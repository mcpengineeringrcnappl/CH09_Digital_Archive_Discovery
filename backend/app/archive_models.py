from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ArchiveModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppError(Exception):
    def __init__(self, category: str, message: str, status: int = 400, retryable: bool = False):
        super().__init__(message)
        self.category = category
        self.message = message
        self.status = status
        self.retryable = retryable


class CatalogueQuery(ArchiveModel):
    workspace_id: Literal["archive-east", "archive-west"]
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=10, ge=1, le=20)
    cursor: str | None = Field(default=None, max_length=512)


class ArchiveRequestInput(ArchiveModel):
    workspace_id: Literal["archive-east", "archive-west"]
    query: str = Field(default="", max_length=200)
    limit: int = Field(default=10, ge=1, le=20)
    cursor: str | None = Field(default=None, max_length=512)


class FeedbackInput(ArchiveModel):
    workspace_id: Literal["archive-east", "archive-west"]
    rating: Literal["helpful", "incorrect", "unsafe"]
    reason: str = Field(default="", max_length=500)


class ArchiveRequestOut(ArchiveModel):
    id: str
    actor: str
    workspace_id: str
    status: Literal["completed", "failed"]
    query: str
    result: dict[str, object] | None = None
    error: dict[str, object] | None = None
    created_at: datetime
    correlation_id: str
