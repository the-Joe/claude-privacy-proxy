"""
proxy.py — Scrubbing proxy for direct Claude API access.

Sits between any tool (scripts, Continue in VS Code, etc.) and the
Claude API. All message content is scrubbed by Presidio before
transmission. Entity values are restored in the response locally.

Run with:
    python proxy.py

Then point your tools at: http://localhost:8100
"""

import os
import json
import uuid
import httpx
import logging
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

from scrubber import Scrubber

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

app = FastAPI(title="Obsidian-Claude Privacy Proxy")
scrubber = Scrubber()

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
RESTORE_RESPONSES = True  # swap placeholders back in Claude's reply


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _scrub_messages(messages: list) -> tuple[list, dict]:
    """Scrub all user-role message content. Returns cleaned list + entity map."""
    combined_map: dict = {}
    cleaned: list = []

    for msg in messages:
        if msg.get("role") != "user":
            cleaned.append(msg)
            continue

        content = msg.get("content", "")

        if isinstance(content, str):
            scrubbed, entity_map = scrubber.scrub(content)
            combined_map.update(entity_map)
            cleaned.append({**msg, "content": scrubbed})

        elif isinstance(content, list):
            new_parts = []
            for part in content:
                if part.get("type") == "text":
                    scrubbed, entity_map = scrubber.scrub(part["text"])
                    combined_map.update(entity_map)
                    new_parts.append({**part, "text": scrubbed})
                else:
                    new_parts.append(part)
            cleaned.append({**msg, "content": new_parts})

        else:
            cleaned.append(msg)

    return cleaned, combined_map


def _restore_response(result: dict, entity_map: dict) -> dict:
    """Restore original entity values in Claude's response content blocks."""
    if not entity_map or not RESTORE_RESPONSES:
        return result
    for block in result.get("content", []):
        if block.get("type") == "text":
            block["text"] = scrubber.restore(block["text"], entity_map)
    return result


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.post("/v1/messages")
async def proxy_messages(request: Request):
    if not ANTHROPIC_API_KEY:
        raise HTTPException(500, "ANTHROPIC_API_KEY is not set.")

    body = await request.json()
    request_id = str(uuid.uuid4())[:8]

    scrubbed_messages, entity_map = _scrub_messages(body.get("messages", []))
    body["messages"] = scrubbed_messages

    log.info(f"[{request_id}] Forwarding to Claude — {len(entity_map)} entities scrubbed.")
    if entity_map:
        log.info(f"[{request_id}] Entity map: {json.dumps(entity_map)}")

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(ANTHROPIC_API_URL, json=body, headers=headers)

    result = response.json()

    if response.status_code != 200:
        log.error(f"[{request_id}] Anthropic error {response.status_code}: {result}")
        return JSONResponse(content=result, status_code=response.status_code)

    result = _restore_response(result, entity_map)
    log.info(f"[{request_id}] Response returned — entities restored.")
    return JSONResponse(content=result)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "proxy": "localhost:8100",
        "restore_responses": RESTORE_RESPONSES,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    print("\n🔒 Privacy Proxy  →  http://localhost:8100")
    print("   Point scripts and tools at this address.\n")
    uvicorn.run(app, host="127.0.0.1", port=8100, log_level="info")
