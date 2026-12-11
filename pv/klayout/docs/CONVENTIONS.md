# KLayout deck conventions (ICS55 / icsprout55-v2)

Contract for all rule modules under `pv/klayout/drc/modules/`.  Read this
before touching a module.  The golden references are:

- `pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc` (Calibre SVRF/TVF deck)
- `docs/ZJCX 55nm Design Rule Manual_V1.1.9.pdf` (DRM V1.1.9)

Rule values and semantics come from those; **never copy Calibre source text
into a module** -- implement the semantics in the KLayout DRC DSL.

## File layout

The decks are *built* from fragments by `tools/build_deck.py`:

    drc/common/config.drc     options, metal stack (READ: TOTAL_METAL, CHECK, ...)
    drc/common/layers.drc     GENERATED input layers (Calibre names)
    drc/common/derived.drc    derived layers (Calibre names)
    drc/modules/*.drc         rule modules (this contract)
    -> drc/icsprout55.drc     GENERATED main deck (committed)

Run `make build` after editing fragments; CI fails if the built decks are
stale.  Modules must be valid KLayout DRC code on their own (no `source`,
no `report`, no `config` -- those come from the build header).

## Rule output naming

    output("<DRM rule id>", "<calibre name> | <description>")

- Category name = the exact DRM rule name, including `[R]`/`[G]` markers
  where the DRM has them, e.g. `ACT-W.1`, `PO.S.4[R]`, `LU.3[G]`.
- When one Calibre rule block covers several DRM ids (`CT_EN_3a_3b_3c`),
  output one category per DRM id.
- When the DRM id is unknown, use the Calibre block name as the category and
  list it in `tests/rules.yaml` as `id_source: calibre`.
- Every `output()` must appear in `tests/rules.yaml` with `impl: done`.

## Switches

Wrap rule groups in the config switches exactly as the Calibre deck does:

    if OPEN_RECOMMENDED        # [R] recommended rules (default off)
    if LATCH_UP_CHECK          # LU guideline rules
    if DUP_CHECK               # duplicate-shape rules
    if METAL_SLOT_CHECK        # metal slot rules
    if MOM_CHECK               # MOM capacitor rules
    if ESD_CHECK               # ESD guideline rules
    if POLY_EFUSE_CHECK        # poly eFuse rules
    if CHIPEDGE_CHECK          # chip-edge rules
    if DENSITY_RULES           # density rules (density deck only)

Metal/via rules must be gated on the stack, e.g.:

    METAL_ALL_STACK.each do |ml| ... end       # every metal in the stack
    if CHECK["M5"] ... end                      # one specific layer

## Calibre -> KLayout operator map

| Calibre | KLayout |
|---|---|
| `A AND B` / `A OR B` / `A NOT B` | `a & b` / `a + b` / `a - b` |
| `A INTERACT B` | `a.interacting(b)` |
| `A INSIDE B` | `a.inside(b)` |
| `A NOT OUTSIDE B` | `a.interacting(b)` (deviation: see below) |
| `A OVERLAP B` | `a.overlapping(b)` |
| `A TOUCH B` | `a.interacting(b)` minus strict overlap (document if you approximate) |
| `SIZE A BY n` | `a.sized(n.um)` |
| `HOLES A INNER` | `a.holes` |
| `AREA A < x` | `a.with_area(nil, x.um2)` |
| `WITH WIDTH >= x` | `wclass(a, x)` (opening; derived.drc helper) |
| `INT A < x` (width) | `a.width(x.um)` |
| `EXT A < x` (space) | `a.space(x.um)` |
| `EXT A B < x` | `a.separation(b, x.um)` |
| `... OPPOSITE` / projection | `projection_limits(lo, hi)` or `projection` option |
| `... ABUT<90` | default edge-pair semantics; add `ignore_angle(90)` where the Calibre deck uses `ABUT == 90` vs `< 90` distinctions |
| `A COIN EDGE B` | `a.edges & b.edges` |
| `EXPAND EDGE E OUTSIDE BY n` | `e.sized(n.um)` (approximation -- document) |
| `ENCLOSE RECTANGLE A w BY h` | `a.rectangles.with_bbox_min(w.um, h.um)` (+ `.with_bbox_max`) |
| `RECTANGLE A == w BY == h` | `without_bbox_min(w,h)` + `without_bbox_max(w,h)` inversion |
| `ANGLE A == 45` | `a.edges.with_angle(45.0)` |
| `NOT INSIDE NODRC` | `- NODRC_AREA` or `.not_inside(NODRC_AREA)` |
| `DENSITY ... WINDOW w STEP s` | `a.density(w, s, ...)` (density deck) |
| `OUTLAYER (...)` | `.output(id, desc)` |

## Unit tests

Every rule needs at least one violating and one clean structure in
`tools/testcases_<module>.py` (follow `tools/testcases_lib.py` API):

    case("ACT-W.1", "ACT width < 0.08",
         shapes=[(ACT, box(0, 0, 60, 1000))],      # 0.06um wide -> fires
         expect=["ACT-W.1"])
    case("ACT-W.1-clean", "ACT width ok",
         shapes=[(ACT, box(0, 0, 80, 1000))],
         expect=[])

The runner (`make test`, `klayout -b -r tools/run_tests.py`) builds one GDS
with one top cell per case, runs the built deck once, and asserts the exact
set of firing rule ids per case (unexpected ids fail the case).

Test geometry is drawn in nm (dbu = 0.001um): `box(0, 0, 80, 1000)` is
0.08um x 1.0um.  Keep cases minimal: only the layers the rule reads.

## Status discipline

`tests/rules.yaml` is the scoreboard.  When a rule cannot be implemented
faithfully in KLayout, set `impl: n/a` (or `pending`) with a `reason`.
A rule is `done` only when: implemented, listed in rules.yaml, and covered by
a unit test.
