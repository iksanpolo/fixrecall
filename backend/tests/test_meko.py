import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_live_stage1_wire_contract():
    from backend.meko import LiveMeko

    steps = iter(
        [
            ("conversation_create", {"id": "svc"}),
            ("datapack_create", {"datapack_id": "pack"}),
            ("conversation_create", {"id": "conv"}),
            ("memory_add", {"results": [{"id": "mem"}]}),
            ("memory_promote", {"inserted_ids": ["mem"]}),
            (
                "context_search",
                {
                    "results": {
                        "knowledge_base": [{"chunk_text": "[fixrecall:r2] approved"}]
                    }
                },
            ),
            ("artifact_get", {"content_hash": "digest"}),
            ("GET", {"data": {"promoted_memories": [{"id": "other"}, {"id": "mem"}]}}),
            ("DELETE", {}),
            ("GET", {"data": []}),
        ]
    )
    calls = []

    def send(request, timeout):
        assert request.get_header("Authorization") == "Bearer test-token"
        name, reply = next(steps)
        if request.data:
            payload = json.loads(request.data)
            assert payload["method"] == "tools/call"
            assert payload["params"]["name"] == name
            calls.append(payload["params"]["arguments"])
            reply = {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {"content": [{"type": "text", "text": json.dumps(reply)}]},
            }
        else:
            assert request.get_method() == name
            calls.append(request.full_url)

        class Response:
            def __enter__(self):
                return SimpleNamespace(read=lambda: json.dumps(reply).encode())

            def __exit__(self, *args):
                pass

        return Response()

    with patch("backend.meko.urlopen", send):
        adapter = LiveMeko("http://127.0.0.1:7777", "test-token")
        assert adapter.create_datapack("a") == "pack"
        assert adapter.conversation("pack") == "conv"
        assert (
            adapter.add(
                "pack", "conv", "[fixrecall:r2] approved", {"revision_id": "r2"}
            )
            == "mem"
        )
        adapter.promote("pack", "conv", "mem")
        assert adapter.visible("pack", "conv", "test", "r2", "r1")
        assert (
            adapter.artifact_get("pack", "conv", "digest")["content_hash"] == "digest"
        )
        adapter.revoke("pack", "mem")
    assert list(steps) == []
    assert calls[1] == {"name": "fixrecall-a", "conversation_id": "svc"}
    assert json.loads(calls[3]["metadata"]) == {"revision_id": "r2"}
    assert calls[3]["text"] == "[fixrecall:r2] approved"
    assert calls[4]["memory_ids"] == ["mem"]
    assert calls[6]["content_hash"] == "digest"
    assert calls[7].endswith("/promoted-memories?datapack_id=pack")
    assert calls[8].endswith("/promoted-memories/mem?datapack_id=pack")


def test_fake_uses_datapack_bound_conversations():
    from backend.meko import FakeMeko, MekoError

    adapter = FakeMeko()
    a, b = adapter.create_datapack("a"), adapter.create_datapack("b")
    conv = adapter.conversation(a)
    mem = adapter.add(a, conv, "[fixrecall:r1] secret", {})
    adapter.promote(a, conv, mem)
    assert adapter.visible(a, adapter.conversation(a), "secret", "r1")
    assert not adapter.visible(b, adapter.conversation(b), "secret", "r1")
    with pytest.raises(MekoError):
        adapter.search(b, conv, "secret")
    with pytest.raises(MekoError):
        adapter.revoke(b, mem)
