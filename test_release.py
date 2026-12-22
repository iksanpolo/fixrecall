import pytest
from fastapi.testclient import TestClient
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
    assert TestClient(build(db)).get("/api/reviews").json() == {"FR-1012": "escalate"}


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
