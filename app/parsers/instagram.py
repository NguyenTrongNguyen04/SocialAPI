import re
from urllib.parse import urlsplit

from app.htmlutil import extract_json_blobs, meta_content, nested_count, parse_count, parse_duration, walk
from app.parsers.common import ParsedPost
from app.timeutil import to_utc_iso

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
            for metric, keys in {
                'reactions': ('like_count', 'likeCount', 'edge_liked_by', 'edge_media_preview_like'),
                'comments': ('comment_count', 'commentCount', 'edge_media_to_comment', 'edge_media_to_parent_comment'),
                'shares': ('share_count', 'reshare_count', 'media_share_count'),
                'views': ('play_count', 'view_count', 'video_view_count'),
            }.items():
                for key in keys:
                    value = nested_count(node.get(key))
                    if value is not None:
                        if metric == 'views':
                            result.views = value
                        result.metric_sources[metric] = 'media.' + key
                        break
            _fill_instagram_metadata(result, node)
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


def _fill_instagram_metadata(result: ParsedPost, node: dict) -> None:
    code = node.get("shortcode") or node.get("code")
    if isinstance(code, str):
        result.post_id = code
        result.identity_tokens.add(code)
        result.matched = True
    result.published_at = to_utc_iso(node.get("taken_at") or node.get("taken_at_timestamp"))
    user = node.get("user") or node.get("owner")
    if isinstance(user, dict):
        if user.get("id") is not None:
            result.author_id = str(user.get("id"))
        result.author_name = user.get("full_name") or user.get("username")
        username = user.get("username")
        if isinstance(username, str) and username:
            result.author_profile_url = f"https://www.instagram.com/{username}/"
        avatar = user.get("profile_pic_url")
        if isinstance(avatar, str) and avatar.startswith("https://"):
            result.author_avatar_url = avatar
    carousel = node.get("carousel_media")
    if isinstance(carousel, list) and carousel:
        image_count = 0
        video_count = 0
        for item in carousel:
            if not isinstance(item, dict):
                continue
            media_type = item.get("media_type")
            if media_type == 2:
                video_count += 1
            elif media_type == 1:
                image_count += 1
        result.image_count = image_count
        if image_count and video_count:
            result.content_type = "mixed"
        elif video_count:
            result.content_type = "video"
        elif image_count:
            result.content_type = "carousel" if image_count > 1 else "image"
        else:
            result.content_type = "unknown"
    elif node.get("media_type") == 2 or node.get("is_video") is True:
        result.content_type = "video"
        result.image_count = 0
        result.video_duration_seconds = parse_duration(node.get("video_duration"))
    elif node.get("media_type") == 1:
        result.content_type = "image"
        result.image_count = 1
    elif result.content:
        result.content_type = "text"
    result.visibility = "public"
