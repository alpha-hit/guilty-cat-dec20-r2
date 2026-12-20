#!/usr/bin/env python3
"""Innocent Pose, Guilty Paw.

A wordless cartoon rendered from scratch with the Python standard library.
One paw is raised in surrender; the other is still frozen on the tipped
coffee mug.  The program writes a single 1024x1024 PNG to the output
directory named by MAKEFUN_OUTPUT_DIR (falling back to /output).
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024
SS = 2  # supersampling factor, box-downsampled for smooth edges

# Palette -----------------------------------------------------------------
WALL_TOP = (18, 74, 84)
WALL_BOT = (13, 52, 64)
SPOT = (238, 216, 164)
SPOT_IN = (246, 230, 188)
TABLE = (176, 106, 53)
TABLE_DARK = (124, 69, 34)
TABLE_LINE = (140, 82, 40)
OUTLINE = (56, 34, 22)
FUR = (245, 155, 53)
FUR_DARK = (201, 106, 27)
FUR_LIGHT = (255, 184, 92)
CREAM = (255, 241, 214)
PINK = (242, 139, 168)
NOSE = (217, 95, 118)
WHITE = (255, 255, 252)
BLACK = (34, 24, 20)
MUG = (217, 58, 58)
MUG_DARK = (168, 38, 42)
MUG_LIGHT = (240, 102, 92)
COFFEE = (74, 42, 22)
COFFEE_LIGHT = (138, 90, 51)
SWEAT = (159, 216, 232)
FRAME = (90, 58, 34)
FRAME_IN = (214, 232, 222)


class Canvas:
    """Tiny scanline rasteriser on a supersampled RGB buffer."""

    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.buf = bytearray(self.w * self.h * 3)

    def span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        row = y * self.w * 3
        chunk = bytes(color) * (x1 - x0 + 1)
        self.buf[row + x0 * 3: row + (x1 + 1) * 3] = chunk

    def polygon(self, pts, color):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        y_lo = max(0, int(math.floor(min(ys))))
        y_hi = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y_lo, y_hi + 1):
            cy = y + 0.5
            nodes = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    nodes.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, nodes[i], nodes[i + 1], color)

    def polyline(self, pts, width, color):
        """Thick stroke with round joints and caps."""
        r = width / 2.0
        for i in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / length * r, dx / length * r
            self.polygon(
                [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                 (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
        for x, y in pts:
            self.ellipse(x, y, r, r, color)

    def ellipse_pts(self, cx, cy, rx, ry, rot=0.0, seg=72):
        ca, sa = math.cos(rot), math.sin(rot)
        pts = []
        for i in range(seg):
            t = 2.0 * math.pi * i / seg
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
        return pts

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, outline=None, ow=7):
        pts = self.ellipse_pts(cx, cy, rx, ry, rot)
        self.polygon(pts, color)
        if outline is not None:
            self.polyline(pts + [pts[0]], ow, outline)

    def shape(self, pts, color, outline=None, ow=7):
        self.polygon(pts, color)
        if outline is not None:
            self.polyline(list(pts) + [pts[0]], ow, outline)

    def stroke(self, pts, width, color, outline=None, ow=7):
        if outline is not None:
            self.polyline(pts, width + 2 * ow, outline)
        self.polyline(pts, width, color)

    def blob(self, cx, cy, rx, ry, wobbles, color, outline=None, ow=6):
        """Organic puddle / splash outline from radial wobbles."""
        pts = []
        seg = 72
        for i in range(seg):
            t = 2.0 * math.pi * i / seg
            f = 1.0
            for k, amp, phase in wobbles:
                f += amp * math.sin(k * t + phase)
            pts.append((cx + rx * f * math.cos(t), cy + ry * f * math.sin(t)))
        self.shape(pts, color, outline, ow)

    def downsample(self):
        out = bytearray(W * H * 3)
        sw = self.w
        for y in range(H):
            src0 = (2 * y) * sw * 3
            src1 = (2 * y + 1) * sw * 3
            dst = y * W * 3
            for x in range(W):
                a = src0 + 6 * x
                b = src1 + 6 * x
                o = dst + 3 * x
                out[o] = (self.buf[a] + self.buf[a + 3] +
                          self.buf[b] + self.buf[b + 3]) >> 2
                out[o + 1] = (self.buf[a + 1] + self.buf[a + 4] +
                              self.buf[b + 1] + self.buf[b + 4]) >> 2
                out[o + 2] = (self.buf[a + 2] + self.buf[a + 5] +
                              self.buf[b + 2] + self.buf[b + 5]) >> 2
        return bytes(out)


def bezier(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        x = (u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
             3 * u * t * t * p2[0] + t ** 3 * p3[0])
        y = (u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
             3 * u * t * t * p2[1] + t ** 3 * p3[1])
        pts.append((x, y))
    return pts


def arc(cx, cy, rx, ry, a0, a1, n=30):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]



def draw():
    cv = Canvas()

    # Wall: vertical gradient, then a warm spotlight behind the suspect.
    for y in range(H):
        t = y / H
        color = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                      for i in range(3))
        cv.polygon([(0, y), (W, y), (W, y + 1), (0, y + 1)], color)
    cv.ellipse(455, 465, 445, 450, SPOT)
    cv.ellipse(455, 465, 385, 392, SPOT_IN)

    # A crooked picture frame, knocked askew by the same incident.
    frame = [(812, 78), (972, 118), (940, 268), (782, 228)]
    cv.shape(frame, FRAME, OUTLINE, 6)
    inner = [(830, 104), (946, 134), (922, 242), (806, 212)]
    cv.shape(inner, FRAME_IN)
    fish = [(838, 178), (880, 148), (918, 176), (880, 204)]
    cv.shape(fish, (70, 140, 150))
    cv.shape([(838, 178), (816, 156), (820, 200)], (70, 140, 150))
    cv.ellipse(902, 172, 6, 6, WHITE)

    # Tabletop and its front edge.
    cv.shape([(0, 712), (W, 664), (W, H), (0, H)], TABLE)
    cv.shape([(0, 952), (W, 928), (W, H), (0, H)], TABLE_DARK)
    cv.stroke([(0, 952), (W, 928)], 7, OUTLINE)
    cv.stroke([(0, 712), (W, 664)], 7, OUTLINE)
    for x0, y0, x1, y1 in [(40, 800, 420, 782), (90, 880, 520, 856),
                           (600, 724, 980, 706)]:
        cv.stroke([(x0, y0), (x1, y1)], 5, TABLE_LINE)

    # The coffee flood, spreading from the mug toward the viewer.
    cv.blob(822, 912, 252, 84,
            [(3, 0.10, 0.6), (5, 0.06, 2.1), (2, 0.08, 4.0)],
            COFFEE, OUTLINE, 6)
    cv.blob(786, 894, 142, 38, [(3, 0.12, 1.2)], COFFEE_LIGHT)
    cv.ellipse(704, 884, 52, 13, (190, 140, 92), rot=-0.08)
    cv.ellipse(922, 934, 62, 14, (190, 140, 92), rot=0.05)
    # Drips running over the table's front edge.
    for dx, length in [(700, 46), (884, 62), (972, 38)]:
        cv.stroke([(dx, 940), (dx, 940 + length)], 17, COFFEE)
        cv.ellipse(dx, 946 + length, 13, 16, COFFEE)

    # Tail: curled up the left side, tip flicking away from the evidence.
    tail = bezier((225, 830), (66, 860), (52, 700), (128, 612), 36)
    cv.stroke(tail, 68, FUR, OUTLINE, 7)
    for tx, ty in [(92, 790), (76, 712)]:
        cv.stroke([(tx - 26, ty), (tx + 30, ty - 12)], 16, FUR_DARK)
    cv.ellipse(134, 602, 42, 34, FUR_LIGHT, rot=-0.5, outline=OUTLINE, ow=6)

    # Body: big haunches, upright chest, cream belly.
    cv.ellipse(415, 765, 305, 252, FUR, outline=OUTLINE, ow=8)
    cv.ellipse(430, 650, 218, 268, FUR)
    cv.stroke(arc(430, 650, 218, 268, math.pi * 0.95, math.pi * 1.62),
              8, OUTLINE)
    cv.stroke(arc(430, 650, 218, 268, -math.pi * 0.42, math.pi * 0.05),
              8, OUTLINE)
    cv.ellipse(432, 730, 142, 198, CREAM)
    for sx, sy, ex, ey in [(205, 690, 285, 712), (195, 775, 282, 788),
                           (650, 700, 578, 720)]:
        cv.stroke(bezier((sx, sy), ((sx + ex) / 2, sy - 16),
                         ((sx + ex) / 2, ey + 16), (ex, ey), 16),
                  19, FUR_DARK)
    # A coffee splash worn like a medal on the chest.
    cv.blob(505, 668, 40, 48, [(3, 0.22, 0.4), (5, 0.12, 2.0)], COFFEE)
    cv.ellipse(478, 724, 11, 15, COFFEE)
    cv.ellipse(532, 730, 8, 12, COFFEE)

    # Hind paws planted primly at the front.
    for px in (282, 572):
        cv.ellipse(px, 948, 124, 56, FUR_LIGHT, outline=OUTLINE, ow=7)
        for tx in (-42, 0, 42):
            cv.stroke([(px + tx, 916), (px + tx, 946)], 6, OUTLINE)

    # Raised left paw: the universal sign for "who, me?".
    cv.stroke(bezier((300, 640), (198, 578), (132, 502), (122, 430), 24),
              96, FUR, OUTLINE, 7)
    cv.stroke([(186, 540), (244, 574)], 17, FUR_DARK)
    cv.ellipse(118, 374, 80, 94, FUR_LIGHT, rot=-0.18,
               outline=OUTLINE, ow=7)
    cv.ellipse(118, 398, 34, 28, PINK, rot=-0.18)
    for dx, dy in [(-46, -34), (-16, -52), (16, -52), (46, -34)]:
        cv.ellipse(118 + dx, 374 + dy, 15, 19, PINK, rot=-0.18)

    # Right arm reaching out to the mug (paw itself drawn over the mug).
    cv.stroke(bezier((585, 655), (670, 680), (720, 700), (762, 712), 24),
              92, FUR, OUTLINE, 7)
    cv.stroke([(655, 648), (672, 712)], 17, FUR_DARK)

    # Flattened ears, stuck straight out sideways in alarm.
    cv.shape([(258, 218), (74, 292), (196, 372), (300, 330)], FUR,
             OUTLINE, 8)
    cv.shape([(232, 258), (126, 296), (208, 336)], PINK)
    cv.shape([(604, 212), (786, 282), (666, 368), (562, 326)], FUR,
             OUTLINE, 8)
    cv.shape([(630, 252), (736, 288), (654, 334)], PINK)

    # Head, filling the frame.
    cv.ellipse(432, 352, 248, 218, FUR, outline=OUTLINE, ow=8)
    for sx in (352, 432, 512):
        cv.stroke(bezier((sx, 152), (sx - 8, 196), (sx + 8, 222),
                         (sx, 252), 14), 20, FUR_DARK)
    for sx, sy, ex, ey in [(196, 392, 272, 404), (204, 452, 276, 452),
                           (668, 392, 592, 404), (660, 452, 588, 452)]:
        cv.stroke([(sx, sy), (ex, ey)], 16, FUR_DARK)
    # One incriminating coffee blob on the forehead.
    cv.blob(548, 196, 30, 36, [(3, 0.25, 1.0)], COFFEE)
    cv.ellipse(580, 238, 9, 13, COFFEE)

    # Worried raised brows.
    cv.stroke(bezier((282, 262), (330, 228), (392, 226), (424, 254), 18),
              13, OUTLINE)
    cv.stroke(bezier((452, 254), (492, 224), (556, 228), (592, 262), 18),
              13, OUTLINE)

    # Huge eyes, pupils slid sideways toward the mug.
    for ex in (352, 512):
        cv.ellipse(ex, 352, 64, 80, WHITE, outline=OUTLINE, ow=7)
        cv.ellipse(ex + 30, 344, 31, 44, BLACK)
        cv.ellipse(ex + 40, 326, 11, 14, WHITE)
        cv.ellipse(ex + 18, 362, 6, 8, WHITE)

    # Muzzle, nose, and a tiny caught-in-the-act mouth.
    cv.ellipse(432, 462, 128, 82, CREAM)
    cv.shape([(404, 430), (460, 430), (432, 462)], NOSE, OUTLINE, 5)
    cv.stroke([(432, 462), (432, 484)], 6, OUTLINE)
    cv.ellipse(470, 508, 23, 29, (92, 38, 34), outline=OUTLINE, ow=5)
    cv.ellipse(470, 522, 15, 12, PINK)
    cv.stroke(bezier((432, 484), (412, 502), (392, 504), (378, 492), 14),
              6, OUTLINE)
    # Whiskers, bristling.
    for sx, sy, ex, ey in [(322, 452, 196, 428), (320, 478, 200, 486),
                           (330, 502, 222, 540), (542, 452, 668, 428),
                           (544, 478, 664, 486), (534, 502, 642, 540)]:
        cv.stroke([(sx, sy), (ex, ey)], 5, (120, 92, 70))

    # Sweat drops flying off the guilty head.
    for dx, dy, s in [(176, 238, 1.0), (700, 226, 1.15), (742, 330, 0.8)]:
        drop = [(dx, dy - 34 * s), (dx + 20 * s, dy + 8 * s),
                (dx + 12 * s, dy + 30 * s), (dx - 12 * s, dy + 30 * s),
                (dx - 20 * s, dy + 8 * s)]
        cv.shape(drop, SWEAT, OUTLINE, 5)
        cv.ellipse(dx - 6 * s, dy + 12 * s, 5 * s, 9 * s, WHITE)

    # The mug, on its side, handle kicked up in the air.
    cv.stroke(bezier((738, 676), (742, 548), (842, 500), (886, 640), 30),
              44, MUG, OUTLINE, 7)
    cv.shape([(704, 658), (878, 644), (878, 886), (704, 872)], MUG)
    cv.stroke([(704, 658), (878, 644)], 8, OUTLINE)
    cv.stroke([(704, 872), (878, 886)], 8, OUTLINE)
    cv.shape([(704, 800), (878, 812), (878, 886), (704, 872)], MUG_DARK)
    cv.shape([(724, 664), (786, 660), (786, 866), (724, 868)], MUG_LIGHT)
    cv.shape([(808, 652), (844, 650), (844, 882), (808, 880)], CREAM)
    cv.ellipse(704, 765, 56, 107, MUG_DARK, outline=OUTLINE, ow=8)
    cv.ellipse(704, 765, 34, 80, MUG)
    # Rim and the last of the coffee inside.
    cv.ellipse(880, 765, 80, 121, CREAM, outline=OUTLINE, ow=8)
    cv.ellipse(880, 765, 60, 99, COFFEE)
    cv.ellipse(862, 712, 26, 42, COFFEE_LIGHT, rot=0.25)
    # Coffee pouring from the mouth into the flood.
    cv.stroke(bezier((918, 842), (946, 884), (940, 912), (916, 938), 20),
              30, COFFEE)
    cv.ellipse(912, 944, 30, 13, COFFEE_LIGHT)

    # Steam curls still rising from the spill.
    for sx in (922, 962):
        cv.stroke(bezier((sx, 612), (sx - 32, 552), (sx + 28, 502),
                         (sx - 8, 438), 26), 13, (245, 248, 244))

    # The guilty paw, still pressed on top of the mug.
    cv.ellipse(756, 668, 82, 52, FUR_LIGHT, rot=0.10,
               outline=OUTLINE, ow=7)
    for tx in (-44, -15, 15, 44):
        cv.stroke([(756 + tx, 700), (756 + tx + 6, 726)], 6, OUTLINE)
    # A coffee drip falling from that paw: case closed.
    cv.stroke([(812, 700), (812, 736)], 13, COFFEE)
    cv.ellipse(812, 748, 12, 16, COFFEE)

    # Splash droplets and a trail of coffee pawprints to the suspect.
    for dx, dy, r in [(646, 884, 13), (1010, 884, 11), (966, 828, 9),
                      (676, 812, 9), (622, 936, 10)]:
        cv.ellipse(dx, dy, r, r * 0.8, COFFEE)
    # (The splash and the drip from the paw tell the trail story.)

    return cv.downsample()


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), draw())


if __name__ == "__main__":
    main()
