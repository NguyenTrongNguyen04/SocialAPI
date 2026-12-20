import re

from app.htmlutil import extract_json_blobs, meta_content, parse_count, walk
from app.parsers.common import ParsedPost

COUNT_PATTERNS = {
    "reactions": [
        re.compile(r'"numLikes"\s*:\s*(\d+)'),
        re.compile(r'"reactionCount"\s*:\s*(\d+)'),
        re.compile(r'data-num-reactions="(\d+)"'),
    ],
    "comments": [
        re.compile(r'"numComments"\s*:\s*(\d+)'),
        re.compile(r'"commentCount"\s*:\s*(\d+)'),
        re.compile(r'data-num-comments="(\d+)"'),
    ],
    "shares": [
        re.compile(r'"numShares"\s*:\s*(\d+)'),
        re.compile(r'"shareCount"\s*:\s*(\d+)'),
    ],
}


def _first_count(page: str, patterns: list[re.Pattern]) -> int | None:
    for pattern in patterns:
        match = pattern.search(page or "")
        if match:
            return parse_count(match.group(1))
    return None


def parse_linkedin(page: str, url: str) -> ParsedPost:
    result = ParsedPost()
    result.reactions = _first_count(page, COUNT_PATTERNS["reactions"])
    result.comments = _first_count(page, COUNT_PATTERNS["comments"])
    result.shares = _first_count(page, COUNT_PATTERNS["shares"])

    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            if result.reactions is None:
                result.reactions = parse_count(node.get("numLikes") or node.get("reactionCount"))
            if result.comments is None:
                result.comments = parse_count(node.get("numComments") or node.get("commentCount"))
            if result.shares is None:
                result.shares = parse_count(node.get("numShares") or node.get("shareCount"))
            text = node.get("text") or node.get("commentary")
            if result.content is None and isinstance(text, str) and len(text) > 20:
                result.content = text

    description = meta_content(page, "og:description") or meta_content(page, "og:title")
    if result.content is None and description:
        result.content = description
    activity = re.search(r"(?:activity|ugcPost)[:%](\d+)", url or "", re.I)
    if activity and activity.group(1) in (page or ""):
        result.post_id = activity.group(1)
        result.identity_tokens.add(activity.group(1))
        result.matched = True
    if result.content:
        result.content_type = "unknown"
    if result.has_data():
        result.visibility = "public"

    lowered = (page or "").lower()
    if not result.has_data() and ("page not found" in lowered or "this post cannot be displayed" in lowered):
        result.not_found = True
    if not result.has_data() and "sign in" in lowered and "join now" in lowered:
        result.login_required = True
    return result
