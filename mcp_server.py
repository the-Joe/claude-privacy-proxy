"""
mcp_server.py — Privacy MCP server for Claude Desktop + Obsidian.

Sits between Claude Desktop and the Obsidian Local REST API plugin.
When Claude Desktop reads vault content via MCP tools, this server:
  1. Fetches the raw content from Obsidian (port 27123)
  2. Scrubs it through Presidio locally
  3. Returns only sanitized content to Claude Desktop

Configure Claude Desktop to use THIS server instead of pointing
directly at the Obsidian Local REST API plugin.

Required env vars:
    OBSIDIAN_API_KEY   — from Obsidian Local REST API plugin settings
    OBSIDIAN_PORT      — default 27124

Claude Desktop config (~/Library/Application Support/Claude/claude_desktop_config.json):
{
  "mcpServers": {
    "obsidian-privacy": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/mcp_server.py"],
      "env": {
        "OBSIDIAN_API_KEY": "your-key-from-plugin-settings",
        "OBSIDIAN_PORT": "27124"
      }
    }
  }
}
"""

import os
import sys
import json
import asyncio
import logging
import httpx
from typing import Any

import mcp.server.stdio
import mcp.types as types
from mcp.server import Server

from scrubber import Scrubber

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [MCP] %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

OBSIDIAN_KEY  = os.environ.get("OBSIDIAN_API_KEY", "")
OBSIDIAN_PORT = os.environ.get("OBSIDIAN_PORT", "27124")
OBSIDIAN_BASE = f"https://127.0.0.1:{OBSIDIAN_PORT}"

scrubber = Scrubber()
server   = Server("obsidian-privacy-mcp")


# ---------------------------------------------------------------------------
# Obsidian REST API helpers
# ---------------------------------------------------------------------------

def _headers() -> dict:
    return {
        "Authorization": f"Bearer {OBSIDIAN_KEY}",
        "Accept": "application/json",
    }


async def _obsidian_get(path: str) -> dict | str:
    """GET from Obsidian REST API. Returns parsed JSON or raw text."""
    url = f"{OBSIDIAN_BASE}{path}"
    async with httpx.AsyncClient(verify=False, timeout=15) as client:
        resp = await client.get(url, headers=_headers())
    resp.raise_for_status()
    try:
        return resp.json()
    except Exception:
        return resp.text


async def _obsidian_search(query: str) -> list:
    """POST to Obsidian simple search endpoint."""
    url = f"{OBSIDIAN_BASE}/search/simple/"
    async with httpx.AsyncClient(verify=False, timeout=15) as client:
        resp = await client.post(
            url,
            headers={**_headers(), "Content-Type": "application/json"},
            json={"query": query},
        )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Scrubbing helpers
# ---------------------------------------------------------------------------

def _scrub_text(raw: str) -> str:
    """Scrub and discard the entity map (vault reads are one-way)."""
    scrubbed, _ = scrubber.scrub(raw)
    return scrubbed


def _scrub_file_content(data: Any) -> str:
    """Extract and scrub content from Obsidian file response."""
    if isinstance(data, str):
        return _scrub_text(data)
    if isinstance(data, dict):
        content = data.get("content", data.get("text", ""))
        scrubbed = _scrub_text(str(content))
        return scrubbed
    return _scrub_text(str(data))


def _scrub_listing(data: Any) -> str:
    """Return a scrubbed, formatted listing of vault files."""
    if isinstance(data, dict):
        files = data.get("files", [])
    elif isinstance(data, list):
        files = data
    else:
        return _scrub_text(str(data))
    # File paths themselves rarely contain PII but scrub anyway
    lines = [_scrub_text(f) if isinstance(f, str) else _scrub_text(str(f)) for f in files]
    return "\n".join(lines)


def _scrub_search_results(results: list) -> str:
    """Format and scrub search results."""
    if not results:
        return "No results found."
    lines = []
    for item in results:
        filename = _scrub_text(item.get("filename", ""))
        score    = item.get("score", "")
        excerpt  = _scrub_text(item.get("content", item.get("context", "")))
        lines.append(f"### {filename}  (score: {score})\n{excerpt}\n")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# MCP tool definitions
# ---------------------------------------------------------------------------

@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="read_note",
            description=(
                "Read a note from the Obsidian vault by its path. "
                "Content is scrubbed for PII and sensitive data before being returned."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Vault-relative path to the note, e.g. '20_Areas/23_Finances/Budget_2025.md'",
                    }
                },
                "required": ["path"],
            },
        ),
        types.Tool(
            name="list_notes",
            description=(
                "List notes and folders inside a vault directory. "
                "Use '/' or '' for the root. Returns scrubbed file paths."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "folder": {
                        "type": "string",
                        "description": "Vault-relative folder path, e.g. '10_Projects'. Use '' for root.",
                        "default": "",
                    }
                },
                "required": [],
            },
        ),
        types.Tool(
            name="search_vault",
            description=(
                "Full-text search across the Obsidian vault. "
                "Returns matching excerpts, scrubbed for PII."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search terms.",
                    }
                },
                "required": ["query"],
            },
        ),
        types.Tool(
            name="get_active_note",
            description=(
                "Get the content of the note currently open in Obsidian. "
                "Content is scrubbed before being returned."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
    ]


# ---------------------------------------------------------------------------
# MCP tool handlers
# ---------------------------------------------------------------------------

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    log.info(f"Tool call: {name}  args={arguments}")

    try:
        if name == "read_note":
            path = arguments.get("path", "").lstrip("/")
            raw  = await _obsidian_get(f"/vault/{path}")
            text = _scrub_file_content(raw)
            log.info(f"read_note '{path}' — content scrubbed.")
            return [types.TextContent(type="text", text=text)]

        elif name == "list_notes":
            folder = arguments.get("folder", "").strip("/")
            endpoint = f"/vault/{folder}/" if folder else "/vault/"
            raw  = await _obsidian_get(endpoint)
            text = _scrub_listing(raw)
            log.info(f"list_notes '{folder}' — listing returned.")
            return [types.TextContent(type="text", text=text)]

        elif name == "search_vault":
            query   = arguments.get("query", "")
            results = await _obsidian_search(query)
            text    = _scrub_search_results(results)
            log.info(f"search_vault '{query}' — {len(results)} results, scrubbed.")
            return [types.TextContent(type="text", text=text)]

        elif name == "get_active_note":
            raw  = await _obsidian_get("/active/")
            text = _scrub_file_content(raw)
            log.info("get_active_note — content scrubbed.")
            return [types.TextContent(type="text", text=text)]

        else:
            return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

    except httpx.HTTPStatusError as e:
        msg = f"Obsidian API error {e.response.status_code}: {e.response.text}"
        log.error(msg)
        return [types.TextContent(type="text", text=msg)]
    except Exception as e:
        log.error(f"Tool error: {e}")
        return [types.TextContent(type="text", text=f"Error: {e}")]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main():
    if not OBSIDIAN_KEY:
        log.warning("OBSIDIAN_API_KEY is not set — Obsidian requests will be unauthenticated.")
    log.info(f"Privacy MCP server starting. Obsidian @ {OBSIDIAN_BASE}")
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
