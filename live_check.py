"""Run the same correction contract against disposable local Meko packs."""

import tempfile
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from backend.app import create_app
from backend.meko import LiveMeko
from backend.tests.test_api import (
    test_revision_correction_blocks_stale_use_and_preserves_other_scope as check,
    test_tenant_isolation as isolation,
)
from transport import TOKEN, BASE_URL


class Sandbox(LiveMeko):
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
                with TestClient(api) as client:
                    contract(client)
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
