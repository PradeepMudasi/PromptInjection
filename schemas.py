
from pydantic import BaseModel, Field
from typing import Any, Optional


class StandardResponse(BaseModel):
    success: bool
    message: str
    data: Optional[Any] = None


class IndustrialInputRequest(BaseModel):
    source_type: str = Field(
        ...,
        description="Source of input: ticket, log, operator_note, or document"
    )
    source_id: str
    factory_id: str
    content: str = Field(..., min_length=1)
    metadata: Optional[dict] = None


class IndustrialInputResponse(BaseModel):
    success: bool
    message: str
    input_id: Optional[int] = None
    status: str
