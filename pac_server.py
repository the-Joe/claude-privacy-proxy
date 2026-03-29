"""
pac_server.py — Serves a Proxy Auto-Config (PAC) file on localhost:8102.

macOS reads this URL to decide which traffic to route through a proxy.
Only api.anthropic.com is routed through the scrubbing interceptor —
all other traffic goes direct. This means your browsing, iCloud,
and everything else is completely unaffected.

PAC URL: http://127.0.0.1:8102/proxy.pac
Interceptor proxy: 127.0.0.1:8101 (mitmproxy + scrub_addon.py)

Started by start_interceptor.sh — do not run directly.
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
import sys

INTERCEPTOR_HOST = "127.0.0.1"
INTERCEPTOR_PORT = 8101
PAC_SERVER_PORT  = 8102

PAC_CONTENT = f"""function FindProxyForURL(url, host) {{
    if (host === "api.anthropic.com") {{
        return "PROXY {INTERCEPTOR_HOST}:{INTERCEPTOR_PORT}";
    }}
    return "DIRECT";
}}
""".encode("utf-8")


class PACHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ns-proxy-autoconfig")
        self.send_header("Content-Length", len(PAC_CONTENT))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(PAC_CONTENT)

    def log_message(self, fmt, *args):
        pass  # suppress per-request logging


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", PAC_SERVER_PORT), PACHandler)
    print(
        f"PAC server running — http://127.0.0.1:{PAC_SERVER_PORT}/proxy.pac\n"
        f"  api.anthropic.com → PROXY {INTERCEPTOR_HOST}:{INTERCEPTOR_PORT}\n"
        f"  Everything else   → DIRECT",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
