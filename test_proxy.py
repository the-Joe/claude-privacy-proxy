"""
test_proxy.py — Verify the scrubbing proxy and (optionally) MCP server.

Run while proxy.py is running in another terminal:
    python test_proxy.py
"""

import asyncio
import httpx
import json
import sys

PROXY_URL     = "http://localhost:8100/v1/messages"
OBSIDIAN_PORT = 27124

SAMPLE_TEXT = """
Please review these meeting notes:

Attendees: Sarah Johnson (sarah.johnson@acmecorp.com), Mike Torres (602-555-0147)
Project: Project Phoenix — Q3 budget allocation $4.2M
Reference SSN for background check: 123-45-6789
Location: Acme Corp HQ, 1 Innovation Drive, Phoenix AZ 85001

Summarize the key action items in bullet points.
"""

EXPECTED_SCRUBBED = ["PERSON", "EMAIL", "PHONE", "SSN", "COMPANY", "LOCATION"]


def section(title: str):
    print(f"\n{'='*55}")
    print(f"  {title}")
    print("="*55)


async def test_proxy():
    section("Test 1: Scrubbing Proxy  (localhost:8100)")

    print("\nSample text contains:")
    print("  • Person name, email, phone, SSN")
    print("  • Company name, project codename, location")
    print("  • Financial figure\n")

    payload = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 500,
        "messages": [{"role": "user", "content": SAMPLE_TEXT}],
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(PROXY_URL, json=payload)

        if resp.status_code == 200:
            result = resp.json()
            reply = result["content"][0]["text"]
            print("✅ Proxy responded successfully.\n")
            print("Claude's reply (entities should be readable — restored locally):")
            print("-"*50)
            print(reply[:600])
        else:
            print(f"❌ Error {resp.status_code}: {resp.text}")

    except httpx.ConnectError:
        print("❌ Cannot connect to proxy. Is proxy.py running?")
        print("   Start it with: python proxy.py")


async def test_obsidian():
    section("Test 2: Obsidian Local REST API (informational)")

    try:
        async with httpx.AsyncClient(verify=False, timeout=5) as client:
            resp = await client.get(f"https://127.0.0.1:{OBSIDIAN_PORT}/", follow_redirects=True)
        if resp.status_code in (200, 401):
            print(f"✅ Obsidian Local REST API is reachable on port {OBSIDIAN_PORT}.")
            if resp.status_code == 401:
                print("   (401 = plugin running, OBSIDIAN_API_KEY needed)")
        else:
            print(f"⚠️  Unexpected status {resp.status_code} from Obsidian API.")
    except Exception:
        print(f"⚠️  Obsidian Local REST API not reachable on port {OBSIDIAN_PORT}.")
        print("   Is Obsidian open with the Local REST API plugin enabled?")


async def test_scrubber_only():
    section("Test 3: Scrubber unit test (no proxy needed)")

    from scrubber import Scrubber
    s = Scrubber()

    text = (
        "Call John Smith at john@example.com or 555-123-4567. "
        "His SSN is 987-65-4321. He works at Acme Corp."
    )
    scrubbed, entity_map = s.scrub(text)

    print(f"\nOriginal:  {text}")
    print(f"Scrubbed:  {scrubbed}")
    print(f"\nEntity map: {json.dumps(entity_map, indent=2)}")

    restored = s.restore(scrubbed, entity_map)
    assert restored == text, "Restore failed!"
    print("\n✅ Scrub and restore verified.")


async def main():
    print("\n🔒 Obsidian-Claude Privacy Proxy — Test Suite\n")
    await test_scrubber_only()
    await test_obsidian()
    await test_proxy()
    print("\n✅ Tests complete.\n")


if __name__ == "__main__":
    asyncio.run(main())
