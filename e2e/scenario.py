"""Issue #17834 e2e on the remote page: touch mode, virtual mouse shown, landscape.

  scenario.py <variant> <out dir> <dpr>

The Linux peer's screen is covered by e2e/server/clicks.py, which logs every button press with its
time. A tap "arrived" when a press was logged between that tap and the next touch.

  1. a control tap away from the mouse
  2. expand the shrunk virtual mouse (tap it) and drag it by its body: dragging the big mouse is
     what registers the area it blocks
  3. tap right of the big mouse
  4. shrink the mouse with its close button and drag the small mouse away
  5. tap a grid of points over the place the big mouse left
  6. expand the mouse where it is now, drag it, leave it alone until it shrinks by itself (7 s), and
     tap a row of points across the place it left

Touches are written to the emulator's touch screen device with sendevent, as a finger makes them.
`adb shell input` cannot drive the remote page: its events have size 1, and for those
AccessibilityListener (flutter/lib/common.dart) repeats every event as a second pointer, a workaround
for gestures an AccessibilityService injects, so a tap becomes a two-finger tap and a drag of the big
mouse moves it twice as far.

Layout of the mouse, from floating_mouse.dart at scale 1, in dp from the widget's top left corner:
the widget is 112 x 138, the body 80 x 120 at (14, 18), the close button's disc 14 across with its
centre at (103, 9), the drag area the lower 64 dp of the body. Shrinking moves the widget by (84, 12)
and scales it to 0.3: the small body is 24 x 36.
"""
import math
import os
import re
import subprocess
import sys
import time
import traceback

from PIL import Image, ImageChops, ImageDraw, ImageFilter

V, OUT, DPR = sys.argv[1], sys.argv[2], float(sys.argv[3])
PAUSE = 1.2
GREY = 158  # Colors.grey, the close button's disc
BLUE = (47, 109, 181)  # the background clicks.py paints on the peer
PEER = (1280, 800)  # the peer's screen, see e2e/server/start.sh
TOUCHES = []  # (label, x px, y px, time)
TOUCH = None  # the way touches are made, picked by calibrate()
IMG = None  # the remote image on the phone's screen, px


def run(*a):
    return subprocess.run(a, capture_output=True)


def result(k, v):
    line = f"RESULT {V}_{k} = {v}"
    print(line, flush=True)
    with open(os.path.join(OUT, "results.txt"), "a") as f:
        f.write(line + "\n")


def shot(name):
    p = os.path.join(OUT, "shots", f"{V}-{name}.png")
    with open(p, "wb") as f:
        f.write(run("adb", "exec-out", "screencap", "-p").stdout)
    return Image.open(p).convert("RGB")


def sh(cmd):
    return run("adb", "shell", cmd).stdout.decode(errors="replace")


class Evdev:
    """Writes multi-touch events to the touch screen's input device (needs adb root)."""

    def __init__(self, w, h, mirrored=False):
        self.name = "sendevent" + (", mirrored" if mirrored else "")
        self.mirrored, self.screen, self.dev, self.tid = mirrored, (w, h), None, 0
        txt = sh("getevent -lp")
        with open(os.path.join(OUT, f"getevent-{V}.txt"), "w") as f:
            f.write(txt)
        for block in re.split(r"(?m)^add device \d+: ", txt)[1:]:
            mx = re.search(r"ABS_MT_POSITION_X\s*:.*?max (\d+)", block)
            my = re.search(r"ABS_MT_POSITION_Y\s*:.*?max (\d+)", block)
            if not (mx and my):
                continue
            name = re.search(r'name:\s+"([^"]*)"', block)
            pr = re.search(r"ABS_MT_PRESSURE\s*:.*?max (\d+)", block)
            mj = re.search(r"ABS_MT_TOUCH_MAJOR\s*:.*?max (\d+)", block)
            # A contact 6 units across only where that is a small part of the range: the size Android
            # derives from it must not come out as 1.
            dev = dict(path=block.split()[0], name=name.group(1) if name else "?", mx=int(mx.group(1)),
                       my=int(my.group(1)), slot="ABS_MT_SLOT" in block, major=bool(mj) and int(mj.group(1)) >= 600,
                       pressure=int(pr.group(1)) if pr else 0, btn="BTN_TOUCH" in block)
            # The emulator has one device a display; the first display's is ..._multi_touch_1.
            if self.dev is None or dev["name"].endswith("touch_1"):
                self.dev = dev
        m = re.search(r"Physical size: (\d+)x(\d+)", sh("wm size"))
        self.natural = (int(m.group(1)), int(m.group(2))) if m else (min(w, h), max(w, h))
        m = re.search(r"mRotation=ROTATION_(\d+)", sh("dumpsys window"))
        self.rot = int(m.group(1)) // 90 if m else (1 if w > h else 0)
        if self.dev:
            self.name += f" on {self.dev['path']} ({self.dev['name']})"

    def ok(self):
        return self.dev is not None

    def raw(self, x, y):
        wn, hn = self.natural
        rot = (self.rot + 2) % 4 if self.mirrored else self.rot
        xn, yn = ((x, y), (wn - y, x), (wn - x, hn - y), (y, hn - x))[rot]
        dev = self.dev
        return (min(dev["mx"], max(0, round(xn * (dev["mx"] + 1) / wn))),
                min(dev["my"], max(0, round(yn * (dev["my"] + 1) / hn))))

    def _send(self, events):
        return "".join(f"sendevent {self.dev['path']} {t} {c} {v};" for t, c, v in events)

    def _down(self, x, y):
        dev, (rx, ry) = self.dev, self.raw(x, y)
        self.tid = self.tid % 9 + 1
        ev = [(3, 47, 0), (3, 57, self.tid)] if dev["slot"] else []
        ev += [(3, 53, rx), (3, 54, ry)]
        if dev["major"]:
            ev.append((3, 48, 6))
        if dev["pressure"]:
            ev.append((3, 58, max(1, dev["pressure"] // 2)))
        if dev["btn"]:
            ev.append((1, 330, 1))
        return self._send(ev + ([] if dev["slot"] else [(0, 2, 0)]) + [(0, 0, 0)])

    def _move(self, x, y):
        rx, ry = self.raw(x, y)
        return self._send([(3, 53, rx), (3, 54, ry)] + ([] if self.dev["slot"] else [(0, 2, 0)]) + [(0, 0, 0)])

    def _up(self):
        dev = self.dev
        ev = [(3, 58, 0)] if dev["pressure"] else []
        ev += [(3, 57, 4294967295)] if dev["slot"] else [(0, 2, 0)]
        if dev["btn"]:
            ev.append((1, 330, 0))
        return self._send(ev + [(0, 0, 0)])

    def tap(self, x, y):
        sh(self._down(x, y) + "sleep 0.06;" + self._up())

    def drag(self, x, y, dx, dy, ms):
        n = max(6, ms // 50)
        cmd = self._down(x, y) + "sleep 0.15;"
        for i in range(1, n + 1):
            cmd += self._move(x + dx * i / n, y + dy * i / n) + "sleep 0.02;"
        sh(cmd + "sleep 0.15;" + self._up())

    def down(self, x, y):
        sh(self._down(x, y))

    def up(self):
        sh(self._up())

    def path(self, pts, wait=0.03):
        """One finger along pts; it stays down."""
        sh(self._down(*pts[0]) + "sleep 0.15;" + "".join(self._move(*p) + f"sleep {wait};" for p in pts[1:]))

    def two_taps(self, a, b):
        """Two taps at two places within the double tap wait."""
        sh(self._down(*a) + "sleep 0.04;" + self._up() + "sleep 0.05;" + self._down(*b) + "sleep 0.04;" + self._up())


class Monkey:
    """A monkey script: DispatchPointer takes the size of the touch. Not tried unless sendevent fails."""
    name = "monkey script"

    def __init__(self):
        self.gesture = 10

    def ok(self):
        return True

    def _play(self, lines):
        p = os.path.join(OUT, "monkey.txt")
        with open(p, "w") as f:
            f.write("type= raw events\ncount= 1\nspeed= 1.0\nstart data >>\n" + "\n".join(lines) + "\n")
        run("adb", "push", p, "/data/local/tmp/touch.mks")
        run("adb", "shell", "monkey", "-f", "/data/local/tmp/touch.mks", "1")

    def _ptr(self, action, x, y):
        g = self.gesture
        return f"DispatchPointer({g},{g},{action},{x:.1f},{y:.1f},{0 if action == 1 else 1}.0,0.05,0,1.0,1.0,0,0)"

    def tap(self, x, y):
        self.gesture += 1
        self._play([self._ptr(0, x, y), "UserWait(70)", self._ptr(1, x, y), "UserWait(30)"])

    def drag(self, x, y, dx, dy, ms):
        self.gesture += 1
        n = max(6, ms // 50)
        lines = [self._ptr(0, x, y), "UserWait(150)"]
        for i in range(1, n + 1):
            lines += [self._ptr(2, x + dx * i / n, y + dy * i / n), "UserWait(40)"]
        self._play(lines + ["UserWait(150)", self._ptr(1, x + dx, y + dy), "UserWait(30)"])

    def down(self, x, y):
        self.gesture += 1
        self._held = (x, y)
        self._play([self._ptr(0, x, y), "UserWait(30)"])

    def up(self):
        self._play([self._ptr(1, *self._held), "UserWait(30)"])


def tap(label, x, y, pause=PAUSE):
    TOUCHES.append((label, round(x), round(y), time.time()))
    TOUCH.tap(round(x), round(y))
    time.sleep(pause)


def drag(label, x, y, dx, dy, ms):
    TOUCHES.append((label, round(x), round(y), time.time()))
    TOUCH.drag(round(x), round(y), round(dx), round(dy), ms)
    time.sleep(0.4)


def remote(x, y):
    """Where a touch at x, y px on the phone's screen is on the peer's screen."""
    return ((x - IMG[0]) * PEER[0] / (IMG[2] - IMG[0]), (y - IMG[1]) * PEER[1] / (IMG[3] - IMG[1]))


def calibrate(w, h):
    """Picks the way to touch the screen that the remote page takes as one finger: a tap away from the
    mouse has to arrive on the peer as a left click at the place it was made. That tap is the control."""
    global TOUCH
    d, notes = DPR, []
    peer_buttons_up()
    for i, drv in enumerate((Evdev(w, h), Evdev(w, h), Evdev(w, h, mirrored=True), Monkey())):
        if not drv.ok():
            notes.append(f"{drv.name}: no touch screen device")
            continue
        TOUCH = drv
        x, y = IMG[0] + (40 + 45 * i) * d, IMG[1] + 40 * d
        want = remote(x, y)
        t = time.time()
        tap(f"control ({drv.name})", x, y, 1.6)
        got = [c for c in clicks() if c[0] >= t and c[1] == 1]
        near = [c for c in got if abs(c[2] - want[0]) <= 10 and abs(c[3] - want[1]) <= 10]
        if near:
            result("touch", f"{drv.name}")
            result("control_tap", f"arrived, at {near[0][2:]} on the peer; the tap was made at ({want[0]:.0f}, {want[1]:.0f}) "
                                  "of the remote screen")
            return True
        notes.append(f"{drv.name}: " + (f"a left click arrived at {got[0][2:]}, not at ({want[0]:.0f}, {want[1]:.0f})"
                                         if got else "no left click arrived"))
    with open(os.path.join(OUT, f"touchlog-{V}.txt"), "w") as f:
        f.write(run("adb", "logcat", "-d", "-t", "400").stdout.decode(errors="replace"))
    result("touch", "NO WAY found to make a one-finger tap: " + "; ".join(notes))
    result("control_tap", "DID NOT ARRIVE")
    return False


def events():
    """[(time, "press"|"release", button, x, y)] the peer recorded."""
    out = run("docker", "exec", "-u", "ubuntu", "srv", "cat", "/tmp/clicks.log").stdout.decode()
    rows = (line.split() for line in out.splitlines())
    return [(float(f[0]), f[1], int(f[2]), int(f[3]), int(f[4])) for f in rows if len(f) == 5]


def clicks():
    return [(e[0], e[2], e[3], e[4]) for e in events() if e[1] == "press"]


def arrivals():
    """[(label, x, y, (peer x, peer y) or None)] for every touch so far: the first left click the peer
    recorded between that touch and the next."""
    cl = clicks()
    out = []
    for i, (label, x, y, t) in enumerate(TOUCHES):
        end = TOUCHES[i + 1][3] if i + 1 < len(TOUCHES) else t + 30
        hit = [c for c in cl if t <= c[0] < end and c[1] == 1]
        out.append((label, x, y, hit[0][2:] if hit else None))
    return out


def clear_dots():
    run("docker", "exec", "-u", "ubuntu", "srv", "touch", "/tmp/clicks.log.clear")
    time.sleep(1.5)


def peer_buttons_up():
    """Lets go of the peer's mouse buttons. A button the session left down makes its X server drop the
    next press of that button, so the tap after it would look lost."""
    run("docker", "exec", "-u", "ubuntu", "srv", "env", "DISPLAY=:0", "xdotool", "mouseup", "1", "mouseup", "2",
        "mouseup", "3")
    time.sleep(0.5)


def strips(im):
    """Widths of the black strips at the left, right and top: SafeArea's padding or the letterbox."""
    px, (w, h) = im.load(), im.size

    def black(p):
        return max(p) <= 3

    y = h // 5
    left = next((x for x in range(w) if not black(px[x, y])), w)
    right = next((x for x in range(w) if not black(px[w - 1 - x, y])), w)
    x = w // 5
    top = next((y for y in range(h) if not black(px[x, y])), h)
    return left, right, top


def clip(box, im):
    w, h = im.size
    return max(0, int(box[0])), max(0, int(box[1])), min(w, int(box[2])), min(h, int(box[3]))


def image_rect(im):
    """Bbox of the remote image, which is clicks.py's background colour."""
    m = None
    for ch, want in zip(im.split(), BLUE):
        n = ch.point(lambda v, want=want: 255 if abs(v - want) <= 25 else 0)
        m = n if m is None else ImageChops.multiply(m, n)
    return m.filter(ImageFilter.MinFilter(3)).getbbox()


def blob(im, box):
    """Bbox of what differs from the remote background (the most frequent colour) inside box."""
    box = clip(box, im)
    crop = im.crop(box)
    bg = max(crop.getcolors(crop.size[0] * crop.size[1]))[1]
    r, g, b = ImageChops.difference(crop, Image.new("RGB", crop.size, bg)).split()
    m = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 48 else 0)
    bb = m.filter(ImageFilter.MinFilter(3)).getbbox()
    return None if bb is None else (bb[0] + box[0], bb[1] + box[1], bb[2] + box[0], bb[3] + box[1])


def disc(im, box):
    """(x, y, width dp, height dp) of the close button, an opaque Colors.grey disc, inside box."""
    box = clip(box, im)
    crop = im.crop(box)

    def near(ch):
        return ch.point(lambda v: 255 if abs(v - GREY) <= 6 else 0)

    r, g, b = crop.split()
    m = ImageChops.multiply(ImageChops.multiply(near(r), near(g)), near(b))
    dens = m.filter(ImageFilter.BoxBlur(max(2, round(5 * DPR))))
    top = dens.getextrema()[1]
    if top < 110:
        return None
    bb = dens.point(lambda v: 255 if v >= top - 6 else 0).getbbox()
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    r_ = round(11 * DPR)
    win = clip((cx - r_, cy - r_, cx + r_, cy + r_), crop)
    bb = m.crop(win).getbbox()
    return (box[0] + win[0] + (bb[0] + bb[2]) / 2, box[1] + win[1] + (bb[1] + bb[3]) / 2,
            (bb[2] - bb[0]) / DPR, (bb[3] - bb[1]) / DPR)


def frange(a, b, step):
    out = []
    while a <= b + 1e-6:
        out.append(a)
        a += step
    return out


def draw_map(base, body, pts, name):
    """pts: [(x px, y px, arrived)]; body: the place the big mouse's body left, px."""
    im = base.copy()
    d = ImageDraw.Draw(im)
    d.rectangle(body, outline=(255, 255, 255), width=3)
    r = round(3.4 * DPR)
    for x, y, ok in pts:
        if ok:
            d.ellipse((x - r, y - r, x + r, y + r), fill=(0, 200, 70), outline=(0, 0, 0))
        else:
            d.ellipse((x - r, y - r, x + r, y + r), fill=(230, 30, 30), outline=(255, 255, 255))
            d.line((x - r, y - r, x + r, y + r), fill=(255, 255, 255), width=3)
            d.line((x - r, y + r, x + r, y - r), fill=(255, 255, 255), width=3)
    im.save(os.path.join(OUT, "shots", f"{V}-{name}.png"))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    m = round(40 * DPR)
    im.crop(clip((min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m), im)).save(
        os.path.join(OUT, "shots", f"{V}-{name}-crop.png"))


def expand(label, x, y):
    """Where the close button of the big mouse is, near the place x, y it had last; taps the small mouse first."""
    d = DPR
    box = (x - 60 * d, y - 60 * d, x + 60 * d, y + 60 * d)
    c = disc(shot(f"{label}-0"), box)
    if c is None:
        tap(label, x - 7 * d, y + 23.7 * d, 0.5)
        c = disc(shot(f"{label}-1"), box)
    return c


def pointer():
    out = run("docker", "exec", "-u", "ubuntu", "srv", "env", "DISPLAY=:0", "xdotool", "getmouselocation").stdout.decode()
    m = re.search(r"x:(\d+) y:(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def extras(x4, y4):
    """x4, y4: where the close button was when the mouse last shrank; the small mouse is 7 dp left of and
    23.7 dp below that point."""
    d = DPR
    if x4 is None:
        return
    # C. A canvas tap where the small mouse is about to appear (right of the big body, below the close
    # button), then the close button within the 300 ms the canvas waits for a double tap.
    c = expand("s11-before-race", x4, y4)
    if c is None:
        return result("race", "close button NOT FOUND, not run")
    x5, y5 = c[0], c[1]
    spot = (round(x5 - 2 * d), round(y5 + 26 * d))
    TOUCHES.append(("race", *spot, time.time()))
    t0 = time.time()
    TOUCH.two_taps(spot, (round(x5), round(y5)))
    time.sleep(1.5)
    ev = [(e[1], e[2], e[3:]) for e in events() if e[0] >= t0 and e[1] == "press"]
    want = remote(*spot)
    small = disc(shot("s12-after-race"), (x5 - 60 * d, y5 - 60 * d, x5 + 60 * d, y5 + 60 * d)) is None
    result("race", f"tap at {tuple(round(v) for v in want)} of the remote screen, then the close button: "
                   f"{'arrived ' + str(ev) if ev else 'LOST'}; mouse shrank: {'yes' if small else 'no'}")

    # D. The wheel: from its up arrow a quarter turn around the middle of the body.
    c = expand("s13-before-wheel", x5, y5)
    if c is None:
        return result("wheel", "close button NOT FOUND, not run")
    x5, y5 = c[0], c[1]
    mx, my, r = x5 - 49 * d, y5 + 69 * d, 51 * d
    pts = [(mx + r * math.cos(math.radians(a)), my + r * math.sin(math.radians(a))) for a in range(-90, 1, 5)]
    TOUCHES.append(("wheel", *(round(v) for v in pts[0]), time.time()))
    t0 = time.time()
    TOUCH.path(pts)
    shot("s14-wheel")
    TOUCH.up()
    time.sleep(1)
    ev = [e[2] for e in events() if e[0] >= t0 and e[1] == "press"]
    result("wheel", f"a quarter turn sent {len(ev)} wheel steps, buttons {sorted(set(ev))}")
    t0 = time.time()
    tap("after-wheel", x5 - 9 * d + 80 * d, y5 + 69 * d, 1.2)
    ev = [e for e in events() if e[0] >= t0 and e[1] == "press" and e[2] == 1]
    result("after_wheel", f"a canvas tap 80 dp right of the mouse {'arrived' if ev else 'LOST'}")

    # A. A virtual mouse button held without moving for longer than the 7 s after which the mouse shrinks.
    c = expand("s15-before-hold", x5, y5)
    if c is None:
        return result("held_button", "close button NOT FOUND, not run")
    x5, y5 = c[0], c[1]
    box = (x5 - 60 * d, y5 - 60 * d, x5 + 60 * d, y5 + 60 * d)
    lx, ly = round(x5 - 75 * d), round(y5 + 36 * d)
    TOUCHES.append(("hold-left", lx, ly, time.time()))
    t0 = time.time()
    TOUCH.down(lx, ly)
    time.sleep(9.5)
    shrank = disc(shot("s16-held-9s"), box) is None
    TOUCH.up()
    time.sleep(1)
    ev = [e for e in events() if e[0] >= t0]
    result("held_button", f"left button held 11 s without moving: mouse shrank under the finger: {'yes' if shrank else 'no'}; "
                          f"the peer had {[(e[1], round(e[0] - t0, 1)) for e in ev]}")
    peer_buttons_up()
    time.sleep(8)
    result("after_hold", f"9 s after the finger was lifted the mouse is {'small' if disc(shot('s17-after-hold'), box) is None else 'STILL BIG'}")

    # B. The big mouse dragged to the right edge and held there, then left alone until it shrinks.
    TOUCHES.append(("after-hold", 0, 0, time.time()))
    c = expand("s18-before-edge", x5, y5)
    if c is None:
        return result("right_edge", "close button NOT FOUND, not run")
    im = shot("s18-size")
    w, h = im.size
    sx, sy = c[0] - 49 * d, c[1] + 97 * d
    TOUCHES.append(("drag-to-edge", round(sx), round(sy), time.time()))
    TOUCH.path([(sx + (w - 4 - sx) * i / 40, sy) for i in range(41)])
    # The finger can go no further than the screen's edge: more of the way comes from a second drag.
    time.sleep(0.3)
    TOUCH.up()
    c2 = disc(shot("s19-first-drag"), (0, c[1] - 60 * d, w, c[1] + 160 * d))
    gx = (c2[0] - 49 * d) if c2 else w - 30 * d
    TOUCHES.append(("drag-to-edge-2", round(gx), round(sy), time.time()))
    TOUCH.path([(gx + (w - 4 - gx) * i / 40, sy) for i in range(41)])
    time.sleep(4)
    at = pointer()
    im = shot("s20-big-at-edge")
    TOUCH.up()
    band = (0, c[1] - 60 * d, w, c[1] + 160 * d)
    e = disc(im, band)
    low = min(c[1] + 150 * d, h - 72 * d)  # above the round button in the corner
    result("right_edge_big", f"close button {'visible at x=%.1fdp' % (e[0] / d) if e else 'NOT VISIBLE'} (screen {w / d:.1f}dp wide); "
                             f"after 4 s there the peer's pointer is at {at} of {PEER}")
    time.sleep(9.5)
    im = shot("s21-small-at-edge")
    bb = blob(im, (w - 80 * d, c[1] - 30 * d, w, low))
    result("right_edge_small", f"after it shrank by itself: {'small mouse at x %.1f..%.1fdp' % (bb[0] / d, bb[2] / d) if bb else 'NO MOUSE ON SCREEN'}")


def main():
    d = DPR
    os.makedirs(os.path.join(OUT, "shots"), exist_ok=True)
    im = shot("s0-landscape")
    w, h = im.size
    left, right, top = strips(im)
    cx, cy = w / 2, h / 2
    result("screen", f"{w}x{h}px, black strips left={left / d:.1f}dp right={right / d:.1f}dp top={top / d:.1f}dp")

    img = image_rect(im)
    if img is None:
        result("remote_image", "NOT FOUND")
        return 1
    result("remote_image", f"x {img[0] / d:.1f}..{img[2] / d:.1f} y {img[1] / d:.1f}..{img[3] / d:.1f}dp")
    global IMG
    IMG = img

    # 1. control: also takes the remote cursor out of the way
    if not calibrate(w, h):
        return 3

    # 2. find the mouse; expand it when it is shrunk; drag it
    mid = (max(cx - 170 * d, img[0] + 70 * d), max(top + 6 * d, img[1] + 4 * d),
           min(cx + 215 * d, img[2] - 4 * d), min(h - 6 * d, img[3] - 4 * d))
    im = shot("s1-start")
    bb = blob(im, mid)
    if bb is None:
        result("mouse", "NOT FOUND")
        return 1
    bw, bh = (bb[2] - bb[0]) / d, (bb[3] - bb[1]) / d
    result("mouse_at_start", f"{bw:.1f}x{bh:.1f}dp at x {bb[0] / d:.1f}..{bb[2] / d:.1f} y {bb[1] / d:.1f}..{bb[3] / d:.1f}dp")
    if bw < 60:
        tap("expand", (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, 0.5)
    im = shot("s2-expanded")
    c = disc(im, mid)
    if c is None:
        result("close_button", "NOT FOUND after expanding")
        return 1
    x1, y1 = c[0], c[1]
    result("expanded", f"close button at ({x1 / d:.1f},{y1 / d:.1f})dp, disc {c[2]:.1f}x{c[3]:.1f}dp")
    dx, dy = 50 * d, 24 * d
    drag("drag-big", x1 - 49 * d, y1 + 97 * d, dx, dy, 700)
    c = disc(shot("s2b-dragged"), mid)
    if c is None:
        result("after_drag", "close button NOT FOUND after the drag")
        return 1
    x2, y2 = c[0], c[1]
    result("after_drag", f"the finger moved by ({dx / d:.0f},{dy / d:.0f})dp, the mouse by "
                         f"({(x2 - x1) / d:.1f},{(y2 - y1) / d:.1f})dp: close button at ({x2 / d:.1f},{y2 / d:.1f})dp")

    # 3. right of the big mouse, at the height of the middle of its body
    for off in (12, 30, 80):
        tap(f"beside {off}", x2 - 9 * d + off * d, y2 + 69 * d)
    im = shot("s3-beside-tapped")
    c = disc(im, mid)
    if c is None:
        result("beside", "the mouse shrank before the taps beside it were done")
    body = (x2 - 89 * d, y2 + 9 * d, x2 - 9 * d, y2 + 129 * d)

    # 4. shrink it, move the small mouse away
    if c is not None:
        tap("close", x2, y2, 0.8)
    clear_dots()
    im = shot("s4-shrunk")
    if disc(im, mid) is not None:
        result("shrunk", "NO, the close button is still there")
        return 1
    sb = blob(im, (x2 - 30 * d, y2 - 4 * d, x2 + 16 * d, y2 + 52 * d))
    if sb is None:
        mx, my = x2 - 7 * d, y2 + 23.7 * d
        result("shrunk", "yes; small mouse not located, using the layout")
    else:
        mx, my = (sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2
        result("shrunk", f"yes; small mouse {(sb[2] - sb[0]) / d:.1f}x{(sb[3] - sb[1]) / d:.1f}dp, centre "
                         f"({mx / d:.1f},{my / d:.1f})dp, the layout says ({(x2 - 7 * d) / d:.1f},{(y2 + 23.7 * d) / d:.1f})dp")
    drag("drag-small", mx, my, -230 * d, -75 * d, 900)
    base = shot("s5-small-moved")

    # 5. the grid over the place the big mouse left, in dp from the top left corner of its body
    inset = left / d
    xs = frange(-30, 80 + inset + 30, 20)
    ys = frange(-30, 150, 20)
    for gy in ys:
        for gx in xs:
            tap(f"grid {gx:.0f} {gy:.0f}", body[0] + gx * d, body[1] + gy * d)
    shot("s6-grid-tapped")
    grid = [a for a in arrivals() if a[0].startswith("grid ")]
    draw_map(base, body, [(a[1], a[2], a[3] is not None) for a in grid], "map")
    lost = [tuple(float(v) for v in a[0].split()[1:]) for a in grid if a[3] is None]
    lines = ["      " + "".join(f"{gx:5.0f}" for gx in xs)]
    for gy in ys:
        row = "".join("    o" if (gx, gy) not in lost else "    X" for gx in xs)
        lines.append(f"{gy:5.0f} {row}")
    with open(os.path.join(OUT, f"grid-{V}.txt"), "w") as f:
        f.write("o = the tap arrived on the peer, X = it did not; dp from the top left corner of the place\n"
                "the big mouse's body left (80 x 120)\n" + "\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)
    if lost:
        lx, ly = [p[0] for p in lost], [p[1] for p in lost]
        inside = [(gx, gy) for gx in xs for gy in ys if min(lx) <= gx <= max(lx) and min(ly) <= gy <= max(ly)]
        result("grid", f"{len(grid)} taps, {len(grid) - len(lost)} arrived, {len(lost)} did not: x {min(lx):.0f}..{max(lx):.0f}, "
                       f"y {min(ly):.0f}..{max(ly):.0f} dp from the corner of the body's old place "
                       f"({'every' if len(inside) == len(lost) else 'not every'} tap in that rectangle)")
    else:
        result("grid", f"{len(grid)} taps, all arrived")

    # 6. shrinking by itself
    x4 = y4 = None
    tx, ty = mx - 230 * d, my - 75 * d
    sb = blob(shot("s7-before-second"), (tx - 50 * d, ty - 50 * d, tx + 75 * d, ty + 60 * d))
    if sb is None:
        result("second", "small mouse NOT FOUND where it was dragged")
    else:
        sx, sy = (sb[0] + sb[2]) / 2, (sb[1] + sb[3]) / 2
        tap("expand-2", sx, sy, 0.5)
        c = disc(shot("s8-expanded-again"), (sx - 60 * d, sy - 90 * d, sx + 70 * d, sy + 60 * d))
        if c is None:
            result("second", "close button NOT FOUND after expanding again")
        else:
            x3, y3 = c[0], c[1]
            drag("drag-big-2", x3 - 49 * d, y3 + 97 * d, 0, 36 * d, 600)
            c = disc(shot("s8b-dragged-again"), (x3 - 60 * d, y3 - 60 * d, x3 + 60 * d, y3 + 100 * d))
            x4, y4 = (c[0], c[1]) if c else (x3, y3 + 36 * d)
            time.sleep(9.5)
            im = shot("s9-shrunk-by-itself")
            alone = disc(im, (x4 - 60 * d, y4 - 60 * d, x4 + 60 * d, y4 + 60 * d)) is None
            offs = (-79, -59, -39, -19, 1, 21, 41, 61)
            for off in offs:
                tap(f"row {off}", x4 + off * d, y4 + 90 * d)
            shot("s10-row-tapped")
            row = [a for a in arrivals() if a[0].startswith("row ")]
            result("shrunk_by_itself", f"{'yes' if alone else 'NO'}; taps across the body's old place (it spans -89..-9 dp "
                                       "from the close button): "
                                       + " ".join(f"{a[0].split()[1]}:{'arrived' if a[3] else 'LOST'}" for a in row))

    arr = arrivals()
    canvas = [a for a in arr if a[0].split()[0] in ("beside", "grid", "row") and a[3]]
    off = [a for a in canvas if max(abs(a[3][0] - remote(a[1], a[2])[0]), abs(a[3][1] - remote(a[1], a[2])[1])) > 10]
    with open(os.path.join(OUT, f"touches-{V}.tsv"), "w") as f:
        f.write("label\tx_px\ty_px\tpeer_x\tpeer_y\texpected_peer_x\texpected_peer_y\n")
        for label, x, y, got in arr:
            want = remote(x, y)
            f.write(f"{label}\t{x}\t{y}\t{got[0] if got else ''}\t{got[1] if got else ''}\t{want[0]:.0f}\t{want[1]:.0f}\n")
    beside = [a for a in arr if a[0].startswith("beside ")]
    result("beside_big_mouse", "taps right of the body's edge by dp: "
           + " ".join(f"{a[0].split()[1]}:{'arrived' if a[3] else 'LOST'}" for a in beside))
    result("click_places", f"{len(canvas)} taps on the canvas arrived, {len(canvas) - len(off)} of them within 10 px of the "
                           "place tapped" + ("; off: " + ", ".join(f"{a[0]} at {a[3]}" for a in off[:6]) if off else ""))
    try:
        extras(x4, y4)
    except Exception:
        traceback.print_exc()
        result("extras", "FAILED with an exception")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        traceback.print_exc()
        result("scenario", "FAILED with an exception")
        rc = 1
    sys.exit(rc)
