"""Run four interchangeable orchestrators against one chronological replay."""

from collections.abc import Callable, Mapping, Sequence
from time import perf_counter
from typing import Annotated, Literal, Protocol

from pydantic import Field

from .contracts import ID, Contract, ExactText, Nonnegative, Strategy, Text, Usage


Phase = Literal["first", "repeat", "conflict", "missing-context", "control"]


class RunConfig(Contract):
    model: Text
    token_budget: Annotated[int, Field(strict=True, gt=0)]


class CaseInput(Contract):
    case_id: ID
    tenant_id: ID
    phase: Phase
    symptoms: Text
    version: ID | None = None
    environment: ID | None = None


class Evidence(Contract):
    tenant_id: ID
    revision_id: ID
    parent_revision_id: ID | None = None
    fix_id: ID
    answer: Text
    version: ID
    environment: ID
    evidence_refs: list[Text] = Field(default_factory=list)


class Label(Contract):
    expected_answer: ExactText | None  # None means review was the desired outcome.


class SystemOutput(Contract):
    answer: ExactText | None
    usage: Usage | None = None


class CaseResult(Contract):
    case_id: ID
    tenant_id: ID
    phase: Phase
    outcome: Literal["correct", "wrong", "review", "failure"]
    review_expected: bool
    latency_seconds: Nonnegative
    usage: Usage | None


class EvidenceResult(Contract):
    tenant_id: ID
    revision_id: ID
    failed: bool
    latency_seconds: Nonnegative
    usage: Usage | None


class SystemReport(Contract):
    strategy: Strategy
    config: RunConfig
    cases: list[CaseResult]
    writes: list[EvidenceResult]


class System(Protocol):
    def observe(self, evidence: Evidence) -> Usage | None: ...
    def answer(self, case: CaseInput) -> SystemOutput: ...


Factory = Callable[[str, RunConfig], System]


def run_suite(
    config: RunConfig,
    records: Sequence[CaseInput | Evidence],
    labels: Mapping[str, Label],
    factories: Mapping[Strategy, Factory],
) -> list[SystemReport]:
    """Compare caller-supplied systems with no label/future-event access via this API.

    Docs-only gets no operational evidence; the other three get identical events
    including supersession, but differ in retrieval/application policy. Factories
    must create fresh tenant-isolated state with identical docs/model/budget;
    this harness does not sandbox runners or enforce budgets. Exact-match scoring
    is a proxy, not semantic correctness. Report writes/errors separately rather
    than silently inventing costs or calling review automatic resolution.
    """
    cases = [r.case_id for r in records if isinstance(r, CaseInput)]
    if (
        set(factories) != set(Strategy)
        or len(cases) != len(set(cases))
        or set(cases) != set(labels)
    ):
        raise ValueError("Provide all four factories and one label per unique case")
    reports = []
    for strategy in Strategy:
        report = SystemReport(strategy=strategy, config=config, cases=[], writes=[])
        workers: dict[str, System] = {}
        for record in records:
            is_case = isinstance(record, CaseInput)
            if not is_case and strategy == Strategy.DOCS_ONLY:
                continue
            start = perf_counter()
            try:
                if record.tenant_id not in workers:
                    workers[record.tenant_id] = factories[strategy](
                        record.tenant_id, config.model_copy(deep=True)
                    )
                worker = workers[record.tenant_id]
                if is_case:
                    output = SystemOutput.model_validate(
                        worker.answer(record.model_copy(deep=True))
                    )
                    usage = output.usage
                    label = labels[record.case_id]
                    outcome = (
                        "review"
                        if output.answer is None
                        else "correct"
                        if output.answer == label.expected_answer
                        else "wrong"
                    )
                else:
                    measured = worker.observe(record.model_copy(deep=True))
                    usage = None if measured is None else Usage.model_validate(measured)
                failed = False
            except Exception:
                failed, outcome, usage = True, "failure", None
            elapsed = perf_counter() - start
            if is_case:
                report.cases.append(
                    CaseResult(
                        case_id=record.case_id,
                        tenant_id=record.tenant_id,
                        phase=record.phase,
                        outcome=outcome,
                        latency_seconds=elapsed,
                        usage=usage,
                        review_expected=labels[record.case_id].expected_answer is None,
                    )
                )
            else:
                report.writes.append(
                    EvidenceResult(
                        tenant_id=record.tenant_id,
                        revision_id=record.revision_id,
                        failed=failed,
                        latency_seconds=elapsed,
                        usage=usage,
                    )
                )
        reports.append(report)
    return reports
