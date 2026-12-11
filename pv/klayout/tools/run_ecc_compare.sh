#!/usr/bin/env bash
# Run ecc-tools' internal DRC (native ecc_py) on the GCD fixture and export GDS.
# Then run the KLayout ICS55 DRC deck on the exported GDS and compare.
#
#   bash pv/klayout/tools/run_ecc_compare.sh
#
# Environment resolution:
#   ECC_ECCPY_DIR  dir containing ecc_py.cpython-311-*.so (the ecc-tools build bin)
#   ECC_PY         Python 3.11 interpreter that can import the ecc-tools stack
#   ECC_BUILD      ecc-tools build tree (for LD_LIBRARY_PATH)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PV="$(dirname "$HERE")"
PDK="$(dirname "$(dirname "$PV")")"          # .../icsprout55-pdk
ECC_TOOLS="${ECC_TOOLS:-/home/ayoub/Pictures/push/ecc-tools}"
FIXTURE="$ECC_TOOLS/test/fixtures/gcd/v2"

ECC_BUILD="${ECC_BUILD:-/home/ayoub/projects/ecc/chipcompiler/thirdparty/ecc-tools}"
ECC_ECCPY_DIR="${ECC_ECCPY_DIR:-$ECC_BUILD/bin}"
ECC_PY="${ECC_PY:-/home/ayoub/projects/ecc/.venv/bin/python}"

WORK="${WORK:-/tmp/opencode/ecc_drc}"
mkdir -p "$WORK"

# Every dir in the ecc-tools build tree that holds a shared lib -> LD_LIBRARY_PATH
LD_PATH="$(find "$ECC_BUILD" -name '*.so' 2>/dev/null | xargs -n1 dirname | sort -u | tr '\n' ':')"
export LD_LIBRARY_PATH="${LD_PATH}${LD_LIBRARY_PATH:-}"

echo "== ecc-tools internal DRC =="
"$ECC_PY" "$HERE/ecc_drc_run.py" \
    --work "$WORK" --pdk "$PDK" --fixture "$FIXTURE"

GDS="$WORK/gcd_from_ecc.gds"
VIOL="$WORK/output/violation_map.json"
echo
echo "== KLayout ICS55 DRC on the exported GDS =="
klayout -b -r "$PV/drc/icsprout55.drc" \
    -rd input="$GDS" -rd report="$WORK/klayout_drc.lyrdb" \
    -rd total_metal=6 -rd top_metal=1 -rd T4V2_T4M2=1 2>&1 | grep -viE 'warning:' | tail -5

echo
echo "== artifacts =="
echo "  ecc violation_map : $VIOL"
echo "  ecc drc report    : $WORK/output/drc_report.txt"
echo "  gds (from ecc)    : $GDS"
echo "  klayout lyrdb     : $WORK/klayout_drc.lyrdb"
echo
echo "Next: python3 $HERE/compare_drc.py --ecc $VIOL --klayout $WORK/klayout_drc.lyrdb"
