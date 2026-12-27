#!/usr/bin/env python3
"""Generate ``pluvioscope_overview.svg``: the conceptual overview figure.

Editing rules (see figures/README.md)

* Small change (a label, a colour, a position) -> edit the committed SVG
  directly. The SVG is self-contained and has no build dependency.
* Structural change (re-composition, a new obstacle, a palette-wide change)
  -> edit this script and regenerate the SVG.

Usage

    python build_overview.py            # write pluvioscope_overview.svg
    python build_overview.py --png      # also render pluvioscope_overview.png

Only the Python standard library is required for the SVG. ``cairosvg`` is
needed for the optional PNG preview.
"""

import argparse
import math
import os
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_OUT = os.path.join(HERE, 'pluvioscope_overview.svg')
PNG_OUT = os.path.join(HERE, 'pluvioscope_overview.png')

INK = '#22303c'
SUB = '#5d6b76'
MUTE = '#9aa6b0'
SKY = '#cfe3f7'
SKY_D = '#8fbde9'
RAIN = '#3f86d6'
RAIN_D = '#2f6cb0'
RED = '#c4574f'
ORANGE = '#e0913f'
GREEN = '#3fa066'
YELLOW = '#d8b53e'
WALL = '#aeb6bf'
WALL_D = '#7c8893'
TOWER = '#8a5651'
TOWER_D = '#5e3733'
TRUNK = '#6e4a2c'
TRUNK_D = '#4e3320'
LEAF = '#3f9a63'
LEAF_D = '#2f7d4e'
LEAF_L = '#63bb84'
METAL = '#626d78'
METAL_D = '#475059'
GLASS = '#eef3f8'

# WMO obstruction classes, low to high severity.
C1, C2, C3, C4 = GREEN, YELLOW, ORANGE, RED
# Shared metre scale for the ground grid and the sight-line angles.
S = 8.0

W, H = 1560, 800
UC, VC = 80, 33
COLS, ROWS = 8, 6
CX, CY = 760, 505


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def txt(x, y, t, s=16, w='normal', f=INK, a='middle', ls=0, fam='DejaVu Sans,Helvetica,Arial'):
    lsattr = f' letter-spacing="{ls:g}"' if ls else ''
    return f'<text x="{x:g}" y="{y:g}" font-family="{fam}" font-size="{s:g}" font-weight="{w}" fill="{f}" text-anchor="{a}"{lsattr}>{esc(t)}</text>'


def rect(x, y, w, h, fill, rx=4, stroke='none', sw=0, op=1):
    o = f' opacity="{op:g}"' if op != 1 else ''
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}"{o}/>'


def circ(x, y, r, fill, stroke='none', sw=0, op=1):
    o = f' opacity="{op:g}"' if op != 1 else ''
    return f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}"{o}/>'


def ell(x, y, rx, ry, fill, stroke='none', sw=0, op=1):
    o = f' opacity="{op:g}"' if op != 1 else ''
    return f'<ellipse cx="{x:g}" cy="{y:g}" rx="{rx:g}" ry="{ry:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}"{o}/>'


def path(d, fill='none', stroke=INK, sw=2, dash='', op=1):
    da = f' stroke-dasharray="{dash}"' if dash else ''
    o = f' opacity="{op:g}"' if op != 1 else ''
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw:g}"{da}{o}/>'


def line(x1, y1, x2, y2, c=INK, w=2, dash='', op=1):
    da = f' stroke-dasharray="{dash}"' if dash else ''
    o = f' opacity="{op:g}"' if op != 1 else ''
    return f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{c}" stroke-width="{w:g}"{da}{o}/>'


def proj(c, r):
    """Isometric projection of a ground-grid corner (metres -> canvas px)."""
    return (CX + (c - r) * UC, CY + (c + r) * (VC / 2))


# Sky-visibility scores per ground-grid cell: green open sky to red obstructed.
PAL = [
    [C3, C3, C3, C3, C4, C4, C3, C3],
    [C3, C3, C1, C3, C3, C4, C4, C3],
    [C3, C1, C1, C1, C3, C3, C4, C4],
    [C3, C3, C1, C3, C4, C4, C4, C3],
    [C3, C4, C3, C3, C3, C4, C3, C3],
    [C3, C3, C3, C4, C4, C3, C3, C3],
]
GAUGE_CELL = (4, 5)  # current position: an orange (C3) field
STAR_CELL = (2, 2)  # sweetspot found by the search: a green (least obstructed) field


def ground():
    b = '<g id="ground-grid">'
    bl, br, fr = proj(0, ROWS), proj(COLS, ROWS), proj(COLS, 0)
    b += ell((bl[0] + br[0]) / 2, br[1] + 30, (br[0] - bl[0]) / 2 + 30, 26, '#000000', 'none', 0, 0.06)
    b += path(f'M {bl[0]:g} {bl[1]:g} L {br[0]:g} {br[1]:g} L {br[0]:g} {br[1] + 18:g} L {bl[0]:g} {bl[1] + 18:g} Z', '#ddd8cc', '#c7c2b4', 1)
    b += path(f'M {fr[0]:g} {fr[1]:g} L {br[0]:g} {br[1]:g} L {br[0]:g} {br[1] + 18:g} L {fr[0]:g} {fr[1] + 18:g} Z', '#e9e5da', '#c7c2b4', 1)
    for r in range(ROWS):
        for c in range(COLS):
            p0, p1 = proj(c, r), proj(c + 1, r)
            p2, p3 = proj(c + 1, r + 1), proj(c, r + 1)
            b += path(f'M {p0[0]:g} {p0[1]:g} L {p1[0]:g} {p1[1]:g} L {p2[0]:g} {p2[1]:g} L {p3[0]:g} {p3[1]:g} Z', PAL[r][c], '#ffffff', 1, op=0.92)
            b += line(p0[0], p0[1], p1[0], p1[1], '#ffffff', 1, op=0.35)
    sb = proj(STAR_CELL[0] + 0.5, STAR_CELL[1] + 0.5)
    b += circ(sb[0], sb[1] + 2, 16, '#ffffff', INK, 2)
    b += txt(sb[0], sb[1] + 9, '*', 24, 'bold', INK)
    b += txt(sb[0], sb[1] + 34, 'sweetspot', 12, 'bold', INK, ls=0.5)
    gb = proj(GAUGE_CELL[0] + 0.5, GAUGE_CELL[1] + 0.5)
    b += ell(gb[0], gb[1] + 3, 34, 12, '#000000', 'none', 0, 0.18)
    b += '</g>'
    return b, gb


def pluvio(x, gy):
    top = gy - 150
    b = '<g id="pluviometer">'
    b += rect(x - 3, top + 40, 6, gy - (top + 40), 'url(#post)', 2)
    b += rect(x - 20, gy - 6, 40, 8, METAL_D, 3)
    b += rect(x - 24, top + 42, 48, 56, 'url(#body)', 8, METAL, 1.5)
    for k in (60, 78, 92):
        b += line(x - 24, top + k, x + 24, top + k, METAL, 1, op=0.6)
    b += path(f'M {x - 40:g} {top:g} L {x + 40:g} {top:g} L {x + 22:g} {top + 42:g} L {x - 22:g} {top + 42:g} Z', 'url(#funnel)', METAL, 2)
    b += ell(x, top, 40, 11, GLASS, METAL, 2)
    b += ell(x - 10, top - 2, 16, 4, '#ffffff', 'none', 0, 0.7)
    b += txt(x, top - 22, 'pluviometer', 14, 'bold', INK, ls=0.4)
    b += '</g>'
    return b, top


def top_for(gx, fy, d_m, ang, side):
    """Obstacle top for a distance (m) and critical angle (deg) at the shared scale."""
    dx = d_m * S
    return gx + side * dx, fy - dx * math.tan(math.radians(ang))


def chip(x, y, lab, col):
    w = len(lab) * 8 + 18
    b = rect(x - w / 2, y - 14, w, 22, '#ffffff', 11, col, 1.5)
    b += txt(x, y + 2, lab, 13, 'bold', col)
    return b


def arc_at(gx, fy, tx, ty, r, col, lab):
    sgn = 1 if tx > gx else -1
    a0 = (gx + sgn * r, fy)
    ang = math.atan2(fy - ty, abs(tx - gx))
    a1 = (gx + sgn * r * math.cos(ang), fy - r * math.sin(ang))
    b = path(f'M {a0[0]:g} {a0[1]:g} A {r:g} {r:g} 0 0 {0 if sgn > 0 else 1} {a1[0]:g} {a1[1]:g}', 'none', col, 1.5, op=0.75)
    b += chip(a1[0] + sgn * 26, a1[1] - 16, lab, col)
    return b


def tree_real(x, base_y, h):
    # tightened crown: dark underside, compact lobes, bright top-light, satellite tufts
    b = '<g id="tree">'
    tw = 7
    b += path(f'M {x - tw:g} {base_y:g} L {x + tw:g} {base_y:g} L {x + tw - 3:g} {base_y - h + 34:g} L {x - tw + 3:g} {base_y - h + 34:g} Z', 'url(#trunk)', TRUNK_D, 1)
    b += line(x, base_y - h + 62, x - 22, base_y - h + 40, TRUNK_D, 3)
    b += line(x, base_y - h + 70, x + 20, base_y - h + 46, TRUNK_D, 3)
    cy = base_y - h
    b += ell(x + 2, cy + 24, 32, 14, LEAF_D, op=0.95)
    for cx, cyy, r in [(-24, 16, 18), (24, 16, 18), (-26, 0, 15), (26, 0, 15), (0, 20, 22), (-12, 6, 20), (14, 6, 20), (0, -6, 17)]:
        b += circ(x + cx, cy + cyy, r, LEAF, op=0.96)
    # satellite tufts
    b += circ(x - 34, cy + 4, 9, LEAF, op=0.9)
    b += circ(x + 34, cy + 2, 8, LEAF, op=0.9)
    b += circ(x - 2, cy - 18, 8, LEAF, op=0.9)
    # top-light highlights
    b += circ(x - 7, cy - 9, 11, LEAF_L, op=0.9)
    b += circ(x + 7, cy - 3, 9, LEAF_L, op=0.85)
    b += circ(x - 1, cy - 16, 7, LEAF_L, op=0.8)
    b += ell(x - 6, base_y + 2, 26, 6, '#000000', 'none', 0, 0.14)
    b += '</g>'
    return b


def house(cx, base_y, w, wall_h, roof_h):
    """Front-facing house (walls + pitched roof + door + windows) spanning several cells."""
    b = '<g id="house">'
    x0, x1 = cx - w / 2, cx + w / 2
    wy = base_y - wall_h
    peak_y = wy - roof_h
    b += ell(cx, base_y + 3, w / 2 + 8, 9, '#000000', 'none', 0, 0.14)
    b += rect(x0, wy, w, wall_h, '#d8cbb6', 2, '#9a8a72', 1.5)
    b += path(f'M {x0 - 12:g} {wy:g} L {cx:g} {peak_y:g} L {x1 + 12:g} {wy:g} Z', TOWER_D, TOWER_D, 1.5)
    b += path(f'M {cx:g} {peak_y:g} L {x1 + 12:g} {wy:g} L {cx:g} {wy:g} Z', '#000000', 'none', 0, 0.10)
    dw, dh = 26, 46
    b += rect(cx - dw / 2, base_y - dh, dw, dh, TRUNK_D, 2)
    b += circ(cx + 7, base_y - dh / 2, 2, METAL_D)
    b += rect(x0 + 16, wy + 18, 30, 26, GLASS, 2, METAL, 1.2)
    b += line(x0 + 31, wy + 18, x0 + 31, wy + 44, METAL, 1)
    b += line(x0 + 16, wy + 31, x0 + 46, wy + 31, METAL, 1)
    b += rect(cx + 30, wy + 18, 30, 26, GLASS, 2, METAL, 1.2)
    b += '</g>'
    return b, peak_y


def lattice_mast(sx, sy, base):
    # two clean panels
    b = '<g id="mast">'
    b += path(f'M {sx - 15:g} {sy + 8:g} L {sx + 15:g} {sy + 8:g} L {sx + 9:g} {base:g} L {sx - 9:g} {base:g} Z', 'url(#tower)', TOWER_D, 1.5)
    b += path(f'M {sx - 15:g} {sy + 8:g} L {sx:g} {sy - 24:g} L {sx + 15:g} {sy + 8:g} Z', TOWER_D, 'none', 0)
    b += line(sx, sy - 24, sx, sy - 40, METAL_D, 2)
    n = 2
    top = sy + 8
    for k in range(n):
        y0 = top + k * (base - top) / n
        y1 = top + (k + 1) * (base - top) / n
        h0 = 14 - k * (14 - 9) / n
        h1 = 14 - (k + 1) * (14 - 9) / n
        b += line(sx - h0, y0, sx + h1, y1, TOWER_D, 1.2, op=0.8)
        b += line(sx + h0, y0, sx - h1, y1, TOWER_D, 1.2, op=0.8)
        b += line(sx - h1, y1, sx + h1, y1, TOWER_D, 1, op=0.5)
    b += ell(sx, base + 2, 22, 6, '#000000', 'none', 0, 0.14)
    b += '</g>'
    return b


def obstacle_zone(gx, fy, gy):
    b = '<g id="obstacle-zone">'
    base = gy - 8
    # tree on the LEFT iso cell; geometry now matches the 20 deg label exactly
    tx, ty = top_for(gx, fy, 13, 20, -1)
    b += tree_real(tx, base, base - ty + 6)
    b += line(gx, fy, tx, ty, C1, 1.6, '6,4', 0.85)
    b += arc_at(gx, fy, tx, ty, 64, C1, '20 deg')
    # house on the RIGHT, further from the gauge, spanning several grid cells
    hx = gx + 32 * S
    hbase = gy - 4
    hw, wall_h, roof_h = 150, 92, 62
    hb, peak_y = house(hx, hbase, hw, wall_h, roof_h)
    b += hb
    b += line(gx, fy, hx, peak_y, C4, 1.6, '6,4', 0.85)
    b += arc_at(gx, fy, hx, peak_y, 118, C4, '50 deg')
    b += '</g>'
    return b


def wind_zone(gx, fy, gy):
    b = '<g id="wind-zone">'
    wx = 190
    wt = fy - 200
    base = gy - 8
    # rain-shadow wedge from wall top across toward gauge (undercatch via geometry)
    b += path(f'M {wx:g} {wt:g} L {gx - 120:g} {base:g} L {gx - 220:g} {gy + 8:g} Z', 'url(#shadow)', 'none', 0)
    b += line(wx, wt, gx - 220, gy + 8, MUTE, 1, '6,5', 0.8)
    b += line(wx, wt, gx - 120, base, MUTE, 1, '6,5', 0.8)
    # windbreak wall (blocks only its own column)
    b += rect(wx - 26, wt, 52, gy - wt, 'url(#wall)', 4, WALL_D, 1.5)
    for i in range(1, 6):
        yy = wt + i * (gy - wt) / 6
        b += line(wx - 26, yy, wx + 26, yy, WALL_D, 1, op=0.7)
    b += line(wx, wt, wx, gy, WALL_D, 1, op=0.4)
    # FULL-WIDTH wind-driven rain field across the whole sky
    rows = 4
    cols = 14
    span = (W - 80) / (cols - 1)
    for i in range(rows * cols):
        col = i % cols
        row = i // cols
        sxr = 40 + col * span + (row % 2) * span * 0.45
        if sxr > W - 30:
            continue
        syr = 106 + row * 88 + (col % 3) * 12
        slp = 0.95 + 0.22 * math.sin(i * 1.9)
        run = 84 + 26 * ((i * 5) % 4)
        wdt = 1.5 + 1.1 * ((i * 3) % 3) / 2
        op = 0.5 + 0.35 * ((i * 7) % 4) / 3
        exr = sxr + run
        eyr = syr + run * slp
        # wall blocks its own column: streaks crossing the wall left face stop there
        if sxr < wx - 26 and exr > wx - 26:
            exr = wx - 26
            eyr = syr + (exr - sxr) * slp
        b += line(sxr, syr, exr, eyr, RAIN, wdt, op=op)
        if i % 3 == 0:
            b += circ(exr, eyr, wdt * 0.9, RAIN_D, op=op)
    # open-sky streaks that reach the funnel rim (gauge in partly rained sky = natural partial catch)
    for sxr in (gx - 150, gx + 40):
        b += line(sxr, 150, gx + (sxr - gx) * 0.1, fy - 8, RAIN, 2.2, op=0.85)
        b += circ(gx + (sxr - gx) * 0.1, fy - 8, 3.2, RAIN)
    # leeward pool connected to the wall base
    pool_y = base - 2
    b += ell(wx + 30, pool_y, 50, 13, 'url(#pool)', 'none', 0, 0.9)
    b += ell(wx + 22, pool_y - 3, 16, 4, '#ffffff', 'none', 0, 0.5)
    for dx in (-20, 0, 20, 38):
        b += path(f'M {wx + 26 + dx * 0.3:g} {pool_y - 26:g} q 4 8 0 12 q -4 -4 0 -12 z', RAIN, 'none', 0, 0.9)
    b += txt(60, 64, 'wind-driven rain', 14, 'bold', SUB, 'start', ls=0.5)
    b += txt((wx + gx) / 2 - 60, wt - 16, 'rain shadow', 13, 'bold', SUB, ls=0.4)
    b += txt(gx - 70, fy + 26, 'undercatch', 13, 'bold', RED, 'end', ls=0.4)
    b += line(gx - 60, fy + 8, gx - 60, fy + 22, RED, 3)
    b += path(f'M {gx - 60:g} {fy + 22:g} l -5 -9 m 5 9 l 5 -9', 'none', RED, 3)
    b += '</g>'
    return b


def legend():
    # Colormap tucked into the top-right corner of the canvas.
    lw, lh = 26, 168
    lx = W - 130
    ly = 104
    bands = [(C4, '> 45'), (C3, '26.5-45'), (C2, '14-26.5'), (C1, '< 14')]
    bh = lh / 4
    b = '<g id="legend">'
    b += rect(lx - 8, ly - 34, lw + 16, lh + 44, '#ffffff', 10, '#e2ded4', 1)
    b += txt(lx + lw / 2, ly - 16, 'WMO class', 12, 'bold', SUB, ls=0.5)
    for i, (c, lab) in enumerate(bands):
        b += rect(lx, ly + i * bh, lw, bh, c, 0)
        b += txt(lx + lw + 8, ly + i * bh + bh / 2 + 4, lab, 12, 'normal', SUB, 'start')
    b += '</g>'
    return b


def defs():
    return ('<defs>'
            '<linearGradient id="hd" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + SKY + '"/><stop offset="100%" stop-color="' + SKY_D + '"/></linearGradient>'
            '<linearGradient id="post" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + METAL + '"/><stop offset="100%" stop-color="' + METAL_D + '"/></linearGradient>'
            '<linearGradient id="body" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#e9eef3"/><stop offset="100%" stop-color="#c3ccd4"/></linearGradient>'
            '<linearGradient id="funnel" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#dde5ec"/></linearGradient>'
            '<linearGradient id="wall" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + WALL + '"/><stop offset="100%" stop-color="' + WALL_D + '"/></linearGradient>'
            '<linearGradient id="tower" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + TOWER + '"/><stop offset="100%" stop-color="' + TOWER_D + '"/></linearGradient>'
            '<linearGradient id="trunk" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + TRUNK + '"/><stop offset="100%" stop-color="' + TRUNK_D + '"/></linearGradient>'
            '<linearGradient id="pool" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="' + RAIN + '"/><stop offset="100%" stop-color="' + RAIN_D + '"/></linearGradient>'
            '<linearGradient id="shadow" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="' + WALL_D + '" stop-opacity="0.30"/><stop offset="100%" stop-color="' + WALL_D + '" stop-opacity="0.02"/></linearGradient>'
            '</defs>')


def build():
    """Assemble the figure and return it as an XML-validated SVG string."""
    body = defs()
    # No background rectangle: the canvas is fully transparent.
    body += '<g id="header">'
    body += txt(W / 2, 38, 'One gauge, one scan:', 25, 'bold', INK, ls=0.3)
    body += txt(W / 2, 66, 'obstruction quantification and optimal placement with wind-driven rain', 17, 'bold', SUB, ls=0.2)
    body += rect(50, 80, W - 100, 4, 'url(#hd)', 2)
    body += '</g>'
    g, gb = ground()
    body += g
    pb, ptop = pluvio(gb[0], gb[1])
    body += wind_zone(gb[0], ptop, gb[1])
    body += obstacle_zone(gb[0], ptop, gb[1])
    body += pb
    body += legend()

    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">{body}</svg>'
    ET.fromstring(svg)  # fail fast on malformed markup
    return svg


def main():
    ap = argparse.ArgumentParser(description='Build the pluvioscope overview figure.')
    ap.add_argument('--png', action='store_true', help='also render pluvioscope_overview.png (needs cairosvg)')
    ap.add_argument('--png-bg', default='', help='composite the png on a colour; default keeps it transparent')
    args = ap.parse_args()

    svg = build()
    with open(SVG_OUT, 'w') as fh:
        fh.write(svg)
    print(f'wrote {SVG_OUT} ({len(svg)} bytes, xml-valid)')

    if args.png:
        try:
            import cairosvg
        except ImportError:
            print('skipped png: cairosvg not installed (pip install cairosvg)')
            return 1
        extra = {'background_color': args.png_bg} if args.png_bg else {}
        cairosvg.svg2png(bytestring=svg.encode(), write_to=PNG_OUT, output_width=1400, **extra)
        print(f'wrote {PNG_OUT}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
