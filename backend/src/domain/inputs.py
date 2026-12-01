from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Code = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9-]{0,19}$")]


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    bay: Code
    cable: Code
    meters: int = Field(ge=1, le=100)
    seal: Literal["red", "blue"] | None = None


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    dispatch: list[Line] = Field(max_length=400)
    receipt: list[Line] = Field(max_length=400)

    @model_validator(mode="after")
    def require_movement(self):
        if not (self.dispatch or self.receipt):
            raise ValueError("交付和回收至少有一条记录")
        return self
