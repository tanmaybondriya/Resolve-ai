from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.modules.knowledge.models import DocumentCategory


DocumentTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    category: DocumentCategory
    filename: str
    uploaded_by_id: UUID
    chunk_count: int
    created_at: datetime


class DocumentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: DocumentTitle | None = None
    category: DocumentCategory | None = None

    @model_validator(mode="after")
    def check_fields(self) -> "DocumentUpdate":
        if not self.model_fields_set or any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Provide a non-null title or category")
        return self


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    sequence: int
    start_offset: int
    end_offset: int
    content: str


class EmbeddingStatus(BaseModel):
    document_id: UUID
    model: str
    dimensions: int
    chunk_count: int
    generated_count: int
    remaining_count: int
