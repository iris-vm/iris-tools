"""Minimal x402 v2 (HTTP transport, exact scheme) server-side helpers. Stdlib only."""
import base64, json, time, ipaddress, socket, urllib.request, urllib.error
from urllib.parse import urlparse

NETWORKS = {
    # eip712_name: USDC's EIP-712 domain name() differs per chain (checked via RPC 2026-12-24)
    "eip155:8453":  {"name": "Base mainnet", "usdc": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "eip712_name": "USD Coin", "eip712_version": "2"},
    "eip155:84532": {"name": "Base Sepolia", "usdc": "0x036CbD53842c5426634e7929541eC2318f3dCF7e", "eip712_name": "USDC",     "eip712_version": "2"},
}
DEFAULT_NETWORK = "eip155:84532"   # free public facilitator is testnet-only
PRICE_ATOMIC = "10000"             # 0.01 USDC (6 decimals)

def b64e(obj):
    raw = obj if isinstance(obj, (bytes, bytearray)) else json.dumps(obj, separators=(",", ":")).encode()
    return base64.b64encode(raw).decode()

def b64d(s):
    s = s.strip()
    s += "=" * (-len(s) % 4)
    return json.loads(base64.b64decode(s).decode("utf-8"))

def payment_required(resource_url, pay_to, amount=PRICE_ATOMIC, network=DEFAULT_NETWORK,
                     description=None, service_name="PageBrief", max_timeout=60, error=None):
    req = {
        "scheme": "exact", "network": network, "amount": str(amount),
        "asset": NETWORKS[network]["usdc"], "payTo": pay_to,
        "maxTimeoutSeconds": max_timeout,
        "extra": {"name": NETWORKS[network]["eip712_name"], "version": NETWORKS[network]["eip712_version"]},
    }
    obj = {
        "x402Version": 2,
        "resource": {
            "url": resource_url,
            "description": description or "URL -> clean LLM-ready article (markdown + metadata JSON)",
            "mimeType": "application/json",
            "serviceName": service_name,
            "tags": ["web-scraping", "markdown", "llm", "extraction"],
        },
        "accepts": [req],
        "extensions": {},
    }
    if error:
        obj["error"] = error
    return obj, req

def _post(url, body, timeout=15):
    data = json.dumps(body).encode()
    r = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "User-Agent": "pagebrief/0.1"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"error": raw[:300]}

def _fac_body(payment_payload, requirements):
    return {"x402Version": 2, "paymentPayload": payment_payload, "paymentRequirements": requirements}

def facilitator_verify(fac_url, payment_payload, requirements):
    status, out = _post(fac_url.rstrip("/") + "/verify", _fac_body(payment_payload, requirements))
    if status != 200:
        return {"isValid": False, "invalidReason": "facilitator_error", "detail": out}
    return out

def facilitator_settle(fac_url, payment_payload, requirements):
    status, out = _post(fac_url.rstrip("/") + "/settle", _fac_body(payment_payload, requirements))
    if status != 200:
        return {"success": False, "errorReason": "facilitator_error", "detail": out,
                "transaction": "", "network": requirements["network"]}
    return out

class MockFacilitator:
    """In-memory stand-in for /verify and /settle used in offline tests/demos.
    Validates every field a real facilitator would check *except* the EIP-712 signature."""
    def __init__(self):
        self.calls = {"verify": 0, "settle": 0}
        self.settled = []

    def verify(self, payment_payload, requirements):
        self.calls["verify"] += 1
        err = self._check(payment_payload, requirements)
        if err:
            return {"isValid": False, "invalidReason": err,
                    "payer": (payment_payload.get("payload", {}).get("authorization") or {}).get("from")}
        return {"isValid": True, "payer": payment_payload["payload"]["authorization"]["from"]}

    def settle(self, payment_payload, requirements):
        self.calls["settle"] += 1
        err = self._check(payment_payload, requirements)
        if err:
            return {"success": False, "errorReason": err, "transaction": "",
                    "network": requirements["network"]}
        auth = payment_payload["payload"]["authorization"]
        tx = "0x" + (auth["nonce"][2:] * 2)[:64]
        self.settled.append({"tx": tx, "payer": auth["from"], "value": auth["value"]})
        return {"success": True, "transaction": tx, "network": requirements["network"],
                "payer": auth["from"], "amount": auth["value"]}

    @staticmethod
    def _check(pp, req):
        if not isinstance(pp, dict) or pp.get("x402Version") != 2:
            return "invalid_x402_version"
        acc = pp.get("accepted") or {}
        for k in ("scheme", "network", "asset", "payTo"):
            if str(acc.get(k, "")).lower() != str(req.get(k, "")).lower():
                return "accepted_mismatch_" + k
        try:
            if int(acc.get("amount", 0)) < int(req["amount"]):
                return "insufficient_amount"
        except Exception:
            return "invalid_amount"
        payload = pp.get("payload") or {}
        sig = payload.get("signature", "")
        if not (isinstance(sig, str) and sig.startswith("0x") and len(sig) >= 130):
            return "missing_signature"
        auth = payload.get("authorization") or {}
        for k in ("from", "to", "value", "validAfter", "validBefore", "nonce"):
            if k not in auth:
                return "missing_" + k
        if auth["to"].lower() != req["payTo"].lower():
            return "payTo_mismatch"
        if int(auth["value"]) < int(req["amount"]):
            return "insufficient_value"
        now = int(time.time())
        if int(auth["validBefore"]) <= now:
            return "authorization_expired"
        if int(auth["validAfter"]) > now + 5:
            return "authorization_not_yet_valid"
        n = auth["nonce"]
        if not (isinstance(n, str) and n.startswith("0x") and len(n) == 66):
            return "invalid_nonce"
        return None

class FetchError(Exception):
    def __init__(self, msg, status=502):
        super().__init__(msg); self.status = status

class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private):
        self.allow_private = allow_private
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def check_url(url, allow_private=False):
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise FetchError("only http/https URLs are supported", 400)
    host = u.hostname
    if not host:
        raise FetchError("missing host", 400)
    if allow_private:
        return
    if host.lower() in ("localhost",) or host.lower().endswith(".local"):
        raise FetchError("private hosts are not allowed", 400)
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise FetchError("could not resolve host", 400)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise FetchError("private hosts are not allowed", 400)

def fetch_html(url, allow_private=False, max_bytes=2_000_000, timeout=12):
    """Fetch a page safely; returns (final_url, html_text). Raises FetchError."""
    check_url(url, allow_private)
    opener = urllib.request.build_opener(_GuardedRedirect(allow_private))
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; PageBrief/0.1; +https://example.invalid/pagebrief)",
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
        "Accept-Language": "en;q=0.8",
    })
    try:
        with opener.open(req, timeout=timeout) as r:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not (ctype.startswith("text/html") or ctype == "application/xhtml+xml" or ctype == "text/plain"):
                raise FetchError("unsupported content-type: " + ctype, 415)
            raw = r.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise FetchError("page too large (max 2 MB)", 413)
            charset = "utf-8"
            if "charset=" in (r.headers.get("Content-Type") or "").lower():
                charset = (r.headers.get("Content-Type").lower().split("charset=")[-1].split(";")[0].strip() or "utf-8")
            try:
                html = raw.decode(charset, errors="replace")
            except LookupError:
                html = raw.decode("utf-8", errors="replace")
            return r.geturl(), html
    except FetchError:
        raise
    except urllib.error.HTTPError as e:
        raise FetchError("upstream returned HTTP %d" % e.code, 502)
    except Exception as e:
        raise FetchError("fetch failed: " + type(e).__name__, 502)
