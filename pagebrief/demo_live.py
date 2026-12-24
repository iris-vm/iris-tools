#!/usr/bin/env python3
"""Real-protocol demo: runs the actual PageBrief handler in-process, pointed at the
REAL x402.org facilitator (Base Sepolia, testnet USDC). Needs a funded payer key.

Usage: PAGEBRIEF_PAYER_KEY=0x... .venv/bin/python demo_live.py [target_url]
With an unfunded key it correctly stops at verify (insufficient_balance)."""
import io, json, os, sys, types
from urllib.parse import quote
import x402, server, pay_client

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
    key = os.environ.get("PAGEBRIEF_PAYER_KEY")
    if not key:
        sys.exit("set PAGEBRIEF_PAYER_KEY (testnet wallet with Base Sepolia USDC)")
    target = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    from eth_account import Account
    payer = Account.from_key(key).address
    st = server.State()
    st.host, st.port = "pagebrief.test", 80
    st.pay_to = os.environ.get("PAGEBRIEF_PAY_TO", "0x" + "ab" * 20)
    st.network, st.price_atomic = "eip155:84532", "10000"
    st.facilitator = server._HttpFacilitator("https://x402.org/facilitator")
    st.allow_private = False
    st.verify_calls = st.settle_calls = st.paid = st.rejected = st.errors = 0
    H = server.make_handler(st)
    path = "/brief?url=" + quote(target, safe="")
    s, h, b = call(H, path)
    pr = x402.b64d(h["payment-required"])
    print("1) unpaid ->", s, "| accepts:", json.dumps(pr["accepts"][0])[:200])
    pp = pay_client.sign_payment_payload(pr["accepts"][0], key)
    print("   signed by", payer)
    s, h, b = call(H, path, {"PAYMENT-SIGNATURE": x402.b64e(pp)})
    print("2) paid   ->", s)
    if s == 200:
        p = x402.b64d(h["payment-response"])
        d = json.loads(b)
        print("   SETTLED tx:", p["transaction"])
        print("   title:", d["title"], "| words:", d["word_count"], "| tokens~:", d["token_estimate"])
    else:
        try:
            err = x402.b64d(h["payment-required"]).get("error")
        except Exception:
            err = b[:200]
        print("   rejected:", err)

if __name__ == "__main__":
    main()
