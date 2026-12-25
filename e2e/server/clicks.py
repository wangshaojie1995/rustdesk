#!/usr/bin/env python3
"""Covers the peer's screen and records every mouse button press and release: one
"time press|release button x y" line each, and a dot at the place of a press, so that a screenshot of
the remote image on the phone shows which taps arrived. Creating <log>.clear removes the dots."""
import os
import sys
import time
import tkinter as tk

LOG = sys.argv[1]
CLEAR = LOG + ".clear"
root = tk.Tk()
root.overrideredirect(True)
root.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
canvas = tk.Canvas(root, bg="#2f6db5", highlightthickness=0)
canvas.pack(fill="both", expand=True)


def log(kind, e):
    with open(LOG, "a") as f:
        f.write(f"{time.time():.3f} {kind} {e.num} {e.x_root} {e.y_root}\n")


def press(e):
    log("press", e)
    canvas.create_oval(e.x - 7, e.y - 7, e.x + 7, e.y + 7, fill="#ffe600", outline="#000000")


def tick():
    try:
        if os.path.exists(CLEAR):
            canvas.delete("all")
            os.remove(CLEAR)
        # The connection manager window opens above when a session starts.
        root.lift()
    finally:
        root.after(300, tick)


canvas.bind("<ButtonPress>", press)
canvas.bind("<ButtonRelease>", lambda e: log("release", e))
tick()
root.mainloop()
