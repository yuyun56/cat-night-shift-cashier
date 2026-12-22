"""Draw a cat working the night shift as a convenience-store cashier.

Pure-stdlib renderer: the scene is painted into a supersampled RGB
framebuffer with scanline primitives, box-downsampled to 1024x1024 and
written as a PNG to /output/entry.png. No third-party packages, no
network, fully deterministic.

The joke in one glance: Miso the tabby, in cap and uniform with a name
tag, yawns behind the till at 3:00 a.m. (wall clock, neon OPEN sign,
crescent moon in the window), one paw pressed on the scanner under a
can of tuna, while a sleepy customer in a nightcap waits by the
"NEXT PLEASE" sign.
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2  # supersampling factor for anti-aliased edges
W = SIZE * SS
H = SIZE * SS

# ---------------------------------------------------------------- canvas

_buf = bytearray(W * H * 3)


def _span(y, x0, x1, color):
    """Fill one horizontal run (supersampled coordinates)."""
    if y < 0 or y >= H:
        return
    x0 = max(0, x0)
    x1 = min(W - 1, x1)
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    _buf[i : i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)


def rect(x, y, w, h, color):
    x0, y0 = int(x * SS), int(y * SS)
    x1, y1 = int((x + w) * SS) - 1, int((y + h) * SS) - 1
    for yy in range(y0, y1 + 1):
        _span(yy, x0, x1, color)


def ellipse(cx, cy, rx, ry, color):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    for yy in range(int(cy - ry), int(cy + ry) + 1):
        t = (yy - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(yy, int(cx - dx), int(cx + dx), color)


def circle(cx, cy, r, color):
    ellipse(cx, cy, r, r, color)


def polygon(points, color):
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            if y1 == y2:
                continue
            if min(y1, y2) <= yy < max(y1, y2):
                xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(yy, int(xs[i]), int(xs[i + 1]), color)


def line(x1, y1, x2, y2, width, color):
    steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * SS / 2))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2, color)


def rrect(x, y, w, h, r, color):
    rect(x + r, y, w - 2 * r, h, color)
    rect(x, y + r, w, h - 2 * r, color)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        circle(cx, cy, r, color)


# ------------------------------------------------------------------- text
# Tiny 5x7 bitmap font, only the glyphs the scene needs.

_FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "X": ("10001", "01010", "00100", "00100", "00100", "01010", "10001"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "$": ("00100", "01111", "10100", "01110", "00101", "11110", "00100"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    " ": ("00000",) * 7,
}


def text(s, cx, y, scale, color):
    """Draw text centred horizontally on cx, top edge at y."""
    width = len(s) * 6 * scale - scale
    x = cx - width / 2
    for ch in s:
        glyph = _FONT.get(ch, _FONT[" "])
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    rect(x + col_i * scale, y + row_i * scale, scale, scale, color)
        x += 6 * scale


# ---------------------------------------------------------------- palette

WALL = (24, 68, 80)
WALL_DARK = (17, 52, 63)
CREAM = (246, 231, 199)
WOOD = (196, 138, 84)
WOOD_DARK = (150, 98, 56)
NIGHT = (18, 28, 66)
MOON = (250, 232, 160)
NEON = (255, 110, 150)
TEAL = (20, 140, 140)
TEAL_DARK = (13, 102, 108)
FUR = (240, 150, 62)
FUR_DARK = (205, 108, 38)
FUR_LIGHT = (252, 214, 164)
PINK = (244, 140, 150)
INK = (38, 34, 44)
RED = (220, 60, 60)
WHITE = (252, 250, 244)
SKIN = (246, 196, 156)


# ------------------------------------------------------------------ scene

def draw_store():
    rect(0, 0, 1024, 1024, WALL)
    for x in range(0, 1024, 128):  # wall panel seams
        rect(x, 0, 4, 720, WALL_DARK)
    # string lights across the top
    for i in range(13):
        x = 30 + i * 80
        y = 34 + (18 if i % 2 else 0)
        line(x - 40, y - 16, x, y, 3, INK)
        line(x, y, x + 40, y - 16, 3, INK)
        circle(x, y + 8, 11, (255, 205, 90) if i % 2 else (255, 150, 120))
        circle(x, y + 8, 5, (255, 240, 190))

    # window with the night outside
    rrect(36, 84, 272, 380, 18, CREAM)
    rrect(52, 100, 240, 348, 12, NIGHT)
    for sx, sy in ((90, 140), (150, 118), (250, 150), (110, 210), (268, 230)):
        circle(sx, sy, 4, WHITE)
    circle(238, 158, 34, MOON)
    circle(222, 146, 30, NIGHT)  # crescent bite
    polygon([(52, 448), (52, 380), (120, 340), (190, 380), (292, 350),
             (292, 448)], (12, 18, 44))
    rect(164, 100, 8, 348, CREAM)
    # neon OPEN sign
    rrect(78, 258, 188, 74, 14, (30, 20, 52))
    text("OPEN", 172, 274, 6, NEON)
    text("24 H", 172, 348, 4, (120, 230, 220))

    # shelves on the right: bottles, cans and snack packets
    rrect(668, 84, 322, 420, 14, WOOD_DARK)
    rrect(684, 100, 290, 388, 10, (52, 44, 58))
    colors = [(232, 84, 84), (245, 180, 60), (90, 190, 120),
              (90, 150, 235), (190, 110, 220), (245, 120, 160)]
    for row in range(3):
        shelf_y = 210 + row * 128
        for col in range(5):
            px = 700 + col * 56
            c = colors[(row * 5 + col) % len(colors)]
            kind = (row + col) % 3
            if kind == 0:  # bottle
                rrect(px + 8, shelf_y - 72, 28, 72, 8, c)
                rect(px + 16, shelf_y - 92, 12, 24, c)
                rect(px + 14, shelf_y - 100, 16, 10, WHITE)
                rect(px + 12, shelf_y - 52, 20, 26, WHITE)
            elif kind == 1:  # can
                rrect(px + 4, shelf_y - 64, 36, 64, 6, c)
                ellipse(px + 22, shelf_y - 64, 18, 6, (205, 218, 230))
                rect(px + 4, shelf_y - 44, 36, 20, WHITE)
                circle(px + 22, shelf_y - 34, 7, c)
            else:  # crimped snack packet
                polygon([(px + 2, shelf_y), (px + 2, shelf_y - 80),
                         (px + 10, shelf_y - 92), (px + 34, shelf_y - 92),
                         (px + 42, shelf_y - 80), (px + 42, shelf_y)], c)
                rect(px + 2, shelf_y - 92, 40, 9, WHITE)
                circle(px + 22, shelf_y - 42, 13, WHITE)
                circle(px + 22, shelf_y - 42, 8, (245, 180, 60))
        rect(684, shelf_y, 290, 12, WOOD)

    # wall clock reading 3:00
    circle(500, 128, 62, RED)
    circle(500, 128, 52, WHITE)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        circle(500 + 42 * math.sin(a), 128 - 42 * math.cos(a), 3, INK)
    line(500, 128, 500, 92, 7, INK)    # minute hand up
    line(500, 128, 532, 128, 9, INK)   # hour hand on 3
    circle(500, 128, 6, RED)


def draw_cat():
    # tail curling up on the right, striped tip, in front of the shelves
    for i in range(41):
        t = i / 40
        x = 636 + 62 * math.sin(t * math.pi * 0.85)
        y = 730 - 262 * t
        circle(x, y, 29 - 8 * t, FUR)
    for i in range(3):
        t = 0.80 + i * 0.08
        x = 636 + 62 * math.sin(t * math.pi * 0.85)
        y = 730 - 262 * t
        circle(x, y, 23 - 8 * t, FUR_DARK)

    # body in a teal uniform vest over a cream shirt
    polygon([(352, 760), (372, 590), (430, 540), (570, 540), (628, 590),
             (648, 760)], TEAL)
    polygon([(452, 545), (548, 545), (500, 660)], CREAM)
    polygon([(452, 545), (500, 660), (470, 760), (410, 760), (420, 600)], TEAL_DARK)
    polygon([(548, 545), (500, 660), (530, 760), (590, 760), (580, 600)], TEAL_DARK)
    for by in (676, 716):
        circle(500, by, 7, (255, 205, 90))
    # name tag on the left chest, lifted clear of the left arm
    rrect(414, 576, 82, 38, 8, WHITE)
    text("MISO", 455, 586, 3, TEAL_DARK)

    # ears
    polygon([(356, 368), (338, 216), (470, 288)], FUR)
    polygon([(644, 368), (662, 216), (530, 288)], FUR)
    polygon([(372, 340), (362, 252), (440, 300)], PINK)
    polygon([(628, 340), (638, 252), (560, 300)], PINK)

    # head
    ellipse(500, 420, 168, 148, FUR)
    ellipse(500, 486, 96, 66, FUR_LIGHT)          # muzzle
    for dx in (-52, 0, 52):                        # forehead stripes
        line(500 + dx, 292, 500 + dx, 338, 13, FUR_DARK)
    for side in (-1, 1):                           # cheek stripes
        line(500 + side * 150, 440, 500 + side * 112, 452, 11, FUR_DARK)
        line(500 + side * 146, 482, 500 + side * 110, 486, 11, FUR_DARK)

    # staff cap
    ellipse(500, 306, 150, 62, TEAL)
    rect(350, 292, 300, 26, TEAL)
    ellipse(500, 322, 196, 30, TEAL_DARK)          # brim
    circle(500, 262, 17, (255, 205, 90))           # cap badge
    text("M", 500, 252, 3, TEAL_DARK)

    # heavy-lidded tired eyes, pupils slid sideways toward the scanner
    for side in (-1, 1):
        ex = 500 + side * 72
        ellipse(ex, 424, 34, 30, WHITE)
        circle(ex + 13, 433, 13, INK)
        circle(ex + 17, 428, 4, WHITE)
        ellipse(ex, 402, 38, 26, FUR)              # drooping lid
        line(ex - 36, 418, ex + 36, 424, 7, FUR_DARK)  # lid line
        line(ex - 34, 372, ex + 30, 380, 9, FUR_DARK)  # tired brow
    ellipse(404, 478, 26, 15, (250, 170, 150))     # blush
    ellipse(596, 478, 26, 15, (250, 170, 150))

    # nose and a small yawn
    polygon([(484, 466), (516, 466), (500, 484)], PINK)
    ellipse(500, 516, 20, 24, (120, 52, 60))
    ellipse(500, 528, 13, 12, PINK)

    # whiskers
    for side in (-1, 1):
        for dy, tilt in ((-14, -16), (2, 0), (18, 16)):
            line(500 + side * 58, 486 + dy, 500 + side * 168, 486 + dy + tilt,
                 4, WHITE)


def draw_counter():
    # counter front and top
    rect(0, 724, 1024, 300, TEAL_DARK)
    for x in range(64, 1024, 160):
        rrect(x, 776, 112, 196, 12, (10, 84, 90))
    rect(0, 688, 1024, 44, WOOD)
    rect(0, 688, 1024, 10, (222, 170, 110))
    rect(0, 724, 1024, 8, WOOD_DARK)

    # conveyor belt
    rrect(36, 700, 300, 26, 10, (44, 44, 56))
    for x in range(60, 330, 36):
        rect(x, 704, 5, 18, (80, 80, 96))

    # till with screen, keys and a curling receipt clear of the total
    rrect(96, 556, 212, 140, 16, (58, 64, 82))
    rrect(108, 476, 172, 96, 12, (44, 50, 68))
    rrect(122, 490, 144, 68, 8, (150, 235, 200))
    text("$3.00", 194, 512, 4, (16, 80, 60))
    for row in range(3):
        for col in range(5):
            rrect(118 + col * 38, 584 + row * 34, 30, 26, 6,
                  (240, 200, 90) if (row, col) == (2, 4) else (214, 220, 232))
    polygon([(284, 556), (320, 556), (326, 452), (306, 428), (288, 452)],
            WHITE)
    for i in range(5):
        rect(294, 470 + i * 16, 24, 5, (170, 176, 190))

    # wide scanner with red glass, tuna can centred over it
    rrect(628, 638, 214, 70, 14, (44, 50, 68))
    rrect(648, 650, 174, 32, 8, (255, 90, 90))
    for x in range(662, 816, 18):
        rect(x, 654, 6, 24, (255, 170, 170))
    rrect(689, 540, 92, 96, 10, (90, 150, 235))    # tuna can
    ellipse(735, 542, 46, 13, (200, 214, 228))
    rect(701, 574, 68, 34, WHITE)                  # barcode label
    for i, bw in enumerate((3, 6, 2, 5, 3, 7, 2, 4)):
        rect(705 + i * 8, 578, bw, 26, INK)
    text("TUNA", 735, 614, 2, WHITE)
    line(692, 612, 664, 650, 4, (255, 120, 120))   # scan beams
    line(778, 612, 806, 650, 4, (255, 120, 120))

    # milk carton waiting its turn
    polygon([(872, 700), (872, 596), (900, 566), (944, 566), (972, 596),
             (972, 700)], WHITE)
    polygon([(872, 596), (900, 566), (944, 566), (972, 596)], (232, 84, 84))
    rect(872, 640, 100, 60, (90, 150, 235))
    text("MILK", 922, 656, 3, WHITE)

    # the cat's coffee, steaming, centred on the counter between its paws
    rrect(468, 640, 54, 58, 8, (232, 84, 84))
    rect(468, 640, 54, 14, WHITE)
    ellipse(495, 674, 14, 10, WHITE)
    line(484, 620, 480, 598, 5, (200, 225, 235))   # steam
    line(506, 620, 510, 598, 5, (200, 225, 235))


def draw_foreground():
    # "NEXT PLEASE" plaque with a paw print on the counter front
    rrect(366, 790, 312, 140, 18, CREAM)
    rrect(380, 804, 284, 112, 12, TEAL)
    ellipse(522, 846, 26, 20, CREAM)               # paw pad
    for dx, dy in ((-38, -16), (-14, -28), (14, -28), (38, -16)):
        ellipse(522 + dx, 846 + dy, 10, 13, CREAM)
    text("NEXT PLEASE", 522, 878, 4, CREAM)

    # sleepy customer in a nightcap, bottom-left foreground
    polygon([(0, 1024), (0, 940), (60, 884), (190, 884), (262, 950),
             (262, 1024)], (120, 150, 220))        # pajama shoulders
    for x in range(20, 262, 44):
        rect(x, 920, 14, 104, (96, 126, 196))
    circle(132, 836, 72, SKIN)                     # head
    ellipse(196, 848, 16, 22, SKIN)                # ear
    ellipse(132, 788, 74, 52, TEAL)                # nightcap dome
    polygon([(168, 748), (224, 772), (214, 806), (172, 792)], TEAL_DARK)
    circle(222, 782, 17, CREAM)                    # pompom on the droop
    rect(58, 782, 148, 24, CREAM)                  # cap band
    line(104, 848, 140, 854, 6, INK)               # closed eye
    ellipse(96, 880, 18, 11, (250, 170, 150))      # blush
    ellipse(150, 888, 12, 9, (160, 90, 80))        # small yawn

    # shopping basket with bread and a bottle, bottom-right
    line(764, 884, 842, 806, 10, INK)              # handle
    line(920, 884, 842, 806, 10, INK)
    ellipse(796, 862, 52, 30, (222, 170, 110))     # bread loaf
    line(772, 846, 788, 862, 6, WOOD_DARK)
    line(800, 842, 816, 858, 6, WOOD_DARK)
    rrect(872, 800, 34, 84, 10, (90, 190, 120))    # bottle
    rect(882, 778, 14, 26, (90, 190, 120))
    rect(879, 770, 20, 12, RED)
    polygon([(724, 884), (960, 884), (926, 1006), (758, 1006)], RED)
    polygon([(724, 884), (960, 884), (952, 916), (732, 916)], (190, 44, 44))
    for x in range(772, 930, 36):                  # basket slats
        line(x, 926, x - 8, 994, 9, (190, 44, 44))


def draw_paws():
    # left paw flat on the counter, right paw pressed on the scanner
    line(398, 632, 322, 702, 54, FUR)
    ellipse(314, 708, 44, 24, FUR)
    for dx in (-24, 0, 24):
        line(314 + dx, 694, 314 + dx, 714, 5, FUR_DARK)
    line(604, 618, 668, 678, 54, FUR)
    ellipse(682, 688, 46, 26, FUR)
    for dx in (-26, 0, 26):
        line(682 + dx, 672, 682 + dx, 694, 5, FUR_DARK)


def render():
    draw_store()
    draw_cat()
    draw_counter()
    draw_foreground()
    draw_paws()


# -------------------------------------------------------------------- png

def write_png(path):
    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)  # filter: none
        top = (2 * y) * W * 3
        bot = (2 * y + 1) * W * 3
        for x in range(SIZE):
            i = top + 6 * x
            j = bot + 6 * x
            raw.append((_buf[i] + _buf[i + 3] + _buf[j] + _buf[j + 3]) >> 2)
            raw.append((_buf[i + 1] + _buf[i + 4] + _buf[j + 1] + _buf[j + 4]) >> 2)
            raw.append((_buf[i + 2] + _buf[i + 5] + _buf[j + 2] + _buf[j + 5]) >> 2)

    def chunk(kind, data):
        out = struct.pack(">I", len(data)) + kind + data
        return out + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def main() -> None:
    render()
    os.makedirs("/output", exist_ok=True)
    write_png("/output/entry.png")


if __name__ == "__main__":
    main()
