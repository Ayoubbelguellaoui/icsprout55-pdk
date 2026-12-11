#!/usr/bin/env python3
"""Seal-ring / chip-frame generator for the ICS55 mask data-prep kit.

Implements the DRM V1.1.9 section 3.3.46 seal-ring layout structure as a GDS
generator:

  SR.1   seal-ring data width                       A = 10 um
  SR.2   assembly isolation width                   B = 10 um
  SR.3   outer seal-ring metal to window edge       C = 2  um
  SR.4   inner<->outer seal-ring metal distance     D = 2  um
  SR.5   outer seal-ring metal width                E = 2  um
  SR.6   inner seal-ring metal width                F = 4  um
  SR.7   RDL to window edge                         G = 4.5 um
  SR.8   RDL width                                  H = 5.5 um
  SR.9   RV (passivation) bar to window edge        I = 6.5 um
  SR.10  RV bar width                               J = 3  um
  SR.23  45-degree corner bend (>= 50 um region)

Geometry model
--------------
The seal ring is a band running around the die just inside the scribe "window"
edge.  Measured inward from the window edge the band stacks as:

    0 --C(2)--> outer metal E(2) --D(2)--> inner metal F(4) --  = 10 um (SR.1)

The RDL ring (G=4.5, H=5.5) and RV ring (I=6.5, J=3) are passivation/reroute
rings stacked over the same band on their own layers.  Every ring is drawn on
the metal stack (MET1..METn) so the seal ring is a stacked metal column; the
fine via/bar fill that ties the metals together (SR.11..SR.19) is generated as
the `.bar` via layers along the rings.  Corners are chamfered at 45 degrees
(SR.23) to relieve scribe stress.

Layers (ICS55 drawn GDS numbers, from the mask layer map):
  frame 183/4, SRINGBLK 354/12, ACT 2/1, PP 53/1,
  METn 80+n/1, VIAn.bar 90+n/7, RDL 123/1, RV 120/1.

This is a representative structural generator: it emits the SR.1-SR.10 ring
structure, the frame and the SRINGBLK marker band, plus `.bar` via rails.  The
detailed square/bar via fill counts (SR.11-SR.19) are parameterised and
simplified; treat the output as a starting point to be checked by the DRC deck
(`drc/modules/sealring.drc`) before sign-off.
"""
import argparse
from pathlib import Path

import klayout.db as db

# --- rule values (DRM V1.1.9 3.3.46.5), in um ---
SR = {
    "A": 10.0,    # seal-ring width
    "B": 10.0,    # assembly isolation width
    "C": 2.0,     # outer metal to window edge
    "D": 2.0,     # inner<->outer metal distance
    "E": 2.0,     # outer metal width
    "F": 4.0,     # inner metal width
    "G": 4.5,     # RDL to window edge
    "H": 5.5,     # RDL width
    "I": 6.5,     # RV to window edge
    "J": 3.0,     # RV width
}

# ICS55 GDS layer/datatype
FRAME = (183, 4)
SRINGBLK = (354, 12)
ACT = (2, 1)
PP = (53, 1)
RDL = (123, 1)
RV = (120, 1)


def met(n):
    return (80 + n, 1)


def via_bar(n):
    return (90 + n, 7)


def chamfered_rect(x1, y1, x2, y2, c):
    """A rectangle with its four corners cut at 45 degrees (cut size c)."""
    c = min(c, (x2 - x1) / 2, (y2 - y1) / 2)
    pts = [
        (x1 + c, y1), (x2 - c, y1), (x2, y1 + c), (x2, y2 - c),
        (x2 - c, y2), (x1 + c, y2), (x1, y2 - c), (x1, y1 + c),
    ]
    return db.Polygon([db.Point(int(round(px * 1000)), int(round(py * 1000)))
                       for px, py in pts])


def inset(die, off):
    """Rectangle inset by `off` um from the die/window edge."""
    x1, y1, x2, y2 = die
    return (x1 + off, y1 + off, x2 - off, y2 - off)


def ring_region(die, off, width, chamfer):
    """A chamfered ring: inset(off) minus inset(off+width)."""
    outer = chamfered_rect(*inset(die, off), chamfer)
    inner = chamfered_rect(*inset(die, off + width), chamfer)
    return db.Region(outer) - db.Region(inner)


def build(die_w, die_h, nmet, chamfer, out_path):
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("SEALRING")
    die = (0.0, 0.0, float(die_w), float(die_h))

    def add(lay, region):
        li = ly.layer(*lay)
        top.shapes(li).insert(region)

    # frame: layout boundary square (drawn as a thin outline ring)
    add(FRAME, ring_region(die, 0.0, 0.5, chamfer))

    # SRINGBLK marker band covers the whole seal-ring width A
    add(SRINGBLK, ring_region(die, SR["C"], SR["A"], chamfer))

    # passivation / reroute rings
    add(RDL, ring_region(die, SR["G"], SR["H"], chamfer))
    add(RV, ring_region(die, SR["I"], SR["J"], chamfer))

    # stacked metal rings: outer (E) at C, inner (F) at C+E+D
    inner_off = SR["C"] + SR["E"] + SR["D"]
    for n in range(1, nmet + 1):
        add(met(n), ring_region(die, SR["C"], SR["E"], chamfer))     # outer metal
        add(met(n), ring_region(die, inner_off, SR["F"], chamfer))   # inner metal
        # via.bar rails between the two metal rings (ties the stack)
        if n < nmet:
            add(via_bar(n), ring_region(die, SR["C"] + SR["E"], SR["D"], chamfer))

    # ACT / PP under the ring
    add(ACT, ring_region(die, SR["C"], SR["A"], chamfer))
    add(PP, ring_region(die, SR["C"], SR["A"], chamfer))

    ly.write(str(out_path))
    return out_path


def main():
    ap = argparse.ArgumentParser(description="ICS55 seal-ring generator")
    ap.add_argument("--die-w", type=float, default=2000.0, help="die width um")
    ap.add_argument("--die-h", type=float, default=2000.0, help="die height um")
    ap.add_argument("--metals", type=int, default=6, help="metal stack count")
    ap.add_argument("--chamfer", type=float, default=30.0,
                    help="45-degree corner chamfer um (SR.23 region >= 50 um)")
    ap.add_argument("--out", type=Path, default=Path("sealring.gds"))
    args = ap.parse_args()
    p = build(args.die_w, args.die_h, args.metals, args.chamfer, args.out)
    print(f"seal ring -> {p}  ({args.die_w}x{args.die_h} um, {args.metals} metals)")


if __name__ == "__main__":
    main()
