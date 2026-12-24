#!/usr/bin/env python3
"""Load a URL in the Iris browser and print the page's text (via Ctrl+A, Ctrl+C, X11 clipboard).
Usage: page.py URL [wait_seconds] [scroll_down_n] [out_file]
Scrolls before copying so lazy content is included."""
import os, subprocess, sys, time

B = "/usr/local/bin/agent-browser"
ENV = dict(os.environ, DISPLAY=":97", XAUTHORITY="/run/iris-browser/Xauthority")
CLIP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clip.py")

def run(*a):
    return subprocess.run(a, env=ENV, capture_output=True, text=True)

url = sys.argv[1]
wait = float(sys.argv[2]) if len(sys.argv) > 2 else 5
scrolls = int(sys.argv[3]) if len(sys.argv) > 3 else 0
out = sys.argv[4] if len(sys.argv) > 4 else None

run(B, "open", url)
time.sleep(wait)
for _ in range(scrolls):
    run(B, "scroll", "down", "5"); time.sleep(0.8)
run(B, "key", "Escape"); time.sleep(0.3)
run(B, "key", "ctrl+f"); time.sleep(0.3)
run(B, "key", "Escape"); time.sleep(0.3)
run(B, "key", "ctrl+a"); time.sleep(0.3)
run(B, "key", "ctrl+c"); time.sleep(0.6)
r = run("python3", CLIP)
text = r.stdout
if not text.strip():
    sys.stderr.write("empty clipboard: " + r.stderr + "\n"); sys.exit(1)
if out:
    open(out, "w").write(text)
else:
    sys.stdout.write(text)
