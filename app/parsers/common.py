from dataclasses import dataclass, field


TRACKED_FIELDS = (
    "post_id",
    "content",
    "published_at",
    "content_type",
    "video_duration_seconds",
    "image_count",
    "visibility",
    "author.id",
    "author.name",
    "author.profile_url",
    "author.avatar_url",
    "metrics.reactions",
    "metrics.comments",
    "metrics.shares",
    "metrics.views",
)


@dataclass
class ParsedPost:
    content: str | None = None
    reactions: int | None = None
    comments: int | None = None
    shares: int | None = None
    views: int | None = None
    post_id: str | None = None
    published_at: str | None = None
    content_type: str | None = None
    video_duration_seconds: int | None = None
    image_count: int | None = None
    visibility: str | None = None
    author_id: str | None = None
    author_name: str | None = None
    author_profile_url: str | None = None
    author_avatar_url: str | None = None
    matched: bool = False
    identity_mismatch: bool = False
    login_required: bool = False
    not_found: bool = False
    private: bool = False
    identity_tokens: set[str] = field(default_factory=set)
    object_ids: dict[str, set[str]] = field(default_factory=dict)
    post_id_kind: str | None = None
    metric_sources: dict[str, str] = field(default_factory=dict)
    share_page_evidence: list[str] = field(default_factory=list)

    def has_data(self) -> bool:
        return self.content is not None or any(
            value is not None for value in (self.reactions, self.comments, self.shares, self.views)
        )

    def missing_fields(self) -> list[str]:
        values = {
            "post_id": self.post_id,
            "content": self.content,
            "published_at": self.published_at,
            "content_type": None if self.content_type in (None, "unknown") else self.content_type,
            "video_duration_seconds": self.video_duration_seconds,
            "image_count": self.image_count,
            "visibility": None if self.visibility in (None, "unknown") else self.visibility,
            "author.id": self.author_id,
            "author.name": self.author_name,
            "author.profile_url": self.author_profile_url,
            "author.avatar_url": self.author_avatar_url,
            "metrics.reactions": self.reactions,
            "metrics.comments": self.comments,
            "metrics.shares": self.shares,
            "metrics.views": self.views,
        }
        return [name for name in TRACKED_FIELDS if values[name] is None]
