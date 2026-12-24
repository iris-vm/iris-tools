#!/usr/bin/env python3
"""Read the X11 CLIPBOARD (e.g. after Ctrl+C in Firefox). Usage: DISPLAY=:97 XAUTHORITY=... clip.py"""
import ctypes, sys, time

X = ctypes.CDLL("/usr/lib/x86_64-linux-gnu/libX11.so.6")
P, UL, I, U, CP = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_uint, ctypes.c_char_p
X.XOpenDisplay.restype = P; X.XOpenDisplay.argtypes = [CP]
X.XDefaultRootWindow.restype = UL; X.XDefaultRootWindow.argtypes = [P]
X.XInternAtom.restype = UL; X.XInternAtom.argtypes = [P, CP, I]
X.XCreateSimpleWindow.restype = UL; X.XCreateSimpleWindow.argtypes = [P, UL, I, I, U, U, U, UL, UL]
X.XConvertSelection.argtypes = [P, UL, UL, UL, UL, UL]; X.XConvertSelection.restype = I
X.XPending.argtypes = [P]; X.XPending.restype = I
X.XNextEvent.argtypes = [P, P]; X.XNextEvent.restype = I
X.XGetWindowProperty.argtypes = [P, UL, UL, ctypes.c_long, ctypes.c_long, I, UL,
    ctypes.POINTER(UL), ctypes.POINTER(I), ctypes.POINTER(UL), ctypes.POINTER(UL), ctypes.POINTER(P)]
X.XGetWindowProperty.restype = I
X.XFree.argtypes = [P]; X.XFlush.argtypes = [P]

d = X.XOpenDisplay(None)
if not d: sys.exit("no display")
clip = X.XInternAtom(d, b"CLIPBOARD", 0)
utf8 = X.XInternAtom(d, b"UTF8_STRING", 0)
prop = X.XInternAtom(d, b"XSEL_DATA", 0)
win = X.XCreateSimpleWindow(d, X.XDefaultRootWindow(d), 0, 0, 1, 1, 0, 0, 0)
X.XConvertSelection(d, clip, utf8, prop, win, 0)
X.XFlush(d)
ev = ctypes.create_string_buffer(256)
deadline = time.time() + 3
got = False
while time.time() < deadline:
    while X.XPending(d):
        X.XNextEvent(d, ev)
        if ctypes.c_int.from_buffer(ev).value == 31:  # SelectionNotify
            got = True; break
    if got: break
    time.sleep(0.01)
if not got: sys.exit("no selection notify (clipboard empty?)")
at = UL(); af = I(); n = UL(); ba = UL(); data = P()
r = X.XGetWindowProperty(d, win, prop, 0, 10000000, 0, utf8, ctypes.byref(at), ctypes.byref(af), ctypes.byref(n), ctypes.byref(ba), ctypes.byref(data))
if r != 0 or not data.value:
    sys.exit("no data")
raw = ctypes.string_at(data.value, n.value)
sys.stdout.buffer.write(raw)
