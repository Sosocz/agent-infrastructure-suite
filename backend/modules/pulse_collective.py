"""Persist bounded, advisory answer aggregation in the Audit product."""

from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field, model_validator

from backend.core import Tenant
from backend.engines.pulse_collective import estimate
from backend.modules.analysis import compute, model_result
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/audit/collective-advice", tags=["Audit"])
MODEL = "dawid_skene_advice_v1"

Votes = Annotated[dict[Id, Id], Field(min_length=1, max_length=16)]


class CollectiveRequest(Input):
    request_id: Id
    classes: list[Id] = Field(min_length=2, max_length=8)
    answers: dict[Id, Votes] = Field(min_length=1, max_length=256)
    iterations: Annotated[int, Field(strict=True, ge=1, le=100)] = 64
    diagnostic: Literal["disabled", "symmetric_errors"] = "disabled"

    @model_validator(mode="after")
    def valid_label_bank(self):
        classes = set(self.classes)
        if len(classes) != len(self.classes):
            raise ValueError("duplicate_class")
        agents = {agent for votes in self.answers.values() for agent in votes}
        if not 2 <= len(agents) <= 16:
            raise ValueError("agent_count_outside_range")
        if any(label not in classes for votes in self.answers.values() for label in votes.values()):
            raise ValueError("unknown_class")
        return self


def evaluate(*, classes, answers, diagnostic, iterations):
    result = estimate(answers, classes, iterations=iterations)
    diagnostics = result.pop("dependence_warning")
    warning = None
    if diagnostic == "symmetric_errors":
        warning = {
            "assumptions": [
                "symmetric_conditional_errors",
                "comparable_shared_item_populations",
                "single_regime_in_shared_items",
            ],
            "interpretation": "heuristic_model_deviation_only",
            "false_positive_rate_controlled": False,
            "per_agent": diagnostics,
        }
    return result | {
        "model": MODEL,
        "symmetric_error_diagnostic": warning,
    }


@router.post("")
def create_collective_advice(spec: CollectiveRequest, ctx: Tenant) -> dict:
    """Aggregate observed votes as model-based advice without feeding verified outcomes."""
    return compute(ctx, "audit", spec, evaluate)


@router.get("/{id}")
def collective_advice_result(id: Digest, ctx: Tenant) -> dict:
    return model_result(ctx, id, MODEL)
