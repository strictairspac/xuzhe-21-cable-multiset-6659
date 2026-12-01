from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.inputs import Line, Payload


class BatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=100)
    data: Payload


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_id: UUID


class HandoffCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=100)
    dispatch_pages: int = Field(ge=0, le=1000)
    receipt_pages: int = Field(ge=0, le=1000)


class PageSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: Literal["dispatch", "receipt"]
    page: int = Field(ge=1, le=1000)
    lines: list[Line] = Field(max_length=1000)
