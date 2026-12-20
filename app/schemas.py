from pydantic import BaseModel, Field


class MetricsRequest(BaseModel):
    url: str = Field(min_length=1)
    max_age_seconds: int | None = Field(default=None, ge=0)
    refresh: bool = False


class MetricsValues(BaseModel):
    reactions: int | None
    comments: int | None
    shares: int | None


class MetricsSuccess(BaseModel):
    ok: bool = True
    platform: str
    url: str
    canonical_url: str
    content: str | None
    metrics: MetricsValues


class ErrorBody(BaseModel):
    code: str
    message: str


class MetricsError(BaseModel):
    ok: bool = False
    error: ErrorBody
