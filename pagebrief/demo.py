#!/usr/bin/env python3
"""In-process PageBrief demo (no sockets needed): shows the 402 challenge,
the paid retry, and the extracted brief. Uses MockFacilitator (no real money)."""
import json, sys, types, io
from urllib.parse import quote
import x402, client, server

class _Conn:
    def __init__(self, req): self.rfile = io.BytesIO(req); self.out = bytearray()
    def makefile(self, mode="rb", *a, **k): return self.rfile
    def sendall(self, d): self.out.extend(d)
    def close(self): pass
    def getpeername(self): return ("127.0.0.1", 0)

def call(H, path, headers=None):
    h = {"Host": "pagebrief.test", "Connection": "close", **(headers or {})}
    raw = ("GET %s HTTP/1.1\r\n" % path + "".join("%s: %s\r\n" % kv for kv in h.items()) + "\r\n").encode()
    c = _Conn(raw); H(c, ("127.0.0.1", 0), types.SimpleNamespace())
    head, _, body = bytes(c.out).partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n"); hd = {}
    for ln in lines[1:]:
        if ":" in ln: k, v = ln.split(":", 1); hd[k.strip().lower()] = v.strip()
    return int(lines[0].split()[1]), hd, body

def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    st = server.State()
    st.host, st.port = "pagebrief.test", 80
    st.pay_to, st.network, st.price_atomic = "0x" + "11" * 20, "eip155:84532", "10000"
    st.facilitator, st.allow_private = x402.MockFacilitator(), False
    st.verify_calls = st.settle_calls = st.paid = st.rejected = st.errors = 0
    H = server.make_handler(st)
    path = "/brief?url=" + quote(target, safe="")
    s, h, b = call(H, path)
    pr = x402.b64d(h["payment-required"])
    print("1) unpaid GET ->", s, "| price:", pr["accepts"][0]["amount"], "atomic USDC on", pr["accepts"][0]["network"])
    print("   PAYMENT-REQUIRED header (decoded):", json.dumps(pr)[:180] + "...")
    pay = x402.b64e(client.make_payment_payload(pr))
    s, h, b = call(H, path, {"PAYMENT-SIGNATURE": pay})
    p = x402.b64d(h["payment-response"])
    print("2) paid GET   ->", s, "| settled:", p["success"], "| tx:", p["transaction"][:20] + "…")
    if s == 200:
        d = json.loads(b)
        print("   title:", d["title"], "| words:", d["word_count"], "| tokens~:", d["token_estimate"], "| links:", len(d["links"]), "| imgs:", len(d["images"]))
        print("   text[:200]:", d["text"][:200].replace("\n", " "))
    else:
        print("   error:", b[:200])

if __name__ == "__main__":
    main()
