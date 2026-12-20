import re
from urllib.parse import urlsplit

from app.htmlutil import extract_json_blobs, meta_content, nested_count, parse_count, walk
from app.parsers.common import ParsedPost

SHORTCODE_RE = re.compile(r"/(?:p|reel|reels|tv)/([^/?#]+)/?", re.I)
OG_COUNTS_RE = re.compile(
    r"([\d.,]+[kKmM]?)\s+likes?,\s+([\d.,]+[kKmM]?)\s+comments?",
    re.I,
)


def _shortcode(url: str) -> str | None:
    match = SHORTCODE_RE.search(urlsplit(url).path)
    return match.group(1) if match else None


def _caption_from_node(node: dict) -> str | None:
    caption = node.get("caption")
    if isinstance(caption, dict) and isinstance(caption.get("text"), str):
        return caption["text"]
    if isinstance(caption, str):
        return caption
    edge = node.get("edge_media_to_caption")
    if isinstance(edge, dict):
        edges = edge.get("edges")
        if isinstance(edges, list) and edges:
            first = edges[0]
            if isinstance(first, dict):
                text = ((first.get("node") or {}) if isinstance(first.get("node"), dict) else {}).get("text")
                if isinstance(text, str):
                    return text
    return None


def _likes_from_node(node: dict) -> int | None:
    for key in ("like_count", "likeCount"):
        parsed = parse_count(node.get(key))
        if parsed is not None:
            return parsed
    for key in ("edge_liked_by", "edge_media_preview_like"):
        parsed = nested_count(node.get(key))
        if parsed is not None:
            return parsed
    return None


def _comments_from_node(node: dict) -> int | None:
    for key in ("comment_count", "commentCount"):
        parsed = parse_count(node.get(key))
        if parsed is not None:
            return parsed
    for key in ("edge_media_to_comment", "edge_media_to_parent_comment"):
        parsed = nested_count(node.get(key))
        if parsed is not None:
            return parsed
    return None


def _shares_from_node(node: dict) -> int | None:
    for key in ("share_count", "reshare_count", "media_share_count"):
        parsed = nested_count(node.get(key)) if isinstance(node.get(key), dict) else parse_count(node.get(key))
        if parsed is not None:
            return parsed
    return None


def _matches_shortcode(node: dict, shortcode: str | None) -> bool:
    if not shortcode:
        return True
    code = node.get("shortcode") or node.get("code")
    return code == shortcode


def _looks_like_media(node: dict) -> bool:
    return any(
        key in node
        for key in (
            "like_count",
            "comment_count",
            "edge_media_preview_like",
            "edge_liked_by",
            "edge_media_to_comment",
            "caption",
            "edge_media_to_caption",
        )
    )


def parse_instagram(page: str, url: str) -> ParsedPost:
    result = ParsedPost()
    shortcode = _shortcode(url)
    lowered = (page or "").lower()

    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict) or not _looks_like_media(node):
                continue
            if not _matches_shortcode(node, shortcode):
                continue
            content = _caption_from_node(node)
            reactions = _likes_from_node(node)
            comments = _comments_from_node(node)
            shares = _shares_from_node(node)
            if content is None and reactions is None and comments is None:
                continue
            result.content = content if content is not None else ""
            result.reactions = reactions
            result.comments = comments
            result.shares = shares
            return result

    description = meta_content(page, "og:description")
    if description:
        counts = OG_COUNTS_RE.search(description)
        if counts:
            result.reactions = parse_count(counts.group(1))
            result.comments = parse_count(counts.group(2))
        caption_split = re.split(r":\s+", description, maxsplit=1)
        result.content = caption_split[1] if len(caption_split) == 2 else description
        result.shares = None
        return result

    if "login" in lowered and ("password" in lowered or "loginform" in lowered.replace("_", "")):
        result.login_required = True
    if "sorry, this page isn't available" in lowered or "page isn't available" in lowered:
        result.not_found = True
    return result
