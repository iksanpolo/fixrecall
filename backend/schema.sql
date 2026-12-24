-- Shared SQLite / PostgreSQL DDL. Run in an empty or schema-compatible database.
CREATE TABLE IF NOT EXISTS tenants (
    tenant_id TEXT PRIMARY KEY,
    datapack_id TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS tenant_provisioning (
    tenant_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    ticket_id TEXT NOT NULL,
    symptoms TEXT NOT NULL,
    version TEXT,
    environment TEXT,
    PRIMARY KEY (tenant_id, ticket_id)
);

CREATE TABLE IF NOT EXISTS revisions (
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    revision_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    fix_id TEXT NOT NULL,
    version TEXT NOT NULL,
    environment TEXT NOT NULL,
    answer TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    evidence_refs TEXT NOT NULL,
    parent_revision_id TEXT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'active', 'withdrawn')),
    memory_id TEXT,
    PRIMARY KEY (tenant_id, revision_id),
    UNIQUE (revision_id),
    UNIQUE (tenant_id, request_id),
    UNIQUE (tenant_id, parent_revision_id),
    FOREIGN KEY (tenant_id, parent_revision_id) REFERENCES revisions(tenant_id, revision_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_revision_per_scope
    ON revisions (tenant_id, fix_id, version, environment) WHERE status IN ('pending', 'active');

CREATE TABLE IF NOT EXISTS outbox (
    tenant_id TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    step TEXT NOT NULL CHECK (step IN ('revoke', 'add', 'promote', 'verify', 'done')),
    state TEXT NOT NULL CHECK (state IN ('queued', 'running', 'waiting', 'blocked', 'done')),
    attempt_id TEXT,
    conversation_id TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, revision_id),
    FOREIGN KEY (tenant_id, revision_id) REFERENCES revisions(tenant_id, revision_id)
);

CREATE INDEX IF NOT EXISTS due_outbox ON outbox (updated_at)
    WHERE state IN ('queued','waiting');

CREATE TABLE IF NOT EXISTS sync_backoff (
    tenant_id TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    delay_seconds INTEGER NOT NULL CHECK (delay_seconds BETWEEN 2 AND 60),
    PRIMARY KEY (tenant_id, revision_id),
    FOREIGN KEY (tenant_id, revision_id) REFERENCES outbox(tenant_id, revision_id)
);

CREATE TABLE IF NOT EXISTS traces (
    tenant_id TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    ticket_id TEXT NOT NULL,
    revision_id TEXT,
    payload TEXT NOT NULL,
    PRIMARY KEY (tenant_id, trace_id),
    UNIQUE (tenant_id, ticket_id, trace_id),
    FOREIGN KEY (tenant_id, ticket_id) REFERENCES tickets(tenant_id, ticket_id),
    FOREIGN KEY (tenant_id, revision_id) REFERENCES revisions(tenant_id, revision_id)
);

CREATE TABLE IF NOT EXISTS replies (
    tenant_id TEXT NOT NULL,
    reply_id TEXT NOT NULL,
    ticket_id TEXT NOT NULL,
    version TEXT,
    environment TEXT,
    usage TEXT CHECK (usage IN ('used', 'not_used')),
    trace_id TEXT,
    revision_id TEXT,
    confirmed_answer TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, reply_id),
    UNIQUE (tenant_id, ticket_id, reply_id),
    FOREIGN KEY (tenant_id, ticket_id) REFERENCES tickets(tenant_id, ticket_id),
    FOREIGN KEY (tenant_id, ticket_id, trace_id) REFERENCES traces(tenant_id, ticket_id, trace_id),
    FOREIGN KEY (tenant_id, revision_id) REFERENCES revisions(tenant_id, revision_id)
);

CREATE TABLE IF NOT EXISTS review_cases (
    tenant_id TEXT NOT NULL,
    correction_id TEXT NOT NULL,
    ticket_id TEXT NOT NULL,
    reply_id TEXT NOT NULL,
    trace_id TEXT,
    classification TEXT NOT NULL CHECK (classification IN ('affected', 'verify')),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, correction_id, ticket_id),
    FOREIGN KEY (tenant_id, correction_id) REFERENCES revisions(tenant_id, revision_id),
    FOREIGN KEY (tenant_id, ticket_id, reply_id) REFERENCES replies(tenant_id, ticket_id, reply_id),
    FOREIGN KEY (tenant_id, ticket_id, trace_id) REFERENCES traces(tenant_id, ticket_id, trace_id)
);

CREATE TABLE IF NOT EXISTS benchmark_runs (
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    run_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (tenant_id, run_id)
);
