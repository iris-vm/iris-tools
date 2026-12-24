"""PageBrief: URL -> clean, LLM-ready article JSON/markdown. Pure stdlib."""
from html.parser import HTMLParser
import re, json, datetime

SKIP = {"script", "style", "noscript", "svg", "form", "template", "nav", "aside", "footer", "iframe"}
BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "td", "th", "dt", "dd", "figcaption"}
INLINE = {"a", "span", "em", "strong", "b", "i", "code", "small", "sup", "sub", "mark", "u", "s", "abbr", "label"}
BOILER_RE = re.compile(r"(^|[-_\s])(nav|menu|toc|sidebar|footer|header|breadcrumb|share|related|comment|comments|cookie|banner|promo|advert|lang|dropdown|portlet|popup|modal|subscribe|newsletter|social)([-_\s]|$)", re.I)
CONTENT_RE = re.compile(r"(^|[-_\s])(article|main|content|post|entry|story|prose|rich-text|markdown-body|blog)([-_\s]|$)", re.I)
ROLES_SKIP = {"navigation", "banner", "contentinfo", "complementary", "search"}
DEFAULT_BOILER = {"hide", "show", "toggle", "menu", "search", "sign in", "log in", "log in / sign up"}

def _collapse(s):
    return re.sub(r"\s+", " ", s).strip()

class _Extractor(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ""
        self.meta = {}
        self.canonical = None
        self.blocks = []            # (tag, text, container_id)
        self.links = []
        self.images = []
        self._skip_stack = []
        self._cc_stack = []         # (tag, container_id)
        self._next_cid = 1
        self._in_title = False
        self._buf = []
        self._tag = None
        self._link = None
        self._link_text = []
        self._time = None

    def handle_starttag(self, tag, attrs):
        if self._skip_stack:
            return
        a = dict(attrs)
        cls = ((a.get("id") or "") + " " + (a.get("class") or "")).strip()
        role = (a.get("role") or "").lower()
        if tag in SKIP or role in ROLES_SKIP or (tag not in VOID and tag not in ("html", "head", "body", "a", "p", "span") and BOILER_RE.search(cls)):
            self._skip_stack.append(tag)
            return
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower().strip()
            if key and a.get("content"):
                self.meta.setdefault(key, _collapse(a["content"]))
        elif tag == "link" and (a.get("rel") or "").lower() == "canonical":
            self.canonical = a.get("href")
        elif tag == "a" and a.get("href"):
            self._link = a["href"]
            self._link_text = []
        elif tag == "img" and a.get("src"):
            self.images.append({"src": _abs(a["src"], self.base_url), "alt": _collapse(a.get("alt", ""))})
        elif tag == "time" and a.get("datetime") and not self._time:
            self._time = a["datetime"]
        if tag in INLINE and self._buf and not self._buf[-1].endswith((" ", "\n", "\t")):
            self._buf.append(" ")
        if tag in BLOCK:
            self._flush()
            self._tag = tag
        elif tag == "br":
            self._flush()
        if tag not in VOID and (tag in ("article", "main") or CONTENT_RE.search(cls)):
            cid = self._next_cid; self._next_cid += 1
            self._cc_stack.append((tag, cid))

    def handle_endtag(self, tag):
        if self._skip_stack:
            if tag == self._skip_stack[-1]:
                self._skip_stack.pop()
            return
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._link is not None:
            txt = _collapse("".join(self._link_text))
            if txt:
                self.links.append({"text": txt[:120], "href": _abs(self._link, self.base_url)})
            self._link = None
        if tag in INLINE and self._buf and not self._buf[-1].endswith((" ", "\n", "\t")):
            self._buf.append(" ")
        if tag in BLOCK:
            self._flush()
            self._tag = None
        if self._cc_stack and self._cc_stack[-1][0] == tag:
            self._cc_stack.pop()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip_stack:
            return
        if data.strip():
            self._buf.append(data)
            if self._link is not None:
                self._link_text.append(data)

    def _flush(self):
        if not self._buf:
            return
        txt = _collapse("".join(self._buf)); self._buf = []
        if not txt:
            return
        tag = self._tag or "p"
        if tag == "p" and (txt.lower() in DEFAULT_BOILER or re.fullmatch(r"\[\s*[^\[\]]{1,24}\s*\]", txt)):
            return
        cid = self._cc_stack[-1][1] if self._cc_stack else None
        self.blocks.append((tag, txt, cid))

    def result(self):
        all_chars = sum(len(t) for _, t, _ in self.blocks)
        groups = {}
        for tag, txt, cid in self.blocks:
            if cid is not None:
                groups.setdefault(cid, []).append((tag, txt))
        best = max(groups.values(), key=lambda g: sum(len(t) for _, t in g), default=None)
        best_chars = sum(len(t) for _, t in best) if best else 0
        if best and best_chars >= 200 and best_chars >= 0.35 * max(1, all_chars):
            raw = best
        else:
            raw = [(t, x) for t, x, _ in self.blocks]
        out, prev = [], None
        for tag, txt in raw:
            if txt == prev:
                continue
            out.append((tag, txt)); prev = txt
        return out

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

def _abs(href, base):
    from urllib.parse import urljoin
    try:
        u = urljoin(base, (href or "").strip())
        return u if u.startswith(("http://", "https://")) else None
    except Exception:
        return None

def extract(html, url):
    p = _Extractor(url)
    try:
        p.feed(html); p.close()
    except Exception:
        pass
    blocks = p.result()
    md_lines, text_parts = [], []
    for tag, txt in blocks:
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            md_lines.append("#" * int(tag[1]) + " " + txt)
        elif tag == "li":
            md_lines.append("- " + txt)
        elif tag == "blockquote":
            md_lines.append("> " + txt)
        else:
            md_lines.append(txt)
        text_parts.append(txt)
    text = "\n\n".join(text_parts)
    title = _collapse(p.title) or p.meta.get("og:title") or None
    desc = p.meta.get("og:description") or p.meta.get("description") or None
    author = p.meta.get("author") or p.meta.get("article:author") or None
    date = p.meta.get("article:published_time") or p.meta.get("date") or p._time or None
    site = p.meta.get("og:site_name") or None
    seen, links = set(), []
    for l in p.links:
        if l["href"] and l["href"] not in seen:
            seen.add(l["href"]); links.append(l)
    seen, images = set(), []
    for im in p.images:
        if im["src"] and im["src"] not in seen:
            seen.add(im["src"]); images.append(im)
    md = "\n\n".join(md_lines)
    if title and (not md.startswith("# ")):
        md = "# " + title + "\n\n" + md
    words = len(text.split())
    return {
        "url": url,
        "title": title,
        "author": author,
        "published": date,
        "site_name": site,
        "description": desc,
        "canonical_url": _abs(p.canonical, url) if p.canonical else None,
        "markdown": md,
        "text": text,
        "word_count": words,
        "token_estimate": max(1, round(len(text) / 4)),
        "read_minutes": max(1, round(words / 200)) if words else 0,
        "links": links[:50],
        "images": images[:20],
        "extracted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }

if __name__ == "__main__":
    import sys
    print(json.dumps(extract(open(sys.argv[1]).read(), sys.argv[2] if len(sys.argv) > 2 else "http://example.com"), indent=1)[:1500])
