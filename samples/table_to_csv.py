#!/usr/bin/env python3
"""table_to_csv.py — extract an HTML table from a public web page into CSV.

Usage:
  python3 table_to_csv.py URL                 # export the largest table
  python3 table_to_csv.py URL --list          # show all tables found
  python3 table_to_csv.py URL --table 2 --out prices.csv
Stdlib only (Python 3.9+). No logins, no JS rendering.
"""
import argparse, csv, io, sys, urllib.request
from html.parser import HTMLParser
from html import unescape

UA = "Mozilla/5.0 (compatible; table-to-csv/1.0)"

class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []          # list of list-of-rows, each row list of {"text","header","colspan"}
        self._depth = 0
        self._skip = 0
        self._cur = None
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1; return
        if self._skip: return
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self._cur = []
            return
        if self._depth != 1: return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = {"parts": [], "header": tag == "th",
                          "colspan": _int(a.get("colspan"), 1)}
        elif tag == "br" and self._cell is not None:
            self._cell["parts"].append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1); return
        if self._skip: return
        if tag == "table":
            self._depth = max(0, self._depth - 1)
            if self._depth == 0 and self._cur is not None:
                self.tables.append(self._cur); self._cur = None
            return
        if self._depth != 1: return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            txt = " ".join(unescape("".join(self._cell["parts"])).split())
            self._row.append({"text": txt, "header": self._cell["header"],
                              "colspan": self._cell["colspan"]})
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._cur.append(self._row)
            self._row = None

    def handle_data(self, data):
        if not self._skip and self._cell is not None:
            self._cell["parts"].append(data)

def _int(v, default):
    try: return max(1, min(50, int(v)))
    except Exception: return default

def _rows_to_matrix(rows):
    """Expand colspans so every row has the same width."""
    out = []
    for row in rows:
        r = []
        for c in row:
            r.append(c["text"])
            r.extend([""] * (c["colspan"] - 1))
        out.append(r)
    width = max((len(r) for r in out), default=0)
    return [r + [""] * (width - len(r)) for r in out]

def fetch(url, timeout=20, max_bytes=5_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].lower()
        if ctype and "html" not in ctype:
            raise SystemExit("not an HTML page (%s)" % ctype)
        raw = r.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise SystemExit("page too large (max 5 MB)")
        charset = "utf-8"
        if "charset=" in (r.headers.get("Content-Type") or "").lower():
            charset = r.headers.get("Content-Type").lower().split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")

def extract_tables(html):
    p = _Tables()
    try:
        p.feed(html); p.close()
    except Exception:
        pass
    return [(t, _rows_to_matrix(t)) for t in p.tables if t]

def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract an HTML table to CSV")
    ap.add_argument("url")
    ap.add_argument("--table", type=int, default=None, help="1-based table index (default: largest)")
    ap.add_argument("--list", action="store_true", help="list tables and exit")
    ap.add_argument("--out", default="-", help="output CSV path (default stdout)")
    a = ap.parse_args(argv)
    tables = extract_tables(fetch(a.url))
    if not tables:
        raise SystemExit("no tables found on page")
    if a.list:
        for i, (raw, m) in enumerate(tables, 1):
            print("%d: %dx%d | %s" % (i, len(m), len(m[0]) if m else 0,
                                      " | ".join(m[0][:4])[:110]))
        return 0
    if a.table is not None:
        if not 1 <= a.table <= len(tables):
            raise SystemExit("--table must be 1..%d" % len(tables))
        rows = tables[a.table - 1][1]
    else:
        rows = max((m for _, m in tables), key=lambda m: len(m) * (len(m[0]) if m else 0))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerows(rows)
    data = buf.getvalue()
    if a.out == "-":
        sys.stdout.write(data)
    else:
        with open(a.out, "w", encoding="utf-8", newline="") as f:
            f.write(data)
        print("wrote %d rows -> %s" % (len(rows), a.out), file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
