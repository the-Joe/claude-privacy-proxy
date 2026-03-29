#!/bin/bash
# setup.sh — One-time setup for the Obsidian-Claude Privacy Proxy on macOS.
# Run with: bash setup.sh

set -e

echo ""
echo "================================================"
echo "  Obsidian-Claude Privacy Proxy — macOS Setup"
echo "================================================"
echo ""

# Check Python 3.9+
if ! command -v python3 &> /dev/null; then
  echo "❌ Python 3 not found. Install via Homebrew: brew install python"
  exit 1
fi

if python3 -c "import sys; exit(0 if sys.version_info >= (3,9) else 1)"; then
  PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
  echo "✅ Python $PYTHON_VERSION"
else
  echo "❌ Python 3.9+ required. Upgrade via: brew install python"
  exit 1
fi

# Virtual environment
if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi

source .venv/bin/activate
echo "✅ Virtual environment ready"

# Dependencies
echo ""
echo "Installing dependencies (this may take a few minutes)..."
pip install --quiet --upgrade pip
pip install --quiet \
  fastapi \
  uvicorn \
  httpx \
  presidio-analyzer \
  presidio-anonymizer \
  spacy \
  mcp \
  mitmproxy

echo "✅ Python packages installed"

# spaCy language model
echo ""
echo "Downloading spaCy language model (required by Presidio)..."
python3 -m spacy download en_core_web_lg --quiet
echo "✅ spaCy model ready"

# Print absolute paths for Claude Desktop config
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"
MCP_SCRIPT="$SCRIPT_DIR/mcp_server.py"

echo ""
echo "================================================"
echo "  Setup complete!"
echo "================================================"
echo ""
echo "STEP 1 — Get your Obsidian API key:"
echo "   Obsidian → Settings → Community Plugins → Local REST API"
echo "   Install and enable the plugin, then copy your API key."
echo ""
echo "STEP 2 — Edit custom_entities.json:"
echo "   Add your company name, project codenames, internal terms."
echo ""
echo "STEP 3 — Set environment variables:"
echo "   export ANTHROPIC_API_KEY=sk-ant-your-key-here"
echo "   export OBSIDIAN_API_KEY=your-obsidian-api-key"
echo ""
echo "STEP 4 — Configure Claude Desktop."
echo "   Edit claude_desktop_config.json and replace the placeholders:"
echo ""
echo "   PATH_TO_VENV_PYTHON → $VENV_PYTHON"
echo "   PATH_TO_MCP_SERVER  → $MCP_SCRIPT"
echo ""
echo "   Then copy it to:"
echo "   ~/Library/Application Support/Claude/claude_desktop_config.json"
echo ""
echo "STEP 5 — Start the full scrubbing stack:"
echo ""
echo "   Terminal 1 (proxy for scripts/tools):"
echo "   source .venv/bin/activate && python proxy.py"
echo ""
echo "   Terminal 2 (Claude Desktop HTTPS interceptor):"
echo "   bash start_interceptor.sh"
echo ""
echo "   start_interceptor.sh will:"
echo "     • Install the mitmproxy CA into macOS System Keychain (sudo, once only)"
echo "     • Start the HTTPS intercepting proxy on port 8101"
echo "     • Start the PAC server on port 8102"
echo "     • Configure macOS to route api.anthropic.com through the proxy"
echo ""
echo "STEP 6 — Restart Claude Desktop."
echo "   Required after start_interceptor.sh so it picks up the new proxy."
echo ""
echo "STEP 7 — Test:"
echo "   python test_proxy.py   (proxy must be running)"
echo ""
echo "STEP 8 — When done for the day:"
echo "   bash stop_interceptor.sh"
echo ""
