"""Local-only synthetic review workspace. Never send a customer reply."""

from pathlib import Path
import sqlite3, json
from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from backend.app import create_app
from backend.safety import audit_exposure
from replay import fixture

ROOT = Path(__file__).resolve().parent


def evidence(mode):
    return json.loads((ROOT / "evidence" / f"{mode}.json").read_text())


def snapshot():
    cases, _, events = fixture()
    old, new = events[0]["default"], events[48]["cloud2"]
    rows = {r["id"]: r for r in evidence("meko")["rows"][:120]}
    tickets = []
    # Usage is a simulated support history, separate from measured retrieval.
    for i, use in [
        (36, "used"),
        (48, "used"),
        (24, "viewed"),
        (12, None),
        (60, "used"),
        (72, "used"),
        (84, None),
        (96, None),
    ]:
        case = cases[i]
        version, env = case["version"], case["env"]
        answer = rows[i]["action"]
        before = i <= 48
        rev = "rev-01" if before else "rev-02"
        incomplete = i == 12
        if incomplete:
            version = None
        audit = audit_exposure(
            target_tenant="Aster",
            target_revision="rev-01",
            target_version="v2",
            target_environment="cloud",
            tenant=case["tenant"],
            revision=rev,
            version=version,
            environment=env,
            usage=use,
            has_trace=not incomplete,
        )
        held = answer in ("ask", "review") or incomplete
        if held:
            use = None
        detail = {
            "ask": "Ask for the missing version or environment.",
            "review": "Escalate for engineering review.",
        }.get(answer, answer)
        tickets.append(
            dict(
                ticket_id=f"FR-{1000 + i}",
                title=case["symptom"],
                version_at_reply=version,
                environment_at_reply=env,
                memory_revision=rev if not held or incomplete else None,
                usage=use,
                phase="before" if before else "after",
                outcome="held"
                if held
                else "rejected"
                if use == "viewed"
                else "accepted",
                reason="Usage log and version unavailable. Verify manually."
                if incomplete
                else detail + " · " + audit.reason.replace("_", " "),
                review_needed=held or audit.classification in ("affected", "verify"),
                risk=None,
                trace=None
                if incomplete
                else dict(
                    trace_id=f"REPLAY-{i}",
                    completeness="complete",
                    steps=[
                        dict(label="Synthetic ticket", detail=case["symptom"]),
                        dict(label="Meko replay · first run", detail=detail),
                        dict(label="Simulated reply", detail=use or "No reply sent"),
                    ],
                ),
            )
        )
    return dict(
        tenant_id="Aster",
        tenant_name="Aster · synthetic replay",
        tickets=tickets,
        correction=dict(
            correction_id="COR-01",
            from_revision="rev-01",
            to_revision="rev-02",
            previous=old,
            replacement=new,
            version="v2",
            environment="cloud",
            reason="Cloud v2 supports background jobs. Local installations keep monthly batches.",
            evidence="Synthetic engineering event following FR-1048",
            reviewer="Demo engineer",
            state="approved",
        ),
    )


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    outcome: Literal["close", "escalate"]
    reason: str = Field(min_length=3, max_length=300)
    revision: Literal["rev-02"]


def build(path="demo.sqlite"):
    app = create_app(path)
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS demo_reviews(ticket TEXT PRIMARY KEY, outcome TEXT,reason TEXT,revision TEXT,actor TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP)"
        )

    @app.get("/api/snapshot")
    def workspace():
        return snapshot()

    @app.get("/api/metrics")
    def metrics():
        return {m: evidence(m)["summary"] for m in ("docs", "nearest", "sql", "meko")}

    @app.get("/api/reviews")
    def reviews():
        with sqlite3.connect(path) as db:
            return {
                row[0]: {"outcome": row[1], "reason": row[2]}
                for row in db.execute("SELECT ticket,outcome,reason FROM demo_reviews")
            }

    @app.post("/api/reviews/{ticket}")
    def save(ticket: str, body: Review):
        if not any(
            t["ticket_id"] == ticket and t["review_needed"]
            for t in snapshot()["tickets"]
        ):
            raise HTTPException(404, "Unknown review")
        try:
            with sqlite3.connect(path) as db:
                db.execute(
                    "INSERT INTO demo_reviews(ticket,outcome,reason,revision,actor) VALUES(?,?,?,?,'local reviewer')",
                    (ticket, body.outcome, body.reason, body.revision),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Already reviewed")
        return {"saved": True}

    app.mount(
        "/", StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False)
    )
    return app
