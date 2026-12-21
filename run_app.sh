#!/usr/bin/env bash
# VideoTranscriber Studio launcher for Linux / macOS.
# First run creates .venv and installs everything; later runs start immediately.
set -uo pipefail
cd "$(dirname "$0")"

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then PY="$candidate"; break; fi
done

if [ -z "$PY" ]; then
  cat <<'EOF'
============================================================
  Python was not found on this machine.
  Install Python 3.10 or newer, then run this script again.
============================================================
EOF
  exit 1
fi

if [ ! -x ".venv/bin/python" ] || [ ! -f ".venv/.setup_ok" ]; then
  "$PY" scripts/bootstrap.py || {
    cat <<'EOF'
============================================================
  Setup did not finish. The reason is printed above.
============================================================
EOF
    exit 1
  }
  touch ".venv/.setup_ok"
fi

exec ".venv/bin/python" server.py
