"""Tenant-scoped workflow; SQL is the authoritative eligibility registry."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException

from .contracts import (
    CandidateSearch,
    CandidateSource,
    DecisionTrace,
    MemoryRevision,
    ReplyCreate,
    ReplyReceipt,
    Tenant,
)
from .meko import MekoError, hit_markers, marker
from .safety import AnswerDecision, CheckedSource, audit_exposure, reject_answer


def now():
    return datetime.now(UTC).isoformat()


def require(row, message):
    if row is None:
        raise HTTPException(404, message)
    return row


def _ticket(db, tenant_id, ticket_id):
    return require(
        db.execute(
            "SELECT * FROM tickets WHERE tenant_id=? AND ticket_id=?",
            (tenant_id, ticket_id),
        ).fetchone(),
        "Ticket not found",
    )


def _revision(db, tenant_id, revision_id):
    return require(
        db.execute(
            """SELECT r.*, o.state AS sync_status, o.step AS sync_step,
                                        o.conversation_id, o.attempt_id, o.updated_at
                                 FROM revisions r JOIN outbox o USING (tenant_id, revision_id)
                                 WHERE r.tenant_id=? AND r.revision_id=?""",
            (tenant_id, revision_id),
        ).fetchone(),
        "Revision not found",
    )


def _public(row):
    fields = {key: row[key] for key in MemoryRevision.model_fields}
    fields["evidence_refs"] = json.loads(fields["evidence_refs"])
    return MemoryRevision(**fields)


def _trace(db, tenant_id, trace_id):
    row = require(
        db.execute(
            "SELECT payload FROM traces WHERE tenant_id=? AND trace_id=?",
            (tenant_id, trace_id),
        ).fetchone(),
        "Trace not found",
    )
    return DecisionTrace.model_validate_json(row["payload"])


class Workflow:
    def __init__(self, storage, meko):
        self.storage = storage
        self.meko = meko

    def get_revision(self, tenant_id, revision_id):
        with self.storage.transaction() as db:
            return _public(_revision(db, tenant_id, revision_id))

    def publish(self, tenant_id, body):
        scope = (tenant_id, body.fix_id, body.version, body.environment)
        with self.storage.transaction(write=True) as db:
            prior = db.execute(
                "SELECT revision_id FROM revisions WHERE tenant_id=? AND request_id=?",
                (tenant_id, body.request_id),
            ).fetchone()
            if prior is not None:
                existing = _public(_revision(db, tenant_id, prior["revision_id"]))
                if (
                    existing.model_dump(include=set(type(body).model_fields))
                    != body.model_dump()
                ):
                    raise HTTPException(
                        409, "Request ID already used with a different revision"
                    )
                return existing
            current = db.execute(
                """SELECT revision_id, status FROM revisions WHERE tenant_id=? AND fix_id=?
                                     AND version=? AND environment=? AND status IN ('pending', 'active')""",
                scope,
            ).fetchone()
            parent = None
            if body.parent_revision_id:
                parent = _revision(db, tenant_id, body.parent_revision_id)
                if (
                    current is None
                    or current["revision_id"] != body.parent_revision_id
                    or parent["status"] != "active"
                ):
                    raise HTTPException(
                        409, "Parent is not the active revision for this exact scope"
                    )
            elif current is not None:
                raise HTTPException(409, "Scope already has a current revision")
            revision_id, timestamp = uuid4().hex, now()
            if parent is not None:
                db.execute(
                    "UPDATE revisions SET status=? WHERE tenant_id=? AND revision_id=?",
                    ("withdrawn", tenant_id, body.parent_revision_id),
                )
            db.execute(
                """INSERT INTO revisions (tenant_id, revision_id, request_id, fix_id, version,
                                                  environment, answer, approved_by, evidence_refs,
                                                  parent_revision_id, created_at, status)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tenant_id,
                    revision_id,
                    body.request_id,
                    body.fix_id,
                    body.version,
                    body.environment,
                    body.answer,
                    body.approved_by,
                    json.dumps(body.evidence_refs),
                    body.parent_revision_id,
                    timestamp,
                    "pending",
                ),
            )
            db.execute(
                """INSERT INTO outbox (tenant_id, revision_id, step, state, updated_at)
                          VALUES (?, ?, ?, ?, ?)""",
                (
                    tenant_id,
                    revision_id,
                    "revoke" if parent else "add",
                    "queued",
                    timestamp,
                ),
            )
            if parent is not None:
                self._audit(db, tenant_id, revision_id, parent, timestamp)
            return _public(_revision(db, tenant_id, revision_id))

    @staticmethod
    def _audit(db, tenant_id, correction_id, parent, timestamp):
        replies = db.execute(
            """SELECT * FROM replies WHERE tenant_id=? AND (revision_id=? OR revision_id IS NULL)
                                AND (version=? OR version IS NULL) AND (environment=? OR environment IS NULL)
                                ORDER BY created_at, reply_id""",
            (
                tenant_id,
                parent["revision_id"],
                parent["version"],
                parent["environment"],
            ),
        )
        for r in replies:
            result = audit_exposure(
                target_tenant=tenant_id,
                target_revision=parent["revision_id"],
                target_version=parent["version"],
                target_environment=parent["environment"],
                tenant=r["tenant_id"],
                revision=r["revision_id"],
                version=r["version"],
                environment=r["environment"],
                usage=r["usage"],
                has_trace=r["trace_id"] is not None,
            )
            if result.classification not in ("affected", "verify"):
                continue
            db.execute(
                """INSERT INTO review_cases VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                          ON CONFLICT (tenant_id, correction_id, ticket_id) DO UPDATE SET
                              reply_id=excluded.reply_id, trace_id=excluded.trace_id,
                              classification=excluded.classification, reason=excluded.reason
                          WHERE review_cases.classification='verify' AND excluded.classification='affected' """,
                (
                    tenant_id,
                    correction_id,
                    r["ticket_id"],
                    r["reply_id"],
                    r["trace_id"],
                    result.classification,
                    result.reason,
                    timestamp,
                ),
            )

    def sync(self, tenant, revision_id, *, expected_update=None):
        """Claim, execute outside SQL, then checkpoint. Never replay uncertain writes."""
        tenant_id, pack = tenant.tenant_id, tenant.datapack_id
        scope = (tenant_id, revision_id)
        while True:
            with self.storage.transaction(write=True) as db:
                row = _revision(db, *scope)
                step, state = row["sync_step"], row["sync_status"]
                if state not in ("queued", "waiting"):
                    return _public(row)
                # Ignore stale worker snapshots after a manual sync or another claim.
                if expected_update is not None and expected_update != row["updated_at"]:
                    return _public(row)
                expected_update = None
                parent = (
                    _revision(db, tenant_id, row["parent_revision_id"])
                    if row["parent_revision_id"]
                    else None
                )
                attempt = uuid4().hex
                db.execute(
                    """UPDATE outbox SET state='running', attempt_id=?, updated_at=?
                              WHERE tenant_id=? AND revision_id=?""",
                    (attempt, now(), *scope),
                )
            conv, memory = row["conversation_id"], row["memory_id"]
            next_step, next_state = step, "queued"
            # A failed read-only preflight is safe to retry. Once a write starts
            # any ambiguous response requires manual reconciliation.
            checking = step != "verify" and hasattr(self.meko, "probe")
            try:
                if checking and not self.meko.probe():
                    raise MekoError("Meko unavailable before write")
                checking = False
                if step == "revoke":
                    if parent is None or not parent["memory_id"]:
                        raise MekoError("Missing parent memory ID")
                    self.meko.revoke(pack, parent["memory_id"])
                    next_step = "add"
                elif step == "add":
                    conv = self.meko.conversation(pack)
                    metadata = {
                        k: row[k]
                        for k in (
                            "revision_id",
                            "fix_id",
                            "version",
                            "environment",
                            "parent_revision_id",
                        )
                    }
                    memory = self.meko.add(
                        pack,
                        conv,
                        f"{marker(revision_id)} {row['fix_id']} {row['version']} {row['environment']} {row['answer']}",
                        metadata,
                    )
                    next_step = "promote"
                elif step == "promote":
                    self.meko.promote(pack, conv, memory)
                    next_step = "verify"
                elif step == "verify":
                    if self.meko.visible(
                        pack,
                        self.meko.conversation(pack),
                        row["answer"],
                        revision_id,
                        row["parent_revision_id"],
                    ):
                        next_step, next_state = "done", "done"
                    else:
                        next_state = "waiting"
            except MekoError:
                next_state = "waiting" if checking or step == "verify" else "blocked"
            with self.storage.transaction(write=True) as db:
                changed = db.execute(
                    """UPDATE outbox SET state=?, step=?, conversation_id=?, updated_at=?
                                        WHERE tenant_id=? AND revision_id=? AND attempt_id=? AND state='running' """,
                    (next_state, next_step, conv, now(), *scope, attempt),
                ).rowcount
                if changed == 1:
                    if next_state == "waiting":
                        db.execute(
                            """INSERT INTO sync_backoff VALUES (?, ?, 2)
                               ON CONFLICT (tenant_id, revision_id) DO UPDATE SET
                               delay_seconds=min(60, delay_seconds * 2)""",
                            scope,
                        )
                    else:
                        db.execute(
                            "DELETE FROM sync_backoff WHERE tenant_id=? AND revision_id=?",
                            scope,
                        )
                if changed == 1 and (memory is not None or next_state == "done"):
                    db.execute(
                        """UPDATE revisions SET memory_id=?, status=?
                                  WHERE tenant_id=? AND revision_id=?""",
                        (
                            memory,
                            "active" if next_state == "done" else "pending",
                            *scope,
                        ),
                    )
                if next_state != "queued" or changed != 1:
                    return _public(_revision(db, *scope))

    def _search_ticket(self, tenant, ticket_id):
        tenant_id, pack = tenant.tenant_id, tenant.datapack_id
        with self.storage.transaction() as db:
            ticket = _ticket(db, tenant_id, ticket_id)
        hits, failure = set(), None
        if ticket["version"] is None or ticket["environment"] is None:
            failure = "missing_scope"
        else:
            try:
                hits = hit_markers(
                    self.meko.search(
                        pack,
                        self.meko.conversation(pack),
                        f"{ticket['version']} {ticket['environment']} {ticket['symptoms']}",
                    ),
                    knowledge_only=True,
                )
            except MekoError:
                failure = "retrieval_unavailable"
        return ticket, hits, failure

    @staticmethod
    def _eligible(db, ticket, hits):
        rows = db.execute(
            """SELECT revision_id, fix_id, answer, evidence_refs FROM revisions
                             WHERE tenant_id=? AND version=? AND environment=? AND status='active'
                             ORDER BY fix_id, revision_id""",
            (ticket["tenant_id"], ticket["version"], ticket["environment"]),
        )
        return [r for r in rows if r["revision_id"] in hits]

    def discover(self, tenant, ticket_id):
        ticket, hits, failure = self._search_ticket(tenant, ticket_id)
        if failure:
            status = (
                "unavailable" if failure == "retrieval_unavailable" else "missing_scope"
            )
            return CandidateSearch(status=status, sources=[])
        with self.storage.transaction() as db:
            rows = self._eligible(db, ticket, hits)[:3]
        return CandidateSearch(
            status="ok" if rows else "empty",
            sources=[
                CandidateSource(
                    **{**dict(r), "evidence_refs": json.loads(r["evidence_refs"])}
                )
                for r in rows
            ],
        )

    def decide(self, tenant, ticket_id, body):
        tenant_id = tenant.tenant_id
        ticket, hits, failure = self._search_ticket(tenant, ticket_id)
        with self.storage.transaction(write=True) as db:
            rows = self._eligible(db, ticket, hits)
            sources = [
                CheckedSource(r["revision_id"], r["answer"])
                for r in rows
                if r["fix_id"] == body.fix_id
            ]
            if failure:
                outcome = AnswerDecision(False, failure)
            elif len({r["answer"] for r in rows}) > 1:
                outcome = AnswerDecision(False, "conflicting_sources")
            else:
                outcome = reject_answer(
                    body.candidate,
                    sources=sources,
                    p_correct=body.p_correct,
                    wrong_cost=body.wrong_cost,
                    review_cost=body.review_cost,
                )
            accepted_source = next(
                (
                    s
                    for s in sources
                    if outcome.accepted
                    and s.revision_id == body.candidate["revision_id"]
                ),
                None,
            )
            trace = DecisionTrace(
                tenant_id=tenant_id,
                ticket_id=ticket_id,
                trace_id=uuid4().hex,
                fix_id=body.fix_id,
                created_at=now(),
                version=ticket["version"],
                environment=ticket["environment"],
                accepted=outcome.accepted,
                reason=outcome.reason,
                source_ids=[r["revision_id"] for r in rows],
                p_correct=body.p_correct,
                wrong_cost=body.wrong_cost,
                review_cost=body.review_cost,
                revision_id=accepted_source.revision_id if accepted_source else None,
                answer=accepted_source.text if accepted_source else None,
            )
            db.execute(
                "INSERT INTO traces VALUES (?, ?, ?, ?, ?)",
                (
                    tenant_id,
                    trace.trace_id,
                    ticket_id,
                    trace.revision_id,
                    trace.model_dump_json(),
                ),
            )
        return trace

    def get_trace(self, tenant_id, trace_id):
        with self.storage.transaction() as db:
            return _trace(db, tenant_id, trace_id)

    @staticmethod
    def _scope_ids(db, ticket):
        return frozenset(
            r[0]
            for r in db.execute(
                "SELECT revision_id FROM revisions WHERE tenant_id=? AND version=? AND environment=? AND status='active'",
                (ticket["tenant_id"], ticket["version"], ticket["environment"]),
            )
        )

    def record_reply(self, tenant_id, ticket_id, body):
        # Never wait for remote retrieval while holding the SQL write lock.
        scope = hits = None
        if body.usage == "used":
            with self.storage.transaction() as db:
                ticket = _ticket(db, tenant_id, ticket_id)
                if not db.execute(
                    "SELECT 1 FROM replies WHERE tenant_id=? AND reply_id=?",
                    (tenant_id, body.reply_id),
                ).fetchone():
                    tenant = Tenant(
                        **db.execute(
                            "SELECT * FROM tenants WHERE tenant_id=?", (tenant_id,)
                        ).fetchone()
                    )
                    scope = self._scope_ids(db, ticket)
            if scope is not None:
                ticket, hits, failure = self._search_ticket(tenant, ticket_id)
                if failure:
                    hits = set()
        with self.storage.transaction(write=True) as db:
            _ticket(db, tenant_id, ticket_id)
            prior = db.execute(
                "SELECT * FROM replies WHERE tenant_id=? AND reply_id=?",
                (tenant_id, body.reply_id),
            ).fetchone()
            if prior is not None:
                existing = ReplyReceipt(**prior)
                if (
                    existing.ticket_id != ticket_id
                    or existing.model_dump(include=set(ReplyCreate.model_fields))
                    != body.model_dump()
                ):
                    raise HTTPException(
                        409, "Reply ID already used with different data"
                    )
                return existing
            trace = _trace(db, tenant_id, body.trace_id) if body.trace_id else None
            revision = (
                _revision(db, tenant_id, body.revision_id) if body.revision_id else None
            )
            if trace is not None and trace.ticket_id != ticket_id:
                raise HTTPException(404, "Trace not found for ticket")
            if body.usage == "used":
                if (
                    trace is None
                    or not trace.accepted
                    or revision is None
                    or revision["status"] != "active"
                    or trace.revision_id != body.revision_id
                    or trace.answer != body.confirmed_answer
                    or trace.version != body.version
                    or trace.environment != body.environment
                ):
                    raise HTTPException(
                        409,
                        "Current accepted trace and exact confirmed answer required",
                    )
                if (
                    scope is None
                    or scope != self._scope_ids(db, ticket)
                    or body.revision_id not in hits
                ):
                    raise HTTPException(
                        409, "Evidence unavailable or changed. Review again."
                    )
                if any(
                    r["answer"] != trace.answer
                    for r in self._eligible(db, ticket, hits)
                ):
                    raise HTTPException(
                        409, "Conflicting current sources. Review again."
                    )
            elif body.confirmed_answer is not None:
                raise HTTPException(422, "Confirmed answer requires usage=used")
            timestamp = now()
            db.execute(
                "INSERT INTO replies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tenant_id,
                    body.reply_id,
                    ticket_id,
                    body.version,
                    body.environment,
                    body.usage,
                    body.trace_id,
                    body.revision_id,
                    body.confirmed_answer,
                    timestamp,
                ),
            )
        return ReplyReceipt(
            **body.model_dump(),
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            created_at=timestamp,
        )

    def review_queue(self, tenant_id):
        with self.storage.transaction() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT * FROM review_cases WHERE tenant_id=?
                                                  ORDER BY created_at, correction_id, ticket_id""",
                    (tenant_id,),
                )
            ]
