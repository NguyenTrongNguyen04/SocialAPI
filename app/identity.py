import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlsplit

TIKTOK_ID_RE = re.compile(r"/(?:video|photo)/(\d+)")
INSTAGRAM_CODE_RE = re.compile(r"/(?:p|reel|reels|tv)/([^/?#]+)")
THREADS_CODE_RE = re.compile(r"/(?:post|t)/([^/?#]+)")
FACEBOOK_REEL_RE = re.compile(r"/(?:reel|reels|videos)/(\d+)")
FACEBOOK_POST_RE = re.compile(r"/posts/([^/?#]+)")
PFBID_RE = re.compile(r"pfbid[A-Za-z0-9]+")
LINKEDIN_URN_RE = re.compile(r"urn:li:(activity|ugcPost|share):(\d+)", re.I)
LINKEDIN_SLUG_RE = re.compile(r"(?:^|[-_/])(activity|ugcPost|share)-(\d+)(?:[-_/]|$)", re.I)


@dataclass
class PostIdentity:
    tokens: set[str] = field(default_factory=set)
    kind: str | None = None

    def known(self) -> bool:
        return bool(self.tokens)


def _add(identity: PostIdentity, value: str | None) -> None:
    if value:
        identity.tokens.add(str(value))


def extract_identity(platform: str, url: str) -> PostIdentity:
    identity = PostIdentity()
    parts = urlsplit(url or "")
    path = parts.path or ""
    query = parse_qs(parts.query)

    if platform == "tiktok":
        match = TIKTOK_ID_RE.search(path)
        if match:
            _add(identity, match.group(1))
            identity.kind = "video"
        return identity

    if platform == "instagram":
        match = INSTAGRAM_CODE_RE.search(path)
        if match:
            _add(identity, match.group(1))
            identity.kind = "shortcode"
        return identity

    if platform == "threads":
        match = THREADS_CODE_RE.search(path)
        if match:
            _add(identity, match.group(1))
            identity.kind = "shortcode"
        return identity

    if platform == "facebook":
        reel = FACEBOOK_REEL_RE.search(path)
        if reel:
            _add(identity, reel.group(1))
            identity.kind = "video"
            return identity
        post = FACEBOOK_POST_RE.search(path)
        if post:
            _add(identity, post.group(1))
            identity.kind = identity.kind or "post"
            return identity
        for pfbid in PFBID_RE.findall(path):
            _add(identity, pfbid)
            identity.kind = identity.kind or "post"
        if identity.known():
            return identity
        for key in ("story_fbid", "fbid", "v"):
            for value in query.get(key, []):
                if value.isdigit() or PFBID_RE.fullmatch(value):
                    _add(identity, value)
                    identity.kind = 'video' if key == 'v' else 'post'
            if identity.known():
                # One identity source at a time; never combine story IDs and
                # video IDs merely because both occur in a query string.
                return identity
        return identity

    if platform == "linkedin":
        decoded = unquote(url or "")
        for kind, value in LINKEDIN_URN_RE.findall(decoded):
            _add(identity, value)
            identity.kind = kind
        for kind, value in LINKEDIN_SLUG_RE.findall(unquote(path)):
            _add(identity, value)
            identity.kind = identity.kind or kind
        return identity

    return identity


def identities_overlap(requested: PostIdentity, parsed_tokens: set[str]) -> bool:
    if not requested.known() or not parsed_tokens:
        return False
    return bool(requested.tokens & parsed_tokens)
