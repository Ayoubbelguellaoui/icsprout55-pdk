#!/usr/bin/env python3
"""Run ecc-tools' internal DRC on a routed design and export GDS for KLayout.

This drives the native `ecc_py` extension (the ecc-tools internal geometry DRC)
over the GCD test fixture, writes its `violation_map.json`, and exports the same
layout to GDS so the KLayout ICS55 deck can be run on identical geometry and the
two checkers compared.

It must be run under the *ecc-tools* Python 3.11 environment that provides
`ecc_py`, with LD_LIBRARY_PATH set to the ecc-tools build-tree library dirs.
Use the wrapper `pv/klayout/tools/run_ecc_compare.sh` which sets that up.

Usage:
  python3 ecc_drc_run.py --work DIR --pdk PDK_ROOT --fixture FIXTURE_DIR
"""
import argparse
import gzip
import json
import shutil
import sys
from pathlib import Path


def gunzip(src: Path, dst: Path):
    with gzip.open(src, "rb") as f, dst.open("wb") as g:
        shutil.copyfileobj(f, g)


def render_db_ecc(fixture: Path, pdk: Path, output: Path) -> Path:
    """Rewrite the fixture db_ecc.json paths to absolute and point OUTPUT at our dir."""
    cfg = json.loads((fixture / "config/db_ecc.json").read_text())

    def rw(v):
        if isinstance(v, str) and v.startswith("./icsprout55-pdk/"):
            return str(pdk / v.removeprefix("./icsprout55-pdk/"))
        return v

    def walk(o):
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(x) for x in o]
        return rw(o)

    cfg = walk(cfg)
    cfg["OUTPUT"]["output_dir_path"] = str(output)
    out = output / "db_ecc.json"
    out.write_text(json.dumps(cfg, indent=1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--pdk", required=True, type=Path)
    ap.add_argument("--fixture", required=True, type=Path)
    ap.add_argument("--top", default="gcd")
    args = ap.parse_args()

    work = args.work.resolve()
    pdk = args.pdk.resolve()
    fixture = args.fixture.resolve()
    out = work / "output"
    inp = work / "input"
    for d in (out, inp):
        d.mkdir(parents=True, exist_ok=True)

    # import ecc_py from the ecc-tools bin dir (set by the wrapper via env)
    import os
    ecc_bin = os.environ.get("ECC_ECCPY_DIR")
    if ecc_bin:
        sys.path.insert(0, ecc_bin)
    import ecc_py  # noqa

    def ck(val, op):
        if val is False:
            print(f"ERROR: {op} failed", file=sys.stderr)
            sys.exit(2)

    # materialize gz inputs
    def_gz = fixture / "input/route_in.def.gz"
    ver_gz = fixture / "input/route_in.v.gz"
    def_path = inp / "route_in.def"
    ver_path = inp / "route_in.v"
    gunzip(def_gz, def_path)
    gunzip(ver_gz, ver_path)

    db_cfg = render_db_ecc(fixture, pdk, out)
    tech_lef = pdk / "prtech/techLEF/N551P6M_ecos.lef"
    lefs = [
        pdk / "IP/STD_cell/ICsprout55_SC9T_BASIC_SVT/lef/ICsprout55_9TSVT_basic.lef",
        pdk / "IP/STD_cell/ICsprout55_SC9T_BASIC_LVT/lef/ICsprout55_9TLVT_basic.lef",
        pdk / "IP/STD_cell/ICsprout55_SC9T_BASIC_HVT/lef/ICsprout55_9THVT_basic.lef",
    ]

    ck(ecc_py.db_init(config_path=str(db_cfg), output_path=str(out)), "db_init")
    ck(ecc_py.tech_lef_init(str(tech_lef)), "tech_lef_init")
    ck(ecc_py.lef_init([str(x) for x in lefs]), "lef_init")
    ck(ecc_py.def_init(str(def_path)), "def_init")
    ck(ecc_py.verilog_init(str(ver_path), args.top), "verilog_init")

    # internal DRC
    ck(ecc_py.init_drc(str(out), 2), "init_drc")
    ck(ecc_py.run_drc(), "run_drc")
    ck(ecc_py.save_drc(str(out / "violation_map.json")), "save_drc")
    ecc_py.report_drc(str(out / "drc_report.txt"))

    # GDS export of the same geometry (for KLayout)
    gds = work / "gcd_from_ecc.gds"
    ck(ecc_py.gds_save(str(gds), False), "gds_save")

    print("=== ecc-tools internal DRC finished ===")
    for p in (out / "violation_map.json", out / "drc_report.txt", gds):
        print(f"  {'OK ' if p.exists() else 'MISSING'} {p}")


if __name__ == "__main__":
    main()
