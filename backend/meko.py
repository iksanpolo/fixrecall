"""Meko operations verified in Stage 1; no MCP updates of promoted rows."""

import json
import re
from threading import RLock
from typing import Protocol
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


urlopen = build_opener(_NoRedirect()).open


class MekoError(RuntimeError):
    """Upstream failure; a failed mutation can have an unknown outcome."""


def marker(revision_id):
    return f"[fixrecall:{revision_id}]"


def hit_markers(result, *, knowledge_only=False):
    """Identify backend-tagged hits; never expose raw upstream text to clients."""
    try:
        rows = result["results"]
        tagged = [(r["chunk_text"]) for r in rows.get("knowledge_base") or []]
        if not knowledge_only:
            tagged.extend(r["memory"] for r in rows.get("memory") or [])
        return {
            m[1]
            for text in tagged
            if (m := re.match(r"^\[fixrecall:([a-zA-Z0-9_-]+)\]", text))
        }
    except (TypeError, KeyError, AttributeError) as exc:
        raise MekoError("Malformed search results") from exc


class Meko(Protocol):
    def create_datapack(self, tenant_id: str) -> str: ...
    def conversation(self, datapack_id: str) -> str: ...
    def add(
        self, datapack_id: str, conversation_id: str, text: str, metadata: dict
    ) -> str: ...
    def promote(
        self, datapack_id: str, conversation_id: str, memory_id: str
    ) -> None: ...
    def revoke(self, datapack_id: str, memory_id: str) -> None: ...
    def search(self, datapack_id: str, conversation_id: str, query: str) -> dict: ...
    def visible(
        self,
        datapack_id: str,
        conversation_id: str,
        query: str,
        revision_id: str,
        old_revision_id: str | None = None,
    ) -> bool: ...


class _Visibility:
    def visible(
        self, datapack_id, conversation_id, query, revision_id, old_revision_id=None
    ):
        result = self.search(datapack_id, conversation_id, query)
        return revision_id in hit_markers(
            result, knowledge_only=True
        ) and old_revision_id not in hit_markers(result)


class FakeMeko(_Visibility):
    """Deterministic, in-process test double, not a retrieval-quality baseline."""

    def __init__(self):
        self.lock = RLock()
        self.packs = {}
        self.conversations = {}
        self.serial = 0

    def _id(self, prefix):
        self.serial += 1
        return f"{prefix}-{self.serial}"

    def create_datapack(self, tenant_id):
        with self.lock:
            pack = f"fake-pack-{tenant_id}"
            self.packs.setdefault(pack, {})
            return pack

    def conversation(self, datapack_id):
        with self.lock:
            if datapack_id not in self.packs:
                raise MekoError("Unknown datapack")
            conv = self._id("conv")
            self.conversations[conv] = datapack_id
            return conv

    def _pack(self, pack, conv):
        if self.conversations.get(conv) != pack:
            raise MekoError("Conversation is outside datapack")
        return self.packs[pack]

    def add(self, datapack_id, conversation_id, text, metadata):
        with self.lock:
            rows = self._pack(datapack_id, conversation_id)
            mem = self._id("mem")
            rows[mem] = (text, False)
            return mem

    def promote(self, datapack_id, conversation_id, memory_id):
        with self.lock:
            rows = self._pack(datapack_id, conversation_id)
            if memory_id not in rows:
                raise MekoError("Unknown memory")
            rows[memory_id] = (rows[memory_id][0], True)

    def revoke(self, datapack_id, memory_id):
        with self.lock:
            rows = self.packs.get(datapack_id, {})
            if memory_id not in rows or not rows[memory_id][1]:
                raise MekoError("Unknown promoted memory")
            del rows[memory_id]

    def search(self, datapack_id, conversation_id, query):
        with self.lock:
            return {
                "results": {
                    "knowledge_base": [
                        {"id": mem, "chunk_text": text}
                        for mem, (text, promoted) in self._pack(
                            datapack_id, conversation_id
                        ).items()
                        if promoted
                    ],
                    "memory": [],
                }
            }


class LiveMeko(_Visibility):
    """Stage 1 JSON-RPC-over-HTTP plus REST. No SSE negotiation or blind retries."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        agent_id="fixrecall_orchestrator",
        timeout=10,
    ):
        if not token:
            raise ValueError("Meko token is required")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.agent_id = agent_id
        self.timeout = timeout

    def _request(self, method, path, payload=None):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json, text/event-stream",
        }
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode()
        try:
            with urlopen(
                Request(
                    self.base_url + path, data=data, headers=headers, method=method
                ),
                timeout=self.timeout,
            ) as response:
                body = response.read()
            result = json.loads(body) if body else {}
            if not isinstance(result, dict):
                raise ValueError("Expected object")
            return result
        except (URLError, OSError, ValueError) as exc:
            raise MekoError("Meko request failed") from exc

    def probe(self) -> bool:
        """Check the MCP catalog without creating sessions or changing memory."""
        call_id = uuid4().hex
        try:
            body = self._request(
                "POST",
                "/mcp",
                {"jsonrpc": "2.0", "id": call_id, "method": "tools/list", "params": {}},
            )
            names = {item["name"] for item in body["result"]["tools"]}
            return (
                body.get("id") == call_id
                and "error" not in body
                and {
                    "conversation_create",
                    "datapack_create",
                    "memory_add",
                    "memory_promote",
                    "context_search",
                }
                <= names
            )
        except (MekoError, KeyError, TypeError):
            return False

    def _call(self, tool, **arguments):
        call_id = uuid4().hex
        body = self._request(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": call_id,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
        )
        try:
            result = body["result"]
            if body.get("id") != call_id or "error" in body or result.get("isError"):
                raise ValueError("RPC failed")
            if result.get("content"):
                result = json.loads(result["content"][0]["text"])
            if not isinstance(result, dict) or any(
                key in result for key in ("error", "_rpc_error")
            ):
                raise ValueError("Tool failed")
            return result
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            raise MekoError(f"Meko {tool} failed") from exc

    def _id(self, result, key):
        value = result.get(key)
        if not isinstance(value, str) or not value:
            raise MekoError(f"Missing Meko {key}")
        return value

    def _context(self, pack, conversation_id):
        return {
            "datapack_id": pack,
            "conversation_id": conversation_id,
            "agent_id": self.agent_id,
        }

    def conversation(self, datapack_id=None):
        scope = {"datapack_id": datapack_id} if datapack_id is not None else {}
        return self._id(
            self._call(
                "conversation_create",
                **scope,
                agent_id=self.agent_id,
                title="FixRecall",
                session_id=uuid4().hex,
            ),
            "id",
        )

    def create_datapack(self, tenant_id):
        return self._id(
            self._call(
                "datapack_create",
                name=f"fixrecall-{tenant_id}",
                conversation_id=self.conversation(),
            ),
            "datapack_id",
        )

    def add(self, datapack_id, conversation_id, text, metadata):
        rows = self._call(
            "memory_add",
            **self._context(datapack_id, conversation_id),
            text=text,
            metadata=json.dumps(metadata, sort_keys=True),
        ).get("results")
        if (
            not isinstance(rows, list)
            or len(rows) != 1
            or not isinstance(rows[0], dict)
        ):
            raise MekoError("Expected one created memory")
        return self._id(rows[0], "id")

    def promote(self, datapack_id, conversation_id, memory_id):
        result = self._call(
            "memory_promote",
            **self._context(datapack_id, conversation_id),
            memory_ids=[memory_id],
        )
        confirmed = [result.get(k) or [] for k in ("inserted_ids", "updated_ids")]
        if (
            result.get("not_found_ids")
            or not all(isinstance(x, list) for x in confirmed)
            or all(memory_id not in x for x in confirmed)
        ):
            raise MekoError("Promotion not confirmed")

    def _promoted_ids(self, query):
        result = self._request("GET", "/api/v1/promoted-memories?" + query)
        data = result.get("data", result)
        rows = data.get("promoted_memories") if isinstance(data, dict) else data
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise MekoError("Malformed promoted memory list")
        return {self._id(row, "id") for row in rows}

    def revoke(self, datapack_id, memory_id):
        query = urlencode({"datapack_id": datapack_id})
        if memory_id not in self._promoted_ids(query):
            raise MekoError("Exact promoted row not found")
        self._request(
            "DELETE", f"/api/v1/promoted-memories/{quote(memory_id, safe='')}?{query}"
        )
        if memory_id in self._promoted_ids(query):
            raise MekoError("Revocation not confirmed")

    def search(self, datapack_id, conversation_id, query):
        return self._call(
            "context_search", **self._context(datapack_id, conversation_id), query=query
        )

    def artifact_get(self, datapack_id, conversation_id, content_hash):
        result = self._call(
            "artifact_get",
            **self._context(datapack_id, conversation_id),
            content_hash=content_hash,
        )
        if result.get("content_hash") != content_hash:
            raise MekoError("Artifact hash reference mismatch")
        return result
