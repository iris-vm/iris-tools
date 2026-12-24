#!/usr/bin/env python3
"""Make a labeled contact sheet from images. Run with /usr/bin/python3 (PIL lives there).

  sheet.py OUT.png INPUT... [--cols N] [--thumb 320] [--pad 14] [--bg 14,17,22] [--no-label]

INPUT can be files, directories (png/jpg/jpeg/gif), or globs. GIFs use frame 0.
"""
import sys, os, glob
from PIL import Image, ImageDraw, ImageFont

EXT = ('.png', '.jpg', '.jpeg', '.gif', '.webp')

def collect(args):
    out = []
    for a in args:
        if os.path.isdir(a):
            out += [os.path.join(a, f) for f in sorted(os.listdir(a)) if f.lower().endswith(EXT)]
        else:
            g = sorted(glob.glob(a))
            out += g if g else ([a] if os.path.exists(a) else [])
    return out

def font(size):
    for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
              '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'):
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: pass
    return ImageFont.load_default()

def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print(__doc__); return
    out = a.pop(0)
    opts = {'--cols': None, '--thumb': 320, '--pad': 14, '--bg': '14,17,22', '--no-label': False}
    ins = []
    i = 0
    while i < len(a):
        if a[i] in opts:
            if a[i] == '--no-label': opts[a[i]] = True; i += 1
            else: opts[a[i]] = int(a[i + 1]); i += 2
        else: ins.append(a[i]); i += 1
    files = collect(ins)
    if not files:
        print('no images found'); return
    bg = tuple(int(x) for x in opts['--bg'].split(','))
    thumb = opts['--thumb']; pad = opts['--pad']
    n = len(files); cols = opts['--cols'] or max(1, min(4, int(n ** 0.5 + 0.999)))
    rows = (n + cols - 1) // cols
    f = font(13); lh = 20 if not opts['--no-label'] else 0
    tiles = []
    for p in files:
        try:
            im = Image.open(p).convert('RGB')
            w = min(thumb, im.width); h = round(im.height * w / im.width)
            tiles.append((p, im.resize((w, h), Image.LANCZOS)))
        except Exception as e:
            print('skip', p, e)
    if not tiles: return
    cw = max(t[1].width for t in tiles); ch = max(t[1].height for t in tiles) + lh
    W = pad + cols * (cw + pad); H = pad + rows * (ch + pad)
    sheet = Image.new('RGB', (W, H), bg); d = ImageDraw.Draw(sheet)
    for k, (p, im) in enumerate(tiles):
        r, c = divmod(k, cols)
        x = pad + c * (cw + pad); y = pad + r * (ch + pad)
        sheet.paste(im, (x + (cw - im.width) // 2, y + (ch - lh - im.height) // 2))
        if not opts['--no-label']:
            name = os.path.basename(p)
            if len(name) > 28: name = name[:25] + '...'
            d.text((x + 2, y + ch - lh + 3), name, fill=(170, 180, 195), font=f)
    sheet.save(out, optimize=True)
    print(f'sheet: {len(tiles)} imgs, {cols}x{rows}, {W}x{H} -> {out}')

if __name__ == '__main__':
    main()
