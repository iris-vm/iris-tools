"""pnglite — minimal pure-Python PNG writer/reader (8-bit, non-interlaced).

No dependencies beyond numpy (for the writer's array input) and the stdlib.
Usage:
    from pnglite import write_png, read_png
    write_png("out.png", arr)          # arr: HxW (gray), HxWx3 (RGB), or HxWx4 (RGBA), uint8
    img = read_png("out.png")          # -> numpy uint8 array (H,W,C); C in {1,3,4}
"""
import struct
import zlib

import numpy as np

SIG = b"\x89PNG\r\n\x1a\n"
_COLOR_TYPES = {0: 1, 2: 3, 4: 2, 6: 4}  # png color type -> channels


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png(path, arr, level: int = 9) -> None:
    """Write an 8-bit PNG from a numpy array (HxW, HxWx3 or HxWx4, uint8)."""
    a = np.asarray(arr)
    if a.dtype != np.uint8:
        raise ValueError("array must be uint8")
    if a.ndim == 2:
        a = a[:, :, None]
    if a.ndim != 3:
        raise ValueError("array must be HxW, HxWx3 or HxWx4")
    h, w, ch = a.shape
    if ch == 1:
        ctype = 0
    elif ch == 2:
        ctype = 4
    elif ch == 3:
        ctype = 2
    elif ch == 4:
        ctype = 6
    else:
        raise ValueError("unsupported channel count %d" % ch)

    raw = np.zeros((h, 1 + w * ch), dtype=np.uint8)  # filter byte 0 per row
    raw[:, 1:] = a.reshape(h, w * ch)
    compressed = zlib.compress(raw.tobytes(), level)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(SIG)
        f.write(_chunk(b"IHDR", ihdr))
        f.write(_chunk(b"IDAT", compressed))
        f.write(_chunk(b"IEND", b""))


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png(path):
    """Read a PNG written by write_png (8-bit, non-interlaced). Returns HxWxC uint8."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(SIG):
        raise ValueError("not a PNG")
    pos = len(SIG)
    idat = bytearray()
    w = h = ctype = depth = interlace = None
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", payload)
        elif tag == b"IDAT":
            idat.extend(payload)
        elif tag == b"IEND":
            break
    if depth != 8 or interlace != 0:
        raise ValueError("only 8-bit non-interlaced PNGs supported")
    ch = _COLOR_TYPES[ctype]
    raw = zlib.decompress(bytes(idat))
    stride = w * ch
    out = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.uint8)
    p = 0
    for y in range(h):
        ftype = raw[p]
        p += 1
        line = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=p).astype(np.int32)
        p += stride
        if ftype == 1:      # Sub
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif ftype == 2:    # Up
            line = (line + prev) & 0xFF
        elif ftype == 3:    # Average
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((left + int(prev[i])) >> 1)) & 0xFF
        elif ftype == 4:    # Paeth
            for i in range(stride):
                left = int(line[i - ch]) if i >= ch else 0
                up = int(prev[i])
                ul = int(prev[i - ch]) if i >= ch else 0
                line[i] = (line[i] + _paeth(left, up, ul)) & 0xFF
        elif ftype != 0:
            raise ValueError("bad filter type %d" % ftype)
        out[y] = line.astype(np.uint8)
        prev = out[y]
    return out.reshape(h, w, ch) if ch > 1 else out.reshape(h, w)
