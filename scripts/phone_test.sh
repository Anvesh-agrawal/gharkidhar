#!/usr/bin/env bash
# Open GharKidhar on your phone over HTTPS (needed for the mic).
# Starts the server if it isn't running, opens a free HTTPS tunnel, and prints the
# link + a QR code in the terminal.
# Stop with Ctrl+C. The link is PUBLIC while this runs, and changes every time.
#
# Tunnel: cloudflared if it is installed (it tells the app each visitor's real
# address, so limits are per visitor), otherwise localhost.run (every visitor looks
# the same; the app then tells them apart only by their own demo cookie or link).
set -euo pipefail
cd "$(dirname "$0")/.."

USE_CF=0
command -v cloudflared >/dev/null 2>&1 && USE_CF=1

if ! curl -s -m 2 http://localhost:8000/api/health >/dev/null; then
  echo "Starting server on 127.0.0.1:8000 (reachable only through the tunnel) ..."
  if [ "$USE_CF" = 1 ]; then export TRUSTED_PROXY_HEADER=cf-connecting-ip; fi
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/gharkidr-server.log 2>&1 &
  SERVER_PID=$!
  trap 'kill $SERVER_PID 2>/dev/null' EXIT
  for _ in $(seq 1 15); do curl -s -m 2 http://localhost:8000/api/health >/dev/null && break; sleep 1; done
elif [ "$USE_CF" = 1 ]; then
  echo "Note: the server was already running. For per-visitor limits, restart it with"
  echo "      TRUSTED_PROXY_HEADER=cf-connecting-ip (or stop it and run this script again)."
fi

show() {
  echo
  echo "  Phone link:  $1"
  echo "  Open it, then tap 'Rider on phone' for the rider's QR code."
  echo
  .venv/bin/python -c "import qrcode,sys; q=qrcode.QRCode(border=1); q.add_data(sys.argv[1]); q.print_ascii(invert=True)" "$1" 2>/dev/null || true
  echo "Keep this window open while testing. Ctrl+C to stop."
}

if [ "$USE_CF" = 1 ]; then
  echo "Opening HTTPS tunnel (cloudflared) ..."
  cloudflared tunnel --no-autoupdate --url http://localhost:8000 2>&1 | while IFS= read -r line; do
    url=$(printf '%s' "$line" | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1 || true)
    [ -n "$url" ] && show "$url"
  done
else
  echo "Opening HTTPS tunnel (localhost.run) ..."
  ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
      -R 80:localhost:8000 nokey@localhost.run 2>&1 | while IFS= read -r line; do
    url=$(printf '%s' "$line" | grep -oE 'https://[a-z0-9.-]+\.lhr\.life' | head -1 || true)
    [ -n "$url" ] && show "$url"
  done
fi
