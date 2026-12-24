import json
import os
import sqlite3
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .contracts import (
    ID,
    BenchmarkRun,
    BenchmarkRunCreate,
    CandidateSearch,
    DecisionRequest,
    DecisionTrace,
    MemoryRevision,
    ReplyCreate,
    ReplyReceipt,
    ReviewCase,
    RevisionCreate,
    Tenant,
    TenantCreate,
    Ticket,
    TicketCreate,
)
from .meko import FakeMeko, LiveMeko, MekoError
from .storage import Storage
from .worker import lifespan
from .workflow import Workflow, now, require

bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def matches(credentials, token):
    return bool(
        credentials
        and token
        and compare_digest(credentials.credentials.encode(), token.encode())
    )


def create_app(db_path=None, *, meko=None, admin_token=None, tenant_tokens=None):
    db = Storage(db_path or os.environ.get("FIXRECALL_DB", "fixrecall.sqlite"))
    if meko is None:
        url = os.environ.get("FIXRECALL_MEKO_URL")
        meko = (
            LiveMeko(url, os.environ.get("FIXRECALL_MEKO_TOKEN", ""))
            if url
            else FakeMeko()
        )
    workflow = Workflow(db, meko)
    admin_token = (
        os.environ.get("FIXRECALL_ADMIN_TOKEN") if admin_token is None else admin_token
    )
    tenant_tokens = (
        json.loads(os.environ.get("FIXRECALL_TENANT_TOKENS", "{}"))
        if tenant_tokens is None
        else dict(tenant_tokens)
    )
    if not isinstance(tenant_tokens, dict) or any(
        not isinstance(v, str) or not v for v in tenant_tokens.values()
    ):
        raise ValueError("Tenant credentials must be a mapping to nonempty strings")
    tokens = [*tenant_tokens.values(), *([admin_token] if admin_token else [])]
    if len(set(tokens)) != len(tokens):
        raise ValueError("Credentials must be distinct")
    app = FastAPI(title="FixRecall", version="0.1.0", lifespan=lifespan)
    app.state.db = db
    app.state.meko = meko
    app.state.workflow = workflow

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {k: issue[k] for k in ("loc", "type", "msg")}
                    for issue in error.errors()
                ]
            },
        )

    def tenant_access(tenant_id: ID, credentials: Credentials) -> Tenant:
        if not matches(credentials, tenant_tokens.get(tenant_id)):
            raise HTTPException(404, "Tenant not found")
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tenants WHERE tenant_id=?", (tenant_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Tenant not found")
        return Tenant(**row)

    Access = Annotated[Tenant, Depends(tenant_access)]

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/tenants", response_model=Tenant, status_code=201)
    def provision(body: TenantCreate, credentials: Credentials):
        if not matches(credentials, admin_token):
            raise HTTPException(403, "Provisioning credentials required")
        if body.tenant_id not in tenant_tokens:
            raise HTTPException(422, "Configure tenant credentials before provisioning")
        with db.transaction(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM tenants WHERE tenant_id=?", (body.tenant_id,)
            ).fetchone()
            if row is not None:
                return Tenant(**row)
            claimed = conn.execute(
                """INSERT INTO tenant_provisioning VALUES (?, ?)
                                      ON CONFLICT (tenant_id) DO NOTHING""",
                (body.tenant_id, now()),
            ).rowcount
        if claimed != 1:
            raise HTTPException(
                503, "Datapack provisioning in progress or requires reconciliation"
            )
        try:
            pack = meko.create_datapack(body.tenant_id)
            with db.transaction(write=True) as conn:
                conn.execute(
                    "INSERT INTO tenants VALUES (?, ?)", (body.tenant_id, pack)
                )
                conn.execute(
                    "DELETE FROM tenant_provisioning WHERE tenant_id=?",
                    (body.tenant_id,),
                )
        except (MekoError, sqlite3.IntegrityError):
            raise HTTPException(503, "Datapack provisioning unavailable") from None
        return Tenant(tenant_id=body.tenant_id, datapack_id=pack)

    @app.get("/tenants/{tenant_id}", response_model=Tenant)
    def get_tenant(tenant: Access):
        return tenant

    @app.post("/tenants/{tenant_id}/tickets", response_model=Ticket, status_code=201)
    def create_ticket(body: TicketCreate, tenant: Access):
        ticket = Ticket(**body.model_dump(), tenant_id=tenant.tenant_id)
        try:
            with db.transaction(write=True) as conn:
                conn.execute(
                    "INSERT INTO tickets VALUES (?, ?, ?, ?, ?)",
                    (
                        ticket.tenant_id,
                        ticket.ticket_id,
                        ticket.symptoms,
                        ticket.version,
                        ticket.environment,
                    ),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Ticket already exists") from None
        return ticket

    @app.get("/tenants/{tenant_id}/tickets/{ticket_id}", response_model=Ticket)
    def get_ticket(ticket_id: ID, tenant: Access):
        with db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tickets WHERE tenant_id=? AND ticket_id=?",
                (tenant.tenant_id, ticket_id),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Ticket not found")
        return Ticket(**row)

    @app.post(
        "/tenants/{tenant_id}/revisions", response_model=MemoryRevision, status_code=202
    )
    def publish_revision(body: RevisionCreate, tenant: Access):
        return workflow.publish(tenant.tenant_id, body)

    @app.get(
        "/tenants/{tenant_id}/revisions/{revision_id}", response_model=MemoryRevision
    )
    def get_revision(revision_id: ID, tenant: Access):
        return workflow.get_revision(tenant.tenant_id, revision_id)

    @app.post(
        "/tenants/{tenant_id}/revisions/{revision_id}/sync",
        response_model=MemoryRevision,
    )
    def sync_revision(revision_id: ID, tenant: Access):
        return workflow.sync(tenant, revision_id)

    @app.post(
        "/tenants/{tenant_id}/tickets/{ticket_id}/decisions",
        response_model=DecisionTrace,
        status_code=201,
    )
    def decide(ticket_id: ID, body: DecisionRequest, tenant: Access):
        return workflow.decide(tenant, ticket_id, body)

    @app.get(
        "/tenants/{tenant_id}/tickets/{ticket_id}/candidates",
        response_model=CandidateSearch,
    )
    def discover(ticket_id: ID, tenant: Access):
        return workflow.discover(tenant, ticket_id)

    @app.get("/tenants/{tenant_id}/traces/{trace_id}", response_model=DecisionTrace)
    def get_trace(trace_id: ID, tenant: Access):
        return workflow.get_trace(tenant.tenant_id, trace_id)

    @app.post(
        "/tenants/{tenant_id}/tickets/{ticket_id}/replies",
        response_model=ReplyReceipt,
        status_code=201,
    )
    def record_reply(ticket_id: ID, body: ReplyCreate, tenant: Access):
        return workflow.record_reply(tenant.tenant_id, ticket_id, body)

    @app.get("/tenants/{tenant_id}/review-queue", response_model=list[ReviewCase])
    def review_queue(tenant: Access):
        return workflow.review_queue(tenant.tenant_id)

    @app.post(
        "/tenants/{tenant_id}/benchmark-runs",
        response_model=BenchmarkRun,
        status_code=201,
    )
    def create_run(body: BenchmarkRunCreate, tenant: Access):
        run = BenchmarkRun(
            **body.model_dump(), tenant_id=tenant.tenant_id, created_at=now()
        )
        try:
            with db.transaction(write=True) as conn:
                conn.execute(
                    "INSERT INTO benchmark_runs VALUES (?, ?, ?)",
                    (tenant.tenant_id, run.run_id, run.model_dump_json()),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Run already exists") from None
        return run

    @app.get(
        "/tenants/{tenant_id}/benchmark-runs/{run_id}", response_model=BenchmarkRun
    )
    def get_run(run_id: ID, tenant: Access):
        with db.transaction() as conn:
            row = require(
                conn.execute(
                    "SELECT payload FROM benchmark_runs WHERE tenant_id=? AND run_id=?",
                    (tenant.tenant_id, run_id),
                ).fetchone(),
                "Run not found",
            )
        return BenchmarkRun.model_validate_json(row["payload"])

    return app
