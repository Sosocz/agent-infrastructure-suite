from datetime import datetime
from typing import Any, Literal, NotRequired

from typing_extensions import TypedDict


class Created(TypedDict):
    id: str


class Recorded(TypedDict):
    duplicate: bool


class Bill(TypedDict):
    billed_micros: int
    estimated_micros: int
    failed_micros: int
    total_micros: int
    charges: int
    attempts: int
    by_category: dict[str, int]
    by_model: dict[str, int]
    settled: bool
    known_charges_settled: NotRequired[bool]
    ledger_complete: NotRequired[bool]
    cost_lower_micros: NotRequired[int]
    cost_upper_micros: NotRequired[int | None]


class ExactRatio(TypedDict):
    num: str
    den: str


class Statement(Bill):
    budget_state: NotRequired[Literal["pass", "fail", "unknown"]]
    micros_per_validated_item: NotRequired[ExactRatio | None]
    currency: Literal["EUR"]
    limit_micros: int | None
    over_budget: bool


class Comparison(TypedDict):
    micros_per_validated_item: NotRequired[ExactRatio | None]
    currency: Literal["EUR"]
    by_model: dict[str, int]
    evaluated_jobs: int
    validated_jobs: int
    cost_per_validated_job_micros: int | None


class Forecast(TypedDict):
    currency: Literal["EUR"]
    jobs: int
    sample: int
    forecast_micros: int | None


class SampleAudit(TypedDict):
    """Statistical certification state (R15). Absent from exhaustive contracts."""

    mode: Literal["statistical"]
    method: Literal["ppr_confidence_sequence"]
    risk_limit: str
    prior: list[int]
    population: int
    tolerance: int
    audit_started: bool
    state: Literal["not_started", "continue", "certified", "proved", "refuted"]
    guarantee: Literal["statistical", "exact"] | None
    checked: int
    defects: int
    seed_digest: NotRequired[str]


class Report(TypedDict):
    job_id: str
    certification: NotRequired[SampleAudit]
    valid: bool
    threshold_state: NotRequired[Literal["pass", "fail", "unknown"]]
    decision: NotRequired[Literal["accept", "reject", "unknown"]]
    violations: list[str]
    rules: dict[str, Any]


class Summary(Created):
    name: str
    created_at: datetime
    closed_at: datetime | None
    status: Literal["open", "closed", "complete", "incomplete"]


class Receipt(Summary, total=False):
    verified_weight: int
    impossible_weight: int
    unknown_weight: int
    conflict_count: int
    coverage_lower: ExactRatio
    coverage_upper: ExactRatio
    expected: int
    validated: int
    claimed: int
    overclaimed: int
    contradictions: int
    critical_missing_count: int
    errors: int
    skipped: int
    duplicates: int
    ratio: float
    weighted_ratio: float
    done_weight: int
    total_weight: int
    formats: list[str]
    costs: Bill
    contract: Report


class Entry(TypedDict):
    id: str
    created_at: datetime
    version: int
    summary: dict[str, Any]


class Page(TypedDict):
    items: list[Entry]
    limit: int
    offset: int
    has_more: bool
