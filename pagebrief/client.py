#!/usr/bin/env python3
"""Minimal x402 v2 client for PageBrief. DEMO uses a placeholder signature:
a real client signs the EIP-3009 authorization (EIP-712) with its wallet."""
import json, os, sys, time, urllib.request, urllib.error
import x402

DEMO_WALLET = "0x" + "22" * 20

def make_payment_payload(pr, wallet=DEMO_WALLET, now=None):
    req = pr["accepts"][0]
    now = int(time.time()) if now is None else now
    auth = {"from": wallet, "to": req["payTo"], "value": str(req["amount"]),
            "validAfter": str(now - 60),
            "validBefore": str(now + int(req.get("maxTimeoutSeconds", 60))),
            "nonce": "0x" + os.urandom(32).hex()}
    # Placeholder signature: accepted by the mock facilitator only.
    sig = "0x" + os.urandom(65).hex()
    return {"x402Version": 2, "resource": pr.get("resource"), "accepted": req,
            "payload": {"signature": sig, "authorization": auth}, "extensions": {}}

def _open(url, headers=None, timeout=25):
    r = urllib.request.Request(url, headers={"User-Agent": "pagebrief-client/0.1", **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()

def get_brief(url, wallet=DEMO_WALLET):
    """GET a PageBrief resource, paying if challenged. Returns dict."""
    status, headers, body = _open(url)
    challenged = status == 402
    if challenged:
        h = headers.get("PAYMENT-REQUIRED")
        if not h:
            raise RuntimeError("402 without PAYMENT-REQUIRED header")
        pr = x402.b64d(h)
        pp = make_payment_payload(pr, wallet)
        status, headers, body = _open(url, {"PAYMENT-SIGNATURE": x402.b64e(pp)})
    pay_resp = headers.get("PAYMENT-RESPONSE")
    return {"status": status, "challenged": challenged,
            "payment_response": x402.b64d(pay_resp) if pay_resp else None,
            "content_type": headers.get("Content-Type"), "body": body}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: client.py <brief-url> [--wallet 0x...] [--raw]")
    url = sys.argv[1]
    wallet = sys.argv[sys.argv.index("--wallet") + 1] if "--wallet" in sys.argv else DEMO_WALLET
    r = get_brief(url, wallet)
    print("status:", r["status"], "| challenged:", r["challenged"], "| paid:",
          (r["payment_response"] or {}).get("success"), "| tx:", ((r["payment_response"] or {}).get("transaction") or "")[:18])
    if "--raw" in sys.argv:
        print(r["body"].decode(errors="replace")[:2000])
    elif r["status"] == 200 and (r["content_type"] or "").startswith("application/json"):
        b = json.loads(r["body"])
        print("title:", b.get("title"))
        print("words:", b.get("word_count"), "| tokens~:", b.get("token_estimate"), "| ms:", b.get("elapsed_ms"))
        print("text[:160]:", (b.get("text") or "")[:160].replace("\n", " "))
    else:
        print(r["body"].decode(errors="replace")[:400])
