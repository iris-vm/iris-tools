#!/usr/bin/env python3
"""Real x402 v2 exact-scheme payer: signs an EIP-3009 TransferWithAuthorization.
Requires eth-account (optional; `python3 -m venv .venv && .venv/bin/pip install eth-account`).
Never commit private keys; pass them via env PAGEBRIEF_PAYER_KEY or a chmod-600 file."""
import json, os, sys, time
import x402

def _chain_id(network):
    return int(network.split(":")[1])

def sign_payment_payload(requirements, private_key, now=None):
    """Build a PaymentsPayload with a real EIP-712 signature (65-byte hex)."""
    from eth_account import Account
    req = requirements
    net = x402.NETWORKS[req["network"]]
    now = int(time.time()) if now is None else now
    auth = {
        "from": Account.from_key(private_key).address,
        "to": req["payTo"],
        "value": str(req["amount"]),
        "validAfter": str(now - 60),
        "validBefore": str(now + int(req.get("maxTimeoutSeconds", 60))),
        "nonce": "0x" + os.urandom(32).hex(),
    }
    extra = req.get("extra") or {}
    domain = {
        "name": extra.get("name") or net["eip712_name"],
        "version": extra.get("version") or net["eip712_version"],
        "chainId": _chain_id(req["network"]),
        "verifyingContract": req["asset"],
    }
    msg = {
        "types": {"TransferWithAuthorization": [
            {"name": "from", "type": "address"},
            {"name": "to", "type": "address"},
            {"name": "value", "type": "uint256"},
            {"name": "validAfter", "type": "uint256"},
            {"name": "validBefore", "type": "uint256"},
            {"name": "nonce", "type": "bytes32"},
        ]},
        "primaryType": "TransferWithAuthorization",
        "domain": domain,
        "message": auth,
    }
    signed = Account.sign_typed_data(private_key, full_message=msg)
    sig = signed.signature.hex()
    if not sig.startswith("0x"):
        sig = "0x" + sig
    return {"x402Version": 2, "accepted": req,
            "payload": {"signature": sig, "authorization": auth}, "extensions": {}}

if __name__ == "__main__":
    # self-test: sign for Base Sepolia and ask the live facilitator to verify (unfunded -> funds error)
    key = os.environ.get("PAGEBRIEF_PAYER_KEY")
    if not key:
        sys.exit("set PAGEBRIEF_PAYER_KEY (hex private key) to run")
    from eth_account import Account
    me = Account.from_key(key).address
    pr, req = x402.payment_required("https://example.invalid/brief", "0x" + "ab" * 20, "10000", "eip155:84532")
    pp = sign_payment_payload(req, key)
    print("payer:", me)
    print("verify(real facilitator):", json.dumps(x402.facilitator_verify("https://x402.org/facilitator", pp, req))[:300])
