"""Re-evaluate declared decision rules. No observation, authorization or action here."""

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AwareDatetime, ConfigDict, Field, StrictBool, field_validator, model_validator

from backend.engines import knowledge, transfers
from backend.schemas import Id, Input


class _Record(Input):
    # Never collapse two different identifiers by trimming their keys.
    model_config = ConfigDict(strict=True, str_strip_whitespace=False)


class RecheckFact(_Record):
    version: Id
    current_version: Id | None = None
    observed_at: AwareDatetime = Field(strict=False)
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=10**12)]
    present: StrictBool
    coverage_complete: StrictBool = False
    invalidated: StrictBool = False

    @field_validator("observed_at", mode="before")
    @classmethod
    def timestamp(cls, value):
        if not isinstance(value, datetime) and not (
            isinstance(value, str) and len(value) <= 40 and "T" in value
        ):
            raise ValueError("expected_timestamp_with_offset")
        return value

    @field_validator("observed_at")
    @classmethod
    def normalize(cls, value):
        try:
            return value.astimezone(UTC)
        except OverflowError as exc:
            raise ValueError("utc_out_of_range") from exc

    def state(self, now: datetime) -> str:
        age = knowledge.status(
            self.observed_at,
            now,
            self.ttl_seconds,
            invalidated=self.invalidated,
            source_changed=self.current_version is not None
            and self.current_version != self.version,
        )
        if not age["usable"]:
            return age["status"]
        if self.present:
            return "present"
        return "absent" if self.coverage_complete else "incomplete"


Support = Annotated[list[Id], Field(min_length=1, max_length=32)]


class RecheckClaim(_Record):
    """Any complete support suffices. Exclusions apply to every alternative."""

    supports: list[Support] = Field(min_length=1, max_length=16)
    excludes: list[Id] = Field(default_factory=list, max_length=32)

    def parents(self) -> set[str]:
        return {key for group in self.supports for key in group}

    @model_validator(mode="after")
    def consistent(self):
        if len(set(self.excludes)) != len(self.excludes) or self.parents().intersection(
            self.excludes
        ):
            raise ValueError("inconsistent_exclusions")
        if any(len(set(group)) != len(group) for group in self.supports):
            raise ValueError("duplicate_parent")
        if len({frozenset(group) for group in self.supports}) != len(self.supports):
            raise ValueError("duplicate_alternative")
        return self


class RecheckInput(_Record):
    facts: dict[Id, RecheckFact] = Field(min_length=1, max_length=2048)
    claims: dict[Id, RecheckClaim] = Field(min_length=1, max_length=1024)

    def graph(self):
        return {key: rule.parents() & self.claims.keys() for key, rule in self.claims.items()}

    @model_validator(mode="after")
    def validate_dependencies(self):
        if self.facts.keys() & self.claims.keys():
            raise ValueError("ambiguous_identifier")
        count = sum(
            len(rule.excludes) + sum(map(len, rule.supports)) for rule in self.claims.values()
        )
        if count > 8192:
            raise ValueError("too_many_references")
        nodes = self.facts.keys() | self.claims.keys()
        for rule in self.claims.values():
            if not rule.parents() <= nodes or not set(rule.excludes) <= self.facts.keys():
                raise ValueError("unknown_or_nonfactual_dependency")
        transfers.order(self.graph())
        return self


def _verdict(rule: RecheckClaim, states: dict[str, str]) -> str:
    if any(states[key] == "present" for key in rule.excludes):
        return "contradicted"
    if all(
        any(states[key] in ("absent", "contradicted") for key in group) for group in rule.supports
    ):
        return "contradicted"
    if all(states[key] == "absent" for key in rule.excludes) and any(
        all(states[key] in ("present", "supported") for key in group) for group in rule.supports
    ):
        return "supported"
    return "recheck"


def _propagate(spec, graph, roots, facts, claims):
    affected = transfers.descendants(graph, roots) if roots else set()
    states = facts | claims
    for key in transfers.order({k: graph[k] & affected for k in affected}):
        claims[key] = states[key] = _verdict(spec.claims[key], states)
    return {
        "scope": "declared_dependencies_only",
        "facts": facts.copy(),
        "claims": claims.copy(),
        "affected": sorted(affected),
        "revalidate": sorted(k for k, s in facts.items() if s not in ("present", "absent")),
        "can_execute": False,
    }


def evaluate(spec: RecheckInput, now: datetime) -> dict:
    """Compute the impact cone relative to satisfied literals, without trusting prior verdicts."""
    facts = {key: fact.state(now) for key, fact in spec.facts.items()}
    graph = spec.graph()
    roots = {
        key
        for key, rule in spec.claims.items()
        if any(facts[p] != "present" for p in rule.parents() if p in facts)
        or any(facts[p] != "absent" for p in rule.excludes)
    }
    # By induction on the DAG every literal outside this cone is satisfied.
    claims = dict.fromkeys(spec.claims, "supported")
    return _propagate(spec, graph, roots, facts, claims)


def replay(
    spec: RecheckInput,
    now: datetime,
    events: Iterable[tuple[datetime, dict[str, RecheckFact]]],
) -> Iterator[dict]:
    """Yield a snapshot per local correction batch. Fixed rules and source namespace."""
    spec = spec.model_copy(deep=True)
    initial = evaluate(spec, now)
    facts, claims = initial["facts"], initial["claims"]
    graph = spec.graph()
    index = {k: set() for k in spec.facts}
    for key, rule in spec.claims.items():
        for parent in (rule.parents() | set(rule.excludes)) & index.keys():
            index[parent].add(key)
    for at, updates in events:
        if at.utcoffset() is None or at < now:
            raise ValueError("invalid_replay_clock")
        if not updates.keys() <= index.keys():
            raise ValueError("unknown_source")
        now = at
        spec.facts.update(updates)
        roots = set()
        # A TTL can lapse even in the absence of a source notification.
        for key, fact in spec.facts.items():
            state = fact.state(now)
            if facts[key] != state:
                roots.update(index[key])
                facts[key] = state
        yield _propagate(spec, graph, roots, facts, claims)
