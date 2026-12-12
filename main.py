#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A stdlib-only PNG painter. It draws the inside of a glowing fridge at
3:00 a.m.: a cake with one slice secretly missing, a crumb trail across
the shelf, and a pickle caught red-handed with pink frosting on its
mouth and a fork in its hand, while the milk stands guard above and
the eggs sleep through it all.

Writes $MAKEFUN_OUTPUT_DIR/entry.png (default /output/entry.png),
1024x1024, deterministic, no third-party imports (no PIL).
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024
SS = 2  # supersampling factor for anti-aliased edges


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


INK = C("#23283d")        # thick cartoon outline
NIGHT = C("#10162e")
NIGHT2 = C("#1b2447")
FRAME = C("#7fb3b0")
FRAME_D = C("#4d7d7f")
GLOW_T = C("#fff6d8")
GLOW_B = C("#cfe8e2")
SHELF = C("#9fc6c2")
PINK = C("#ff8fab")
PINK_D = C("#e75480")
CREAM = C("#fff1d6")
CHOCO = C("#6b3a2a")
RED = C("#e63946")
GREEN = C("#58a65c")
GREEN_D = C("#2f6b3a")
GREEN_L = C("#9ed08a")
YELLOW = C("#ffd166")
ORANGE = C("#f4842c")
WHITE = C("#ffffff")
MILK_BLUE = C("#4a90d9")


class Canvas:
    def __init__(self):
        self.w, self.h = W * SS, H * SS
        self.px = bytearray(self.w * self.h * 3)

    def blend(self, x, y, col, a=1.0):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            if a >= 1.0:
                self.px[i], self.px[i + 1], self.px[i + 2] = col
            elif a > 0.0:
                b = 1.0 - a
                self.px[i] = int(self.px[i] * b + col[0] * a)
                self.px[i + 1] = int(self.px[i + 1] * b + col[1] * a)
                self.px[i + 2] = int(self.px[i + 2] * b + col[2] * a)

    def vgrad(self, x0, y0, x1, y1, top, bot):
        x0, y0, x1, y1 = [int(v * SS) for v in (x0, y0, x1, y1)]
        span = max(1, y1 - y0)
        for y in range(max(0, y0), min(self.h, y1)):
            t = (y - y0) / span
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            row = bytes(col) * (min(self.w, x1) - max(0, x0))
            i = (y * self.w + max(0, x0)) * 3
            self.px[i:i + len(row)] = row

    def rect(self, x0, y0, x1, y1, col, a=1.0):
        x0, y0, x1, y1 = [int(round(v * SS)) for v in (x0, y0, x1, y1)]
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                self.blend(x, y, col, a)

    def rrect(self, x0, y0, x1, y1, r, col, a=1.0):
        # rounded rect via signed distance to the inner box
        for yy in range(int(y0 * SS), int(y1 * SS)):
            y = yy / SS
            cy = min(max(y, y0 + r), y1 - r)
            for xx in range(int(x0 * SS), int(x1 * SS)):
                x = xx / SS
                cx = min(max(x, x0 + r), x1 - r)
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    self.blend(xx, yy, col, a)

    def ellipse(self, cx, cy, rx, ry, col, a=1.0):
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            y = yy / SS
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            for xx in range(int((cx - dx) * SS), int((cx + dx) * SS) + 1):
                self.blend(xx, yy, col, a)

    def circle(self, cx, cy, r, col, a=1.0):
        self.ellipse(cx, cy, r, r, col, a)

    def ring(self, cx, cy, rx, ry, thick, col, a=1.0):
        self.ellipse(cx, cy, rx, ry, col, a)
        # caller redraws the middle; used only where that is wanted

    def poly(self, pts, col, a=1.0):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        n = len(pts)
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for k in range(0, len(nodes) - 1, 2):
                for xx in range(int(nodes[k] * SS), int(nodes[k + 1] * SS) + 1):
                    self.blend(xx, yy, col, a)

    def line(self, x1, y1, x2, y2, thick, col, a=1.0):
        # capsule: distance from segment <= thick/2
        r = thick / 2
        dx, dy = x2 - x1, y2 - y1
        ll = dx * dx + dy * dy or 1.0
        for yy in range(int((min(y1, y2) - r) * SS), int((max(y1, y2) + r) * SS) + 1):
            y = yy / SS
            for xx in range(int((min(x1, x2) - r) * SS), int((max(x1, x2) + r) * SS) + 1):
                x = xx / SS
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / ll))
                px, py = x1 + t * dx, y1 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= r * r:
                    self.blend(xx, yy, col, a)

    def outline_ellipse(self, cx, cy, rx, ry, thick, col):
        steps = 90
        prev = None
        for i in range(steps + 1):
            t = 2 * math.pi * i / steps
            p = (cx + rx * math.cos(t), cy + ry * math.sin(t))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], thick, col)
            prev = p

    def outline_poly(self, pts, thick, col):
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            self.line(x1, y1, x2, y2, thick, col)

    def downscale(self):
        out = bytearray(W * H * 3)
        sw = self.w
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * sw + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += self.px[i]
                        g += self.px[i + 1]
                        b += self.px[i + 2]
                o = (y * W + x) * 3
                n = SS * SS
                out[o], out[o + 1], out[o + 2] = r // n, g // n, b // n
        return bytes(out)


FONT = {
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
}


def text(cv, s, x, y, scale, col):
    cx = x
    for ch in s:
        glyph = FONT.get(ch)
        if glyph:
            for row_i, row in enumerate(glyph):
                for col_i, bit in enumerate(row):
                    if bit == "1":
                        cv.rect(cx + col_i * scale, y + row_i * scale,
                                cx + (col_i + 1) * scale, y + (row_i + 1) * scale, col)
        cx += 6 * scale
    return cx


def eyes(cv, cx, cy, gap, r=13, look=5, happy=False):
    for sgn in (-1, 1):
        ex = cx + sgn * gap
        cv.circle(ex, cy, r, WHITE)
        cv.outline_ellipse(ex, cy, r, r, 4, INK)
        cv.circle(ex + look, cy + 2, r * 0.45, INK)
        cv.circle(ex + look + 3, cy - 3, 3, WHITE)


def draw(cv):
    # --- dark kitchen around the fridge ---
    cv.vgrad(0, 0, W, H, NIGHT2, NIGHT)
    for sx, sy, sr in [(60, 120, 4), (950, 90, 5), (40, 500, 3), (975, 430, 4),
                       (80, 820, 4), (960, 760, 3), (500, 34, 4)]:
        cv.circle(sx, sy, sr, C("#8fa3d9"), 0.7)
    cv.rect(0, 950, W, H, C("#0a0f22"))

    # --- fridge body and glowing interior ---
    cv.rrect(104, 52, 920, 972, 42, FRAME_D)
    cv.rrect(118, 66, 906, 958, 36, FRAME)
    cv.vgrad(150, 98, 874, 926, GLOW_T, GLOW_B)
    cv.rrect(150, 98, 874, 150, 20, C("#fffbe9"), 0.55)
    # fridge light bulb + glow
    for r, a in [(150, 0.10), (105, 0.14), (66, 0.20)]:
        cv.circle(512, 128, r, YELLOW, a)
    cv.circle(512, 124, 22, C("#fff3b0"))
    cv.outline_ellipse(512, 124, 22, 22, 5, INK)
    cv.rect(496, 92, 528, 108, INK)
    # shelves
    for sy in (348, 672, 884):
        cv.rect(150, sy, 874, sy + 14, SHELF)
        cv.rect(150, sy + 14, 874, sy + 20, C("#7fa8a4"))

    # --- digital clock: 3:00 ---
    cv.rrect(676, 116, 856, 196, 16, INK)
    text(cv, "3:00", 694, 134, 6, RED)

    # --- top shelf: milk standing guard (left) ---
    cv.ellipse(258, 352, 86, 14, INK, 0.18)
    cv.poly([(206, 348), (206, 216), (258, 168), (310, 216), (310, 348)], WHITE)
    cv.poly([(206, 216), (258, 168), (310, 216)], MILK_BLUE)
    cv.outline_poly([(206, 348), (206, 216), (258, 168), (310, 216), (310, 348)], 7, INK)
    cv.rect(206, 282, 310, 348, MILK_BLUE)
    text(cv, "MILK", 220, 302, 3, WHITE)
    eyes(cv, 258, 248, 26, 14, look=6)          # watching the cake
    cv.line(228, 222, 252, 232, 7, INK)          # stern brows
    cv.line(288, 222, 264, 232, 7, INK)
    cv.line(246, 272, 270, 272, 6, INK)          # flat guard mouth
    cv.line(210, 302, 178, 268, 13, WHITE)       # arm up: halt!
    cv.circle(176, 264, 14, WHITE)
    cv.outline_ellipse(176, 264, 14, 14, 5, INK)
    cv.line(176, 250, 176, 236, 7, WHITE)        # one raised guard finger
    cv.line(176, 250, 176, 236, 3, INK)

    # --- top shelf: eggs asleep in their carton (right) ---
    cv.ellipse(560, 352, 130, 14, INK, 0.18)
    for ex in (478, 545, 612):
        cv.ellipse(ex, 292, 34, 44, C("#fff7ea"))
        cv.outline_ellipse(ex, 292, 34, 44, 6, INK)
        cv.line(ex - 17, 288, ex - 6, 295, 5, INK)   # closed, droopy eyes
        cv.line(ex - 6, 295, ex + 6, 295, 5, INK)
        cv.line(ex + 6, 295, ex + 17, 288, 5, INK)
        cv.circle(ex - 20, 308, 7, PINK, 0.65)
        cv.circle(ex + 20, 308, 7, PINK, 0.65)
    cv.poly([(428, 348), (440, 306), (680, 306), (692, 348)], C("#d9b380"))
    cv.outline_poly([(428, 348), (440, 306), (680, 306), (692, 348)], 7, INK)
    text(cv, "Z", 640, 226, 5, MILK_BLUE)
    text(cv, "Z", 672, 196, 6, MILK_BLUE)

    # --- main shelf: the cake, one slice secretly gone ---
    cv.ellipse(400, 676, 238, 26, INK, 0.20)                 # shadow
    cv.ellipse(400, 652, 232, 34, C("#dfe9f5"))              # plate
    cv.outline_ellipse(400, 652, 232, 34, 7, INK)
    # cake body: layers
    cv.rect(218, 520, 582, 648, CHOCO)
    cv.rect(218, 472, 582, 524, CREAM)
    cv.rect(218, 424, 582, 476, PINK)
    cv.ellipse(400, 424, 182, 46, PINK)                      # top
    # frosting drips
    for dx, dl in [(250, 34), (320, 52), (400, 30), (478, 48), (545, 32)]:
        cv.ellipse(dx, 452 + dl // 2, 20, dl // 2 + 12, PINK_D)
    cv.outline_poly([(218, 424), (218, 648), (582, 648), (582, 424)], 8, INK)
    cv.outline_ellipse(400, 424, 182, 46, 8, INK)
    # the missing slice: the right wedge is gone, leaving a wide cut face
    # of pale sponge with the three layers showing, open to the shelf.
    cv.poly([(400, 424), (600, 368), (600, 648), (512, 648)], GLOW_B)
    cut = [(400, 424), (512, 472), (512, 648), (438, 648)]
    cv.poly(cut, C("#f7d774"))                       # exposed sponge
    cv.poly([(408, 462), (512, 500), (512, 536), (420, 512)], PINK)
    cv.poly([(424, 528), (512, 552), (512, 584), (432, 572)], CREAM)
    cv.poly([(434, 588), (512, 600), (512, 648), (438, 648)], CHOCO)
    for sx, sy in [(452, 492), (478, 540), (460, 612), (492, 472)]:
        cv.circle(sx, sy, 5, C("#d9a441"))           # sponge pores
    cv.outline_poly(cut, 8, INK)
    cv.line(400, 424, 582, 392, 8, INK)              # where the top was cut
    # cherries that remain
    for cx, cy in [(286, 402), (372, 384), (452, 398)]:
        cv.line(cx, cy - 8, cx + 12, cy - 30, 5, GREEN_D)
        cv.circle(cx, cy, 21, RED)
        cv.outline_ellipse(cx, cy, 21, 21, 5, INK)
        cv.circle(cx - 7, cy - 7, 6, WHITE, 0.85)
    # cake face: guilty sideways look toward the pickle
    eyes(cv, 330, 548, 38, 17, look=8)
    cv.line(282, 512, 312, 522, 7, INK)
    cv.line(378, 512, 348, 522, 7, INK)
    cv.ellipse(330, 606, 16, 20, INK)                        # small "o" mouth
    cv.circle(262, 592, 14, PINK_D, 0.55)
    cv.circle(398, 592, 14, PINK_D, 0.55)

    # --- the stolen slice itself, on a little plate by the pickle ---
    cv.ellipse(638, 666, 82, 16, C("#dfe9f5"))
    cv.outline_ellipse(638, 666, 82, 16, 6, INK)
    cv.poly([(572, 658), (688, 658), (688, 562)], PINK)
    cv.poly([(572, 658), (688, 658), (688, 620), (604, 640)], CHOCO)
    cv.poly([(596, 632), (688, 600), (688, 578), (622, 614)], CREAM)
    cv.outline_poly([(572, 658), (688, 658), (688, 562)], 7, INK)
    cv.circle(670, 552, 16, RED)                     # its cherry, still on
    cv.outline_ellipse(670, 552, 16, 16, 5, INK)
    cv.circle(664, 546, 4, WHITE, 0.9)
    cv.circle(618, 618, 6, PINK_D)                   # frosting dab on the slice
    cv.circle(640, 640, 5, CREAM)

    # --- crumb trail from cake to culprit ---
    for cx, cy, cr in [(612, 652, 9), (648, 664, 7), (682, 650, 8),
                       (712, 666, 6), (596, 626, 6), (668, 628, 5)]:
        cv.circle(cx, cy, cr, C("#e8b04b"))
        cv.outline_ellipse(cx, cy, cr, cr, 3, CHOCO)
    cv.circle(636, 640, 8, PINK)                             # frosting smear
    cv.circle(700, 640, 6, PINK)

    # --- the pickle, caught with frosting on its mouth ---
    cv.ellipse(786, 676, 84, 16, INK, 0.20)
    cv.line(742, 560, 706, 606, 16, GREEN_D)                 # arm holding fork
    cv.line(706, 606, 682, 548, 10, INK)                     # fork, outlined
    cv.line(706, 606, 682, 548, 5, C("#cfd8e3"))
    for fx in (-14, 0, 14):
        cv.line(682 + fx, 552, 682 + fx, 504, 8, INK)
        cv.line(682 + fx, 552, 682 + fx, 504, 4, C("#cfd8e3"))
    cv.ellipse(786, 512, 62, 158, GREEN)                     # body
    cv.outline_ellipse(786, 512, 62, 158, 8, INK)
    cv.ellipse(762, 512, 22, 128, GREEN_L, 0.55)             # highlight
    for bx, by in [(752, 420), (820, 452), (748, 600), (824, 578), (786, 640)]:
        cv.circle(bx, by, 8, GREEN_D, 0.8)                   # bumps
    eyes(cv, 786, 452, 27, 15, look=-7)                      # looking back at cake
    cv.line(742, 418, 768, 410, 7, INK)                      # raised brows
    cv.line(830, 418, 804, 410, 7, INK)
    # pink frosting moustache: the evidence
    cv.ellipse(762, 512, 30, 15, PINK)
    cv.ellipse(810, 512, 30, 15, PINK)
    cv.circle(786, 500, 13, PINK)
    cv.ellipse(786, 540, 13, 16, INK)                        # caught "o" mouth
    cv.line(832, 548, 868, 500, 15, GREEN_D)                 # other arm up
    cv.circle(872, 494, 14, GREEN)
    cv.outline_ellipse(872, 494, 14, 14, 5, INK)

    # --- bottom shelf: cheese and carrot asleep ---
    cv.ellipse(300, 888, 150, 16, INK, 0.18)
    cv.poly([(190, 884), (410, 884), (410, 756)], YELLOW)    # cheese wedge
    cv.outline_poly([(190, 884), (410, 884), (410, 756)], 8, INK)
    for hx, hy, hr in [(360, 850, 20), (300, 862, 13), (382, 800, 12)]:
        cv.circle(hx, hy, hr, C("#e8a93d"))
        cv.outline_ellipse(hx, hy, hr, hr, 4, C("#b97a1e"))
    cv.line(282, 832, 302, 839, 6, INK)                      # sleeping eye
    cv.line(302, 839, 322, 832, 6, INK)
    cv.circle(272, 858, 10, PINK, 0.6)
    text(cv, "Z", 430, 740, 6, MILK_BLUE)

    # carrot lying on its side, greens to the left, fast asleep
    cv.ellipse(650, 888, 180, 16, INK, 0.18)
    for gx, gy in [(520, 800), (498, 838), (526, 762)]:
        cv.line(566, 838, gx, gy, 13, GREEN)
        cv.circle(gx, gy, 11, GREEN)
    cv.poly([(560, 788), (560, 884), (838, 852)], ORANGE)
    cv.outline_poly([(560, 788), (560, 884), (838, 852)], 8, INK)
    cv.ellipse(560, 836, 16, 48, C("#f79a4e"))
    cv.outline_ellipse(560, 836, 16, 48, 6, INK)
    for lx, ly in [(640, 822), (700, 838), (752, 848)]:
        cv.line(lx, ly - 14, lx + 8, ly + 16, 6, C("#c65f16"))
    cv.line(596, 830, 618, 837, 6, INK)                      # sleeping eye
    cv.line(618, 837, 640, 830, 6, INK)
    cv.circle(612, 858, 10, PINK, 0.55)
    text(cv, "Z", 800, 742, 7, MILK_BLUE)

    # a soft spotlight cone from the bulb onto the caught pickle
    cv.poly([(512, 140), (700, 672), (872, 672)], YELLOW, 0.10)

    # door handle on the frame itself, clear of the pickle
    cv.rrect(880, 330, 898, 590, 8, FRAME_D)


def write_png(path, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    cv = Canvas()
    draw(cv)
    rgb = cv.downscale()
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, rgb)
    if size > 1048576:
        print(f"error: entry.png is {size} bytes, over 1 MiB", file=sys.stderr)
        return 1
    print(f"wrote {path}: {W}x{H}, {size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
