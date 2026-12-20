from dataclasses import dataclass


@dataclass
class ParsedPost:
    content: str | None = None
    reactions: int | None = None
    comments: int | None = None
    shares: int | None = None
    login_required: bool = False
    not_found: bool = False

    def has_data(self) -> bool:
        return self.content is not None or any(
            value is not None for value in (self.reactions, self.comments, self.shares)
        )
