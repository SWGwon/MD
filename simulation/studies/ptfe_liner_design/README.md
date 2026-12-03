# PTFE liner thickness rescan (10" 4x4 module)

> **Moved 2026-12-03:** all 10MD / next-module *design* files (Blender models, drawing scripts, RFQ package,
> concept sheets, geometry JSON, HANDOFF.md, option-A liner and end-section scripts) are now in
> `/home/sgwon/MD/design/10MD/` (see its `README.md`). Only the PTFE thickness rescan simulation stays here;
> its results stay in `/home/sgwon/MD/results/simulation/ptfe_liner_design/20261117_thickness_rescan/`.

| Script | Output |
|---|---|
| `run_thickness_rescan.sh OUT [EVENTS] [JOBS]` | PTFE thickness rescan: IBD arrays (`ibd_module_size/make_array.py --liner-ptfe T --liner-back B`) and 10" optics grids at R = 0.90/0.92/0.95 for steel inner 320/360/400 x 2000/2500/3000 mm |
| `rescan_thickness.C+("OUT")` | combines the rescan (needs `OUT/optics/grid_t{0,5,10}_r{090,092,095}.json` from `box_width_scan/scan_box_grid.C`) -> `thickness_rescan.{png,pdf,json}`, `thickness_rescan_ratio.{png,pdf}` |


Liner model in the IBD arrays: per steel module a dead (non-scintillating, no OPTICS entry) Gd-LS
layer B behind the plates, T mm PTFE, then the active Gd-LS; end plates T mm directly on the
flanges; corner posts not modelled.  `.make_array.py.orig` is the pre-change copy of
`ibd_module_size/make_array.py` (the default, no-liner output is byte-identical).
