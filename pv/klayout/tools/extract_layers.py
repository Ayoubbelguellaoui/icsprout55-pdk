#!/usr/bin/env python3
"""Build the canonical layer tables for the KLayout port.

Authority order for layer/datatype numbers:
  1. docs/ZJCX 55nm Design Rule Manual V1.1.9, section 3.2.2 (Drawn Layer map)
  2. techfile/icsprout55.layermap
  3. pv/DRC/*.drc "LAYER MAP" statements

Variable naming in drc/common/layers.drc follows the Calibre deck names where
the deck defines a layer (rule bodies reference them); DRM/layermap names are
emitted as aliases + comments.

Outputs (all GENERATED):
  pv/klayout/tests/layers.json        canonical table + conflict log
  pv/klayout/drc/common/layers.drc    KLayout input-layer definitions
  pv/klayout/mask/mask_layers.tsv     drawn layer -> design name table
  pv/klayout/mask/mask_handoff.tsv    mask layer hand-off (name/id/tone/CD)
"""
import json
import re
from pathlib import Path

PDK_ROOT = Path(__file__).resolve().parents[3]
LAYERMAP = PDK_ROOT / "techfile/icsprout55.layermap"
DRC_DECK = PDK_ROOT / "pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc"
DRM_TEXT = Path("/tmp/opencode/drm.txt")

OUT_JSON = PDK_ROOT / "pv/klayout/tests/layers.json"
OUT_DRC = PDK_ROOT / "pv/klayout/drc/common/layers.drc"
OUT_TSV = PDK_ROOT / "pv/klayout/mask/mask_layers.tsv"
OUT_HANDOFF = PDK_ROOT / "pv/klayout/mask/mask_handoff.tsv"

# GDS pairs where sources disagree; resolution recorded in tests/layers.json.
# DRM 3.2.2.2 says 354/12 and 387/12; the Calibre deck reads 354/13 (SRINGBLK)
# and names 387/12 NW1CAP.  The KLayout decks accept BOTH forms.
ACCEPT_BOTH = {
    "354/12": "SRINGBLK accepted as 354/12 (DRM, layermap) and 354/13 (Calibre deck)",
    "387/12": "SUBTXT (DRM, layermap) is also NW1CAP in the Calibre deck",
}


def parse_layermap(path):
    out = {}
    for ln, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\s+", line)
        if len(parts) != 4:
            print(f"warning: {path.name}:{ln}: unparsed: {line!r}")
            continue
        name, purpose, lay, dt = parts
        out[(int(lay), int(dt))] = {"name": name, "purpose": purpose}
    return out


def parse_calibre_layermap(path):
    """'LAYER MAP <l> DATATYPE <d> <id>' + 'LAYER <name> <id>' (TEXTTYPE too)."""
    ids, names, pending = {}, {}, {}
    map_re = re.compile(r"^LAYER MAP\s+(\d+)\s+(?:DATA|TEXT)TYPE\s+(\d+)\s+(\d+)\s*$")
    name_re = re.compile(r"^LAYER\s+([A-Za-z0-9_]+)\s+(\d+)\s*$")
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        m = map_re.match(line)
        if m:
            pending.setdefault(int(m.group(3)), (int(m.group(1)), int(m.group(2))))
            continue
        m = name_re.match(line)
        if m:
            names.setdefault(int(m.group(2)), m.group(1))
    for cid, gds in pending.items():
        ids[gds] = names.get(cid, f"INTERNAL_{cid}")
    return ids


# pdftotext page headers/footers that bleed into table continuation lines
PAGE_MARKS = ("文件名称", "保密等级", "页码", "文件编码", "浙江创芯")


def is_page_noise(line):
    return any(mk in line for mk in PAGE_MARKS)


def drm_section(text, start, end):
    """Return the section between two headers.

    The headers also appear in the table of contents and in cross references;
    the real section body is the longest run between start and end.
    """
    runs = [p.split(end)[0] for p in text.split(start)[1:]]
    return max(runs, key=len) if runs else ""


def parse_drm_drawn(path):
    """DRM 3.2.2.2 Drawn Layer map: NAME  <layer>  <datatype>  description."""
    text = path.read_text(errors="replace")
    section = drm_section(text, "3.2.2.2", "3.2.3")
    out = {}
    row_re = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s+(\d{1,3})\s+(\d{1,2})?\s{2,}(\S.*)$")
    for line in section.splitlines():
        m = row_re.match(line.rstrip())
        if not m:
            continue
        name, lay, dt, desc = m.group(1), int(m.group(2)), m.group(3), m.group(4).strip()
        if name in ("GDS", "MASK"):
            continue
        out[(lay, int(dt) if dt else None)] = {"name": name, "desc": desc}
    return out


def parse_drm_mask(path):
    """DRM 3.2.2.1 mask table: NAME ID Tone CD/PITCH [layer# drawn datatype desc].

    Rows come in two shapes: layer info inline after the CD, or on the
    following line(s).  Continuation description lines are joined.
    """
    text = path.read_text(errors="replace")
    section = drm_section(text, "3.2.2.1", "3.2.2.2")
    head_re = re.compile(
        r"^\s*([A-Za-z][A-Za-z0-9_]*)\s+(\d{3,4})\s+(Dark|Clear)\s+([\d.]+/[\d.]+)\s*(.*)$"
    )
    layer_re = re.compile(r"^\s*(\d{1,3})\s+([A-Za-z][A-Za-z0-9_]*)\s+(\d)\s*(.*)$")
    out, rows = [], []
    for line in section.splitlines():
        m = head_re.match(line)
        if m:
            row = {
                "mask_name": m.group(1),
                "mask_id": int(m.group(2)),
                "tone": m.group(3),
                "cd_pitch_um": m.group(4),
                "order": None,
                "layer_name": "",
                "datatype": None,
                "desc": "",
                "_tail": m.group(5),
            }
            lm = layer_re.match(row["_tail"])
            if lm:
                row["order"] = int(lm.group(1))
                row["layer_name"] = lm.group(2)
                row["datatype"] = int(lm.group(3))
                row["desc"] = lm.group(4).strip()
            rows.append(row)
            continue
        if rows:
            lm = layer_re.match(line)
            if lm and rows[-1]["layer_name"] == "":
                rows[-1]["order"] = int(lm.group(1))
                rows[-1]["layer_name"] = lm.group(2)
                rows[-1]["datatype"] = int(lm.group(3))
                rows[-1]["desc"] = lm.group(4).strip()
            elif line.strip() and "3.2.2" not in line and not is_page_noise(line):
                # continuation of the description or of the pending tail
                if rows[-1]["desc"]:
                    rows[-1]["desc"] += " " + line.strip()
                else:
                    rows[-1]["_tail"] += " " + line.strip()
    for r in rows:
        if not r["desc"]:
            r["desc"] = r.pop("_tail").strip()
        else:
            r.pop("_tail")
        if r["order"] is not None:
            out.append(r)
    return out


def calibre_var_name(cal_name, drm_name, purpose):
    if cal_name:
        return cal_name
    return re.sub(r"[^A-Za-z0-9_]", "_", f"{drm_name}_{purpose}")


def main():
    lm = parse_layermap(LAYERMAP)
    cal = parse_calibre_layermap(DRC_DECK)
    drm = parse_drm_drawn(DRM_TEXT) if DRM_TEXT.exists() else {}
    drm_mask = parse_drm_mask(DRM_TEXT) if DRM_TEXT.exists() else []
    print(f"layermap={len(lm)} calibre={len(cal)} drm_drawn={len(drm)} drm_mask={len(drm_mask)}")

    merged, conflicts = {}, []

    def entry(gds, drm_e, lm_e, cal_name):
        key = f"{gds[0]}/{gds[1]}"
        name = (drm_e or {}).get("name") or (lm_e or {}).get("name") or cal_name
        purpose = (lm_e or {}).get("purpose") or "drawing"
        e = {
            "gds_layer": gds[0],
            "gds_datatype": gds[1],
            "name": name,
            "purpose": purpose,
            "drm_desc": (drm_e or {}).get("desc", ""),
            "calibre_name": cal_name,
            "var": calibre_var_name(cal_name, name, purpose),
        }
        merged[key] = e
        return e

    all_keys = (
        set(lm)
        | set(cal)
        | {k for k in drm if k[1] is not None}
    )
    for gds in sorted(all_keys):
        drm_e = drm.get(gds) or (drm.get((gds[0], None)) if (gds[0], None) in drm else None)
        lm_e = lm.get(gds)
        cal_name = cal.get(gds)
        entry(gds, drm_e, lm_e, cal_name)

    # SRINGBLK conflict: DRM/layermap say 354/12, the Calibre deck reads 354/13.
    # Accept both datatypes as one merged layer so either stream checks clean.
    if "354/12" in merged:
        extra = (354, 13)
        if "354/13" in merged:
            del merged["354/13"]
        merged["354/12"]["var"] = "SRINGBLK"
        merged["354/12"]["extra_input"] = extra

    # conflict log
    for key, e in sorted(merged.items()):
        if e["calibre_name"] and e["name"] and e["calibre_name"] != e["name"]:
            if not (
                e["calibre_name"].startswith(e["name"])
                or e["name"].startswith(e["calibre_name"].rstrip("io"))
            ):
                conflicts.append(
                    {
                        "gds": key,
                        "drm_name": e["name"],
                        "calibre_name": e["calibre_name"],
                        "status": "name-mismatch",
                        "note": ACCEPT_BOTH.get(key, ""),
                    }
                )
        if key in ACCEPT_BOTH:
            conflicts.append({"gds": key, "status": "accept-both", "note": ACCEPT_BOTH[key]})

    OUT_JSON.write_text(json.dumps({"layers": merged, "conflicts": conflicts}, indent=1))
    print(f"wrote {OUT_JSON.relative_to(PDK_ROOT)} ({len(merged)} layers, {len(conflicts)} conflicts)")
    for c in conflicts:
        print("   ", c)
    write_layers_drc(merged)
    write_mask_tsv(merged)
    write_handoff(drm_mask)


HDR = """# GENERATED by tools/extract_layers.py -- DO NOT EDIT BY HAND
# ICS55 (icsprout55-v2) input layers for the KLayout DRC decks.
# dbu = 1nm (Calibre deck: PRECISION 1000 / RESOLUTION 1).
# Authority: DRM V1.1.9 3.2.2.2 (Drawn Layer map), see tests/layers.json.
#
# name: <layermap/DRM name> (<purpose>)  [calibre alias]
"""


def write_layers_drc(merged):
    lines = [HDR]
    for key in sorted(merged, key=lambda k: (merged[k]["gds_layer"], merged[k]["gds_datatype"])):
        e = merged[key]
        alias = f"  # calibre: {e['calibre_name']}" if e["calibre_name"] and e["calibre_name"] != e["var"] else ""
        desc = f"  # {e['drm_desc']}" if e["drm_desc"] else ""
        extra = e.get("extra_input")
        rhs = f"input({e['gds_layer']}, {e['gds_datatype']})"
        if extra:
            rhs += f" + input({extra[0]}, {extra[1]})"
        lines.append(f"{e['var']} = {rhs}{alias}{desc}")
        # Canonical/alias names for rule bodies live in derived.drc (which may
        # refine them, e.g. CT = CTi + CTbar); do not re-alias here or the deck
        # emits constant-redefinition warnings.
    lines += [
        "",
        "# Conflict resolution: the seal-ring marker appears as 354/12 (DRM, layermap)",
        "# and 354/13 (Calibre deck); both datatypes are accepted (see tests/layers.json).",
        "",
    ]
    OUT_DRC.write_text("\n".join(lines))
    print(f"wrote {OUT_DRC.relative_to(PDK_ROOT)}")


def write_mask_tsv(merged):
    rows = [
        "# GENERATED by tools/extract_layers.py -- DO NOT EDIT BY HAND",
        "# Drawn layer -> design name (DRM V1.1.9 3.2.2.2 Drawn Layer map)",
        "# gds_layer\tgds_datatype\tname\tpurpose\tcalibre_name\tdescription",
    ]
    for key in sorted(merged, key=lambda k: (merged[k]["gds_layer"], merged[k]["gds_datatype"])):
        e = merged[key]
        rows.append(
            f"{e['gds_layer']}\t{e['gds_datatype']}\t{e['name']}\t{e['purpose']}\t{e['calibre_name'] or ''}\t{e['drm_desc']}"
        )
    OUT_TSV.write_text("\n".join(rows) + "\n")
    print(f"wrote {OUT_TSV.relative_to(PDK_ROOT)}")


def write_handoff(drm_mask):
    rows = [
        "# GENERATED by tools/extract_layers.py -- DO NOT EDIT BY HAND",
        "# Mask hand-off table (DRM V1.1.9 3.2.2.1).  Mask data prep outputs these",
        "# mask layers; 'layer_name'/'datatype' is the drawn GDS source layer.",
        "# mask_name\tmask_id\ttone\tcd_pitch_um\torder\tdrawn_name\tdrawn_datatype\tdescription",
    ]
    for r in drm_mask:
        rows.append(
            f"{r['mask_name']}\t{r['mask_id']}\t{r['tone']}\t{r['cd_pitch_um']}\t{r['order']}\t"
            f"{r['layer_name']}\t{r['datatype']}\t{r['desc']}"
        )
    OUT_HANDOFF.write_text("\n".join(rows) + "\n")
    print(f"wrote {OUT_HANDOFF.relative_to(PDK_ROOT)} ({len(drm_mask)} mask layers)")


if __name__ == "__main__":
    main()
