#!/bin/bash
# start_interceptor.sh
#
# Starts the full Claude Desktop scrubbing stack:
#   1. mitmproxy interceptor on port 8101 (scrubs Claude Desktop HTTPS traffic)
#   2. PAC file server on port 8102 (routes only api.anthropic.com through proxy)
#   3. Configures all macOS network interfaces to use the PAC file
#   4. Installs and trusts the mitmproxy CA certificate (first run only)
#
# Run with: bash start_interceptor.sh
# Stop with: bash stop_interceptor.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"
MITMDUMP="$SCRIPT_DIR/.venv/bin/mitmdump"
PAC_URL="http://127.0.0.1:8102/proxy.pac"
MITMPROXY_CA="$HOME/.mitmproxy/mitmproxy-ca-cert.pem"
PID_FILE="$SCRIPT_DIR/.interceptor.pids"

# ─── Preflight checks ──────────────────────────────────────────────────────

if [ ! -f "$VENV_PYTHON" ]; then
  echo "❌ Virtual environment not found. Run: bash setup.sh"
  exit 1
fi

if [ ! -f "$MITMDUMP" ]; then
  echo "❌ mitmdump not found. Run: bash setup.sh"
  exit 1
fi

if [ -f "$PID_FILE" ]; then
  echo "⚠️  Interceptor appears to already be running. Run stop_interceptor.sh first."
  exit 1
fi

# ─── Generate mitmproxy CA if this is the first run ───────────────────────

if [ ! -f "$MITMPROXY_CA" ]; then
  echo "First run — generating mitmproxy CA certificate..."
  # Run briefly to trigger CA generation, then kill
  "$MITMDUMP" --listen-port 18998 &
  TEMP_PID=$!
  sleep 2
  kill $TEMP_PID 2>/dev/null || true
  wait $TEMP_PID 2>/dev/null || true
  echo "✅ CA generated at $MITMPROXY_CA"
fi

# ─── Install CA into macOS System Keychain (requires sudo, first run only) ─

CERT_LABEL="mitmproxy"
if ! security find-certificate -c "$CERT_LABEL" /Library/Keychains/System.keychain &>/dev/null; then
  echo ""
  echo "Installing mitmproxy CA into macOS System Keychain."
  echo "This is required so Claude Desktop trusts the local interceptor."
  echo "You will be prompted for your Mac password."
  echo ""
  sudo security add-trusted-cert \
    -d \
    -r trustRoot \
    -k /Library/Keychains/System.keychain \
    "$MITMPROXY_CA"
  echo "✅ CA installed and trusted."
else
  echo "✅ CA already trusted in System Keychain."
fi

# ─── Start PAC server ──────────────────────────────────────────────────────

echo ""
echo "Starting PAC server on http://127.0.0.1:8102/proxy.pac ..."
"$VENV_PYTHON" "$SCRIPT_DIR/pac_server.py" &
PAC_PID=$!
sleep 0.5

# Verify it started
if ! curl -sf "$PAC_URL" > /dev/null; then
  echo "❌ PAC server failed to start."
  kill $PAC_PID 2>/dev/null || true
  exit 1
fi
echo "✅ PAC server running (PID $PAC_PID)"

# ─── Start mitmproxy interceptor ──────────────────────────────────────────

echo "Starting mitmproxy interceptor on port 8101..."
"$MITMDUMP" \
  --listen-port 8101 \
  --mode regular \
  --ssl-insecure \
  -s "$SCRIPT_DIR/scrub_addon.py" \
  --set confdir="$HOME/.mitmproxy" \
  2>> "$SCRIPT_DIR/interceptor.log" &
MITM_PID=$!
sleep 1

if ! kill -0 $MITM_PID 2>/dev/null; then
  echo "❌ mitmproxy failed to start. Check interceptor.log for details."
  kill $PAC_PID 2>/dev/null || true
  exit 1
fi
echo "✅ mitmproxy interceptor running (PID $MITM_PID)"

# ─── Save PIDs for stop script ────────────────────────────────────────────

echo "$PAC_PID $MITM_PID" > "$PID_FILE"

# ─── Configure macOS proxy on all active network interfaces ───────────────

echo ""
echo "Configuring macOS network proxy..."

CONFIGURED=0
while IFS= read -r SERVICE; do
  # Skip the header line and disabled services (marked with *)
  [[ "$SERVICE" == *"asterisk"* ]] && continue
  [[ -z "$SERVICE" ]] && continue

  # Set auto-proxy URL and enable it
  if networksetup -setautoproxyurl "$SERVICE" "$PAC_URL" 2>/dev/null && \
     networksetup -setautoproxystate "$SERVICE" on 2>/dev/null; then
    echo "  ✅ $SERVICE → PAC proxy enabled"
    CONFIGURED=$((CONFIGURED + 1))
  fi
done < <(networksetup -listallnetworkservices 2>/dev/null)

if [ "$CONFIGURED" -eq 0 ]; then
  echo "⚠️  Could not configure any network interfaces automatically."
  echo "   Manually set proxy in: System Settings → Network → [interface] → Proxies"
  echo "   Auto Proxy URL: $PAC_URL"
fi

# ─── Done ──────────────────────────────────────────────────────────────────

echo ""
echo "════════════════════════════════════════════════════"
echo "  Scrubbing interceptor is ACTIVE"
echo "════════════════════════════════════════════════════"
echo ""
echo "  Coverage:"
echo "    ✅ Claude Desktop chat input  (HTTPS intercepted)"
echo "    ✅ Obsidian vault reads       (MCP server)"
echo "    ✅ Scripts / tools            (proxy on :8100)"
echo ""
echo "  Interceptor log: $SCRIPT_DIR/interceptor.log"
echo ""
echo "  To stop: bash stop_interceptor.sh"
echo ""
echo "  ⚠️  Restart Claude Desktop now for the proxy to take effect."
echo ""
