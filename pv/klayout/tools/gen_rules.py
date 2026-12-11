#!/usr/bin/env python3
"""Translate the golden Calibre rule blocks into KLayout DRC + a coverage matrix.

Reads tests/rules_calibre.json (extracted golden blocks).  A small SVRF->KLayout
translator turns the regular check forms (width/space/separation/enclosure/area/
size) plus simple boolean layer expressions into real KLayout DRC code in
drc/modules/gen_rules.drc.  Complex bodies are recorded in tests/rules.yaml as
`pending` (hand port) or `n/a` (guideline / documentation).

Outputs (GENERATED):
  drc/modules/gen_rules.drc   machine-translated rule checks
  tests/rules.yaml            coverage scoreboard (every golden block)
  tests/testcases_gen.py      auto unit tests for translated checks

Usage:
  python3 pv/klayout/tools/gen_rules.py
"""
import json
import re
from pathlib import Path

KLAYOUT = Path(__file__).resolve().parents[1]
RULES_JSON = KLAYOUT / "tests/rules_calibre.json"
OUT_DRC = KLAYOUT / "drc/modules/gen_rules.drc"
OUT_YAML = KLAYOUT / "tests/rules.yaml"
OUT_TC = KLAYOUT / "tools/testcases_gen.py"

import sys
sys.path.insert(0, str(KLAYOUT / "tools"))
from testcases_lib import drawable  # noqa: E402

NODRC = "NODRC_AREA"

# layer alias: golden SVRF name -> derived.drc variable
ALIAS = {
    "AA": "AA", "ACT": "AA", "NW": "NW", "NW1": "NW", "PSUB": "PSUB",
    "DNW": "DNW", "PO": "PO", "POLY": "PO", "CT": "CT", "HRP": "HRP",
    "SAB": "SAB", "SDN": "SDN", "SDP": "SDP", "NP": "SDN", "PP": "SDP",
    "NACT": "NACT", "PACT": "PACT", "NGATE": "NGATE", "PGATE": "PGATE",
    "M1": "M1", "M2": "M2", "M3": "M3", "M4": "M4", "M5": "M5", "M6": "M6",
    "M7": "M7", "M8": "M8",
    "V1": "V1", "V2": "V2", "V3": "V3", "V4": "V4", "V5": "V5", "V6": "V6",
    "V7": "V7",
    "T2M1": "T2M1", "T2M2": "T2M2", "T4M1": "T4M1", "T4M2": "T4M2",
    "T8M1": "T8M1", "T8M2": "T8M2",
    "T2V1": "T2V1", "T2V2": "T2V2", "T4V1": "T4V1", "T4V2": "T4V2",
    "T8V1": "T8V1", "T8V2": "T8V2",
    "RDL": "RDL", "RDLV": "RDLV", "PA": "PA", "ALPA": "ALPA", "GRID": "GRID",
    "DEUPAD": "DEUPAD", "COVER": "RDLPA2", "FUSE": "FUSE",
    "NODRC": NODRC, "CHIPBLK": "CHIPEDGE",
    "AADUM": "AADUM", "PODUM": "PODUM",
    "M1DUM": "M1DUM", "M2DUM": "M2DUM", "M3DUM": "M3DUM", "M4DUM": "M4DUM",
    "M5DUM": "M5DUM", "M6DUM": "M6DUM", "M7DUM": "M7DUM", "M8DUM": "M8DUM",
    "AADUMB": "AADUMB", "PODUMB": "PODUMB",
    "M1DUMB": "M1DUMB", "M2DUMB": "M2DUMB", "M3DUMB": "M3DUMB",
    "M4DUMB": "M4DUMB", "M5DUMB": "M5DUMB", "M6DUMB": "M6DUMB",
    "M7DUMB": "M7DUMB", "M8DUMB": "M8DUMB",
}

# variable names that already exist in layers.drc / derived.drc (used verbatim)
def _defined_vars():
    names = set()
    for f in (KLAYOUT / "drc/common/layers.drc", KLAYOUT / "drc/common/derived.drc"):
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            line = line.split("#")[0]
            for m in re.finditer(r"(?:^|[,;]\s*|\s)([A-Za-z_][A-Za-z0-9_]*)\s*=", line):
                names.add(m.group(1))
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if m:
                names.add(m.group(1))
    return names


KNOWN = _defined_vars()


def desc_esc(s):
    return (s or "").replace('"', "'").replace("\\", "").replace("\n", " ")[:200]


def norm(b):
    b = b.replace("\\\n", " ")
    b = re.sub(r"\bINTERNAL\b", "INT", b)
    b = re.sub(r"\bEXTERNAL\b", "EXT", b)
    b = re.sub(r"ABUT\s*<\s*90", "ABUT<90", b)
    b = re.sub(r"ABUT\s*<\s*=\s*90", "ABUT==90", b)
    b = re.sub(r"\s+", " ", b)
    return b.strip()


# ---------------------------------------------------------------------------
# expression translator: SVRF boolean/relational -> KLayout
# ---------------------------------------------------------------------------

TOKEN = re.compile(
    r"\(|\)|\bAND\b|\bOR\b|\bNOT\b|\bINTERACT\b|\bINSIDE\b|\bOVERLAP\b|"
    r"\bTOUCH\b|\bNOT\s+OUTSIDE\b|[A-Za-z_][A-Za-z0-9_]*|\d+\.?\d*")


def translate_expr(e):
    """Translate a simple SVRF layer expression to KLayout Ruby.

    Supports AND/OR/NOT, parens, INTERACT/INSIDE/OVERLAP and identifiers.
    Returns None if the expression contains constructs we don't model."""
    e = e.strip()
    if not e:
        return None
    if re.search(r"\b(DFM|SKEW|SIZE|HOLES|AREA|ENC|INT|EXT|RECTANGLE|COIN|"
                 r"EXPAND|ENCLOSE|WITH|ANGLE|LENGTH)\b", e):
        return None
    toks = [t for t in TOKEN.findall(e) if t.strip()]
    # reconstruct full token stream (NOT OUTSIDE glued)
    out = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "NOT" and i + 1 < len(toks) and toks[i + 1] == "OUTSIDE":
            out.append("NOT_OUTSIDE")
            i += 2
            continue
        out.append(t)
        i += 1
    try:
        node, pos = parse_or(out, 0)
        if pos != len(out):
            return None
        return node
    except Exception:
        return None


def parse_or(t, i):
    left, i = parse_and(t, i)
    while i < len(t) and t[i] == "OR":
        right, i = parse_and(t, i + 1)
        left = f"({left} + {right})"
    return left, i


def parse_and(t, i):
    left, i = parse_unary(t, i)
    while i < len(t) and t[i] in ("AND", "NOT", "INTERACT", "INSIDE",
                                  "OVERLAP", "NOT_OUTSIDE", "TOUCH"):
        op = t[i]
        right, i = parse_unary(t, i + 1)
        left = {
            "AND": f"({left} & {right})",
            "NOT": f"({left} - {right})",
            "INTERACT": f"{left}.interacting({right})",
            "INSIDE": f"{left}.inside({right})",
            "OVERLAP": f"{left}.overlapping({right})",
            "NOT_OUTSIDE": f"{left}.interacting({right})",
            "TOUCH": f"{left}.interacting({right})",
        }[op]
    return left, i


def parse_unary(t, i):
    return parse_atom(t, i)


def parse_atom(t, i):
    if i < len(t) and t[i] == "(":
        node, i = parse_or(t, i + 1)
        if i >= len(t) or t[i] != ")":
            raise ValueError("unbalanced")
        return node, i + 1
    if i < len(t) and re.match(r"^[A-Za-z_]", t[i]):
        name = t[i]
        if name in ("AND", "OR", "NOT", "INTERACT", "INSIDE", "OVERLAP",
                    "TOUCH", "NOT_OUTSIDE"):
            raise ValueError("unexpected op")
        if name in KNOWN:
            return name, i + 1
        var = ALIAS.get(name)
        if var is None or var not in KNOWN:
            raise ValueError(f"unknown layer {name}")
        return var, i + 1
    raise ValueError("bad atom")


def translate_expr_safe(e):
    return translate_expr(e)


# ---------------------------------------------------------------------------
# check translation
# ---------------------------------------------------------------------------

RE_CHECK = re.compile(
    r"^(INT|EXT|ENC|AREA)\s+(.+?)\s*<\s*([\d.]+)\s*(.*)$")
RE_EXACT = re.compile(
    r"^NOT\s+RECTANGLE\s+(.+?)\s*==\s*([\d.]+)\s+BY\s*==\s*([\d.]+)\s*(.*)$")


def excl_code(tail):
    mapped = set()
    for m in re.finditer(r"NOT\s+INSIDE(?:\s+EDGE)?\s+(?:\(([^)]+)\)|([A-Za-z0-9_]+))",
                         tail or ""):
        grp = m.group(1) or m.group(2) or ""
        for tok in re.split(r"\s+OR\s+|\s*,\s*", grp):
            tok = tok.strip()
            if tok:
                mapped.add(tok if tok != "NODRC" else NODRC)
    if not mapped:
        return ""
    return ".not_inside(" + " + ".join(sorted(mapped)) + ")"


def check_to_code(check, block, desc):
    """Translate one check string to a KLayout output statement (or None)."""
    c = check.strip()
    m = RE_EXACT.match(c)
    if m:
        lay_e, w, h, tail = m.groups()
        lay_e = lay_e.strip()
        lay = lay_e if lay_e in KNOWN else ALIAS.get(lay_e)
        if lay is None or lay not in KNOWN:
            return None
        code = (f"({lay} - {lay}.rectangles.with_bbox_min({w}.um, {h}.um)"
                f".with_bbox_max({w}.um, {h}.um)){excl_code(tail)}"
                f".output(\"{block}\", \"{desc_esc(desc)}\")")
        return code

    m = RE_CHECK.match(c)
    if not m:
        return None
    op, args, val, opts = m.groups()
    if "RECTANGLE" in opts or "GOOD" in opts or "OUTSIDE ALSO" in c:
        return None
    toks = args.split()
    def tr(s):
        v = translate_expr_safe(s)
        return v
    try:
        if op == "INT" and len(toks) == 1:
            lay = tr(toks[0])
            if lay is None:
                return None
            return (f"{lay}.width({val}.um){excl_code(opts)}"
                    f".output(\"{block}\", \"{desc_esc(desc)}\")")
        if op == "EXT" and len(toks) == 1:
            lay = tr(toks[0])
            if lay is None:
                return None
            return (f"{lay}.space({val}.um){excl_code(opts)}"
                    f".output(\"{block}\", \"{desc_esc(desc)}\")")
        if op == "EXT" and len(toks) == 2:
            l1 = tr(toks[0])
            l2 = tr(toks[1])
            if l1 is None or l2 is None:
                return None
            return (f"{l1}.separation({l2}, {val}.um){excl_code(opts)}"
                    f".output(\"{block}\", \"{desc_esc(desc)}\")")
        if op == "ENC" and len(toks) == 2:
            l1 = tr(toks[0])
            l2 = tr(toks[1])
            if l1 is None or l2 is None:
                return None
            return (f"{l2}.enclosing({l1}, {val}.um){excl_code(opts)}"
                    f".output(\"{block}\", \"{desc_esc(desc)}\")")
        if op == "AREA" and len(toks) == 1:
            lay = tr(toks[0])
            if lay is None:
                return None
            return (f"{lay}.with_area(nil, {val}.um2){excl_code(opts)}"
                    f".output(\"{block}\", \"{desc_esc(desc)}\")")
        if op == "AREA":
            # AREA ((HOLES L INNER) NOT L) < v  handled by hole form
            hm = re.match(
                r"^\(\(\s*HOLES\s+([A-Za-z0-9_]+)\s+INNER\s*\)\s*NOT\s+([A-Za-z0-9_]+)\)$",
                args.strip())
            if hm:
                l1 = hm.group(1)
                return (f"{l1}.holes.with_area(nil, {val}.um2){excl_code(opts)}"
                        f".output(\"{block}\", \"{desc_esc(desc)}\")")
    except Exception:
        return None
    return None


def split_outlayers(body):
    """Split a body into (prefix_alias_list, check_strings)."""
    b = norm(body)
    checks = []
    # split OUTLAYER clauses at '|' boundaries and across statements
    parts = re.split(r"\s*\|\s*", b)
    for p in parts:
        p = p.strip()
        # strip leading SETLAYER defs within the clause
        p = re.sub(r"^SETLAYER\s+[A-Za-z0-9_]+\s*=\s*[^|]*", "", p).strip()
        if p.startswith("OUTLAYER"):
            p = p[len("OUTLAYER"):].strip()
        if p.startswith("(") and p.endswith(")"):
            # peel one balanced outer paren group that wraps the check
            depth = 0
            wrap = True
            for idx, ch in enumerate(p):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0 and idx != len(p) - 1:
                        wrap = False
                        break
            if wrap:
                inner = p[1:-1]
                # split trailing NOT INSIDE tail outside the check paren
                checks.append(inner)
                continue
        if re.match(r"^(INT|EXT|ENC|AREA|NOT)\b", p):
            checks.append(p)
    return checks


class Rule:
    def __init__(self, block, desc, line, status, kind, codes=None, reason=""):
        self.block, self.desc, self.line = block, desc, line
        self.status, self.kind = status, kind
        self.codes = codes or []
        self.reason = reason


def classify(block, desc, body, line):
    b = norm(body)
    # density
    if "DENSITY" in b:
        return Rule(block, desc, line, "density", "density", [],
                    "density check -> density deck")
    # guideline families
    if re.match(r"^(LU_|ESD|ESDN|ESDP)", block):
        return Rule(block, desc, line, "pending", "guideline", [],
                    "guideline rule; needs manual port from DRM 3.3 text")

    codes = []
    for check in split_outlayers(body):
        # strip trailing NOT INSIDE tail from the check for the matcher by
        # keeping it (check_to_code uses opts for exclusions)
        code = check_to_code(check, block, desc)
        if code:
            codes.append(code)
    if codes:
        return Rule(block, desc, line, "done", "generated", codes)
    return Rule(block, desc, line, "pending", "complex", [],
                "multi-statement body; manual port required")


def main():
    data = json.loads(RULES_JSON.read_text())
    rules = data["rules"] if isinstance(data, dict) and "rules" in data else data
    seen = {}
    for r in rules:
        seen.setdefault(r["block"], r)

    rows = []
    for blk, r in sorted(seen.items()):
        rows.append(classify(blk, r.get("desc", ""), r.get("body", ""),
                             r.get("line", 0)))

    # --- auto unit tests first (so we know which rules are tested) ---
    tested = write_testcases(rows)

    # --- gen_rules.drc ---
    out = [
        "# GENERATED by tools/gen_rules.py -- DO NOT EDIT BY HAND",
        "# Machine-translated rule checks from the golden Calibre deck",
        "# (pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc).  Category names",
        "# are the golden block names; see tests/rules.yaml for DRM cross refs.",
        "#",
        "# Layer variables are defined in drc/common/derived.drc and layers.drc.",
        "# Operator map is documented in docs/CONVENTIONS.md.",
        "",
    ]
    nd = 0
    for rule in rows:
        if not rule.codes:
            continue
        nd += 1
        out.append(f"# {rule.block}: {rule.desc}")
        for code in rule.codes:
            out.append(f"if true\n  {code}\nend")
    OUT_DRC.write_text("\n".join(out) + "\n")
    print(f"wrote {OUT_DRC.relative_to(KLAYOUT.parent)} ({nd} rules translated)")

    # --- rules.yaml ---
    y = [
        "# GENERATED by tools/gen_rules.py -- DO NOT EDIT BY HAND",
        "# Coverage scoreboard: every golden Calibre block and its port status.",
        "# status: done | pending | n/a | density",
        "#   done    = implemented in drc/modules/gen_rules.drc + unit test",
        "#   pending = needs manual port (complex body)",
        "#   density = implemented in the density deck",
        "---",
    ]
    for rule in rows:
        y.append(f"- block: {rule.block}")
        y.append(f"  status: {rule.status}")
        y.append(f"  kind: {rule.kind}")
        y.append(f"  line: {rule.line}")
        if rule.status == "done":
            y.append(f"  test: {'auto' if rule.block in tested else 'manual-needed'}")
        if rule.desc:
            y.append(f"  desc: \"{desc_esc(rule.desc)}\"")
        if rule.reason:
            y.append(f"  reason: \"{desc_esc(rule.reason)}\"")
    OUT_YAML.write_text("\n".join(y) + "\n")
    n_done = sum(1 for r in rows if r.status == "done")
    print(f"wrote {OUT_YAML.relative_to(KLAYOUT.parent)} "
          f"({n_done} done / {len(rows)} total)")

    write_testcases(rows)


def write_testcases(rows):
    tc = [
        "# GENERATED by tools/gen_rules.py -- DO NOT EDIT BY HAND",
        "# Auto unit tests for the machine-translated checks.  Each violating case",
        "# draws minimal geometry that trips the rule; the clean twin checks silence.",
        "from testcases_lib import case, box, poly",
        "",
    ]
    tested = set()
    for rule in rows:
        if not rule.codes:
            continue
        lines = gen_case(rule)
        real = any(l.lstrip().startswith("case(") for l in lines)
        tc.append(f"# {rule.block}: {rule.desc}")
        tc.extend(lines)
        if real:
            tested.add(rule.block)
    OUT_TC.write_text("\n".join(tc) + "\n")
    print(f"wrote {OUT_TC.relative_to(KLAYOUT.parent)} ({len(tested)} tested rules)")
    return tested


def gen_case(rule):
    """Minimal geometric unit tests for the first translated check of a rule."""
    code = rule.codes[0]
    name = rule.block
    safe = re.sub(r"[^A-Za-z0-9_]", "_", name)

    def todo():
        return [f"# TODO(manual): unit test for {name} (layer not drawable)"]

    lines = []
    m = re.match(r"([A-Za-z0-9_]+)\.width\(([\d.]+)\.um\)", code)
    if m:
        lay, val = m.groups()
        if not drawable(lay):
            return todo()
        nm = int(round(float(val) * 1000))
        lines += [
            f"case(\"{safe}\", \"width {val} on {lay}\",",
            f"     shapes=[(\"{lay}\", box(0, 0, {max(nm-20,10)}, 1000))],",
            f"     expect=[\"{name}\"])",
            f"case(\"{safe}_clean\", \"{lay} width ok\",",
            f"     shapes=[(\"{lay}\", box(0, 0, {nm}, 1000))],",
            f"     expect=[])",
        ]
        return lines
    m = re.match(r"([A-Za-z0-9_]+)\.space\(([\d.]+)\.um\)", code)
    if m:
        lay, val = m.groups()
        if not drawable(lay):
            return todo()
        nm = int(round(float(val) * 1000))
        gap = max(nm - 20, 10)
        lines += [
            f"case(\"{safe}\", \"space {val} on {lay}\",",
            f"     shapes=[(\"{lay}\", box(0, 0, 400, 1000)),",
            f"             (\"{lay}\", box({400+gap}, 0, {800+gap}, 1000))],",
            f"     expect=[\"{name}\"])",
            f"case(\"{safe}_clean\", \"{lay} space ok\",",
            f"     shapes=[(\"{lay}\", box(0, 0, 400, 1000)),",
            f"             (\"{lay}\", box({400+nm}, 0, {800+nm}, 1000))],",
            f"     expect=[])",
        ]
        return lines
    m = re.match(r"([A-Za-z0-9_]+)\.separation\(([A-Za-z0-9_]+), ([\d.]+)\.um\)", code)
    if m:
        l1, l2, val = m.groups()
        if not (drawable(l1) and drawable(l2)):
            return todo()
        nm = int(round(float(val) * 1000))
        gap = max(nm - 20, 10)
        lines += [
            f"case(\"{safe}\", \"separation {val} {l1}/{l2}\",",
            f"     shapes=[(\"{l1}\", box(0, 0, 400, 1000)),",
            f"             (\"{l2}\", box({400+gap}, 0, {800+gap}, 1000))],",
            f"     expect=[\"{name}\"])",
            f"case(\"{safe}_clean\", \"{l1}/{l2} separation ok\",",
            f"     shapes=[(\"{l1}\", box(0, 0, 400, 1000)),",
            f"             (\"{l2}\", box({400+nm}, 0, {800+nm}, 1000))],",
            f"     expect=[])",
        ]
        return lines
    m = re.match(r"([A-Za-z0-9_]+)\.enclosing\(([A-Za-z0-9_]+), ([\d.]+)\.um\)", code)
    if m:
        l2, l1, val = m.groups()
        if not (drawable(l1) and drawable(l2)):
            return todo()
        nm = int(round(float(val) * 1000))
        enc_bad = max(nm - 20, 5)
        lines += [
            f"case(\"{safe}\", \"enclosure {val} {l2} over {l1}\",",
            f"     shapes=[(\"{l2}\", box(0, 0, 1000, 1000)),",
            f"             (\"{l1}\", box({enc_bad}, {enc_bad}, {1000-enc_bad}, {1000-enc_bad}))],",
            f"     expect=[\"{name}\"])",
            f"case(\"{safe}_clean\", \"{l2} enclosure ok\",",
            f"     shapes=[(\"{l2}\", box(0, 0, 1000, 1000)),",
            f"             (\"{l1}\", box({nm}, {nm}, {1000-nm}, {1000-nm}))],",
            f"     expect=[])",
        ]
        return lines
    m = re.match(r"([A-Za-z0-9_]+)\.with_area\(nil, ([\d.]+)\.um2\)", code)
    if m:
        lay, val = m.groups()
        if not drawable(lay):
            return todo()
        nm2 = int(round(float(val) * 1_000_000))
        side = max(int(nm2 ** 0.5) - 20, 10)
        okside = max(int(nm2 ** 0.5) + 20, 10)
        lines += [
            f"case(\"{safe}\", \"area {val} on {lay}\",",
            f"     shapes=[(\"{lay}\", box(0, 0, {side}, {side}))],",
            f"     expect=[\"{name}\"])",
            f"case(\"{safe}_clean\", \"{lay} area ok\",",
            f"     shapes=[(\"{lay}\", box(0, 0, {okside}, {okside}))],",
            f"     expect=[])",
        ]
        return lines
    return []


if __name__ == "__main__":
    main()
