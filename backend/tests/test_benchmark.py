import pytest


def test_four_clean_systems_receive_same_cases_and_equivalent_operational_evidence():
    from backend.benchmark import (
        CaseInput,
        Evidence,
        Label,
        RunConfig,
        SystemOutput,
        Strategy,
        Usage,
        run_suite,
    )

    calls = []

    class Worker:
        def __init__(self, strategy, tenant, config):
            self.identity = (strategy, tenant, config.model)
            self.evidence = []
            calls.append(self.identity)

        def observe(self, event):
            self.evidence.append(event.answer)
            return Usage(tool_calls=1)

        def answer(self, case):
            assert not hasattr(case, "expected_answer")
            answer = self.evidence[-1] if self.evidence else None
            return SystemOutput(answer=answer, usage=Usage(input_tokens=1))

    configs = RunConfig(model="fixed-model", token_budget=100)
    records = [
        CaseInput(case_id="first", tenant_id="a", symptoms="export", phase="first"),
        Evidence(
            tenant_id="a",
            revision_id="r1",
            fix_id="exp",
            answer="old",
            version="v2",
            environment="cloud",
        ),
        CaseInput(case_id="control", tenant_id="b", symptoms="export", phase="repeat"),
        CaseInput(case_id="repeat", tenant_id="a", symptoms="export", phase="repeat"),
        Evidence(
            tenant_id="a",
            revision_id="r2",
            parent_revision_id="r1",
            fix_id="exp",
            answer="new",
            version="v2",
            environment="cloud",
        ),
        CaseInput(
            case_id="conflict", tenant_id="a", symptoms="export", phase="conflict"
        ),
    ]
    labels = {
        k: Label(expected_answer=a)
        for k, a in (
            ("first", "old"),
            ("control", "B"),
            ("repeat", "old"),
            ("conflict", "new"),
        )
    }
    factories = {
        s: (lambda tenant, config, strategy=s: Worker(strategy, tenant, config))
        for s in Strategy
    }
    report = run_suite(configs, records, labels, factories)
    assert len(calls) == 8
    for system in report:
        assert [r.case_id for r in system.cases] == [
            "first",
            "control",
            "repeat",
            "conflict",
        ]
        assert system.cases[0].outcome == system.cases[1].outcome == "review"
        assert len(system.writes) == (0 if system.strategy == Strategy.DOCS_ONLY else 2)
        assert system.cases[-1].outcome == (
            "review" if system.strategy == Strategy.DOCS_ONLY else "correct"
        )


def test_benchmark_captures_runner_failures():
    from backend.benchmark import CaseInput, Label, RunConfig, Strategy, run_suite

    class Broken:
        def answer(self, case):
            raise RuntimeError("sensitive internal error")

    case = CaseInput(case_id="x", tenant_id="a", phase="first", symptoms="export")
    with pytest.raises(ValueError):
        run_suite(RunConfig(model="model", token_budget=1), [case], {}, {})
    report = run_suite(
        RunConfig(model="model", token_budget=1),
        [case],
        {"x": Label(expected_answer=None)},
        {s: lambda *_: Broken() for s in Strategy},
    )
    assert all(
        r.cases[0].outcome == "failure" and r.cases[0].usage is None for r in report
    )
