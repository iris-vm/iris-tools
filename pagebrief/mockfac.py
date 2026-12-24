#!/usr/bin/env python3
"""HTTP mock x402 facilitator for offline demos (NOT for real payments)."""
import argparse, json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import x402

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        mf = self.server.mf
        if self.path == "/stats":
            return self._send(200, {"calls": mf.calls, "settled": mf.settled})
        if self.path == "/supported":
            return self._send(200, {"kinds": [{"x402Version": 2, "scheme": "exact", "network": "eip155:84532"}]})
        return self._send(404, {"error": "not found"})
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})
        mf = self.server.mf
        pp, req = body.get("paymentPayload", {}), body.get("paymentRequirements", {})
        if self.path == "/verify":
            return self._send(200, mf.verify(pp, req))
        if self.path == "/settle":
            return self._send(200, mf.settle(pp, req))
        return self._send(404, {"error": "not found"})

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8403)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H); srv.mf = x402.MockFacilitator()
    print("mockfac on", a.port, flush=True); srv.serve_forever()
