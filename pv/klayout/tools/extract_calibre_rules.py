#!/usr/bin/env python3
"""Extract the rule universe from the golden Calibre TVF decks.

Sources (relative to the PDK root):
  pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc   main DRC deck
  pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.ant   antenna deck

Output: pv/klayout/tests/rules_calibre.json
  [{block, desc, body, deck, line}, ...]

This is build tooling for the KLayout port: the Calibre deck is the golden
semantics reference.  No Calibre code is copied into the KLayout decks; this
tool only indexes rule names/descriptions for the coverage matrix.
"""
import json
import re
import sys
from pathlib import Path

PDK_ROOT = Path(__file__).resolve().parents[3]
DRC = PDK_ROOT / "pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc"
ANT = PDK_ROOT / "pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.ant"
OUT = PDK_ROOT / "pv/klayout/tests/rules_calibre.json"

SKIP = {"VERBATIM", "GROUP", "DRC", "LAYOUT", "PRECISION", "RESOLUTION", "FLAG"}

# Rule blocks appear as `RULECHECK NAME {` or bare `NAME {` inside VERBATIM
# SVRF sections; both are Calibre rule definitions.
BLOCK_RE = re.compile(r"^(?:RULECHECK\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*\{\s*$")


def parse_blocks(text, deck):
    """Return rule blocks with their @ description, at any nesting depth."""
    lines = text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        m = BLOCK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        name = m.group(1)
        if name in SKIP:
            # Do not consume wrapper blocks (e.g. VERBATIM): scan inside them,
            # the rule blocks we want are nested in there.
            i += 1
            continue
        start = i
        depth = 1
        body = []
        i += 1
        while i < len(lines) and depth > 0:
            line = lines[i]
            depth += line.count("{") - line.count("}")
            if depth > 0:
                body.append(line)
            i += 1
        desc = ""
        for b in body:
            dm = re.match(r"^\s*@\s*(.*)$", b)
            if dm:
                desc = dm.group(1).strip()
                break
        stmt = "\n".join(b for b in body if b.strip() and not b.strip().startswith("@"))
        blocks.append(
            {
                "block": name,
                "desc": desc,
                "body": stmt,
                "deck": deck,
                "line": start + 1,
            }
        )
    return blocks


def main():
    blocks = []
    for path, deck in ((DRC, "drc"), (ANT, "ant")):
        if not path.exists():
            print(f"warning: missing {path}", file=sys.stderr)
            continue
        blocks.extend(parse_blocks(path.read_text(errors="replace"), deck))
    OUT.write_text(json.dumps(blocks, indent=1))
    names = [b["block"] for b in blocks]
    dup = {n for n in names if names.count(n) > 1}
    print(f"extracted {len(blocks)} rule blocks -> {OUT.relative_to(PDK_ROOT)}")
    print(f"duplicate block names: {sorted(dup) if dup else 'none'}")


if __name__ == "__main__":
    main()
