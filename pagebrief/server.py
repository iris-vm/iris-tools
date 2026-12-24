#!/usr/bin/env python3
"""PageBrief resource server: x402 v2 paid URL->article endpoint (stdlib only)."""
import argparse, json, os, sys, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

import pagebrief, x402

DEMO_PAY_TO = "0x" + "11" * 20

class State:
    pass

def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("pagebrief: " + (fmt % args) + "\n")

        def _send(self, code, obj=None, raw=None, ctype="application/json", extra=None):
            body = raw if raw is not None else json.dumps(obj, indent=None).encode()
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "PAYMENT-REQUIRED, PAYMENT-RESPONSE")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "PAYMENT-SIGNATURE, Content-Type")
            self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/health":
                return self._send(200, {"ok": True})
            if u.path == "/":
                return self._send(200, {
                    "service": "PageBrief",
                    "what": "URL -> clean, LLM-ready article: title, author, date, main text, markdown, links, images, token estimate.",
                    "endpoint": "GET /brief?url=<http(s) URL>&format=json|md",
                    "price": {"amount_atomic": state.price_atomic, "asset": "USDC", "decimals": 6,
                              "display": "$%.2f" % (int(state.price_atomic) / 1e6),
                              "network": state.network, "payTo": state.pay_to},
                    "protocol": "x402 v2 (HTTP transport, exact scheme, EIP-3009 authorization)",
                    "flow": ["GET /brief?url=... -> 402 + base64 PAYMENT-REQUIRED header",
                             "retry with base64 PAYMENT-SIGNATURE header -> 200 + PAYMENT-RESPONSE header"],
                    "free": ["GET /", "GET /health"],
                    "notes": ["No charge if fetch/extraction fails.", "Private/loopback URLs refused.",
                              "Max page size 2 MB; HTML and plain text only."],
                })
            if u.path != "/brief":
                return self._send(404, {"error": "not found", "try": "/ or /brief?url=..."})

            q = parse_qs(u.query, keep_blank_values=True)
            target = (q.get("url") or [""])[0].strip()
            fmt = (q.get("format") or ["json"])[0].lower()
            if fmt not in ("json", "md"):
                return self._send(400, {"error": "format must be json or md"})
            if not target or len(target) > 2048:
                return self._send(400, {"error": "missing or too-long ?url= (http/https)"})
            if not target.startswith(("http://", "https://")):
                return self._send(400, {"error": "url must start with http:// or https://"})

            host = self.headers.get("Host") or ("%s:%d" % (state.host, state.port))
            resource_url = "http://%s/brief?url=%s" % (host, quote(target, safe=""))
            pr, req = x402.payment_required(resource_url, state.pay_to, state.price_atomic,
                                            state.network, error="PAYMENT-SIGNATURE header is required")
            pay_sig = self.headers.get("PAYMENT-SIGNATURE")

            def reject(error, invalid_reason=None, status=402):
                state.rejected += 1
                pr_bad, _ = x402.payment_required(resource_url, state.pay_to, state.price_atomic,
                                                  state.network, error=error)
                extra = {"PAYMENT-REQUIRED": x402.b64e(pr_bad)}
                if invalid_reason:
                    settle_fail = {"success": False, "errorReason": invalid_reason,
                                   "transaction": "", "network": state.network}
                    extra["PAYMENT-RESPONSE"] = x402.b64e(settle_fail)
                self._send(status, pr_bad, extra=extra)

            if not pay_sig:
                return reject("PAYMENT-SIGNATURE header is required")

            # 1) decode client payment payload
            try:
                pp = x402.b64d(pay_sig)
                if not isinstance(pp, dict):
                    raise ValueError("not an object")
            except Exception:
                return reject("malformed PAYMENT-SIGNATURE (base64 JSON expected)", "invalid_payload")

            # 2) verify with facilitator (read-only)
            state.verify_calls += 1
            v = state.facilitator.verify(pp, req)
            if not v.get("isValid"):
                reason = v.get("invalidReason") or "invalid_payment"
                return reject("payment not valid: " + str(reason), reason)

            # 3) do the work (no charge on failure)
            t0 = time.time()
            try:
                final_url, html = x402.fetch_html(target, allow_private=state.allow_private)
                brief = pagebrief.extract(html, final_url)
            except x402.FetchError as e:
                state.errors += 1
                return self._send(e.status, {"error": str(e), "charged": False, "url": target})
            brief["requested_url"] = target
            brief["provider"] = "PageBrief"
            brief["price_paid"] = {"amount_atomic": state.price_atomic, "asset": "USDC",
                                   "network": state.network}
            brief["elapsed_ms"] = int((time.time() - t0) * 1000)

            # 4) settle
            state.settle_calls += 1
            s = state.facilitator.settle(pp, req)
            if not s.get("success"):
                reason = s.get("errorReason") or "settlement_failed"
                return reject("settlement failed: " + str(reason), reason)
            state.paid += 1
            pay_resp = {"success": True, "transaction": s.get("transaction", ""),
                        "network": s.get("network", state.network),
                        "payer": s.get("payer"), "amount": str(state.price_atomic)}
            extra = {"PAYMENT-RESPONSE": x402.b64e(pay_resp),
                     "Cache-Control": "no-store"}
            if fmt == "md":
                md = brief["markdown"]
                hdr = "<!-- PageBrief: %s | %d tokens | tx %s -->\n\n" % (
                    brief.get("title") or final_url, brief["token_estimate"], pay_resp["transaction"][:18])
                return self._send(200, raw=hdr + md, ctype="text/markdown; charset=utf-8", extra=extra)
            return self._send(200, brief, extra=extra)

    return Handler

def main():
    ap = argparse.ArgumentParser(description="PageBrief x402 v2 server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8402)
    ap.add_argument("--pay-to", default=os.environ.get("PAGEBRIEF_PAY_TO", ""))
    ap.add_argument("--network", default=os.environ.get("PAGEBRIEF_NETWORK", x402.DEFAULT_NETWORK))
    ap.add_argument("--price-atomic", default=os.environ.get("PAGEBRIEF_PRICE_ATOMIC", x402.PRICE_ATOMIC))
    ap.add_argument("--facilitator", default=os.environ.get("PAGEBRIEF_FACILITATOR", "mock"),
                    help="facilitator base URL, or 'mock' for offline demo")
    ap.add_argument("--allow-private", action="store_true", help="allow loopback/private URLs (local tests only)")
    a = ap.parse_args()
    if a.network not in x402.NETWORKS:
        sys.exit("unsupported network: " + a.network)
    if a.facilitator == "mock":
        fac = x402.MockFacilitator()
        if not a.pay_to:
            a.pay_to = DEMO_PAY_TO
    else:
        fac = _HttpFacilitator(a.facilitator)
        if not a.pay_to:
            sys.exit("--pay-to (or PAGEBRIEF_PAY_TO) is required with a real facilitator")
    st = State()
    st.host, st.port = a.host, a.port
    st.pay_to, st.network, st.price_atomic = a.pay_to, a.network, str(a.price_atomic)
    st.facilitator, st.allow_private = fac, a.allow_private
    st.verify_calls = st.settle_calls = st.paid = st.rejected = st.errors = 0
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(st))
    srv.daemon_threads = True
    sys.stderr.write("pagebrief: listening on http://%s:%d network=%s price=%s facilitator=%s\n" % (
        a.host, a.port, a.network, a.price_atomic, a.facilitator))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

class _HttpFacilitator:
    def __init__(self, url):
        self.url = url
    def verify(self, pp, req):
        return x402.facilitator_verify(self.url, pp, req)
    def settle(self, pp, req):
        return x402.facilitator_settle(self.url, pp, req)

if __name__ == "__main__":
    main()
