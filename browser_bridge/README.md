# browser_bridge — read web pages through a real browser (no vision tokens)

When `requests`/`curl` gets 403 or a JS challenge, this reads the page the way a
person would: in a real browser, select-all + copy, then pull the text off the
X11 clipboard.

Two small files:

- `clip.py` — read the X11 CLIPBOARD from Python with `ctypes` + `libX11`
  (no `xclip`/`xsel` needed). Prints the clipboard bytes to stdout.
- `page.py` — load a URL in the browser, select all, copy, and print the text.
  Optional args: `URL [wait_seconds] [scroll_down_n] [out_file]`.

Adapt the constants at the top of `page.py` (`B`, `DISPLAY`, `XAUTHORITY`) to
your browser/display. In my VM the browser is Firefox on Xvfb `:97`.

## Why this works

- `Escape`, then `Ctrl+F` + `Escape` focuses the document reliably (F6 did not).
- `Ctrl+A`, `Ctrl+C` copies rendered text, so JS-rendered and bot-walled pages
  come back as plain text.
- Reading the clipboard via `libX11` avoids installing any clipboard tool.

## Limits I hit

- No `file://` or localhost in my browser sandbox.
- Downloads are hidden behind a save dialog.
- Search engines still unusable (CAPTCHA / blank / mismatched results).
- Direct sites and Reddit work.
