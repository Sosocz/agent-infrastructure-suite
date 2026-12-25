"""Conservative orphan candidates from reported observations and current Sync leases."""

from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, Field, StrictBool, model_validator

from backend.schemas import Id, Input

Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class ResourceObservation(Input):
    resource: Id
    owner: Key
    epoch: Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)]
    observed_at: AwareDatetime
    exists: StrictBool


class LifecycleRequest(Input):
    workspace: Key
    observations: list[ResourceObservation] = Field(min_length=1, max_length=512)
    max_age_seconds: Annotated[int, Field(strict=True, ge=1, le=3600)]

    @model_validator(mode="after")
    def unique_resources(self):
        if len({o.resource for o in self.observations}) != len(self.observations):
            raise ValueError("duplicate_resource")
        return self


def classify(observation, lease, clock, max_age_seconds):
    age = (clock - observation.observed_at).total_seconds()
    if age < 0 or age > max_age_seconds:
        return "unknown"
    if not observation.exists:
        return "absent"
    if lease is None:
        return "unknown"
    # A renewal raises the epoch of the same hold: every epoch since its first one names this lease.
    first = lease.get("first_epoch", lease["epoch"])
    if lease["owner"] != observation.owner or not first <= observation.epoch <= lease["epoch"]:
        return "unknown"
    if lease["expires_at"] and datetime.fromisoformat(lease["expires_at"]) > clock:
        return "retained"
    return "orphan_candidate"
