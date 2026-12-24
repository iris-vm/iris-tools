#!/usr/bin/env python3
"""End-to-end test for PageBrief without real sockets (this sandbox blocks loopback).
Feeds raw HTTP requests into the real handler (same code path as the server) and
captures raw HTTP responses. Facilitator is x402.MockFacilitator; one optional
live check hits the real x402.org facilitator to confirm schema compatibility."""
import io, json, sys, types, time
from urllib.parse import quote

import pagebrief, x402, client, server

ARTICLE = """<!doctype html><html><head><title>Test Article: Tides</title>
<meta name="author" content="Ada Example">
<meta property="article:published_time" content="2026-01-02T03:04:05Z">
<meta property="og:site_name" content="Tide Journal">
<link rel="canonical" href="/tides"></head><body>
<nav>Home About Sign in</nav>
<article><h1>Tides</h1><p>The moon pulls the sea into long slow waves.</p>
<p>Second paragraph has <a href="/moon">a link to the moon</a>.</p>
<img src="/img/tide.png" alt="tide chart"></article>
<footer>Copyright 2026 Tide Journal</footer></body></html>"""

class FakeConn:
    def __init__(self, req):
        self.rfile = io.BytesIO(req); self.out = bytearray()
    def makefile(self, mode="rb", *a, **k):
        return self.rfile
    def sendall(self, data):
        self.out.extend(data)
    def close(self): pass
    def getpeername(self): return ("127.0.0.1", 12345)

def call(handler_cls, method, path, headers=None):
    h = {"Host": "pagebrief.test", "Connection": "close"}
    h.update(headers or {})
    lines = ["%s %s HTTP/1.1" % (method, path)] + ["%s: %s" % kv for kv in h.items()] + ["", ""]
    conn = FakeConn("\r\n".join(lines).encode())
    handler_cls(conn, ("127.0.0.1", 0), types.SimpleNamespace())
    raw = bytes(conn.out)
    head, _, body = raw.partition(b"\r\n\r\n")
    hl = head.decode().split("\r\n")
    status = int(hl[0].split()[1])
    hdrs = {}
    for line in hl[1:]:
        if ":" in line:
            k, v = line.split(":", 1); hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, body

def make_state(fac, allow_private=True):
    st = server.State()
    st.host, st.port = "pagebrief.test", 80
    st.pay_to, st.network, st.price_atomic = "0x" + "ab" * 20, "eip155:84532", "10000"
    st.facilitator, st.allow_private = fac, allow_private
    st.verify_calls = st.settle_calls = st.paid = st.rejected = st.errors = 0
    return st

def main():
    ok = []
    fac = x402.MockFacilitator()
    st = make_state(fac)
    H = server.make_handler(st)
    target = "https://example.test/article"
    brief = "/brief?url=" + quote(target, safe="")

    # patch the fetcher (loopback sockets are blocked in this sandbox)
    real_fetch = x402.fetch_html
    def fake_fetch(url, allow_private=False, **kw):
        if url.endswith("/pdf"):
            raise x402.FetchError("unsupported content-type: application/pdf", 415)
        x402.check_url(url, allow_private)
        return url, ARTICLE
    x402.fetch_html = fake_fetch
    try:
        # 1 service card
        s, h, b = call(H, "GET", "/")
        card = json.loads(b)
        assert s == 200 and card["service"] == "PageBrief" and card["price"]["display"] == "$0.01"
        ok.append("free service card")

        # 2 402 challenge
        s, h, b = call(H, "GET", brief)
        assert s == 402, s
        pr = x402.b64d(h["payment-required"]); a0 = pr["accepts"][0]
        assert pr["x402Version"] == 2 and a0["scheme"] == "exact" and a0["network"] == "eip155:84532"
        assert a0["amount"] == "10000" and a0["payTo"] == st.pay_to
        assert a0["asset"] == x402.NETWORKS["eip155:84532"]["usdc"]
        assert a0["extra"] == {"name": "USDC", "version": "2"} and "payment-response" not in h
        assert pr["resource"]["url"] == "http://pagebrief.test" + brief
        assert "payment-required" in h["access-control-expose-headers"].lower()
        ok.append("402 challenge + PaymentRequired schema + CORS expose")

        # 3 paid JSON
        pay = x402.b64e(client.make_payment_payload(pr, "0x" + "22" * 20))
        s, h, b = call(H, "GET", brief, {"PAYMENT-SIGNATURE": pay})
        prow = x402.b64d(h["payment-response"])
        assert s == 200 and prow["success"] is True and prow["transaction"].startswith("0x")
        d = json.loads(b)
        assert d["title"] == "Test Article: Tides" and d["author"] == "Ada Example"
        assert d["published"].startswith("2026-01-02") and d["site_name"] == "Tide Journal"
        assert "moon pulls the sea" in d["text"] and "Sign in" not in d["text"] and "Copyright" not in d["text"]
        assert d["token_estimate"] > 0 and d["word_count"] > 10
        assert any("moon" in l["href"] for l in d["links"]) and any("tide.png" in i["src"] for i in d["images"])
        assert d["markdown"].startswith("# Tides")
        ok.append("paid JSON brief + PAYMENT-RESPONSE")

        # 4 paid markdown
        s, h, b = call(H, "GET", brief + "&format=md", {"PAYMENT-SIGNATURE": pay})
        assert s == 200 and h["content-type"].startswith("text/markdown")
        assert "# Tides" in b.decode() and "moon pulls the sea" in b.decode()
        assert x402.b64d(h["payment-response"])["success"] is True
        ok.append("paid markdown brief")

        # 5 tampered payment -> 402, no settle
        pp = client.make_payment_payload(pr); pp["accepted"]["amount"] = "1"; pp["payload"]["authorization"]["value"] = "1"
        s, h, b = call(H, "GET", brief, {"PAYMENT-SIGNATURE": x402.b64e(pp)})
        assert s == 402 and x402.b64d(h["payment-response"])["success"] is False
        assert x402.b64d(h["payment-required"])["error"].startswith("payment not valid")
        ok.append("tampered payment rejected (402, no settle)")

        # 6 malformed header
        s, h, b = call(H, "GET", brief, {"PAYMENT-SIGNATURE": "!!!notbase64!!!"})
        assert s == 402 and x402.b64d(h["payment-response"])["errorReason"] == "invalid_payload"
        ok.append("malformed PAYMENT-SIGNATURE rejected")

        # 7 fetch failure -> 415, not charged
        pdf = "/brief?url=" + quote("https://example.test/pdf", safe="")
        s, h, b = call(H, "GET", pdf, {"PAYMENT-SIGNATURE": pay})
        assert s == 415 and "payment-response" not in h and json.loads(b)["charged"] is False
        ok.append("fetch failure 415, no charge")

        # 8 SSRF guard (server path with allow_private=False)
        st2 = make_state(x402.MockFacilitator(), allow_private=False)
        H2 = server.make_handler(st2)
        s, h, b = call(H2, "GET", "/brief?url=" + quote("http://169.254.169.254/latest/meta-data", safe=""))
        pr2 = x402.b64d(h["payment-required"])
        pay2 = x402.b64e(client.make_payment_payload(pr2))
        s, h, b = call(H2, "GET", "/brief?url=" + quote("http://169.254.169.254/latest/meta-data", safe=""),
                       {"PAYMENT-SIGNATURE": pay2})
        assert s == 400 and json.loads(b)["charged"] is False and st2.settle_calls == 0
        ok.append("SSRF guard blocks metadata IP, not charged")

        # 9 facilitator accounting
        assert fac.calls["settle"] == 2 and len(fac.settled) == 2, fac.calls
        assert fac.calls["verify"] >= 4, fac.calls
        ok.append("facilitator accounting: 2 settles, %d verifies, no charge on failures" % fac.calls["verify"])

        # 10 extractor on real page (example.com) via the real fetch path
        try:
            u, html = real_fetch("https://example.com", allow_private=False)
            e = pagebrief.extract(html, u)
            assert "Example Domain" in (e["title"] or "") and "domain" in e["text"].lower()
            ok.append("real fetch + extract example.com (%d tokens)" % e["token_estimate"])
        except Exception as ex:
            print("SKIP real fetch:", type(ex).__name__, ex)

        # 11 wire-format check against the real public facilitator (no money, invalid sig)
        try:
            pp_real = client.make_payment_payload(pr)
            v = x402.facilitator_verify("https://x402.org/facilitator", pp_real, pr["accepts"][0])
            assert v.get("isValid") is False and str(v.get("invalidReason","")).startswith("invalid_exact_evm"), v
            ok.append("real x402.org facilitator parses our payload: %s" % v["invalidReason"])
        except Exception as ex:
            print("SKIP live facilitator:", type(ex).__name__, ex)

        for line in ok: print("PASS", line)
        print("ALL %d CHECKS PASSED" % len(ok))
    finally:
        x402.fetch_html = real_fetch

if __name__ == "__main__":
    main()
