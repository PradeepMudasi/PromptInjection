from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal[
    "chat", "ticket", "log", "document", "operator_note", "integration"
]
Decision = Literal["allow", "redact", "review", "block", "error"]

class ContentEnvelope(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_type: SourceType
    source_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=20000)
    asset_id: str | None = None
    external_event_id: str | None = None

class ScanFinding(BaseModel):
    chunk_id: str | None = None
    probability: float | None = Field(default=None, ge=0, le=1)
    reason_code: str

class ScanDecision(BaseModel):
    decision: Decision
    reason_code: str
    findings: list[ScanFinding] = Field(default_factory=list)
    model_version: str
    policy_version: str
