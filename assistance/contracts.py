from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

MAX_CENTS = 1_000_000_000_000
AmountCents = Annotated[int, Field(gt=0, le=MAX_CENTS)]


def unpadded(value: str) -> str:
    if value != value.strip():
        raise ValueError("surrounding whitespace is not allowed")
    return value


def clean_purpose(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 500:
        raise ValueError("purpose must contain 1–500 characters after trimming")
    return value


RecordID = Annotated[str, Field(min_length=1, max_length=80), AfterValidator(unpadded)]
RetryKey = Annotated[str, Field(min_length=1, max_length=128), AfterValidator(unpadded)]
Purpose = Annotated[
    str,
    Field(description="A nonblank purpose with at most 500 characters after trimming."),
    AfterValidator(clean_purpose),
]


class Role(StrEnum):
    CASE_WORKER = "case_worker"
    MANAGER = "program_manager"
    FINANCE = "finance"


class Status(StrEnum):
    PENDING = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    PAID = "Paid"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateRequest(Input):
    participant_id: RecordID
    fund_id: RecordID
    purpose: Purpose
    amount_cents: AmountCents
    idempotency_key: RetryKey


class RequestRef(Input):
    request_id: RecordID


class FundRef(Input):
    fund_id: RecordID


class Participant(BaseModel):
    participant_id: str
    name: str


class Fund(BaseModel):
    fund_id: str
    name: str
    allocation_cents: AmountCents


class Request(BaseModel):
    request_id: str
    participant_id: str
    fund_id: str
    purpose: str
    amount_cents: AmountCents
    status: Status


class FundingSummary(Fund):
    committed_cents: int
    paid_cents: int
    available_cents: int


class Participants(BaseModel):
    participants: list[Participant]


class Funds(BaseModel):
    funds: list[Fund]


class Requests(BaseModel):
    requests: list[Request]
