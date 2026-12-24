"""Drain due outbox entries. Workflow.sync owns the atomic claim and checkpoint."""

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from threading import Event, Thread

from .contracts import Tenant

log = logging.getLogger(__name__)


def run_due(workflow, stop):
    with workflow.storage.transaction() as db:
        jobs = db.execute(
            """SELECT o.tenant_id, t.datapack_id, o.revision_id, o.updated_at
               FROM outbox o JOIN tenants t USING (tenant_id)
               LEFT JOIN sync_backoff b USING (tenant_id, revision_id)
               WHERE o.state IN ('queued','waiting')
                 AND (julianday('now') - julianday(o.updated_at))*86400
                     >= COALESCE(b.delay_seconds, 2)
               ORDER BY o.updated_at LIMIT 32"""
        ).fetchall()
    for job in jobs:
        if stop.is_set():
            break
        try:
            tenant = Tenant(tenant_id=job["tenant_id"], datapack_id=job["datapack_id"])
            workflow.sync(tenant, job["revision_id"], expected_update=job["updated_at"])
        except Exception as error:  # noqa: BLE001 - isolate unexpected adapter failures per job
            # Do not include tenant content, URLs or authorization data in logs.
            log.error(
                "Outbox job failed (%s). Check reconciliation.", type(error).__name__
            )


def drain(workflow, stop):
    while not stop.is_set():
        try:
            run_due(workflow, stop)
        except sqlite3.Error as error:
            log.error("Outbox scan failed (%s).", type(error).__name__)
        stop.wait(1)


@asynccontextmanager
async def lifespan(app):
    if os.getenv("FIXRECALL_WORKER") != "1":
        yield
        return
    stop = Event()
    thread = Thread(
        target=drain, args=(app.state.workflow, stop), name="fixrecall-sync"
    )
    thread.start()
    try:
        yield
    finally:
        stop.set()
        # Finish checkpointing an in-flight mutation before closing the process.
        await asyncio.to_thread(thread.join)
