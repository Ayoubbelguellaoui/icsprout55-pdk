#!/usr/bin/env python3
"""ICS55 mask data-prep / stream-out.

Takes the merged design GDS and produces the tape-out stream plus the mask
layer hand-off tables.  All drawn geometry is 65nm-class (unshrunk).  The
foundry applies the 0.9x (55DR_S) shrink at mask making; `--shrink` is offered
only for exploration and is gated behind an explicit warning.

Usage:
  python3 pv/klayout/mask/streamout.py design.gds -o out.gds \
      [--shrink 0.9] [--top TOPCELL] [--layer-map mask/mask_layers.tsv]

  python3 pv/klayout/mask/streamout.py design.gds --report-only

Run with plain Python 3 (uses the standalone `klayout` module if present, else
drives `klayout -b`).
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

MASK_HANDOFF = HERE / "mask_handoff.tsv"
MASK_LAYERS = HERE / "mask_layers.tsv"


def load_mask_handoff():
    rows = []
    if not MASK_HANDOFF.exists():
        return rows
    for line in MASK_HANDOFF.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        f = line.split("\t")
        if len(f) >= 8:
            rows.append({"mask_name": f[0], "mask_id": f[1], "tone": f[2],
                         "cd_pitch_um": f[3], "order": f[4], "drawn_name": f[5],
                         "drawn_datatype": f[6], "desc": f[7]})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("design", help="merged design GDS (65nm-class drawing)")
    ap.add_argument("-o", "--out", help="output stream GDS")
    ap.add_argument("--top", help="top cell name")
    ap.add_argument("--shrink", type=float, default=None,
                    help="EXPLORATORY ONLY: shrink factor (0.9 for 55DR_S)")
    ap.add_argument("--report-only", action="store_true",
                    help="print the mask hand-off table and exit")
    args = ap.parse_args()

    rows = load_mask_handoff()
    if args.report_only:
        print(f"# {len(rows)} mask layers (DRM V1.1.9 3.2.2.1)")
        for r in rows:
            print(f"{r['mask_name']:8s} id={r['mask_id']:>4s} {r['tone']:5s} "
                  f"CD={r['cd_pitch_um']:>9s} order={r['order']:>3s} "
                  f"src={r['drawn_name']}/{r['drawn_datatype']}")
        return 0

    if not args.out:
        ap.error("-o/--out is required unless --report-only")

    if args.shrink is not None:
        print("WARNING: --shrink is EXPLORED-ONLY.  ICS55 GDS is drawn to",
              file=sys.stderr)
        print("65nm-class unshrunk rules; the 0.9x (55DR_S) shrink is applied by",
              file=sys.stderr)
        print("the foundry at mask making.  Do NOT use shrunk GDS for sign-off.",
              file=sys.stderr)

    try:
        import klayout.db as db  # noqa: F401
        return streamout_py(args)
    except ImportError:
        return streamout_rb(args)


def streamout_py(args):
    import klayout.db as db
    ly = db.Layout()
    ly.read(args.design)
    if args.top:
        ly.top_cell().name = args.top
    if args.shrink is not None:
        scale = args.shrink
        t = db.ICplxTrans(scale, 0.0, False, 0, 0)
        for cell in ly.each_cell():
            cell.transform(t)
        ly.dbu = ly.dbu / scale if False else ly.dbu  # dbu unchanged; geometry scaled
    ly.write(args.out)
    print(f"wrote {args.out} (masks: {len(load_mask_handoff())})")
    return 0


def streamout_rb(args):
    # drive klayout -b with a small Ruby script
    tmp = Path(tempfile.mkdtemp(prefix="ics55_stream_"))
    rb = tmp / "s.rb"
    shrink_line = ""
    if args.shrink is not None:
        shrink_line = f"""
ly.each_cell {{ |c| c.transform(RBA::ICplxTrans.new({args.shrink}, 0.0, false, 0, 0)) }}
"""
    rb.write_text(f"""
ly = RBA::Layout.new
ly.read("{args.design}")
{shrink_line}
ly.write("{args.out}")
puts "wrote {args.out}"
""")
    cmd = ["klayout", "-b", "-r", str(rb)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.stdout.write(res.stdout or "")
    sys.stderr.write(res.stderr or "")
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
