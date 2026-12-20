import html as html_lib
import json
import re
from typing import Any, Iterator

SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
META_RE = re.compile(
    r'<meta\b[^>]+(?:property|name)=["\']([^"\']+)["\'][^>]+content=["\']([^"\']*)["\']',
    re.I,
)
META_RE_SWAP = re.compile(
    r'<meta\b[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']([^"\']+)["\']',
    re.I,
)


def parse_count(value: Any, locale: str | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")) or value < 0 or not value.is_integer():
            return None
        return int(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or re.search(r"[kKmM]$", text):
        return None
    if re.fullmatch(r"\d+", text):
        return int(text)
    if locale == "en-US" and re.fullmatch(r"\d{1,3}(,\d{3})+", text):
        return int(text.replace(",", ""))
    if locale == "vi-VN" and re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        return int(text.replace(".", ""))
    return None


def parse_duration(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")) or value < 0:
            return None
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        return int(value.strip())
    return None


def extract_json_blobs(page: str) -> list[Any]:
    blobs: list[Any] = []
    for attrs, body in SCRIPT_RE.findall(page or ""):
        raw = body.strip()
        if not raw:
            continue
        if "application/json" not in attrs.lower() and not raw.startswith(("{", "[")):
            continue
        try:
            blobs.append(json.loads(raw))
        except (ValueError, RecursionError):
            continue
    return blobs


def walk(node: Any) -> Iterator[Any]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        if isinstance(current, dict):
            stack.extend(reversed(list(current.values())))
        elif isinstance(current, list):
            stack.extend(reversed(current))
        elif isinstance(current, str) and current[:1] in "{[":
            try:
                stack.append(json.loads(current))
            except (ValueError, RecursionError):
                pass


def meta_content(page: str, key: str) -> str | None:
    wanted = key.lower()
    for name, content in META_RE.findall(page or ""):
        if name.lower() == wanted:
            return html_lib.unescape(content).strip()
    for content, name in META_RE_SWAP.findall(page or ""):
        if name.lower() == wanted:
            return html_lib.unescape(content).strip()
    return None


def nested_count(node: Any) -> int | None:
    if isinstance(node, dict):
        for key in ("count", "total_count", "COUNT"):
            parsed = parse_count(node.get(key))
            if parsed is not None:
                return parsed
        return None
    return parse_count(node)
