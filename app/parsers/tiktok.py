from app.htmlutil import extract_json_blobs, parse_count, parse_duration, walk
from app.parsers.common import ParsedPost
from app.timeutil import to_utc_iso

MISSING_STATUS = {10204, 10216, 10217, 10221, 10222}


def parse_tiktok(page: str, url: str) -> ParsedPost:
    result = ParsedPost()
    lowered = (page or "").lower()
    if "wafchallenge" in lowered or ("please wait" in lowered and "__universal_data_for_rehydration__" not in lowered):
        return result
    if ("login-title" in lowered or "log in to tiktok" in lowered) and "__universal_data_for_rehydration__" not in lowered:
        result.login_required = True
        return result

    for blob in extract_json_blobs(page):
        if not isinstance(blob, dict):
            continue
        scope = blob.get("__DEFAULT_SCOPE__")
        if not isinstance(scope, dict):
            continue
        detail = scope.get("webapp.video-detail") or scope.get("webapp.reflow.video.detail")
        if not isinstance(detail, dict):
            continue
        status = detail.get("statusCode")
        if isinstance(status, int) and status in MISSING_STATUS:
            result.not_found = True
            return result
        item = ((detail.get("itemInfo") or {}) if isinstance(detail.get("itemInfo"), dict) else {}).get("itemStruct")
        if not isinstance(item, dict):
            if isinstance(status, int) and status != 0:
                result.not_found = True
                return result
            continue
        stats = item.get("stats") if isinstance(item.get("stats"), dict) else {}
        desc = item.get("desc")
        result.content = desc if isinstance(desc, str) else ""
        result.reactions = parse_count(stats.get("diggCount"))
        result.comments = parse_count(stats.get("commentCount"))
        result.shares = parse_count(stats.get("shareCount"))
        result.views = parse_count(stats.get("playCount"))
        _fill_tiktok_metadata(result, item)
        return result

    # Fallback: walk any JSON for a stats object that looks like a TikTok item.
    for blob in extract_json_blobs(page):
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            stats = node.get("stats")
            if isinstance(stats, dict) and "diggCount" in stats and "desc" in node:
                desc = node.get("desc")
                result.content = desc if isinstance(desc, str) else ""
                result.reactions = parse_count(stats.get("diggCount"))
                result.comments = parse_count(stats.get("commentCount"))
                result.shares = parse_count(stats.get("shareCount"))
                result.views = parse_count(stats.get("playCount"))
                _fill_tiktok_metadata(result, node)
                return result
    return result


def _fill_tiktok_metadata(result: ParsedPost, item: dict) -> None:
    post_id = item.get("id")
    if post_id is not None:
        result.post_id = str(post_id)
        result.identity_tokens.add(str(post_id))
        result.matched = True
    result.published_at = to_utc_iso(item.get("createTime"))
    author = item.get("author") if isinstance(item.get("author"), dict) else {}
    if author:
        result.author_id = str(author.get("id")) if author.get("id") is not None else None
        result.author_name = author.get("nickname") or author.get("uniqueId")
        unique_id = author.get("uniqueId")
        if isinstance(unique_id, str) and unique_id:
            result.author_profile_url = f"https://www.tiktok.com/@{unique_id}"
        avatar = author.get("avatarThumb") or author.get("avatarMedium") or author.get("avatarLarger")
        if isinstance(avatar, str) and avatar.startswith("https://"):
            result.author_avatar_url = avatar
    image_post = item.get("imagePost") if isinstance(item.get("imagePost"), dict) else None
    images = image_post.get("images") if image_post else None
    video = item.get("video") if isinstance(item.get("video"), dict) else None
    if isinstance(images, list):
        result.image_count = len(images)
        result.content_type = "carousel" if len(images) > 1 else "image"
    elif video:
        result.content_type = "video"
        result.video_duration_seconds = parse_duration(video.get("duration"))
        result.image_count = 0
    elif result.content:
        result.content_type = "text"
    else:
        result.content_type = "unknown"
    if item.get("secret") is True or item.get("forFriend") is True:
        result.private = True
        result.visibility = "private"
    else:
        result.visibility = "public"
