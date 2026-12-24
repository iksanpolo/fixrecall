"""Exercise the private playground in an isolated database and disposable packs."""

import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx

from demo import build


async def check(path):
    from transport import BASE_URL, TOKEN

    with patch.dict(
        os.environ, FIXRECALL_MEKO_URL=BASE_URL, FIXRECALL_MEKO_TOKEN=TOKEN
    ):
        app = build(path)
    adapter = app.state.meko
    assert adapter.probe()
    packs = []
    create = adapter.create_datapack

    def track(_):
        pack = create(uuid4().hex)
        packs.append(pack)
        return pack

    adapter.create_datapack = track
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/live/"
            ) as client,
        ):

            async def post(name, **kwargs):
                response = await client.post(name, **kwargs)
                response.raise_for_status()
                return response.json()

            initial = await post("quickstart")
            assert initial["meko_connected"] and len(initial["replies"]) == 1
            print("Quickstart and confirmed reply passed")
            expected = dict(own_hit=True, foreign_hit=False)
            assert (await post("isolation"))["isolation"] == expected
            old = initial["revisions"][0]
            with patch.object(adapter, "probe", return_value=False):
                assert not (await client.get("status")).json()["meko_connected"]
                revision = (
                    await post(
                        "revisions",
                        json=dict(
                            fix_id="csv-export",
                            version="v2",
                            environment="cloud",
                            answer="Enable background export jobs in Cloud v2 settings.",
                            parent_revision_id=old["revision_id"],
                            auto_sync=False,
                        ),
                    )
                )["revision"]

                async def wait_for(status):
                    for _ in range(100):
                        state = (await client.get("status")).json()
                        if any(
                            r["revision_id"] == revision["revision_id"]
                            and r["sync_status"] == status
                            for r in state["revisions"]
                        ):
                            return state
                        await asyncio.sleep(0.25)
                    raise AssertionError(status)

                await wait_for("waiting")
            state = await wait_for("done")
            assert state["revisions"][0]["status"] == "active"
            assert (await post("isolation"))["isolation"] == expected
            print(
                "Simulated failed preflight, automatic recovery, live correction and isolation passed"
            )
            (case,) = state["review_queue"]
            assert case["classification"] == "affected"
            body = {k: case[k] for k in ("ticket_id", "correction_id", "reply_id")}
            await post(
                "review",
                json=dict(**body, decision="closed", reason="Verified correction"),
            )
            assert (await client.get("status")).json()["review_history"][0][
                "decision"
            ] == "closed"
            print("Review and readback passed")
    finally:
        for pack in packs:
            result = adapter._call(
                "datapack_delete",
                datapack_id=pack,
                conversation_id=adapter.conversation(),
            )
            if result.get("message") != "datapack deleted":
                raise RuntimeError("Check sandbox cleanup")
        print("Packs removed", len(packs))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.dict(os.environ, FIXRECALL_WORKER="1"),
    ):
        asyncio.run(check(Path(folder) / "demo.sqlite"))
