"""
scrub_addon.py — mitmproxy addon for Claude Desktop HTTPS interception.

Loaded by mitmproxy at startup. Intercepts all HTTPS requests to
api.anthropic.com /v1/messages, scrubs them via Presidio, and
restores entities in the response — all before any data leaves
your Mac.

This covers the path that proxy.py cannot: content typed directly
into Claude Desktop's chat UI.

Started by start_interceptor.sh — do not run directly.
"""

import json
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scrubber import Scrubber

from mitmproxy import http
from mitmproxy.net.http import http1

log = logging.getLogger("scrub_addon")
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s [INTERCEPT] %(message)s",
)

_scrubber = Scrubber()
TARGET_HOST = "api.anthropic.com"
TARGET_PATH = "/v1/messages"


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
            scrubbed, entity_map = _scrubber.scrub(content)
            combined_map.update(entity_map)
            cleaned.append({**msg, "content": scrubbed})

        elif isinstance(content, list):
            new_parts = []
            for part in content:
                if part.get("type") == "text":
                    scrubbed, entity_map = _scrubber.scrub(part["text"])
                    combined_map.update(entity_map)
                    new_parts.append({**part, "text": scrubbed})
                else:
                    new_parts.append(part)
            cleaned.append({**msg, "content": new_parts})

        else:
            cleaned.append(msg)

    return cleaned, combined_map


class ScrubAddon:

    def request(self, flow: http.HTTPFlow) -> None:
        """Intercept outbound requests and scrub before forwarding."""
        if flow.request.pretty_host != TARGET_HOST:
            return
        if TARGET_PATH not in flow.request.path:
            return

        try:
            body = json.loads(flow.request.content)
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("Could not parse request body as JSON — passing through unscrubbed.")
            return

        messages = body.get("messages", [])
        if not messages:
            return

        scrubbed_messages, entity_map = _scrub_messages(messages)
        body["messages"] = scrubbed_messages

        flow.request.content = json.dumps(body).encode("utf-8")
        flow.metadata["entity_map"] = entity_map

        if entity_map:
            log.info(f"{len(entity_map)} entities scrubbed before forwarding to Claude API.")
            log.info(f"Entity map: {json.dumps(entity_map)}")
        else:
            log.info("No sensitive entities detected in this request.")

    def response(self, flow: http.HTTPFlow) -> None:
        """Restore original entity values in Claude's response."""
        if flow.request.pretty_host != TARGET_HOST:
            return

        entity_map = flow.metadata.get("entity_map", {})
        if not entity_map:
            return

        try:
            result = json.loads(flow.response.content)
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("Could not parse response body as JSON — returning as-is.")
            return

        for block in result.get("content", []):
            if block.get("type") == "text":
                block["text"] = _scrubber.restore(block["text"], entity_map)

        flow.response.content = json.dumps(result).encode("utf-8")
        log.info("Entity values restored in response.")


addons = [ScrubAddon()]
