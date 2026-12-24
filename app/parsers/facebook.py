import base64
import html as html_lib
import re

from app.htmlutil import extract_json_blobs, meta_content, nested_count, parse_count, walk
from app.parsers.common import ParsedPost
from app.timeutil import to_utc_iso
from app.identity import extract_identity
from app.detector import detect_platform
from app.errors import ApiError

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
PFBID_RE = re.compile(r"pfbid[A-Za-z0-9]+")
REEL_ID_RE = re.compile(r"/(?:reel|reels|videos)/(\d+)", re.I)
ERROR_MARKERS = ("field_exception", "check server logs", "server error")


def _page_title(page: str) -> str:
    match = TITLE_RE.search(page or "")
    if not match:
        return ""
    return re.sub(r"\s+", " ", html_lib.unescape(match.group(1))).strip()


def _normalize_text(value: str) -> str:
    text = html_lib.unescape(value or "")
    text = text.replace('"', " ").replace("“", " ").replace("”", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


def _is_error_text(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in ERROR_MARKERS)


def _story_message(node: dict) -> str | None:
    message = node.get("message")
    text = None
    if isinstance(message, dict) and isinstance(message.get("text"), str):
        text = message["text"]
    elif isinstance(message, str) and node.get("severity") != "ERROR":
        text = message
    if not text or _is_error_text(text):
        return None
    return html_lib.unescape(text)


def _feedback_id(node: dict) -> str | None:
    node_id = node.get("id")
    if isinstance(node_id, str) and node_id.startswith("ZmVlZGJhY2s6"):
        return node_id
    feedback = node.get("feedback")
    if isinstance(feedback, dict) and isinstance(feedback.get("id"), str):
        return feedback["id"]
    return None


def _feedback_metrics(node: dict) -> tuple[int | None, int | None, int | None]:
    feedback = node.get("feedback") if isinstance(node.get("feedback"), dict) else node
    reactions = nested_count(feedback.get("reaction_count"))
    if reactions is None:
        reactions = nested_count(node.get("reaction_count"))
    comments = nested_count(feedback.get("comment_count"))
    if comments is None:
        comments = nested_count(feedback.get("comments"))
    if comments is None:
        rendering = feedback.get("comment_rendering_instance")
        if isinstance(rendering, dict):
            comments = nested_count(rendering.get("comments"))
    if comments is None:
        rendering = node.get("comment_rendering_instance")
        if isinstance(rendering, dict):
            comments = nested_count(rendering.get("comments"))
    if reactions is None:
        reactions = nested_count(feedback.get("unified_reactors"))
    if reactions is None:
        reactions = nested_count(feedback.get("likers"))
    if reactions is None:
        reactions = nested_count(node.get("unified_reactors"))
    if comments is None:
        comments = parse_count(feedback.get("total_comment_count"))
    if comments is None:
        comments = parse_count(node.get("total_comment_count"))
    shares = nested_count(feedback.get("share_count"))
    if shares is None:
        shares = nested_count(node.get("share_count"))
    if shares is None:
        shares = parse_count(feedback.get("share_count_reduced"))
    if shares is None:
        shares = parse_count(node.get("share_count_reduced"))
    return reactions, comments, shares


def _decode_fb_id(value: str) -> str:
    if not value:
        return ""
    try:
        padded = value + ("=" * (-len(value) % 4))
        return base64.b64decode(padded).decode("utf-8", errors="ignore")
    except (ValueError, TypeError):
        return ""


def _merge_metrics(current: ParsedPost, reactions, comments, shares) -> None:
    if current.reactions is None and reactions is not None:
        current.reactions = reactions
    if current.comments is None and comments is not None:
        current.comments = comments
    if current.shares is None and shares is not None:
        current.shares = shares


def _story_haystack(node: dict) -> str:
    node_id = str(node.get("id") or "")
    return " ".join(
        [
            node_id,
            _decode_fb_id(node_id),
            str(node.get("permalink_url") or ""),
            str(node.get("wwwURL") or ""),
            str(node.get("url") or ""),
            str(node.get("post_id") or ""),
            str(node.get("video_id") or node.get("videoId") or ""),
            str(node.get("share_pfbid") or ""),
        ]
    )


def _story_objects(node: dict) -> dict[str, set[str]]:
    objects: dict[str, set[str]] = {}
    def add(kind, value):
        if value is not None and str(value):
            objects.setdefault(kind, set()).add(str(value))
    for key in ("post_id", "video_id", "videoId"):
        value = node.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).isdigit():
            add('post' if key == 'post_id' else 'video', value)
    for key in ('permalink_url', 'wwwURL', 'url'):
        value = node.get(key)
        if not isinstance(value, str):
            continue
        try:
            if detect_platform(value).platform != 'facebook':
                continue
        except (ApiError, ValueError):
            continue
        identity = extract_identity('facebook', value)
        for value_id in identity.tokens:
            add('pfbid' if value_id.startswith('pfbid') else identity.kind or 'post', value_id)
    wrapper = node.get('share_pfbid')
    if isinstance(wrapper, str) and re.fullmatch(r'pfbid[A-Za-z0-9]+', wrapper):
        add('pfbid', wrapper)
    decoded = _decode_fb_id(str(node.get("id") or ""))
    # Known Reel story encoding. The actor ID before :VK: is NOT a post ID.
    video = re.fullmatch(r'S:_I\d+:VK:(\d+)', decoded)
    if video:
        add('video', video.group(1))
    return objects


def _story_tokens(node: dict) -> set[str]:
    return {value for values in _story_objects(node).values() for value in values}


def _story_matches_url(node: dict, url: str) -> bool:
    objects = _story_objects(node)
    requested = extract_identity('facebook', url)
    tokens = objects.get('video', set()) if requested.kind == 'video' else objects.get('post', set()) | objects.get('pfbid', set())
    return bool(requested.tokens & tokens)


def _primary_share_candidate(blobs: list, title: str):
    """Infer only from the primary permalink payload, never news-feed items.

    Facebook can render a wrapper pfbid route whose main node_v2 holds a
    different story pfbid. This is page evidence, not an ID alias mapping.
    """
    normalized_title = _normalize_text(title)
    candidates = {}
    for blob in blobs:
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            bbox = node.get('__bbox')
            if not isinstance(bbox, dict):
                continue
            data = bbox.get('result', {})
            data = data.get('data', {}) if isinstance(data, dict) else {}
            primary = data.get('node_v2') if isinstance(data, dict) else None
            if not isinstance(primary, dict):
                continue
            sections = primary.get('comet_sections')
            content = sections.get('content') if isinstance(sections, dict) else None
            story = content.get('story') if isinstance(content, dict) else None
            if not isinstance(story, dict):
                continue
            text = _story_message(story)
            normalized = _normalize_text(text or '')
            post_id = str(story.get('post_id') or '')
            feedback_id = _feedback_id(story)
            if not post_id.isdigit() or not feedback_id or len(normalized) < 40:
                continue
            if normalized[:40] not in normalized_title:
                continue
            candidates[(post_id, feedback_id, normalized)] = (story, text, feedback_id)
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def parse_facebook(page: str, url: str, *, allow_share_page: bool = False) -> ParsedPost:
    result = ParsedPost()
    title = _page_title(page)
    blobs = extract_json_blobs(page)
    stories: list[tuple[dict, str, str | None]] = []
    metrics_by_feedback: dict[str, ParsedPost] = {}
    loose_best = ParsedPost()

    for blob in blobs:
        for node in walk(blob):
            if not isinstance(node, dict):
                continue
            text = _story_message(node)
            feedback_id = _feedback_id(node)
            if text and (node.get("post_id") or feedback_id or node.get("permalink_url") or node.get("wwwURL")):
                stories.append((node, text, feedback_id))

            reactions, comments, shares = _feedback_metrics(node)
            if feedback_id and any(value is not None for value in (reactions, comments, shares)):
                bucket = metrics_by_feedback.setdefault(feedback_id, ParsedPost())
                _merge_metrics(bucket, reactions, comments, shares)

            if text or any(value is not None for value in (reactions, comments, shares)):
                candidate = ParsedPost(content=text, reactions=reactions, comments=comments, shares=shares)
                score = sum(value is not None for value in (candidate.content, candidate.reactions, candidate.comments, candidate.shares))
                best_score = sum(
                    value is not None
                    for value in (loose_best.content, loose_best.reactions, loose_best.comments, loose_best.shares)
                )
                if score > best_score:
                    loose_best = candidate

    chosen_text = None
    chosen_feedback = None
    chosen_node = None
    for node, text, feedback_id in stories:
        if _story_matches_url(node, url):
            chosen_text, chosen_feedback, chosen_node = text, feedback_id, node
            break
    if chosen_text is None and allow_share_page:
        candidate = _primary_share_candidate(blobs, title)
        if candidate:
            chosen_node, chosen_text, chosen_feedback = candidate
            result.share_page_evidence = ['primary_node_v2_story', 'page_title_prefix', 'keyed_feedback']
    url_has_identity = extract_identity('facebook', url).known()
    if chosen_text is None and not url_has_identity:
        normalized_title = _normalize_text(title)
        for node, text, feedback_id in stories:
            snippet = _normalize_text(text)[:40]
            if snippet and snippet in normalized_title:
                chosen_text, chosen_feedback, chosen_node = text, feedback_id, node
                break
    if chosen_text is None and stories and not url_has_identity:
        chosen_text, chosen_feedback, chosen_node = stories[0][1], stories[0][2], stories[0][0]
    if chosen_text is None and stories and url_has_identity:
        result.identity_mismatch = True

    if chosen_text is not None:
        result.content = chosen_text
        if isinstance(chosen_node, dict):
            tokens = _story_tokens(chosen_node)
            post_id = chosen_node.get("post_id") or chosen_node.get("video_id") or chosen_node.get("videoId")
            if post_id is not None and not str(post_id).startswith("ZmVlZGJhY2s6"):
                result.post_id = str(post_id)
            elif tokens:
                result.post_id = sorted(tokens)[0]
            result.identity_tokens.update(tokens)
            result.object_ids = _story_objects(chosen_node)
            result.post_id_kind = 'post' if chosen_node.get('post_id') is not None else 'video' if chosen_node.get('video_id') or chosen_node.get('videoId') else next((kind for kind, ids in result.object_ids.items() if result.post_id in ids), None)
            result.matched = _story_matches_url(chosen_node, url)
            result.published_at = to_utc_iso(chosen_node.get("creation_time") or chosen_node.get("publish_time"))
            actors = chosen_node.get("actors")
            actor = actors[0] if isinstance(actors, list) and actors and isinstance(actors[0], dict) else None
            if actor:
                if actor.get("id") is not None:
                    result.author_id = str(actor.get("id"))
                result.author_name = actor.get("name")
                profile = actor.get("url") or actor.get("profile_url")
                if isinstance(profile, str) and profile.startswith("https://"):
                    result.author_profile_url = profile
            result.visibility = "public"
            result.content_type = "unknown"
        if chosen_feedback and chosen_feedback in metrics_by_feedback:
            merged = metrics_by_feedback[chosen_feedback]
            result.reactions = merged.reactions
            result.comments = merged.comments
            result.shares = merged.shares
        else:
            # Equal captions are not identity evidence. Only this exact story
            # can supply counts when no keyed feedback fragments are available.
            result.reactions, result.comments, result.shares = _feedback_metrics(chosen_node)
        if result.has_data():
            return result

    targeted = bool(REEL_ID_RE.search(url or "") or PFBID_RE.search(url or ""))
    if (
        not targeted
        and loose_best.has_data()
        and loose_best.content
        and not _is_error_text(loose_best.content)
    ):
        return loose_best

    description = meta_content(page, "og:description")
    if description and not _is_error_text(description):
        result.content = description
        return result

    if title and " - " in title:
        maybe_content = title.split(" - ", 1)[1].strip()
        if maybe_content and maybe_content.lower() != "facebook":
            result.content = maybe_content
            return result

    lowered = (page or "").lower()
    if 'id="login_form"' in lowered or ("/login/" in lowered and 'name="pass"' in lowered):
        result.login_required = True
    if "this content isn't available right now" in lowered:
        result.not_found = True
    return result
