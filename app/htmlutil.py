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


def parse_count(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        return int(value) if value >= 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip().lower().replace(" ", "")
    if not text:
        return None
    multiplier = 1
    if text.endswith("k"):
        multiplier = 1_000
        text = text[:-1]
    elif text.endswith("m"):
        multiplier = 1_000_000
        text = text[:-1]
    text = text.replace(",", "")
    try:
        number = float(text)
    except ValueError:
        digits = re.sub(r"[^\d]", "", value)
        return int(digits) if digits else None
    result = int(number * multiplier)
    return result if result >= 0 else None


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
