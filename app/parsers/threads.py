import re
from urllib.parse import urlsplit

from app.htmlutil import extract_json_blobs, meta_content, parse_count, walk
from app.parsers.common import ParsedPost
from app.timeutil import to_utc_iso

SHORTCODE_RE = re.compile(r"/(?:post|t|share)/([^/?#]+)/?", re.I)


def _shortcode(url: str) -> str | None:
    match = SHORTCODE_RE.search(urlsplit(url).path)
    return match.group(1) if match else None


def _caption(node: dict) -> str | None:
    caption = node.get("caption")
    if isinstance(caption, dict) and isinstance(caption.get("text"), str):
        return caption["text"]
    if isinstance(caption, str):
        return caption
    if isinstance(node.get("text"), str) and node.get("code"):
        return node["text"]
    return None


def _info(node: dict) -> dict:
    info = node.get("text_post_app_info")
    return info if isinstance(info, dict) else {}


def _shares(info: dict) -> int | None:
    reshare = parse_count(info.get("reshare_count"))
    if reshare is not None:
        return reshare
    repost = parse_count(info.get("repost_count"))
    quote = parse_count(info.get("quote_count"))
    if repost is None and quote is None:
        return None
    return (repost or 0) + (quote or 0)


def parse_threads(page: str, url: str) -> ParsedPost:
    result = ParsedPost()
    shortcode = _shortcode(url)
    lowered = (page or "").lower()

    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            info = _info(node)
            code = node.get("code") or node.get("shortcode")
            if info.get("is_post_unavailable") and (not shortcode or code == shortcode or code is None):
                result.not_found = True
            if shortcode and code != shortcode:
                continue
            if not code and "like_count" not in node:
                continue
            content = _caption(node)
            reactions = parse_count(node.get("like_count"))
            comments = parse_count(info.get("direct_reply_count"))
            if comments is None:
                comments = parse_count(node.get("reply_count") or info.get("reply_count"))
            shares = _shares(info)
            if content is None and reactions is None and comments is None and shares is None:
                continue
            if shortcode and code != shortcode:
                continue
            result.content = content if content is not None else ""
            result.reactions = reactions
            result.comments = comments
            result.shares = shares
            result.post_id = str(code)
            result.identity_tokens.add(str(code))
            result.matched = True
            result.published_at = to_utc_iso(node.get("taken_at"))
            user = node.get("user") if isinstance(node.get("user"), dict) else {}
            if user.get("id") is not None:
                result.author_id = str(user.get("id"))
            result.author_name = user.get("full_name") or user.get("username")
            username = user.get("username")
            if isinstance(username, str) and username:
                result.author_profile_url = f"https://www.threads.com/@{username}"
            avatar = user.get("profile_pic_url")
            if isinstance(avatar, str) and avatar.startswith("https://"):
                result.author_avatar_url = avatar
            result.content_type = "text" if content else "unknown"
            result.visibility = "public"
            result.not_found = False
            return result

    description = meta_content(page, "og:description")
    if description:
        result.content = description
        return result

    if "this post is unavailable" in lowered or "post isn't available" in lowered:
        result.not_found = True
    if "login" in lowered and "password" in lowered and "like_count" not in lowered:
        result.login_required = True
    return result
