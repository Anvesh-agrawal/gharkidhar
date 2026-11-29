#!/usr/bin/env bash
# Open Gharkidr on your phone over HTTPS (needed for mic + GPS).
# Starts the server if it isn't running, opens a free localhost.run tunnel,
# and prints the https link + a QR code in the terminal.
# Stop with Ctrl+C. The link is PUBLIC while this runs, and changes every time.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! curl -s -m 2 http://localhost:8000/api/health >/dev/null; then
  echo "Starting server on :8000 ..."
  .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 > /tmp/gharkidr-server.log 2>&1 &
  SERVER_PID=$!
  trap 'kill $SERVER_PID 2>/dev/null' EXIT
  for _ in $(seq 1 15); do curl -s -m 2 http://localhost:8000/api/health >/dev/null && break; sleep 1; done
fi

echo "Opening HTTPS tunnel (localhost.run) ..."
ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
    -R 80:localhost:8000 nokey@localhost.run 2>&1 | while IFS= read -r line; do
  url=$(printf '%s' "$line" | grep -oE 'https://[a-z0-9.-]+\.lhr\.life' | head -1 || true)
  if [ -n "$url" ]; then
    echo
    echo "  Phone link:  $url"
    echo "  Rider demo:  $url/r/<code>"
    echo
    .venv/bin/python -c "import qrcode,sys; q=qrcode.QRCode(border=1); q.add_data(sys.argv[1]); q.print_ascii(invert=True)" "$url" 2>/dev/null || true
    echo "Keep this window open while testing. Ctrl+C to stop."
  fi
done
