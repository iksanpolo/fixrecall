"""Run the same correction contract against disposable local Meko packs."""

import tempfile, json, sqlite3
from collections import Counter
from pathlib import Path
from uuid import uuid4
from backend.tests.test_api import TestClient
from backend.app import create_app
from backend.meko import LiveMeko
from backend.tests.test_api import (
    test_revision_correction_blocks_stale_use_and_preserves_other_scope as check,
    test_tenant_isolation as isolation,
)
from transport import TOKEN, BASE_URL


class Sandbox(LiveMeko):
    calls = Counter()

    def _call(self, tool, **kwargs):
        self.calls[tool] += 1
        return super()._call(tool, **kwargs)

    def revoke(self, pack, mid):
        super().revoke(pack, mid)
        self.calls["verified_rest_revocation"] += 1

    def create_datapack(self, tenant_id):
        pack = super().create_datapack(uuid4().hex)
        created.append(pack)
        return pack


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    adapter = Sandbox(BASE_URL, TOKEN)
    created = []
    try:
        for contract in [isolation, check]:
            with tempfile.TemporaryDirectory() as folder:
                api = create_app(
                    Path(folder) / "probe.sqlite",
                    meko=adapter,
                    admin_token="admin-test",
                    tenant_tokens={"a": "tenant-a-test", "b": "tenant-b-test"},
                )
                contract(TestClient(api))
                if contract is check:
                    with sqlite3.connect(Path(folder) / "probe.sqlite") as db:
                        traces = [
                            json.loads(row[0])
                            for row in db.execute(
                                "SELECT payload FROM traces ORDER BY rowid"
                            )
                        ]
                        report = dict(
                            decisions=[
                                {
                                    k: t[k]
                                    for k in (
                                        "ticket_id",
                                        "accepted",
                                        "reason",
                                        "version",
                                        "environment",
                                    )
                                }
                                for t in traces
                            ],
                            audit=dict(
                                db.execute(
                                    "SELECT ticket_id, classification FROM review_cases"
                                )
                            ),
                            replies=dict(
                                db.execute("SELECT ticket_id,usage FROM replies")
                            ),
                        )

                print(contract.__name__, "passed")
    finally:
        for dp in created:
            result = adapter._call(
                "datapack_delete",
                datapack_id=dp,
                conversation_id=adapter.conversation(),
            )
            if result.get("message") != "datapack deleted":
                raise RuntimeError("Check sandbox cleanup")
    report["calls_across_contracts"] = dict(adapter.calls)
    report["packs_cleaned"] = len(created)
    Path("evidence/live.json").write_text(json.dumps(report, indent=2) + "\n")
