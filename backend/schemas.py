from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, model_validator

Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._:/-]{1,128}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Money = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Weight = Annotated[int, Field(strict=True, ge=1, le=10**6)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Scope(Input):
    revision: Id
    data_version: Id
    rule_version: Id


class Job(Input):
    scope: Scope | None = None
    expected_sources: list[Id] = Field(
        default_factory=list,
        max_length=128,
        description="Public observer key IDs required for ledger reconciliation.",
    )
    name: Annotated[str, Field(min_length=1, max_length=100)] = "Mission"
    items: dict[Id, Weight] = Field(min_length=1, max_length=100_000)

    critical: list[Id] = Field(default_factory=list, max_length=100_000)

    @model_validator(mode="after")
    def check_critical(self):
        if len(set(self.expected_sources)) != len(self.expected_sources):
            raise ValueError("Duplicate expected sources")
        if len(set(self.critical)) != len(self.critical) or not set(self.critical).issubset(
            self.items
        ):
            raise ValueError("Invalid critical obligations")
        return self


class Item(Input):
    item: Id
    status: Literal["success", "failed", "skipped", "impossible_for_epoch"]
    attempt: Id | None = None
    sha256: Digest | None = None
    format: Id | None = None


class Charge(Input):
    currency: Literal["EUR"] = Field(
        default="EUR", description="Integer micro-euros only. No conversion."
    )
    charge_id: Id
    category: Literal["model", "tool", "infra", "storage", "human", "other"]
    attempt: Id
    model: Id = "shared"
    amount_micros: Money
    outcome: Literal["success", "failed"]
    basis: Literal["estimated", "billed"]


class Payload(Input):
    reconciliation: Literal["final"] | None = None
    items: list[Item] = Field(default_factory=list, max_length=10000)
    charges: list[Charge] = Field(default_factory=list, max_length=1000)
    review: StrictBool | None = None
    review_digest: Digest | None = None

    @model_validator(mode="after")
    def check_content(self):
        if self.review_digest and self.review is None:
            raise ValueError("Review target requires a review")
        if self.reconciliation is not None:
            if self.review is not None or self.items:
                raise ValueError("Reconciliation must be separate from work and review")
            return self
        if (self.review is None) != bool(self.items or self.charges):
            raise ValueError("An event requires work, costs, or a separate review")
        return self


class Event(Input):
    scope: Scope | None = None
    schema_version: Literal["1.0"] = "1.0"
    event_id: Id = Field(description="Stable retry ID scoped to organization, source key and job.")
    job_id: Id
    agent_id: Id | None = None
    timestamp: AwareDatetime | None = None
    event_type: Literal["mission.observation"] = "mission.observation"
    data: Payload
