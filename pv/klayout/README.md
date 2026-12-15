# ICS55 (icsprout55-v2) KLayout PV + tape-out suite

Open-source physical-verification and mask-data-prep kit for the ICS55 PDK,
built on [KLayout](https://www.klayout.org) 0.30.x.  It provides a DRC deck,
antenna and density decks, and a mask/tape-out data-prep toolkit — validated
without Calibre via a coverage matrix, per-rule unit tests, and CI.

The rule semantics come from **DRM V1.1.9** (`docs/ZJCX 55nm Design Rule
Manual_V1.1.9.pdf`) and the reference Calibre deck
`pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc`.  **LVS is out of scope**
(it stays Calibre-side).

> All rule values are **unshrunk 65nm-class drawing numbers**.  The 0.9× (55DR_S)
> shrink is applied by the foundry at mask making — the decks never apply it.
> `mask/streamout.py --shrink` exists for exploration only and prints a warning.

Validation results (KLayout vs the ecc-tools internal DRC) are auto-generated into
[`docs/klayout_vs_eccdrc.md`](docs/klayout_vs_eccdrc.md) by `make compare`.

## Layout

```
pv/klayout/
  drc/
    common/config.drc      options + metal-stack derivation (runtime -rd vars)
    common/layers.drc      GENERATED input layers (tests/layers.json is source)
    common/derived.drc     derived layers (Calibre names; shared contract)
    modules/gen_rules.drc  GENERATED machine-translated checks
    modules/*.drc          hand-ported rule modules (feol*, beol, special, ...)
    icsprout55.drc         GENERATED main DRC deck (committed)
    icsprout55_ant.drc     GENERATED antenna deck
    icsprout55_density.drc GENERATED density deck
    ics55.drc              complete open-source full-mask DRC deck (ECC signoff)
    ics55_ant.drc          complete open-source cumulative antenna deck (ECC signoff)
    ics55_density.drc      complete open-source global + window density deck (ECC signoff)
  lvs/
    ics55.lvs              open-source transistor-level LVS deck (ECC signoff)
  scripts/
    filler.rb              open-source FEOL/BEOL dummy fill generator (ECC signoff)
    sealring.py            open-source chip-frame sealring inserter (ECC signoff)
  ics55.lyt / ics55.lyp / ics55.map   KLayout technology & layer properties
  mask/                    mask-layer tables, standalone seal-ring, stream-out
  tools/                   extractors, translators, build_deck, test runner
  tests/                   rules_calibre.json, layers.json, rules.yaml (scoreboard)
  ci/                      GitHub Actions workflow
  docs/CONVENTIONS.md      module contract + Calibre->KLayout operator map
  NOTICE                   third-party attribution (Apache-2.0 seed)
```

Decks are **built** from fragments by `tools/build_deck.py` (KLayout `load()`
needs absolute paths and shares no locals, so fragments are concatenated).
Edit the fragments, never the built deck.

## Build & test

```bash
make -C pv/klayout build      # regenerate layers, rules, decks from sources
make -C pv/klayout check      # CI: fail if built decks are stale
make -C pv/klayout test       # run the unit-test suite (needs klayout in PATH)
```

Run a deck on a design:

```bash
klayout -b -r pv/klayout/drc/icsprout55.drc \
        -rd input=chip.gds -rd report=chip_drc.lyrdb \
        -rd total_metal=6 -rd top_metal=1 -rd T4V2_T4M2=1
```

Runtime options (`-rd`) mirror the Calibre deck's choices: `IO` (1825/1833),
`total_metal` (4–10), `top_metal` (1/2), the `T2/T4/T8` pair flags,
`OPEN_RECOMMENDED_ON`, `LATCH_UP_CHECK`, `DUP_CHECK`, `Metal_Slot_CHECK`,
`MOM_CHECK`, `ESD_CHECK`, `Poly_EFuse_CHECK`, `CHIPEDGE_CHECK`,
`Density_rules`, `ALLOW_V01`, `DEFINE_PAD_BY_TEXT`, `CONNECT_ALL_RESISTOR`,
`LU_3_CHECK`.  Illegal metal combinations are rejected using the golden
combination table.

## Rule-ID policy

- Where a golden Calibre block maps cleanly to a DRM rule id, the **DRM id** is
  canonical and is recorded in `tests/rules.yaml` (`drm:`, `id_source: drm`).
- Otherwise the **Calibre block name** is used as the rule id
  (`id_source: calibre`).  289 of 703 blocks currently carry a DRM id.
- `tests/rules.yaml` is the **coverage scoreboard**: every golden block appears
  with a status and, when not implemented, a reason.

## Coverage

Machine-translated checks (`tools/gen_rules.py`) implement the regular width,
space, separation, enclosure, area and exact-size forms directly in the KLayout
DRC DSL.  Current status across the 703 unique golden rule blocks:

| status            | count | meaning                                                    |
|-------------------|------:|------------------------------------------------------------|
| `done`            |    61 | implemented in `gen_rules.drc`                              |
| &nbsp;— auto test |    24 | covered by an auto-generated unit test (48 cases pass)      |
| &nbsp;— manual    |    37 | implemented; unit test needs hand-written geometry          |
| `pending`         |   604 | complex body (SETLAYER chains, `RECTANGLE ENC`, loops, …)   |
| `density`         |    38 | routed to the density deck                                  |

**This is a partial port.**  The 604 `pending` blocks are the multi-statement
Calibre bodies (layer-derrivation chains, `RECTANGLE … OUTSIDE ALSO GOOD`,
per-metal Tcl loops) that the one-pass translator does not model yet.  Each is
enumerated in `tests/rules.yaml` with a reason so nothing is silently dropped.
Guideline families (ESD, latch-up `LU_*`) are documentation/guidelines in the
DRM and are marked accordingly rather than machine-checked.

To advance coverage, extend `tools/gen_rules.py`'s classifier (or hand-port a
block into `drc/modules/<family>.drc` following `docs/CONVENTIONS.md`) and add
a unit test.

## Cross-check against the ecc-tools internal DRC

To validate the KLayout deck's rule *semantics* against an independent reference
checker, `tools/compare_drc.py` feeds the **same geometry** to both KLayout and
the [ecc-tools](../ecc-tools) internal DRC (**iDRC**) rule engine.  The ecc-tools
iDRC test corpus (`ecc-tools/src/operation/iDRC/test/cases/*.drc`) declares, per
case, the rule parameter values, the shapes under check, and the exact violations
the internal engine must report — written from the iDRC rule definitions and
validated by its own CTest suite.

The harness emits the identical shapes as GDS plus a *parameter-matched* KLayout
mini-deck (same `min_width` / `spacing` / `min_area` / cut-spacing values), runs
KLayout, and diffs the findings against the internal DRC's expectations.

**Result: 17/17 cases agree.**  See [`docs/klayout_vs_eccdrc.md`](docs/klayout_vs_eccdrc.md).

```bash
make -C pv/klayout compare     # regenerates docs/klayout_vs_eccdrc.md
```

Findings worth knowing:

- **Net-aware rules need net encoding.** `metal_short` / `same_net_spacing` depend
  on which net a shape is on.  A plain KLayout DRC deck is geometry-only, so the
  harness encodes each net as a distinct GDS datatype.  Overlapping different-net
  metal is caught directly; **abutting (touching) shorts are a net-connectivity
  (LVS) concept** — in production that is LVS work, not DRC.
- **Marker granularity.** KLayout reports one marker per edge-pair (a corner gap
  can yield 2 where iDRC yields 1); matching is by location overlap.
- The ecc-tools *live* engine has documented cluster-partition defects that drop a
  few of these cases; where KLayout matches the correct `expect`, it is the
  ecc-tools engine that is wrong.

This cross-check complements the per-rule unit tests above: the unit tests pin
the deck's ICS55 rule values and behavior, while this compares the underlying
DRC *operator semantics* against an independent engine.

## Layer reconciliation

`tools/extract_layers.py` merges the layer/datatype table from three sources,
with the DRM as arbiter (see `tests/layers.json` for the full conflict log):

1. `docs/…DRM…pdf` §3.2.2.2 (Drawn Layer map) — authoritative
2. `techfile/icsprout55.layermap`
3. the Calibre deck's `LAYER MAP` block

Real conflicts are resolved explicitly: the seal-ring marker is accepted as both
`354/12` (DRM/layermap) and `354/13` (Calibre), and `387/12` (`SUBTXT` in the
DRM / `NW1CAP` in Calibre) is mapped to one layer.  Benign name differences
(`ACT` vs `ACTi`, `VDD` vs `PVDD`, …) are logged.

## Mask data-prep

- `mask/mask_handoff.tsv` — the 56 mask layers (DRM §3.2.2.1): name, mask ID,
  tone, CD/pitch, layer order, drawn source layer.
- `mask/mask_layers.tsv` — drawn layer → design name (DRM §3.2.2.2).
- `mask/streamout.py` — final GDS stream-out + mask hand-off report; the 0.9×
  shrink is warning-gated and must **not** be used for sign-off.
- `mask/sealring.py` — seal-ring / chip-frame generator (DRM §3.3.46): the 10 µm
  stacked-metal seal ring with 45° corners, `frame(183/4)` and `SRINGBLK(354/12)`.
- `mask/fill.py` (density fill, §3.3.42/43) and a standalone pad-ring/frame tool
  are **roadmap** — the density *checks* are in the density deck; the fill
  *generator* is not yet written.

## Provenance

Built from scratch in the KLayout DRC DSL; no Calibre TVF/SVRF source text is
redistributed.  Structure and idioms were informed by the open-source
`ics55-pdk-foss` seed decks (Apache-2.0) — see `NOTICE`.
