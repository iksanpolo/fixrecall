import pytest
from backend.tests.test_api import TestClient
from demo import build, evidence
from replay import fixture, run, summarize


def test_timeline():
    cases, gold, events = fixture()
    assert len(cases) == len(gold) == 120
    assert [c["id"] for c in cases] == list(range(120))
    assert all(set(c) == {"id", "version", "env", "symptom", "tenant"} for c in cases)
    assert list(sorted(events)) == list(range(12)) + list(range(48, 60))
    assert len(set(c["symptom"].split(" again today")[0] for c in cases[12:24])) == 12
    assert all(c["tenant"] == "Birch" for c in cases[-12:])
    assert [c["symptom"] for c in cases[-12:]] == [c["symptom"] for c in cases[12:24]]
    assert all(x["action"] == "review" for x in run("sql", cases, {})[:84])
    assert all(x["action"] == gold[x["id"]] for x in run("sql", cases, events))


@pytest.mark.parametrize("mode", ["docs", "nearest", "sql", "meko"])
def test_receipts(mode):
    data = evidence(mode)
    _, gold, _ = fixture()
    assert [r["id"] for r in data["rows"]] == list(range(120)) * 3
    assert summarize(data["rows"], gold) == data["summary"]
    assert all(
        r["action"] == "review" for r in data["rows"] if r["id"] >= 108 or r["id"] < 12
    )
    if mode in ("meko", "sql"):
        assert data["summary"]["wrong_auto"] == 0


def test_review(tmp_path):
    db = tmp_path / "demo.sqlite"
    client = TestClient(build(db))
    s = client.get("/api/snapshot").json()
    assert {x["ticket_id"] for x in s["tickets"] if x["review_needed"]} == {
        "FR-1036",
        "FR-1012",
        "FR-1084",
        "FR-1096",
    }
    assert len(client.get("/api/metrics").json()) == 4
    payload = {"outcome": "escalate", "reason": "Missing trace", "revision": "rev-02"}
    url = "/api/reviews/FR-1012"
    assert client.post(url, json={**payload, "revision": "rev-01"}).status_code == 422
    assert client.post("/api/reviews/FR-1060", json=payload).status_code == 404
    assert client.post(url, json=payload).status_code == 200
    assert client.post(url, json=payload).status_code == 409
    assert TestClient(build(db)).get("/api/reviews").json() == {
        "FR-1012": {"outcome": "escalate", "reason": "Missing trace"}
    }


def test_api_matches_ui_contract():
    from demo import snapshot, ROOT
    import json

    assert snapshot() == json.loads((ROOT / "frontend/src/snapshot.json").read_text())


def test_every_mask_of_correct_historical_logs():
    from backend.safety import audit_exposure
    from itertools import product

    # Ground truth is computed before masking. Unknown tenant must never be served.
    target = ("r1", "v2", "cloud", "used")
    for truth in product(
        ("r1", "r2"), ("v1", "v2"), ("cloud", "local"), ("used", "viewed")
    ):
        for mask in product((True, False), repeat=5):
            rev, v, e, u = [x if known else None for x, known in zip(truth, mask)]
            result = audit_exposure(
                target_tenant="A",
                target_revision="r1",
                target_version="v2",
                target_environment="cloud",
                tenant="A",
                revision=rev,
                version=v,
                environment=e,
                usage=u,
                has_trace=mask[-1],
            )
            compatible = all(
                not known or actual == wanted
                for known, actual, wanted in zip(mask, truth, target)
            )
            expected = (
                "excluded" if not compatible else "affected" if all(mask) else "verify"
            )
            assert result.classification == expected
            if truth == target:
                assert result.classification in {"affected", "verify"}
            if result.classification == "affected":
                assert truth == target and all(mask)
            if all(mask) and truth != target:
                assert result.classification == "excluded"


def test_local_assets(tmp_path):
    from demo import ROOT

    if not (ROOT / "frontend/dist/index.html").exists():
        pytest.skip("Build the UI first")
    client = TestClient(build(tmp_path / "local.sqlite"))
    import re

    html = client.get("/").text
    assets = re.findall(r'"/assets/([^"]+)"', html)
    assert len(assets) >= 2
    for name in assets:
        response = client.get("/assets/" + name)
        assert response.status_code == 200
        if name.endswith(".js"):
            assert "/api/snapshot" in response.text


def test_shift_receipt():
    import json
    from stress import experiment
    from demo import ROOT

    result = experiment()
    assert result == json.loads((ROOT / "evidence/stress.json").read_text())
    assert result["label_delay"]["recent"] == result["unobserved_shift"]["recent"]
    assert (
        result["visible_shift"]["recent"]["auto"] < result["steady"]["recent"]["auto"]
    )


def test_episode_set_separation_and_controls():
    from episode_check import read
    from collections import Counter

    queries, events, gold = map(read, ["queries", "approvals", "scoring"])
    assert len(queries) == len(gold) == 120 and len(events) == 12
    assert len(set(q["at"] for q in queries + events)) == 132
    assert len(set(q["id"] for q in queries)) == 120
    assert set(q["id"] for q in queries) == set(g["id"] for g in gold)
    assert all(
        set(q)
        == {
            "id",
            "synthetic",
            "at",
            "tenant",
            "product",
            "message",
            "version",
            "deployment",
        }
        for q in queries
    )
    assert Counter(Counter(g["family"] for g in gold).values()) == {10: 12}
    assert len(set(q["tenant"] for q in queries)) == 24
    for event in events:
        episode = [x for x in queries if x["product"] == event["product"]]
        assert len(episode) == 10 and episode[4]["at"] < event["at"] < episode[5]["at"]
        assert all(q["tenant"] == event["tenant"] for q in episode[:9])
        assert episode[9]["tenant"] != event["tenant"]
        assert all(
            episode[1][k] == episode[9][k] for k in ["version", "deployment", "message"]
        )
        assert sum(not q["version"] or not q["deployment"] for q in episode) == 2
        assert all(event["answer"] not in q["message"] for q in episode)


def test_paraphrase_benchmark_fixture_and_offline_arms():
    from paraphrase_benchmark import build_fixture, run_arm, summarize

    cases, gold, events = build_fixture()
    assert len(cases) == len(gold) == 96
    assert len(events) == 24
    assert sum(c["kind"] == "distractor" for c in cases) == 12
    assert sum(c["kind"] == "cross_tenant" for c in cases) == 12
    assert sum(c["kind"] == "missing_context" for c in cases) == 12

    for mode in ("sql_exact", "sql_fts", "nearest_char"):
        rows = run_arm(mode, cases, events)
        summary = summarize(rows, gold)
        assert summary["n"] == 96
        assert summary["cross_tenant_leaks"] == 0


def test_live_sandbox_bridge(tmp_path):
    client = TestClient(build(tmp_path / "sandbox.sqlite"))
    status = client.get("/api/live/status").json()
    assert status["mode"] == "fake_meko"
    assert status["tenant"] is None
    qs = client.post("/api/live/quickstart").json()
    assert qs["tenant"]["tenant_id"] == "sandbox"
    assert len(qs["revisions"]) == 1
    assert qs["revisions"][0]["status"] == "active"
    assert len(qs["replies"]) == 1
    old_id = qs["revisions"][0]["revision_id"]
    corr = client.post(
        "/api/live/revisions",
        json={
            "fix_id": "csv-export",
            "version": "v2",
            "environment": "cloud",
            "answer": "Enable background export jobs in Cloud v2 settings.",
            "parent_revision_id": old_id,
            "auto_sync": True,
        },
    ).json()
    assert corr["revision"]["status"] == "active"
    assert len(corr["state"]["review_queue"]) == 1
    assert corr["state"]["review_queue"][0]["classification"] == "affected"


def test_probe_rejects_missing_tools_wrong_id_and_transport_errors(monkeypatch):
    from backend.meko import LiveMeko, MekoError

    adapter = LiveMeko("http://localhost", "test-only")
    tools = [
        {"name": name}
        for name in (
            "conversation_create",
            "datapack_create",
            "memory_add",
            "memory_promote",
            "context_search",
        )
    ]

    def reply(method, path, payload):
        assert method == "POST" and path == "/mcp" and payload["method"] == "tools/list"
        return {"id": payload["id"], "result": {"tools": tools}}

    monkeypatch.setattr(adapter, "_request", reply)
    assert adapter.probe()
    monkeypatch.setattr(adapter, "_request", lambda *a: dict(reply(*a), id="wrong"))
    assert not adapter.probe()
    monkeypatch.setattr(adapter, "_request", reply)
    tools.pop()
    assert not adapter.probe()

    def offline(*args):
        raise MekoError("offline")

    monkeypatch.setattr(adapter, "_request", offline)
    assert not adapter.probe()


@pytest.mark.parametrize("decision", ["closed", "escalated"])
def test_sandbox_case_readback_and_isolation(tmp_path, decision):
    path = tmp_path / "sandbox.sqlite"
    client = TestClient(build(path))
    assert client.post("/api/live/isolation").status_code == 409
    old = client.post("/api/live/quickstart").json()["revisions"][0]
    assert client.post("/api/live/isolation").json()["isolation"] == {
        "own_hit": True,
        "foreign_hit": False,
    }
    (case,) = client.post(
        "/api/live/revisions",
        json={
            "fix_id": "csv-export",
            "version": "v2",
            "environment": "cloud",
            "answer": "Use a background job",
            "parent_revision_id": old["revision_id"],
        },
    ).json()["state"]["review_queue"]
    ids = {k: case[k] for k in ("correction_id", "ticket_id", "reply_id")}
    body = dict(**ids, decision=decision, reason="Checked scope")
    url = "/api/live/review"
    assert client.post(url, json=dict(body, reply_id="other")).status_code == 404
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json=body).status_code == 409
    state = TestClient(build(path)).get("/api/live/status").json()
    assert state["decisions"] == {
        case["correction_id"] + ":" + case["ticket_id"]: decision
    }
    assert state["review_history"][0]["reason"] == "Checked scope"
    assert not state["meko_connected"]
