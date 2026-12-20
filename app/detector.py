from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit, urlunsplit

from app.errors import ApiError

PLATFORM_HOSTS = {
    "facebook": ("facebook.com", "fb.com", "fb.watch"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com", "instagr.am"),
    "threads": ("threads.com", "threads.net"),
    "linkedin": ("linkedin.com", "lnkd.in"),
}


@dataclass(frozen=True)
class DetectedUrl:
    platform: str
    url: str
    host: str


def _hostname(url: str) -> tuple[str, str]:
    raw = (url or "").strip()
    if not raw:
        raise ApiError("INVALID_URL", "URL khong hop le")
    parts = urlsplit(raw)
    if parts.scheme != "https":
        raise ApiError("INVALID_URL", "Chi chap nhan URL https")
    if parts.username or parts.password:
        raise ApiError("INVALID_URL", "URL khong duoc chua thong tin dang nhap")
    if parts.port not in (None, 443):
        raise ApiError("INVALID_URL", "URL chi chap nhan cong 443")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise ApiError("INVALID_URL", "URL khong hop le")
    if host == "localhost" or host.endswith(".localhost"):
        raise ApiError("INVALID_URL", "URL noi bo khong duoc phep")
    try:
        ip_address(host)
    except ValueError:
        pass
    else:
        raise ApiError("INVALID_URL", "URL noi bo khong duoc phep")
    normalized = urlunsplit(("https", parts.netloc, parts.path or "/", parts.query, ""))
    return host, normalized


def host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def platform_for_host(host: str) -> str | None:
    for platform, domains in PLATFORM_HOSTS.items():
        if any(host_matches(host, domain) for domain in domains):
            return platform
    return None


def detect_platform(url: str) -> DetectedUrl:
    host, normalized = _hostname(url)
    platform = platform_for_host(host)
    if platform is None:
        # Distinguish blocked local-looking hosts already handled; unknown public hosts are unsupported.
        if "." not in host:
            raise ApiError("INVALID_URL", "URL khong hop le")
        raise ApiError("UNSUPPORTED_URL", "URL không thuộc Facebook, TikTok, Instagram, Threads hoặc LinkedIn")
    return DetectedUrl(platform=platform, url=normalized, host=host)


def assert_same_platform(url: str, platform: str) -> str:
    detected = detect_platform(url)
    if detected.platform != platform:
        raise ApiError("UPSTREAM_ERROR", "Redirect ra ngoai nen tang dang xu ly")
    return detected.url
