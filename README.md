# Obsidian-Claude Privacy Proxy

A local scrubbing stack that enforces your AI usage policy across
**all three paths** through which content can reach Claude:

| Path | How it's covered |
|------|-----------------|
| Claude Desktop chat input | HTTPS interceptor (`start_interceptor.sh`) |
| Obsidian vault reads via MCP | Privacy MCP server (`mcp_server.py`) |
| Scripts and tools | HTTP proxy (`proxy.py` on port 8100) |

All scrubbing runs 100% locally (Microsoft Presidio + spaCy).
Raw data never leaves your Mac. Claude only ever sees placeholders
like `[PERSON_1]`, `[COMPANY_NAME_1]`, etc.

---

## Architecture

```
Obsidian Vault (local markdown files)
        |
Obsidian Local REST API plugin  (port 27123)
        |
Privacy MCP Server  <-  mcp_server.py
  Scrubs vault content before Claude Desktop sees it
        |
Claude Desktop
  (chat input typed here)
        |
        | HTTPS to api.anthropic.com
        |
PAC file (port 8102)
  Routes api.anthropic.com -> interceptor
        |
HTTPS Interceptor  <-  scrub_addon.py + mitmproxy
  TLS termination, Presidio scrub, re-encrypt
        |
Claude API  <-  sees only sanitized placeholders

Scripts / Tools
  Point at localhost:8100
        |
HTTP Proxy  <-  proxy.py
  Presidio scrub, forward, restore response
        |
Claude API
```

All three paths share scrubber.py and custom_entities.json.

---

## Files

| File | Purpose |
|------|---------|
| `scrubber.py` | Shared Presidio engine (used by all three paths) |
| `proxy.py` | HTTP proxy for scripts / tools (port 8100) |
| `mcp_server.py` | MCP server — scrubs Obsidian vault reads |
| `scrub_addon.py` | mitmproxy addon — scrubs Claude Desktop HTTPS |
| `pac_server.py` | PAC file server — routes Anthropic traffic to interceptor |
| `start_interceptor.sh` | Starts interceptor + PAC server + configures macOS |
| `stop_interceptor.sh` | Stops everything + reverts macOS proxy settings |
| `claude_desktop_config.json` | Claude Desktop MCP config template |
| `custom_entities.json` | Your sensitive terms (company names, projects, etc.) |
| `setup.sh` | One-time install script |
| `test_proxy.py` | Verification tests |

---

## Quick Start

### 1. Install
```bash
bash setup.sh
```

### 2. Install the Obsidian plugin
Obsidian -> Settings -> Community Plugins -> Browse -> "Local REST API"
Install, enable, copy your API key.

### 3. Add your sensitive terms
Edit custom_entities.json with your company name, project codenames, etc.

### 4. Set environment variables
```bash
export ANTHROPIC_API_KEY=sk-ant-your-key-here
export OBSIDIAN_API_KEY=your-obsidian-plugin-key
```

### 5. Configure Claude Desktop
Edit claude_desktop_config.json with the absolute paths printed by
setup.sh, then copy to:
  ~/Library/Application Support/Claude/claude_desktop_config.json

### 6. Start everything

Terminal 1 - HTTP proxy for scripts/tools:
```bash
source .venv/bin/activate && python proxy.py
```

Terminal 2 - Claude Desktop HTTPS interceptor:
```bash
bash start_interceptor.sh
```

On first run, start_interceptor.sh will:
- Generate the mitmproxy CA certificate
- Install it into your macOS System Keychain (sudo required, once only)
- Configure all macOS network interfaces to use the PAC file

### 7. Restart Claude Desktop
Required so it picks up both the MCP server and the system proxy.

### 8. Test
```bash
source .venv/bin/activate && python test_proxy.py
```

### 9. When done
```bash
bash stop_interceptor.sh
```

---

## What gets scrubbed

| Entity | Example | Placeholder |
|--------|---------|-------------|
| Person name | Sarah Johnson | [PERSON_1] |
| Email | sarah@co.com | [EMAIL_ADDRESS_1] |
| Phone | 602-555-0147 | [PHONE_NUMBER_1] |
| SSN | 123-45-6789 | [US_SSN_1] |
| Credit card | 4111 1111... | [CREDIT_CARD_1] |
| Location | Phoenix, Arizona | [LOCATION_1] |
| URL | https://internal.co | [URL_1] |
| IP address | 192.168.1.1 | [IP_ADDRESS_1] |
| Company / project * | Acme Corp | [COMPANY_NAME_1] |

* Configured in custom_entities.json

---

## How the HTTPS interception works

mitmproxy acts as a local TLS intermediary between Claude Desktop and
api.anthropic.com. A PAC file routes only Anthropic traffic through it.
All other traffic (browsing, iCloud, etc.) goes direct.

The mitmproxy CA certificate is installed into macOS System Keychain
so Claude Desktop trusts the local TLS termination. This is a
one-time sudo step. The certificate is local and never transmitted.

---

## Troubleshooting

"Claude Desktop shows connection failed after start_interceptor.sh"
-> CA may not be trusted. Check:
   security find-certificate -c mitmproxy /Library/Keychains/System.keychain
-> Re-run start_interceptor.sh if missing.

"Interceptor is running but Claude Desktop connects directly"
-> Restart Claude Desktop after start_interceptor.sh.

"Custom terms not caught"
-> Edit custom_entities.json, restart proxy.py and start_interceptor.sh.

"To remove the mitmproxy CA entirely"
   sudo security delete-certificate -c mitmproxy /Library/Keychains/System.keychain
