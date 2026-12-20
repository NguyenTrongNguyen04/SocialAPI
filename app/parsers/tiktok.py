from app.htmlutil import extract_json_blobs, parse_count, walk
from app.parsers.common import ParsedPost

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
                return result
    return result
