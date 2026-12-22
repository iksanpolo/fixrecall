from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)


ID = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
]
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)
]
ExactText = Annotated[str, StringConstraints(min_length=1, max_length=12000)]
Count = Annotated[int, Field(strict=True, ge=0)]
Nonnegative = Annotated[float, Field(strict=True, ge=0)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TenantCreate(Contract):
    tenant_id: ID


class Tenant(TenantCreate):
    datapack_id: str


class TicketCreate(Contract):
    ticket_id: ID
    symptoms: Text
    version: ID | None = None
    environment: ID | None = None


class Ticket(TicketCreate):
    tenant_id: ID


class RevisionCreate(Contract):
    request_id: ID
    fix_id: ID
    version: ID
    environment: ID
    answer: Text
    approved_by: ID
    evidence_refs: Annotated[list[Text], Field(min_length=1, max_length=20)]
    parent_revision_id: ID | None = None


class MemoryRevision(RevisionCreate):
    tenant_id: ID
    revision_id: ID
    created_at: datetime
    status: Literal["pending", "active", "withdrawn"]
    sync_status: Literal["queued", "running", "waiting", "blocked", "done"]
    sync_step: str


class DecisionRequest(Contract):
    fix_id: ID
    candidate: JsonValue = (
        None  # Opaque black-box output is gated, not returned on failure.
    )
    p_correct: Annotated[float, Field(strict=True, ge=0, le=1)] | None = None
    wrong_cost: Annotated[float, Field(strict=True, gt=0)]
    review_cost: Annotated[float, Field(strict=True, ge=0)]


class DecisionTrace(Contract):
    tenant_id: ID
    trace_id: ID
    ticket_id: ID
    fix_id: ID
    created_at: datetime
    version: ID | None
    environment: ID | None
    accepted: bool
    reason: str
    source_ids: list[ID]
    revision_id: ID | None = None
    answer: Text | None = None
    p_correct: float | None
    wrong_cost: float
    review_cost: float


class ReplyCreate(Contract):
    reply_id: ID
    version: ID | None = None
    environment: ID | None = None
    usage: Literal["used", "not_used"] | None = None
    trace_id: ID | None = None
    revision_id: ID | None = None
    confirmed_answer: ExactText | None = None


class ReplyReceipt(ReplyCreate):
    tenant_id: ID
    ticket_id: ID
    created_at: datetime


class ReviewCase(Contract):
    tenant_id: ID
    correction_id: ID
    ticket_id: ID
    reply_id: ID
    trace_id: ID | None
    classification: Literal["affected", "verify"]
    reason: str
    created_at: datetime


class CandidateSource(Contract):
    fix_id: ID
    revision_id: ID
    answer: Text
    evidence_refs: list[Text]


class CandidateSearch(Contract):
    status: Literal["ok", "empty", "missing_scope", "unavailable"]
    sources: list[CandidateSource]


class Strategy(StrEnum):
    DOCS_ONLY = "docs-only"
    MEMORY_HISTORY = "memory-history"
    MEMORY_CORRECTION = "memory-correction"
    STRUCTURED_DATABASE = "structured-database"


class Usage(Contract):
    input_tokens: Count | None = None
    output_tokens: Count | None = None
    tool_calls: Count | None = None
    cost_usd: Nonnegative | None = None
    human_seconds: Nonnegative | None = None


class BenchmarkRunCreate(Contract):
    run_id: ID
    strategy: Strategy
    model: Text
    dataset: ID
    sample_count: Count
    failure_count: Count
    usage: Usage | None = None

    @model_validator(mode="after")
    def counts_consistent(self):
        if self.failure_count > self.sample_count:
            raise ValueError("failure_count exceeds sample_count")
        return self


class BenchmarkRun(BenchmarkRunCreate):
    tenant_id: ID
    created_at: datetime
