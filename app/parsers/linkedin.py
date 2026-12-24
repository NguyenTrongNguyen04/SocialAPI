import re
from html.parser import HTMLParser
from urllib.parse import unquote

from app.htmlutil import extract_json_blobs, meta_content, parse_count, walk
from app.identity import extract_identity
from app.parsers.common import ParsedPost
from app.detector import detect_platform
from app.errors import ApiError
from app.timeutil import to_utc_iso


def _structured_post(node: dict, target_ids: set[str]) -> ParsedPost | None:
    if node.get('@type') != 'SocialMediaPosting':
        return None
    url = node.get('@id')
    try:
        if not isinstance(url, str) or detect_platform(url).platform != 'linkedin':
            return None
        matched = extract_identity('linkedin', url).tokens & target_ids
    except (ValueError, ApiError):
        return None
    if not matched:
        return None
    body = node.get('articleBody')
    result = ParsedPost(content=body if isinstance(body, str) else None)
    stats = node.get('interactionStatistic')
    for stat in stats if isinstance(stats, list) else [stats]:
        if not isinstance(stat, dict):
            continue
        action = stat.get('interactionType')
        if isinstance(action, dict):
            action = action.get('@type')
        if not isinstance(action, str):
            continue
        field = {
            'LikeAction':'reactions', 'CommentAction':'comments', 'ShareAction':'shares',
            'ViewAction':'views',
        }.get(action.removeprefix('https://schema.org/').removeprefix('http://schema.org/'))
        value = parse_count(stat.get('userInteractionCount'))
        if field and value is not None:
            setattr(result, field, value)
            result.metric_sources[field] = 'SocialMediaPosting.interactionStatistic'
    if not result.has_data():
        return None
    result.post_id = sorted(matched)[0]
    result.identity_tokens.update(matched)
    result.matched = True
    result.visibility = 'public'
    result.content_type = 'unknown'
    result.published_at = to_utc_iso(node.get('datePublished'))
    return result


class _CanonicalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'link' and 'canonical' in (attrs.get('rel') or '').lower().split():
            self.urls.add(attrs.get('href'))


def _ugc_alias(page, requested):
    if (requested.kind or '').lower() != 'ugcpost':
        return None
    links = _CanonicalLinks()
    links.feed(page)
    og = meta_content(page, 'og:url')
    if links.urls != {og} or not og:
        return None
    try:
        if detect_platform(og).platform != 'linkedin':
            return None
        target = extract_identity('linkedin', og)
        return target if target.kind == 'activity' and target.known() else None
    except (ValueError, ApiError):
        return None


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
    alias = _ugc_alias(page, requested)

    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            structured = _structured_post(node, target_ids)
            if structured:
                return structured
            if alias:
                structured = _structured_post(node, alias.tokens)
                if structured:
                    structured.object_ids = {
                        'activity': set(alias.tokens),
                        'ugcpost': set(requested.tokens),
                    }
                    structured.post_id = sorted(requested.tokens)[0]
                    structured.post_id_kind = 'ugcpost'
                    structured.identity_tokens.update(requested.tokens)
                    return structured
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
