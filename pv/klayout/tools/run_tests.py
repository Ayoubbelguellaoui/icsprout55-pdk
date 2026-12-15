#!/usr/bin/env python3
"""Unit test runner for the ICS55 KLayout DRC decks.

Run it *with KLayout* (needs klayout.db).  Configuration uses shell environment
variables (NOT -rd, which does not populate os.environ):

    klayout -b -r pv/klayout/tools/run_tests.py            # all cases
    ONLY=<regex> DECK=drc VERBOSE=1 klayout -b -r pv/klayout/tools/run_tests.py

Each case gets its own single-cell GDS and its own deck run (cases are isolated
because derived layers like CHIP=extent are global).  The report is checked for
the exact expected rule ids.
"""
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testcases_lib as lib  # noqa: E402

KLAYOUT_DIR = Path(__file__).resolve().parents[1]
BUILD_DECK = KLAYOUT_DIR / "tools/build_deck.py"
DECKS = {
    "drc": KLAYOUT_DIR / "drc/icsprout55.drc",
    "ant": KLAYOUT_DIR / "drc/icsprout55_ant.drc",
    "density": KLAYOUT_DIR / "drc/icsprout55_density.drc",
}

import testcases_gen  # noqa: E402,F401


def env(name, default=None):
    v = os.environ.get(name)
    return default if v in (None, "") else v


def build_case_gds(case, gds_path):
    ly = db.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("TOP")
    cache = {}
    for lname, geom in case["shapes"]:
        pair = lib.lay(lname)
        if pair not in cache:
            cache[pair] = ly.layer(*pair)
        li = cache[pair]
        if geom[0] == "box":
            _, x1, y1, x2, y2 = geom
            top.shapes(li).insert(db.Box(x1, y1, x2, y2))
        elif geom[0] == "poly":
            _, pts = geom
            top.shapes(li).insert(db.Polygon([db.Point(x, y) for x, y in pts]))
        else:
            raise ValueError(f"bad geometry {geom}")
    ly.write(str(gds_path))


def run_deck(deck_path, gds_path, rpt_path, log_path, rdopts):
    klayout_bin = env("KLAYOUT_BIN", "klayout")
    cmd = [klayout_bin, "-b", "-r", str(deck_path),
           "-rd", f"input={gds_path}", "-rd", f"report={rpt_path}"]
    for k, v in rdopts.items():
        cmd += ["-rd", f"{k}={v}"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    log_path.write_text((res.stdout or "") + (res.stderr or ""))
    return res.returncode


def parse_report(rpt_path):
    """Return the set of firing rule ids (categories with at least one item)."""
    tree = ET.parse(rpt_path)
    root = tree.getroot()
    cats = {}
    for cat in root.iter("category"):
        cid = cat.findtext("id") or cat.findtext("name")
        nm = cat.findtext("name") or cid
        if cid:
            cats[cid] = nm
    firing = set()
    for it in root.iter("item"):
        cat_id = it.findtext("category")
        if cat_id:
            firing.add(cats.get(cat_id, cat_id))
    return firing


def main():
    only = env("ONLY")
    deck_name = env("DECK", "drc")
    verbose = env("VERBOSE") == "1"
    cases = lib.all_cases()
    if only:
        rx = re.compile(only)
        cases = [c for c in cases if rx.search(c["name"])]
    if not cases:
        print("no test cases selected")
        return 1

    deck_path = DECKS.get(deck_name)
    if deck_path is None:
        print(f"unknown deck {deck_name!r}")
        return 1

    subprocess.run(["python3", str(BUILD_DECK)], capture_output=True)

    tmp = Path(tempfile.mkdtemp(prefix="ics55_drc_tests_"))
    npass = nfail = 0
    for c in cases:
        safe = re.sub(r"[^A-Za-z0-9_]", "_", c["name"])
        gds = tmp / f"{safe}.gds"
        rpt = tmp / f"{safe}.lyrdb"
        build_case_gds(c, gds)
        rc = run_deck(deck_path, gds, rpt, tmp / f"{safe}.log", c.get("rdopts", {}))
        if rc != 0 or not rpt.exists():
            nfail += 1
            print(f"FAIL {c['name']}: deck error (rc={rc}); "
                  f"{(tmp / (safe + '.log')).read_text()[-400:]}")
            continue
        got = parse_report(rpt)
        expected = set(c["expect"])
        missing = expected - got
        extra = got - expected
        if missing or extra:
            nfail += 1
            print(f"FAIL {c['name']}: missing={sorted(missing)} extra={sorted(extra)}")
        else:
            npass += 1
            if verbose:
                print(f"pass {c['name']} ({len(got)} fired)")
    print(f"\n{npass} passed, {nfail} failed, {len(cases)} total")
    if nfail:
        print(f"reports in {tmp}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
