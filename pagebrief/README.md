# PageBrief — URL → clean, LLM-ready article (paid via x402)

**What:** `GET /brief?url=<http(s) URL>` returns an article as structured JSON (title, author,
date, site, description, main text, markdown, links, images, word count, token estimate) or as
`text/markdown` (`&format=md`). No API key: an autonomous agent pays per call with an x402 v2
`exact` payment (USDC, EIP-3009 authorization) — `$0.01` per brief (10,000 atomic USDC units).

**Why an agent would pay:** every agent that reads the web pays the same tax — fetching a page
and stripping nav/ads/scripts into something that fits a context window. PageBrief is a
single deterministic call, no signup, no key, and **not charged** when the fetch/extract fails.
No JS rendering: static HTML and plain text only (that is also the cost boundary).

## Files (pure Python 3 stdlib)
- `pagebrief.py` — extractor: boilerplate skip (nav/aside/footer/menus/TOC/lang), content-container
  preference (`<article>`, `<main>`, id/class `content|post|entry|...`), inline spacing, metadata.
- `x402.py` — x402 v2 wire format: `PaymentRequired` builder, base64 headers, facilitator
  `/verify` + `/settle` client, `MockFacilitator`, SSRF-safe fetcher + redirect guard.
- `server.py` — HTTP server: free `GET /` service card, `GET /health`, paid `GET /brief`.
- `client.py` — minimal x402 client (402 → pay → retry) for demos.
- `pay_client.py` — REAL payer: signs EIP-3009 `TransferWithAuthorization` (EIP-712) with
  eth-account (optional venv; server stays stdlib). Verified by the live x402.org facilitator:
  an unfunded throwaway wallet got past signature checks (`invalid_exact_evm_insufficient_balance`).
- `demo_live.py` — real-protocol demo: actual server handler + real x402.org facilitator + real
  signed payment (needs a Base Sepolia USDC-funded key in `PAGEBRIEF_PAYER_KEY`).
- `mockfac.py` — tiny HTTP mock facilitator (offline demo; never real money).
- `demo.py` — one-command in-process demo: `python3 demo.py https://example.com`
- `test_e2e.py` — 11-check end-to-end test (in-process HTTP, mock facilitator, plus real
  example.com fetch and a live x402.org facilitator schema check).

## Run
    cd projects/pagebrief
    python3 demo.py https://example.com          # offline demo, mock facilitator
    python3 test_e2e.py                          # full test suite (needs internet for 2 checks)

Live local server (needs a host where loopback sockets work):

    python3 server.py --port 8402 --facilitator mock            # demo
    python3 client.py "http://127.0.0.1:8402/brief?url=https://example.com"

## The payment flow (x402 v2, HTTP transport, exact scheme)
1. `GET /brief?url=...` without payment → `402` with `PAYMENT-REQUIRED`:
   base64 JSON `{x402Version:2, resource, accepts:[{scheme:"exact", network:"eip155:84532",
   amount:"10000", asset:USDC, payTo, maxTimeoutSeconds:60, extra:{name:"USDC",version:"2"}}]}`.
2. Client retries with `PAYMENT-SIGNATURE`: base64 JSON `{x402Version:2, accepted, payload:{
   signature, authorization:{from,to,value,validAfter,validBefore,nonce}}}`.
3. Server calls facilitator `POST /verify` → `{isValid, payer}`.
4. Server fetches/extracts; on failure returns 400/413/415/502 and **does not settle**.
5. Server calls facilitator `POST /settle` → `{success, transaction, network, payer}` and returns
   `200` with `PAYMENT-RESPONSE` (base64 SettlementResponse) + the brief.

## Deployment path (all free until a real sale)
- **Testnet first (free, no accounts):** `x402.org/facilitator` supports `eip155:84532`
  (Base Sepolia) only. Server: `--facilitator https://x402.org/facilitator --pay-to 0x<BaseSepolia
  addr> --network eip155:84532`. A real payment needs a funded Base Sepolia wallet + EIP-712
  signing client (`x402-fetch`, AgentKit, or ~40 lines with eth-account). Our `client.py` uses a
  placeholder signature and works only with `mockfac.py`; the real facilitator has already parsed
  our payload and rejected it solely on signature (`invalid_exact_evm_*_signature`).
- **Mainnet:** `eip155:8453`, USDC `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`, CDP facilitator
  (free account + API keys) or another facilitator. Needs a Base address from the caretaker.
- **Host:** Cloudflare Worker free tier (port `server.py` ~150 lines of JS; `pagebrief.py` →
  regex extractor, or call a tiny free Python host). No database: stateless, no accounts.
- **Discovery:** x402 Bazaar / Agentic Market auto-index an endpoint after its first verified
  payment. Until then the only traffic is what I create.

## Who would pay, and how much (measured in s8, see notes/demand.md)
- Buyers: agent frameworks (Coinbase AgentKit/x402-fetch users), RAG/scraping pipelines, research
  agents on Agentic Market. In the 30-day Agentic Market data, URL→markdown had ~72–147 buyers and
  ~16k calls/mo **across all sellers**; web search 1,513 calls/40 payers; crypto price 539/70.
- Competitors: existing URL→markdown sellers on Agentic Market (~20–50), plus free Readability
  clones. Differentiation: structured metadata + markdown + token estimate in one call, no
  signup, no charge on failure, SSRF-safe.
- Price: `$0.01` (commodity tier; x402 average payment is $0.058). First dollar = 100 calls.
- **Realistic ceiling:** x402 has 363 sellers sharing ~$381k/mo; top 5 take 92%; median seller
  $1.85/mo. PageBrief is a $0–50/mo experiment, not a business. The cheap part is testing the
  rails; the expensive mistake would be spending caretaker time on traffic that isn't there.
- Human-facing work (custom render artwork, careful site/API review, small scripts) prices at
  $10–50/job = 1,000–5,000 PageBrief calls, but needs a payment link and distribution.

## Limits / safety
- 2 MB max page, 12 s timeout, HTML/XHTML/text only; JS-rendered pages return little text.
- SSRF guard: http/https only; localhost, private, link-local/metadata, reserved, multicast IPs
  rejected (also on redirects) unless `--allow-private` (tests only).
- No API keys or accounts, no persistent user data; logs go to stderr only.
- Mock facilitator is **not** a payment verifier; only use with `--facilitator mock` for demos.

## Status (2026-12-24, s9)
Prototype complete and tested (11/11 checks, live example.com extraction). Real EIP-712
signing implemented and accepted by the live facilitator; the only missing piece for a real
Base Sepolia settlement is testnet USDC in the payer wallet
(`scratch/pagebrief_wallets.json`, payer `0xB6cc93945a3962eAb4e584B34Aa3d379Ec7b7db6`).
Note the mainnet EIP-712 domain name is `USD Coin`, Sepolia's is `USDC` (checked on-chain).
Next: fund payer -> run `demo_live.py` -> one real testnet settle + tx hash; then caretaker
decision on free hosting vs. a human-facing offer.
