import re
from urllib.parse import unquote

from app.htmlutil import extract_json_blobs, meta_content, parse_count, walk
from app.identity import extract_identity
from app.parsers.common import ParsedPost


def _node_ids(node: dict) -> set[str]:
    values = []
    for key in ("urn", "activityUrn", "entityUrn", "id", "activityId"):
        value = node.get(key)
        if isinstance(value, (str, int)):
            values.append(str(value))
    found = set()
    for value in values:
        decoded = unquote(value)
        for match in re.findall(r"(?:activity|ugcPost|share):(\d+)", decoded, re.I):
            found.add(match)
        if decoded.isdigit():
            found.add(decoded)
    return found


def _commentary(node: dict) -> str | None:
    for key in ("commentary", "text", "title"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value
        if isinstance(value, dict) and isinstance(value.get("text"), str):
            return value["text"]
    return None


def parse_linkedin(page: str, url: str) -> ParsedPost:
    result = ParsedPost()
    requested = extract_identity("linkedin", url)
    target_ids = set(requested.tokens)

    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            node_ids = _node_ids(node)
            if target_ids and not (target_ids & node_ids):
                continue
            if not target_ids:
                continue
            content = _commentary(node)
            reactions = parse_count(node.get("numLikes") if "numLikes" in node else node.get("reactionCount"))
            comments = parse_count(node.get("numComments") if "numComments" in node else node.get("commentCount"))
            shares = parse_count(node.get("numShares") if "numShares" in node else node.get("shareCount"))
            if content is None and reactions is None and comments is None and shares is None:
                continue
            result.content = content
            result.reactions = reactions
            result.comments = comments
            result.shares = shares
            result.post_id = next(iter(target_ids & node_ids))
            result.identity_tokens.update(target_ids & node_ids)
            result.matched = True
            result.content_type = "unknown"
            result.visibility = "public"
            return result

    # Short links have no ID until the canonical URL is known. Do not treat page-wide counts as verified.
    if not target_ids:
        description = meta_content(page, "og:description") or meta_content(page, "og:title")
        if description:
            result.content = description
            result.content_type = "unknown"
        return result

    lowered = (page or "").lower()
    if "page not found" in lowered or "this post cannot be displayed" in lowered:
        result.not_found = True
    if "sign in" in lowered and "join now" in lowered:
        result.login_required = True
    return result
