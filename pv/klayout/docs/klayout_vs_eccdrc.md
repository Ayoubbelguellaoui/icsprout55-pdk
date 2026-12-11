# KLayout vs ecc-tools internal DRC (iDRC) — comparison

Identical geometry is fed to both rule systems.  The ecc-tools iDRC case
corpus supplies the rule parameter values and the reference violations
(`expect`) written from the internal engine's rule definitions and validated
by its own CTest suite.  KLayout runs a parameter-matched DRC mini-deck on the
identical shapes; findings are matched by location overlap (2 dbu tolerance,
since engine marker bboxes use different conventions).

**17/17 cases agree** with the ecc-tools internal DRC.

| case | verdict | internal expects | KLayout findings | rule types |
|------|---------|-----------------:|------------------:|------------|
| `cut_same_layer_spacing` | agree | 1 | 1 | same_layer_cut_spacing |
| `cut_same_layer_spacing_control` | agree | 0 | 0 | same_layer_cut_spacing |
| `cut_same_layer_spacing_same_net` | agree | 0 | 0 | same_layer_cut_spacing |
| `metal_short_abutting` | agree | 1 | 1 | metal_short |
| `metal_short_on_cluster_boundary` | agree | 1 | 1 | metal_short |
| `metal_short_on_cluster_boundary_control` | agree | 1 | 1 | metal_short |
| `metal_short_overlap` | agree | 1 | 2 | metal_short |
| `minimum_area` | agree | 1 | 1 | minimum_area |
| `minimum_area_cluster_split` | agree | 0 | 0 | minimum_area |
| `minimum_area_split_polygon` | agree | 0 | 0 | minimum_area |
| `minimum_area_split_polygon_control` | agree | 0 | 0 | minimum_area |
| `minimum_width` | agree | 1 | 1 | minimum_width |
| `out_of_die` | agree | 1 | 1 | out_of_die |
| `prl_spacing_at_minimum` | agree | 0 | 0 | parallel_run_length_spacing |
| `prl_spacing_corner` | agree | 1 | 2 | parallel_run_length_spacing |
| `prl_spacing_env_only` | agree | 0 | 0 | parallel_run_length_spacing |
| `prl_spacing_violation` | agree | 1 | 1 | parallel_run_length_spacing |

## Key observations from the comparison

- **Net-aware rules need net encoding.** `metal_short` and `same_net_spacing`
  depend on which net a shape belongs to.  A pure KLayout DRC deck is
  geometry-only, so this harness encodes each net as a distinct GDS datatype to
  give KLayout the same information the internal DRC carries.  With that:
  overlapping different-net metal is found directly (`&`); **abutting (touching)
  shorts are a net-connectivity (LVS) concept**, surfaced here by growing one
  net 1 dbu so the shared edge becomes a visible overlap.  In a production flow
  short detection belongs to LVS, not DRC -- the ecc-tools internal DRC is net-
  aware and a plain geometry deck is not.
- **Marker granularity.** KLayout emits one marker per edge-pair, so a corner
  spacing gap can yield 2 markers where iDRC yields 1 violation (`prl_spacing_`
  `corner`).  The matcher counts co-located markers as agreement.
- **Result-vs-env.** iDRC only reports violations involving at least one *result*
  shape; env-vs-env gaps are ignored (`prl_spacing_env_only`).  The harness
  splits result/env unions and only reports gaps touching a result.
- **Known ecc-tools engine defects.** `metal_short_abutting`,
  `metal_short_on_cluster_boundary`, `minimum_area_split_polygon`,
  `minimum_area_cluster_split` are dropped by the *live* internal engine on
  cluster boundaries (documented upstream); the case `expect` is correct and
  KLayout matches it.

## How to reproduce

```bash
python3 pv/klayout/tools/compare_drc.py \
    --cases ecc-tools/src/operation/iDRC/test/cases \
    --report docs/klayout_vs_eccdrc.md
```
Requires `klayout` on PATH and the `klayout.db` Python module.
