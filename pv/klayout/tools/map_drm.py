#!/usr/bin/env python3
"""Map golden Calibre block names to DRM V1.1.9 rule IDs.

Reads tests/rules_calibre.json and the extracted DRM text (/tmp/opencode/drm.txt),
joins them on (family, check-type letter, number), and writes the DRM cross
reference into tests/rules.yaml (field `drm`) plus tests/drm_map.json.

Naming:
  DRM    ACT-W.1      family=ACT   type=W  num=1
  Calibre ACT_W_1     family=ACT   type=W  num=1
  DRM    ACTdm-S.1  <-> Calibre AADUM_S_1   (family alias)
  DRM    ACTres-R.1 <-> Calibre AAres_R_1   (family alias)

Loop-generated Calibre families (M2_*..M8_*, V1_*..V7_*, T2/T4/T8*) map to the
per-metal DRM families (METn-*, Vn-*, T2/T4/T8-*).

Run after gen_rules.py (it rewrites tests/rules.yaml in place, adding `drm:`).
"""
import json
import re
from pathlib import Path

KLAYOUT = Path(__file__).resolve().parents[1]
RULES_JSON = KLAYOUT / "tests/rules_calibre.json"
RULES_YAML = KLAYOUT / "tests/rules.yaml"
DRM_MAP = KLAYOUT / "tests/drm_map.json"
DRM_TEXT = Path("/tmp/opencode/drm.txt")

# Calibre family -> DRM family
FAM_ALIAS = {
    "AADUM": "ACTdm", "PODUM": "POdm", "AAres": "ACTres", "POLYres": "POres",
    "NWresAA": "NW1res", "NWresSTI": "NW1res", "NW1res": "NW1res",
    "AA": "ACT", "ACT": "ACT", "PO": "PO", "POLY": "PO",
    "NW": "NW1", "NW1": "NW1", "PSUB": "PSUB", "DNW": "DNW",
    "CT": "CT", "HRP": "HRP", "SAB": "SAB", "NP": "NP", "PP": "PP",
    "NVT1": "NVT1", "NVT3": "NVT3", "PVT1": "PVT1", "PVT3": "PVT3",
    "ULLD": "ULLD", "DG": "DG", "TG": "TG",
    "RV": "RV", "RDL": "RDL", "CB": "CB", "COVER": "COVER",
    "DEUPAD": "DEUPAD", "EFU": "EFU", "MOM": "MOM",
    "SRCK": "SRCK", "ESDN": "ESD", "ESDP": "ESD", "ESD": "ESD",
    "LU": "LU", "AR": "AR", "DGR": "DGR", "SL": "SL",
}
# loop families: Mn_* -> METn-*, Vn_* -> Vn-*, T2/T4/T8 metal/via
def fam_of(block):
    m = re.match(r"^([A-Za-z_]+?)(?:_|$)", block)
    return m.group(1) if m else block


def norm_drm_ids(text):
    ids = re.findall(
        r"\b([A-Z][A-Za-z0-9]{1,8})-([A-Z]{1,3})\.?([0-9]+)([a-z]?)\b", text)
    out = {}
    for fam, typ, num, sub in ids:
        key = (fam.upper(), typ.upper(), num, sub)
        out.setdefault(key, f"{fam}-{typ}.{num}{sub}")
    return out


def parse_calibre(block):
    # loops: M2_W_1, V3_S_2, T4M1_W_1, T2V1_EN_1 ...
    m = re.match(r"^M(\d+)_([A-Z]+)_([0-9]+)(.*)$", block)
    if m:
        return (f"MET{m.group(1)}", m.group(2), m.group(3), m.group(4))
    m = re.match(r"^V(\d+)_([A-Z]+)_([0-9]+)(.*)$", block)
    if m:
        return (f"V{m.group(1)}", m.group(2), m.group(3), m.group(4))
    m = re.match(r"^(T[248](?:M|V)\d?)_([A-Z]+)_([0-9]+)(.*)$", block)
    if m:
        return (m.group(1), m.group(2), m.group(3), m.group(4))
    m = re.match(r"^([A-Za-z_]+?)_([A-Z]+)_([0-9]+)(.*)$", block)
    if m:
        return (m.group(1), m.group(2), m.group(3), m.group(4))
    return None


def main():
    drm_ids = norm_drm_ids(DRM_TEXT.read_text(errors="replace")) if DRM_TEXT.exists() else {}
    print(f"drm ids: {len(drm_ids)}")

    data = json.loads(RULES_JSON.read_text())
    rules = data["rules"] if isinstance(data, dict) and "rules" in data else data
    blocks = []
    seen = set()
    for r in rules:
        if r["block"] not in seen:
            seen.add(r["block"])
            blocks.append(r["block"])

    mapping = {}
    for blk in blocks:
        parsed = parse_calibre(blk)
        if not parsed:
            continue
        fam, typ, num, _ = parsed
        drm_fam = FAM_ALIAS.get(fam, fam)
        # try direct and alias family, exact then loose num
        for cf in (fam.upper(), drm_fam.upper()):
            key = (cf, typ.upper(), num, "")
            if key in drm_ids:
                mapping[blk] = drm_ids[key]
                break
            # num with sub letter variants
            for sub in "abcd":
                if (cf, typ.upper(), num, sub) in drm_ids:
                    mapping[blk] = drm_ids[(cf, typ.upper(), num, sub)]
                    break
            if blk in mapping:
                break
    DRM_MAP.write_text(json.dumps(mapping, indent=1, sort_keys=True))
    print(f"mapped {len(mapping)} / {len(blocks)} blocks -> DRM ids")

    # fold into rules.yaml (idempotent: drop any prior drm/id_source lines)
    if RULES_YAML.exists():
        lines = [
            ln for ln in RULES_YAML.read_text().splitlines()
            if not re.match(r"^\s+(drm|id_source):", ln)
        ]
        out = []
        cur = None
        for ln in lines:
            m = re.match(r"^- block: (.+)$", ln)
            if m:
                cur = m.group(1).strip()
                out.append(ln)
                if cur in mapping:
                    out.append(f"  drm: {mapping[cur]}")
                    out.append("  id_source: drm")
                else:
                    out.append("  id_source: calibre")
                continue
            out.append(ln)
        RULES_YAML.write_text("\n".join(out) + "\n")
        print(f"updated {RULES_YAML.relative_to(KLAYOUT.parent)}")


if __name__ == "__main__":
    main()
