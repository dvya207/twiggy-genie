#!/usr/bin/env bash
# Keep the backend running locally and expose it over a free, no-expiration
# Cloudflare quick tunnel. The URL changes when the tunnel restarts; this script
# reads the current URL and configures FastAPI CORS/MCP origins for the tunnel,
# local Vite development, and any Vercel frontend origins you provide.
set -euo pipefail

APP_DIR="${TWIGGY_APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
DATA_DIR="${TWIGGY_DATA_DIR:-${APP_DIR}/data}"
PYTHON="${TWIGGY_PYTHON:-${APP_DIR}/.venv/bin/python}"
CLOUDFLARED="${CLOUDFLARED_BIN:-cloudflared}"
PORT="${TWIGGY_PORT:-8000}"
LOG_DIR="${TWIGGY_TUNNEL_LOG_DIR:-${TMPDIR:-/tmp}/twiggy-genie}"
FRONTEND_ORIGINS="${TWIGGY_FRONTEND_ORIGINS:-}"

mkdir -p "$LOG_DIR"

for required in "$PYTHON"; do
  if [[ ! -x "$required" ]]; then
    echo "Python executable not found: $required" >&2
    echo "Create a virtual environment first: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
    exit 1
  fi
done

if [[ ! -d "$DATA_DIR" ]]; then
  echo "Dataset directory not found: ${DATA_DIR}" >&2
  echo "Set TWIGGY_DATA_DIR to the folder containing restaurants.json, dishes.json and intents.json." >&2
  exit 1
fi
DATA_DIR="$(cd "$DATA_DIR" && pwd)"

for file in restaurants.json dishes.json intents.json; do
  if [[ ! -f "${DATA_DIR}/${file}" ]]; then
    echo "Dataset file not found: ${DATA_DIR}/${file}" >&2
    echo "Set TWIGGY_DATA_DIR to the folder containing restaurants.json, dishes.json and intents.json." >&2
    exit 1
  fi
done

if ! command -v "$CLOUDFLARED" >/dev/null 2>&1 && [[ ! -x "$CLOUDFLARED" ]]; then
  echo "cloudflared was not found. Install the free Cloudflare tunnel client, then rerun this script." >&2
  echo "For example, download cloudflared from https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/" >&2
  exit 1
fi

CF_LOG="${LOG_DIR}/cloudflared.log"
CF_ERR="${LOG_DIR}/cloudflared.err.log"
CF_PID_FILE="${LOG_DIR}/cloudflared.pid"
UV_LOG="${LOG_DIR}/uvicorn.log"
UV_ERR="${LOG_DIR}/uvicorn.err.log"
UV_PID_FILE="${LOG_DIR}/uvicorn.pid"

find_tunnel_url() {
  grep -Eho 'https://[a-z0-9-]+\.trycloudflare\.com' "$CF_LOG" "$CF_ERR" 2>/dev/null | tail -n 1 || true
}

url=''
if [[ -f "$CF_PID_FILE" ]] && kill -0 "$(cat "$CF_PID_FILE")" 2>/dev/null; then
  url="$(find_tunnel_url)"
fi

if [[ -z "$url" ]]; then
  nohup "$CLOUDFLARED" tunnel --url "http://127.0.0.1:${PORT}" --no-autoupdate \
    >"$CF_LOG" 2>"$CF_ERR" &
  echo $! >"$CF_PID_FILE"
  for _ in $(seq 1 40); do
    sleep 1
    url="$(find_tunnel_url)"
    if [[ -n "$url" ]]; then break; fi
  done
fi

if [[ -z "$url" ]]; then
  echo "Cloudflare tunnel URL was not found in ${CF_LOG} / ${CF_ERR}" >&2
  exit 1
fi

# Restart only the uvicorn process started by this script.
if [[ -f "$UV_PID_FILE" ]] && kill -0 "$(cat "$UV_PID_FILE")" 2>/dev/null; then
  kill "$(cat "$UV_PID_FILE")" 2>/dev/null || true
  sleep 1
fi

if "$PYTHON" - "$PORT" <<'PY'
import socket
import sys

with socket.socket() as sock:
    sock.settimeout(0.5)
    sys.exit(0 if sock.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PY
then
  echo "Port ${PORT} is already in use by another process. Stop it or set TWIGGY_PORT." >&2
  exit 1
fi

if [[ -n "$FRONTEND_ORIGINS" ]]; then
  FRONTEND_ORIGINS="${FRONTEND_ORIGINS//[[:space:]]/}"
  FRONTEND_ORIGINS="${FRONTEND_ORIGINS#,}"
  FRONTEND_ORIGINS="${FRONTEND_ORIGINS%,}"
fi

origins="${url},http://localhost:5173,http://127.0.0.1:5173"
mcp_origins="${origins},http://localhost:8000,http://127.0.0.1:8000"
if [[ -n "$FRONTEND_ORIGINS" ]]; then
  origins="${origins},${FRONTEND_ORIGINS}"
  mcp_origins="${mcp_origins},${FRONTEND_ORIGINS}"
fi

(
  cd "$APP_DIR"
  nohup env \
    PYTHONIOENCODING=utf-8 \
    "TWIGGY_LLM_ENABLED=${TWIGGY_LLM_ENABLED:-0}" \
    "TWIGGY_DATA_DIR=$DATA_DIR" \
    "TWIGGY_CORS_ORIGINS=$origins" \
    "TWIGGY_MCP_ALLOWED_ORIGINS=$mcp_origins" \
    "$PYTHON" -m uvicorn main:app --host 127.0.0.1 --port "$PORT" \
    --proxy-headers --forwarded-allow-ips '*' \
    >"$UV_LOG" 2>"$UV_ERR" &
  echo $! >"$UV_PID_FILE"
)

ready=0
for _ in $(seq 1 25); do
  if "$PYTHON" - "$PORT" <<'PY'
import sys
import urllib.request

try:
    with urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/api/health", timeout=1) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
  then
    ready=1
    break
  fi
  sleep 1
done

if [[ "$ready" != "1" ]]; then
  echo "Backend did not become healthy. Check ${UV_ERR}." >&2
  tail -n 20 "$UV_ERR" >&2 || true
  exit 1
fi

echo "Twiggy Genie backend live at ${url}"
echo "Local API health: http://127.0.0.1:${PORT}/api/health"
echo "Set Vercel env VITE_API_BASE=${url} and redeploy the frontend."
echo "Add your Vercel origin to TWIGGY_FRONTEND_ORIGINS before starting this script."
