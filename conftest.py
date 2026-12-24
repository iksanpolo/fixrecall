"""The offline suite must never inherit a live server configuration."""
import pytest


@pytest.fixture(autouse=True)
def isolate_server_settings(monkeypatch):
    for name in ("MEKO_URL", "MEKO_TOKEN", "WORKER", "DB", "ADMIN_TOKEN", "TENANT_TOKENS"):
        monkeypatch.delenv("FIXRECALL_" + name, raising=False)
