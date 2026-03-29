#!/bin/bash
# stop_interceptor.sh — Stops the scrubbing interceptor and reverts macOS proxy settings.
#
# Run with: bash stop_interceptor.sh

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PID_FILE="$SCRIPT_DIR/.interceptor.pids"

echo ""
echo "Stopping scrubbing interceptor..."

# ─── Kill tracked processes ────────────────────────────────────────────────

if [ -f "$PID_FILE" ]; then
  read -r PAC_PID MITM_PID < "$PID_FILE"

  for PID in $PAC_PID $MITM_PID; do
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
      kill "$PID"
      echo "  Stopped PID $PID"
    fi
  done

  rm -f "$PID_FILE"
else
  # Fallback: kill by process name
  pkill -f "pac_server.py"  2>/dev/null && echo "  Stopped PAC server"  || true
  pkill -f "scrub_addon.py" 2>/dev/null && echo "  Stopped mitmproxy"   || true
fi

# ─── Revert macOS proxy on all interfaces ─────────────────────────────────

echo ""
echo "Reverting macOS network proxy settings..."

while IFS= read -r SERVICE; do
  [[ "$SERVICE" == *"asterisk"* ]] && continue
  [[ -z "$SERVICE" ]] && continue

  if networksetup -setautoproxystate "$SERVICE" off 2>/dev/null; then
    echo "  ✅ $SERVICE → proxy disabled"
  fi
done < <(networksetup -listallnetworkservices 2>/dev/null)

echo ""
echo "════════════════════════════════════════════════════"
echo "  Interceptor stopped. Traffic is now direct."
echo "════════════════════════════════════════════════════"
echo ""
echo "  ⚠️  Restart Claude Desktop to clear the proxy from its session."
echo ""
