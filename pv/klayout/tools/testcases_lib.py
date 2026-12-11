#!/usr/bin/env python3
"""Unit test case API for the ICS55 KLayout deck.

Used by tools/testcases_*.py.  Run with tools/run_tests.py:

    klayout -b -r pv/klayout/tools/run_tests.py        # all cases
    klayout -b -r pv/klayout/tools/run_tests.py -rd only=ACT-W            # filter
    klayout -b -r pv/klayout/tools/run_tests.py -rd verbose=1

Geometry is drawn in nm (dbu = 0.001um).
"""
import json
import re
from pathlib import Path

KLAYOUT_DIR = Path(__file__).resolve().parents[1]
LAYERS_JSON = KLAYOUT_DIR / "tests/layers.json"

_registry = []


# --- layer constants -------------------------------------------------------
def _load_layers():
    data = json.loads(LAYERS_JSON.read_text())
    out = {}
    for key, e in data["layers"].items():
        out[e["var"]] = (e["gds_layer"], e["gds_datatype"])
        if e.get("calibre_name") and e["calibre_name"] not in out:
            out[e["calibre_name"]] = (e["gds_layer"], e["gds_datatype"])
        if e.get("name") and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", e["name"]) and e["name"] not in out:
            out[e["name"]] = (e["gds_layer"], e["gds_datatype"])
    return out


L = _load_layers()


def _load_derived():
    """Map derived.drc variable -> its dominant source input GDS pair.

    Handles `NAME = INPUTVAR`, `NAME = INPUTVAR +/- ...`, `NAME = INPUTVAR & ...`.
    Returns NAME -> (layer, datatype) for drawing test geometry."""
    d = {}
    f = KLAYOUT_DIR / "drc/common/derived.drc"
    if not f.exists():
        return d
    for line in f.read_text().splitlines():
        line = line.split("#")[0].strip()
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$", line)
        if not m:
            continue
        name, expr = m.groups()
        # first identifier in the RHS that resolves to an input layer
        for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", expr):
            if tok in L:
                d[name] = L[tok]
                break
            if tok in d:
                d[name] = d[tok]
                break
    return d


DERIVED = _load_derived()


def lay(name):
    """GDS (layer, datatype) to DRAW on so that derived layer `name` appears."""
    if name in L:
        return L[name]
    if name in DERIVED:
        return DERIVED[name]
    raise KeyError(f"unknown layer {name!r}; add it to layers.json or derived.drc")


def drawable(name):
    return name in L or name in DERIVED


# --- geometry helpers ------------------------------------------------------
def box(x1, y1, x2, y2):
    return ("box", x1, y1, x2, y2)


def poly(points):
    return ("poly", points)


def case(name, desc, shapes, expect, expect_absent=None):
    """Register a unit test.

    shapes: list of (layer_name, geometry) with geometry from box()/poly().
    expect: rule ids that MUST fire in this cell.
    expect_absent: extra rule ids that must NOT fire (all others are checked
    anyway; this is for documentation).
    """
    _registry.append(
        {
            "name": name,
            "desc": desc,
            "shapes": shapes,
            "expect": sorted(set(expect)),
            "expect_absent": sorted(set(expect_absent or [])),
        }
    )


def all_cases():
    return list(_registry)
