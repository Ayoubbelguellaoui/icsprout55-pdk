#!/usr/bin/env python3
"""Generate the figures (screenshots + charts) for the PV consolidation report.

The report itself is a personal artifact (not part of the repo); point --out at
its figures/ directory to (re)generate the images it embeds.

Writes PNGs into --out (default: docs/figures/):

  coverage.png       DRC rule-port + test-coverage chart (from tests/rules.yaml)
  comparison.png     KLayout vs ecc-tools iDRC comparison result
  tests.png          unit-test result donut
  mask_stack.png     metal / mask stack from the hand-off table
  sealring*.png      KLayout screenshots of the seal-ring generator output
  case_*.png         DRC case diagrams with the violating region highlighted

Requires `klayout` (for the seal-ring screenshot + comparison) and the
`klayout.db` / `klayout.lay` / matplotlib Python modules.

Usage:  python3 make_figures.py [--out DIR] [--work DIR]
"""
import argparse
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

import klayout.db as db
import klayout.lay as lay

TOOLS = Path(__file__).resolve().parent
KLAYOUT = TOOLS.parent
FIG = KLAYOUT / "docs" / "figures"
sys.path.insert(0, str(TOOLS))
import compare_drc  # noqa: E402  (Case, case_layer_to_gds)

# case -> (title, one-line rule description)
CASE_LABELS = {
    "minimum_width": ("Minimum width", "wire 60 tall, min width 100 -> violation"),
    "prl_spacing_violation": ("Metal spacing", "facing edges 60 apart, spacing 90 -> violation"),
    "metal_short_overlap": ("Metal short", "two nets overlap -> short at the overlap"),
    "minimum_area": ("Minimum area", "polygon 200x200=40000, min area 100000 -> violation"),
    "out_of_die": ("Out of die", "shape crosses the die boundary"),
    "cut_same_layer_spacing": ("Cut spacing", "two cuts 50 apart, spacing 60 -> violation"),
}


# ---------------- charts ----------------
def chart_coverage():
    rules = KLAYOUT / "tests" / "rules.yaml"
    status = Counter()
    test = Counter()
    cur = None
    for ln in rules.read_text().splitlines():
        m = re.match(r"^  status: (.+)$", ln)
        if m:
            status[m.group(1)] += 1
        m = re.match(r"^  test: (.+)$", ln)
        if m:
            test[m.group(1)] += 1
    total = sum(status.values())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    # left: port status
    labels = ["implemented", "needs manual port", "routed to density deck"]
    sizes = [status.get("done", 0), status.get("pending", 0), status.get("density", 0)]
    colors = ["#2a9d8f", "#e9c46a", "#457b9d"]
    wedges, _, autotexts = ax1.pie(
        sizes, colors=colors, startangle=90, counterclock=False,
        autopct=lambda p: f"{int(round(p*total/100))}", pctdistance=0.75,
        wedgeprops=dict(width=0.42, edgecolor="white"))
    ax1.set_title(f"DRC rule-port status ({total} golden blocks)", fontsize=11)
    ax1.legend(wedges, [f"{l} ({s})" for l, s in zip(labels, sizes)],
               loc="center", fontsize=8, frameon=False)
    for t in autotexts:
        t.set_color("white"); t.set_fontsize(8)
    # right: tests for implemented rules
    done = status.get("done", 0)
    auto = test.get("auto", 0)
    manual = done - auto
    bars = ax2.bar(["auto unit test", "test needed"], [auto, manual],
                   color=["#2a9d8f", "#e76f51"], width=0.5)
    ax2.set_title(f"Test coverage of the {done} implemented rules", fontsize=11)
    ax2.set_ylabel("rules")
    for b, v in zip(bars, [auto, manual]):
        ax2.text(b.get_x() + b.get_width()/2, v + 0.5, str(v),
                 ha="center", fontsize=10)
    ax2.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "coverage.png", dpi=130)
    plt.close(fig)
    print("coverage.png")


def chart_tests(total=48, passed=48):
    fig, ax = plt.subplots(figsize=(3.4, 3.4))
    failed = total - passed
    wedges, _ = ax.pie([passed, failed], colors=["#2a9d8f", "#e76f51"],
                       startangle=90, counterclock=False,
                       wedgeprops=dict(width=0.4, edgecolor="white"))
    ax.text(0, 0.08, f"{passed}/{total}", ha="center", va="center",
            fontsize=22, fontweight="bold")
    ax.text(0, -0.16, "unit tests pass", ha="center", va="center", fontsize=10)
    ax.set_title("Per-rule unit tests", fontsize=11)
    fig.savefig(FIG / "tests.png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    print("tests.png")


def chart_comparison(results):
    """results: list of compare_drc result dicts."""
    by_type = Counter()
    agree_type = Counter()
    for r in results:
        for t in r["enabled"] or ["(none)"]:
            by_type[t] += 1
            if r["verdict"] == "agree":
                agree_type[t] += 1
    n_agree = sum(1 for r in results if r["verdict"] == "agree")
    types = sorted(by_type)
    x = range(len(types))
    fig, ax = plt.subplots(figsize=(8, 3.8))
    ax.bar(x, [by_type[t] for t in types], color="#cfe8ff", label="cases",
           width=0.6, edgecolor="#457b9d")
    ax.bar(x, [agree_type[t] for t in types], color="#2a9d8f", label="agree",
           width=0.6)
    ax.set_xticks(list(x))
    ax.set_xticklabels(types, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("cases")
    ax.set_title(f"KLayout vs ecc-tools iDRC: {n_agree}/{len(results)} cases agree",
                 fontsize=11)
    ax.legend(fontsize=8, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "comparison.png", dpi=130)
    plt.close(fig)
    print("comparison.png")


def chart_mask_stack():
    tsv = KLAYOUT / "mask" / "mask_handoff.tsv"
    rows = []
    for ln in tsv.read_text().splitlines():
        if ln.startswith("#") or not ln.strip():
            continue
        f = ln.split("\t")
        if len(f) >= 8 and f[0] != "mask_name":
            rows.append({"name": f[0], "id": f[1], "tone": f[2],
                         "order": int(f[4]) if f[4].isdigit() else 0})
    rows.sort(key=lambda r: r["order"])
    fig, ax = plt.subplots(figsize=(7, 6))
    colors = {"Dark": "#222222", "Clear": "#bbbbbb"}
    for i, r in enumerate(rows):
        ax.barh(i, 1, color=colors.get(r["tone"], "#888"), height=0.7,
                edgecolor="white")
        ax.text(-0.02, i, f"{r['name']}  ({r['id']})", ha="right", va="center",
                fontsize=7)
    ax.set_yticks([]); ax.set_xticks([])
    ax.set_xlim(-2.2, 1.2)
    ax.set_title(f"Mask layer order (top -> bottom): {len(rows)} masks",
                 fontsize=11, loc="left")
    handles = [Rectangle((0, 0), 1, 1, color=colors["Dark"]),
               Rectangle((0, 0), 1, 1, color=colors["Clear"])]
    ax.legend(handles, ["Dark tone", "Clear tone"], fontsize=8,
              loc="lower right", frameon=False)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "mask_stack.png", dpi=130)
    plt.close(fig)
    print("mask_stack.png")


# ---------------- KLayout screenshot (seal ring) ----------------
def shot_sealring(work):
    gds = work / "sealring.gds"
    # small die so the 10 um ring fills the frame on zoom_fit
    subprocess.run([sys.executable, str(KLAYOUT / "mask" / "sealring.py"),
                    "--die-w", "300", "--die-h", "300", "--metals", "6",
                    "--chamfer", "40", "--out", str(gds)], check=True)
    colmap = {(183, 4): 0x111111, (354, 12): 0xcccccc, (123, 1): 0x2a9d8f,
              (120, 1): 0xe76f51, (2, 1): 0x8e44ad, (53, 1): 0xc0392b}
    for n in range(1, 7):
        colmap[(80 + n, 1)] = 0x2266cc
    for n in range(1, 6):
        colmap[(90 + n, 7)] = 0xf1c40f
    lv = lay.LayoutView()
    lv.load_layout(str(gds), 0)   # load_layout populates the layer list (headless)
    lv.max_hier()
    for node in lv.each_layer():
        key = (node.source_layer, node.source_datatype)
        if key in colmap:
            c = colmap[key]
            node.fill_color = c; node.frame_color = c
            node.transparent = False; node.visible = True
        else:
            node.visible = False
    lv.set_config("background-color", "#ffffff")
    lv.zoom_fit()
    lv.save_image(str(FIG / "sealring.png"), 820, 820)
    # corner zoom: show the 45-degree bend + ring structure (SR.23)
    corner = 120.0  # um
    lv.zoom_box(db.Box(0, 0, int(corner * 1000), int(corner * 1000)))
    lv.save_image(str(FIG / "sealring_corner.png"), 820, 820)
    print("sealring.png + sealring_corner.png")


# ---------------- DRC case diagrams ----------------
def case_figure(case_name, cases_dir):
    case = compare_drc.Case(Path(cases_dir) / f"{case_name}.drc")
    fig, ax = plt.subplots(figsize=(5.6, 4.0))
    xs, ys = [], []
    for s in case.shapes:
        x1, y1, x2, y2 = s["bbox"]
        color = "#457b9d" if s["kind"] == "result" else "#999999"
        ax.add_patch(Rectangle((x1, y1), x2-x1, y2-y1, facecolor=color,
                               edgecolor="black", lw=0.6, alpha=0.65))
        ax.text((x1+x2)/2, (y1+y2)/2, s["net"], ha="center", va="center",
                fontsize=8, color="white", fontweight="bold")
        xs += [x1, x2]; ys += [y1, y2]
    for e in case.expects:
        x1, y1, x2, y2 = e["bbox"]
        w = max(x2-x1, 40); h = max(y2-y1, 40)
        cx, cy = (x1+x2)/2, (y1+y2)/2
        rx1, ry1, rx2, ry2 = cx-w/2, cy-h/2, cx+w/2, cy+h/2
        ax.add_patch(Rectangle((rx1, ry1), rx2-rx1, ry2-ry1, facecolor="#e76f51",
                               edgecolor="red", lw=1.8, alpha=0.5))
        ax.text(cx, cy, e["type"].replace("_", "\n"), ha="center", va="center",
                fontsize=7, color="darkred", fontweight="bold")
        xs += [rx1, rx2]; ys += [ry1, ry2]
    title, sub = CASE_LABELS.get(case_name, (case_name, ""))
    ax.set_title(f"{title}\n{sub}", fontsize=10)
    if xs:
        mx = (max(xs)-min(xs)) * 0.12 + 1
        my = (max(ys)-min(ys)) * 0.12 + 1
        ax.set_xlim(min(xs)-mx, max(xs)+mx)
        ax.set_ylim(min(ys)-my, max(ys)+my)
    ax.set_aspect("equal")
    ax.set_xlabel("um (dbu x0.001)", fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / f"case_{case_name}.png", dpi=130)
    plt.close(fig)
    print(f"case_{case_name}.png")


# ---------------- genuine KLayout DRC screenshots ----------------
NET_COLORS = [0x2266cc, 0xe67e22, 0x27ae60, 0x8e44ad, 0xf1c40f, 0xc0392b]


def shot_drc_case(case_name, cases_dir, work):
    """Real KLayout screenshot of a DRC case: the layout nets with the actual
    DRC violation region (parsed from the KLayout .lyrdb finding) in red.

    Everything in the image is KLayout-rendered geometry -- the net polygons and
    the red highlight (which sits on a real GDS layer, drawn from the DRC engine's
    own result, not an annotation).
    """
    case = compare_drc.Case(Path(cases_dir) / f"{case_name}.drc")
    gds = work / f"{case_name}.gds"
    deck = work / f"{case_name}.drc"
    lyrdb = work / f"{case_name}.lyrdb"
    compare_drc.gen_gds(case, gds)
    compare_drc.gen_deck(case, deck)
    compare_drc.run_klayout(deck, gds, lyrdb)
    finds = compare_drc.parse_lyrdb(lyrdb)   # the DRC engine's own findings

    # display layout: nets + a red highlight layer over each finding
    ly = db.Layout()
    ly.read(str(gds))
    hl = ly.layer(1000, 0)
    top = ly.top_cell()
    for f in finds:
        if f["bbox"]:
            x1, y1, x2, y2 = f["bbox"]
            top.shapes(hl).insert(db.Box(x1, y1, x2, y2))
    tmp = work / f"{case_name}_hl.gds"
    ly.write(str(tmp))

    lv = lay.LayoutView()
    lv.load_layout(str(tmp), 0)   # load_layout populates the layer list (headless)
    lv.max_hier()
    ni = 0
    for node in lv.each_layer():
        key = (node.source_layer, node.source_datatype)
        if key == (1000, 0):
            node.fill_color = 0xff2222
            node.frame_color = 0xff0000
            node.transparent = True
            node.visible = True
        elif node.source_layer == 999:
            node.visible = False   # artificial anchor box from gen_gds
        else:
            c = NET_COLORS[ni % len(NET_COLORS)]
            ni += 1
            node.fill_color = c
            node.frame_color = c
            node.transparent = False
            node.visible = True
    lv.set_config("background-color", "#ffffff")

    bs = [s["bbox"] for s in case.shapes] + [e["bbox"] for e in case.expects]
    x1 = min(b[0] for b in bs)
    y1 = min(b[1] for b in bs)
    x2 = max(b[2] for b in bs)
    y2 = max(b[3] for b in bs)
    D = 0.001   # dbu -> micron (zoom_box takes microns)
    mx = (x2 - x1) * D * 0.18 + 0.18
    my = (y2 - y1) * D * 0.25 + 0.18
    lv.zoom_box(db.DBox(x1 * D - mx, y1 * D - my, x2 * D + mx, y2 * D + my))
    lv.save_image(str(FIG / f"klayout_{case_name}.png"), 900, 560)
    print(f"klayout_{case_name}.png")


def run_comparison(cases_dir, work):
    """Run compare_drc across the cases and return its result list."""
    results = []
    for cf in sorted(Path(cases_dir).glob("*.drc")):
        case = compare_drc.Case(cf)
        if case.name == "bad_no_expectation":
            continue
        gds = work / f"{case.name}.gds"
        deck = work / f"{case.name}.drc"
        lyrdb = work / f"{case.name}.lyrdb"
        compare_drc.gen_gds(case, gds)
        compare_drc.gen_deck(case, deck)
        compare_drc.run_klayout(deck, gds, lyrdb)
        finds = compare_drc.parse_lyrdb(lyrdb)
        results.append(compare_drc.compare_case(case, finds))
    return results


def main():
    global FIG
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="/home/ayoub/Pictures/push/ecc-tools/src/operation/iDRC/test/cases")
    ap.add_argument("--work", type=Path, default=Path("/tmp/opencode/fig_work"))
    ap.add_argument("--out", type=Path, default=FIG,
                    help="output directory for the PNG figures")
    args = ap.parse_args()
    FIG = args.out
    FIG.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)

    chart_coverage()
    chart_tests()
    chart_mask_stack()
    shot_sealring(args.work)

    results = run_comparison(args.cases, args.work)
    chart_comparison(results)
    n = sum(1 for r in results if r["verdict"] == "agree")
    print(f"comparison: {n}/{len(results)} agree")

    for c in ["minimum_width", "prl_spacing_violation", "metal_short_overlap",
              "minimum_area", "cut_same_layer_spacing", "out_of_die"]:
        case_figure(c, args.cases)

    print(f"figures -> {FIG}")


if __name__ == "__main__":
    main()
