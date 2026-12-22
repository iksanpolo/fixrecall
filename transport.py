#!/usr/bin/env python3
"""Stage 1 live verification of Meko MCP & REST API for FixRecall."""

import json
import subprocess
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:7777"
MCP_URL = f"{BASE_URL}/mcp"
REST_URL = f"{BASE_URL}/api/v1"


def get_meko_token() -> str:
    out = subprocess.check_output(
        ["meko", "token", "--json"],
        text=True,
    )
    return json.loads(out)["token"]


TOKEN = get_meko_token()
_RPC_ID = 0


def mcp_call(tool_name: str, arguments: dict) -> dict:
    global _RPC_ID
    _RPC_ID += 1
    payload = {
        "jsonrpc": "2.0",
        "id": _RPC_ID,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    req = urllib.request.Request(
        MCP_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "error" in body:
        return {"_rpc_error": body["error"]}
    result = body.get("result", {})
    content = result.get("content", [])
    if content and isinstance(content[0], dict) and "text" in content[0]:
        text = content[0]["text"]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"_raw_text": text, "_isError": result.get("isError")}
    return result


def rest_call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {TOKEN}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        f"{REST_URL}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"_raw": raw}
