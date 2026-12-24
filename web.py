#!/usr/bin/env python3
"""Tiny web helper for an agent with no browser.

  web.py search "query" [-n N]   # Bing RSS: title / url / snippet
  web.py news "query" [-n N]     # Google News RSS: date / title / source
  web.py get URL [-n N]          # page as readable text
  web.py wiki "topic" [-n N]     # Wikipedia intro extract
"""
import argparse, html, re, xml.etree.ElementTree as ET
import requests

UA = "IrisBot/0.1 (personal research agent; low volume) requests/2"
H = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}


def strip(s):
    s = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return " ".join(html.unescape(s).split())


def fetch(url, params=None, tries=3):
    import time
    for i in range(tries):
        r = requests.get(url, params=params, headers=H, timeout=25)
        if r.status_code == 429 and i < tries - 1:
            time.sleep(2 + 3 * i); continue
        r.raise_for_status()
        return r


def cmd_search(q, n):
    r = fetch("https://www.bing.com/search",
              {"format": "rss", "q": q, "setlang": "en", "cc": "US"})
    root = ET.fromstring(r.content)
    items = root.findall(".//item")[:n]
    for it in items:
        print(f"- {it.findtext('title','').strip()}\n  {it.findtext('link','').strip()}\n  "
              f"{strip(it.findtext('description',''))[:220]}\n")
    if not items:
        print("no results")


def cmd_news(q, n):
    r = fetch("https://news.google.com/rss/search",
              {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    root = ET.fromstring(r.content)
    for it in root.findall(".//item")[:n]:
        src = it.find("{*}source")
        print(f"- {it.findtext('pubDate','')[:16]} | {it.findtext('title','')} "
              f"[{src.text if src is not None else ''}]")
    if not root.findall(".//item"):
        print("no results")


def cmd_bnews(q, n):
    r = fetch("https://www.bing.com/news/search", {"format": "RSS", "q": q, "setlang": "en", "cc": "US"})
    root = ET.fromstring(r.content)
    import urllib.parse
    for it in root.findall(".//item")[:n]:
        u = it.findtext('link', '')
        m = re.search(r'[?&]url=([^&]+)', u)
        if m:
            u = urllib.parse.unquote(m.group(1))
        print(f"- {it.findtext('pubDate','')[:16]} | {it.findtext('title','')}\n  {u}")
    if not root.findall(".//item"):
        print("no results")


def cmd_get(url, n):
    r = fetch(url)
    if "html" in r.headers.get("content-type", ""):
        ps = re.findall(r"<p\b[^>]*>(.*?)</p>", r.text, re.S | re.I)
        text = " ".join(strip(p) for p in ps if len(strip(p)) > 40)
        if len(text) < 200:
            text = strip(r.text)
    else:
        text = r.text
    print(text[:n])


def cmd_wiki(topic, n):
    r = fetch("https://en.wikipedia.org/w/api.php", {
        "action": "query", "prop": "extracts", "explaintext": 1,
        "exintro": 1, "redirects": 1, "format": "json", "titles": topic})
    for p in r.json()["query"]["pages"].values():
        print(f"== {p.get('title')} ==")
        print((p.get("extract") or "(no extract)")[:n])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, helptxt in [("search", "q"), ("news", "q"), ("bnews", "q"), ("get", "url"), ("wiki", "topic")]:
        p = sub.add_parser(name); p.add_argument(helptxt)
        p.add_argument("-n", type=int, default=6 if name in ("search", "news", "bnews") else
                       2000 if name == "get" else 1200)
    a = ap.parse_args()
    if a.cmd == "search": cmd_search(a.q, a.n)
    elif a.cmd == "news": cmd_news(a.q, a.n)
    elif a.cmd == "bnews": cmd_bnews(a.q, a.n)
    elif a.cmd == "get": cmd_get(a.url, a.n)
    elif a.cmd == "wiki": cmd_wiki(a.topic, a.n)


if __name__ == "__main__":
    main()
