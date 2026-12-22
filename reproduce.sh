#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v uv >/dev/null; then
  uv venv --allow-existing --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
elif python3.12 -c "import ensurepip" 2>/dev/null; then
  python3.12 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
else
  python3.12 -m venv --without-pip .venv
  python3.12 -m pip --python .venv/bin/python install -r requirements.txt
fi
(cd frontend && npm ci --no-audit --no-fund && npm test && npm run build)
.venv/bin/python -m pytest -q
if [[ "${1:-}" == "--serve" ]]; then
  exec .venv/bin/python -m uvicorn demo:build --factory --host 127.0.0.1 --port 8042
fi
