"""Local-only synthetic review workspace. Never send a customer reply."""

from pathlib import Path
import sqlite3, json, os
from threading import Lock
from uuid import uuid4
from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from backend.app import create_app
from backend.contracts import (
    DecisionRequest,
    ReplyCreate,
    RevisionCreate,
    Tenant,
    TicketCreate,
)
from backend.meko import LiveMeko, MekoError, hit_markers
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


class LiveRevisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    fix_id: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    environment: str = Field(min_length=1, max_length=64)
    answer: str = Field(min_length=3, max_length=500)
    approved_by: str = Field(default="local-engineer", min_length=1, max_length=64)
    parent_revision_id: str | None = None
    auto_sync: bool = True


class LiveTicketInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ticket_id: str = Field(min_length=1, max_length=64)
    symptoms: str = Field(min_length=3, max_length=500)
    version: str | None = None
    environment: str | None = None


class LiveDecideInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fix_id: str = Field(min_length=1, max_length=64)
    revision_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(min_length=1, max_length=500)
    p_correct: float | None = Field(default=0.95, ge=0.0, le=1.0)
    wrong_cost: float = Field(default=5.0, gt=0.0)
    review_cost: float = Field(default=1.0, ge=0.0)


class LiveReplyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usage: Literal["used", "not_used"] | None = "used"
    trace_id: str | None = None
    revision_id: str | None = None
    confirmed_answer: str | None = None
    version: str | None = None
    environment: str | None = None


class SandboxReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str
    correction_id: str
    reply_id: str
    decision: Literal["closed", "escalated"]
    reason: str = Field(default="", max_length=500)


def build(path="demo.sqlite"):
    if path == "demo.sqlite" and os.environ.get("FIXRECALL_DB"):
        path = os.environ["FIXRECALL_DB"]
    app = create_app(path)
    storage = app.state.db
    meko = app.state.meko
    workflow = app.state.workflow
    sandbox_tenant_id = "sandbox"

    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS demo_reviews(ticket TEXT PRIMARY KEY, outcome TEXT,reason TEXT,revision TEXT,actor TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP)"
        )

        db.execute("""CREATE TABLE IF NOT EXISTS sandbox_reviews (
            correction_id TEXT NOT NULL, ticket_id TEXT NOT NULL,
            reply_id TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL,
            actor TEXT DEFAULT 'sandbox reviewer', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(correction_id,ticket_id))""")

    provision_lock = Lock()

    def _get_sandbox_tenant(scope=sandbox_tenant_id) -> Tenant | None:
        with storage.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tenants WHERE tenant_id=?", (scope,)
            ).fetchone()
        return Tenant(**row) if row is not None else None

    def _ensure_sandbox_tenant(scope=sandbox_tenant_id) -> Tenant:
        with provision_lock:
            return _provision(scope)

    def _provision(scope):
        existing = _get_sandbox_tenant(scope)
        if existing is not None:
            return existing
        try:
            pack = meko.create_datapack(f"{scope}-{uuid4().hex[:8]}")
        except MekoError:
            raise HTTPException(503, "Meko datapack provisioning unavailable") from None
        with storage.transaction(write=True) as conn:
            conn.execute("INSERT OR IGNORE INTO tenants VALUES (?, ?)", (scope, pack))
            row = conn.execute(
                "SELECT * FROM tenants WHERE tenant_id=?", (scope,)
            ).fetchone()
        return Tenant(**row)

    def _sandbox_state():
        tenant = _get_sandbox_tenant()
        is_live = isinstance(meko, LiveMeko)
        connected = is_live and meko.probe()
        with storage.transaction() as conn:
            history = [
                dict(r)
                for r in conn.execute("SELECT * FROM sandbox_reviews ORDER BY rowid")
            ]
        details = dict(
            meko_connected=connected,
            isolation=None,
            review_history=history,
            decisions={
                r["correction_id"] + ":" + r["ticket_id"]: r["decision"]
                for r in history
            },
        )
        if tenant is None:
            return {
                "mode": "live_meko" if is_live else "fake_meko",
                **details,
                "tenant": None,
                "revisions": [],
                "tickets": [],
                "traces": [],
                "replies": [],
                "review_queue": [],
            }
        with storage.transaction() as conn:
            revs = [
                {
                    **dict(r),
                    "evidence_refs": json.loads(r["evidence_refs"]),
                }
                for r in conn.execute(
                    """SELECT r.*, o.state AS sync_status, o.step AS sync_step
                       FROM revisions r JOIN outbox o USING (tenant_id, revision_id)
                       WHERE r.tenant_id=? ORDER BY r.created_at DESC""",
                    (tenant.tenant_id,),
                )
            ]
            tickets = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM tickets WHERE tenant_id=? ORDER BY rowid DESC",
                    (tenant.tenant_id,),
                )
            ]
            traces = [
                json.loads(r["payload"])
                for r in conn.execute(
                    "SELECT payload FROM traces WHERE tenant_id=? ORDER BY rowid DESC LIMIT 20",
                    (tenant.tenant_id,),
                )
            ]
            replies = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM replies WHERE tenant_id=? ORDER BY created_at DESC",
                    (tenant.tenant_id,),
                )
            ]
        return {
            "mode": "live_meko" if is_live else "fake_meko",
            **details,
            "tenant": tenant.model_dump(),
            "revisions": revs,
            "tickets": tickets,
            "traces": traces,
            "replies": replies,
            "review_queue": workflow.review_queue(tenant.tenant_id),
        }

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

    @app.get("/api/live/status")
    def live_status():
        return _sandbox_state()

    @app.post("/api/live/review")
    def live_review(body: SandboxReview):
        with storage.transaction(write=True) as conn:
            case = (body.correction_id, body.ticket_id, body.reply_id)
            if not conn.execute(
                """SELECT 1 FROM review_cases WHERE tenant_id=?
                AND correction_id=? AND ticket_id=? AND reply_id=?""",
                (sandbox_tenant_id, *case),
            ).fetchone():
                raise HTTPException(404, "Unknown sandbox case")
            if not conn.execute(
                """INSERT OR IGNORE INTO sandbox_reviews
                (correction_id,ticket_id,reply_id,decision,reason) VALUES(?,?,?,?,?)""",
                (*case, body.decision, body.reason.strip()),
            ).rowcount:
                raise HTTPException(409, "Case already reviewed")
        return _sandbox_state()

    @app.post("/api/live/isolation")
    def live_isolation():
        state = _sandbox_state()
        rev = next((r for r in state["revisions"] if r["status"] == "active"), None)
        if not rev:
            raise HTTPException(409, "Sync a revision first")
        peer = _ensure_sandbox_tenant("sandbox-peer")
        own = state["tenant"]["datapack_id"]
        if peer.datapack_id == own:
            raise HTTPException(503, "Distinct sandbox packs required")

        def contains(pack, knowledge_only):
            result = meko.search(pack, meko.conversation(pack), rev["answer"])
            return rev["revision_id"] in hit_markers(
                result, knowledge_only=knowledge_only
            )

        try:
            state["isolation"] = dict(
                own_hit=contains(own, True),
                foreign_hit=contains(peer.datapack_id, False),
            )
        except MekoError:
            raise HTTPException(503, "Isolation check unavailable") from None
        return state

    @app.post("/api/live/provision")
    def live_provision():
        _ensure_sandbox_tenant()
        return _sandbox_state()

    @app.post("/api/live/revisions")
    def live_publish_revision(body: LiveRevisionInput):
        tenant = _ensure_sandbox_tenant()
        rev = workflow.publish(
            tenant.tenant_id,
            RevisionCreate(
                request_id=f"ui-{uuid4().hex[:12]}",
                fix_id=body.fix_id,
                version=body.version,
                environment=body.environment,
                answer=body.answer,
                approved_by=body.approved_by,
                evidence_refs=["ui-sandbox-approval"],
                parent_revision_id=body.parent_revision_id,
            ),
        )
        if body.auto_sync:
            rev = workflow.sync(tenant, rev.revision_id)
        return {"revision": rev.model_dump(), "state": _sandbox_state()}

    @app.post("/api/live/revisions/{revision_id}/sync")
    def live_sync_revision(revision_id: str):
        tenant = _ensure_sandbox_tenant()
        rev = workflow.sync(tenant, revision_id)
        return {"revision": rev.model_dump(), "state": _sandbox_state()}

    @app.post("/api/live/tickets")
    def live_create_ticket(body: LiveTicketInput):
        tenant = _ensure_sandbox_tenant()
        try:
            with storage.transaction(write=True) as conn:
                conn.execute(
                    "INSERT INTO tickets VALUES (?, ?, ?, ?, ?)",
                    (
                        tenant.tenant_id,
                        body.ticket_id,
                        body.symptoms,
                        body.version,
                        body.environment,
                    ),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Ticket already exists") from None
        return {"state": _sandbox_state()}

    @app.get("/api/live/tickets/{ticket_id}/candidates")
    def live_candidates(ticket_id: str):
        tenant = _ensure_sandbox_tenant()
        return workflow.discover(tenant, ticket_id).model_dump()

    @app.post("/api/live/tickets/{ticket_id}/decide")
    def live_decide(ticket_id: str, body: LiveDecideInput):
        tenant = _ensure_sandbox_tenant()
        trace = workflow.decide(
            tenant,
            ticket_id,
            DecisionRequest(
                fix_id=body.fix_id,
                candidate={"revision_id": body.revision_id, "answer": body.answer},
                p_correct=body.p_correct,
                wrong_cost=body.wrong_cost,
                review_cost=body.review_cost,
            ),
        )
        return {"trace": trace.model_dump(), "state": _sandbox_state()}

    @app.post("/api/live/tickets/{ticket_id}/reply")
    def live_reply(ticket_id: str, body: LiveReplyInput):
        tenant = _ensure_sandbox_tenant()
        receipt = workflow.record_reply(
            tenant.tenant_id,
            ticket_id,
            ReplyCreate(
                reply_id=f"rep-{uuid4().hex[:10]}",
                usage=body.usage,
                trace_id=body.trace_id,
                revision_id=body.revision_id,
                confirmed_answer=body.confirmed_answer,
                version=body.version,
                environment=body.environment,
            ),
        )
        return {"receipt": receipt.model_dump(), "state": _sandbox_state()}

    @app.post("/api/live/quickstart")
    def live_quickstart():
        tenant = _ensure_sandbox_tenant()
        state = _sandbox_state()
        if state["revisions"]:
            return state
        rev = workflow.publish(
            tenant.tenant_id,
            RevisionCreate(
                request_id=f"qs-rev-{uuid4().hex[:8]}",
                fix_id="csv-export",
                version="v2",
                environment="cloud",
                answer="Split large CSV exports into monthly batches to avoid timeout.",
                approved_by="qa-engineer",
                evidence_refs=["runbook-export-v2"],
            ),
        )
        rev = workflow.sync(tenant, rev.revision_id)
        ticket_id = "LIVE-101"
        with storage.transaction(write=True) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO tickets VALUES (?, ?, ?, ?, ?)",
                (
                    tenant.tenant_id,
                    ticket_id,
                    "Customer CSV export times out on cloud v2",
                    "v2",
                    "cloud",
                ),
            )
        trace = workflow.decide(
            tenant,
            ticket_id,
            DecisionRequest(
                fix_id="csv-export",
                candidate={"revision_id": rev.revision_id, "answer": rev.answer},
                p_correct=0.95,
                wrong_cost=5.0,
                review_cost=1.0,
            ),
        )
        if trace.accepted:
            workflow.record_reply(
                tenant.tenant_id,
                ticket_id,
                ReplyCreate(
                    reply_id=f"qs-rep-{uuid4().hex[:8]}",
                    usage="used",
                    trace_id=trace.trace_id,
                    revision_id=rev.revision_id,
                    confirmed_answer=rev.answer,
                    version="v2",
                    environment="cloud",
                ),
            )
        return _sandbox_state()

    app.mount(
        "/", StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False)
    )
    return app
