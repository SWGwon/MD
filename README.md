# MD Analysis

ROOT-based analysis tools and experiment-specific macros for PMT/liquid-scintillator measurements.

## Repository Layout

Five top-level folders, one rule: **code** lives in `analysis_code/`, `simulation/` or
`design/*/scripts`; **everything a script writes** lives in `results/` (or `design/*/results`);
raw detector files live in `data/`.

```text
analysis_code/            Analysis code for measured data (one folder per analysis)
  compton_edge/           Cs137/Co60/Ba133 Compton-edge tool (GUI + CLI)          -> results/compton_edge/
  spe/                    SPE / gain calibration                                  -> results/spe/
  truck2/                 Truck-mounted field campaign (2026-09/10), by topic     -> results/truck2/
    time_stability/  campaign/  physics/  source_precision/  kps/  capture/
  IBD/                    IBD analysis framework + GUI (own venv, cache, tests)   -> results/ibd/
  data_mc_comparison/     Data vs MC, optical gel                                 -> results/data_mc/optical_gel/
  data_mc_systematics/    Data vs MC systematics (+ trigger/ emulation)           -> results/data_mc/systematics/
  data_mc_template_fit/   Template fit of data to MC                              -> results/data_mc/template_fit/
  co60_blind_holdout/     Co60 blind hold-out test                                -> results/data_mc/co60_blind_holdout/
  gdls_comparison/        Gd-LS 0.1% vs 0.6% comparison (container A)          -> data/container_a/comparison_0p1_vs_0p6/
  reflection_legacy/      Old reflection-test macros, kept for reference
  view_waveforms.C        General waveform viewer

simulation/               RAT-PAC detector simulation (setup, run, GUI, geometry)
  macros/  ratdb/         Detector geometry and run macros
  studies/<study>/        Simulation studies                                      -> results/simulation/<study>/
                          (RAT runs from run.sh                                    -> results/simulation/runs/)

design/                   Mechanical design of new detector modules
  10MD/                   10" next MD module: spec, Blender models, drawing scripts, RFQ package (see its README)

data/                     Raw/processed detector files by campaign (local only, ignored by git)
  final_module/ optical_test/ reflection_test/ stainless/ SPE/ container_a/ field_test/ truck2/ day1/

results/                  Outputs of the code above (local only, ignored by git)
  compton_edge/  spe/  truck2/  ibd/  data_mc/  simulation/
  (dated sub-folders are named YYYYMMDD_<topic>)

docs/                     Notes; docs/reorg_20261203/ records the 2026-12-03 folder reorganisation
```

Folders were reorganised on 2026-12-03. To find where an old path went, look it up in
[docs/reorg_20261203/moves.tsv](docs/reorg_20261203/moves.tsv).

## Data Policy

Large or generated files are intentionally not tracked:

- ROOT files (`*.root`)
- plots (`*.png`, `*.pdf`)
- ROOT ACLiC/build products (`*_C.so`, `*_C.d`, `*.pcm`)
- local outputs under `data/` and `results/`

Keep reproducible analysis code in `analysis_code/`, and keep raw/processed run files under `data/` or another external data directory.

## Cs137 Compton Edge Analysis

The current user-facing analysis entry point is:

```bash
analysis_code/compton_edge/run_compton_edge_gui.sh
```

It automatically uses the Tkinter desktop GUI when available, otherwise it falls back to a browser-based GUI that only needs standard Python.

Command-line usage is also available:

```bash
analysis_code/compton_edge/run_compton_edge_analysis.sh \
  -d /path/to/data \
  -s source.root \
  -b background.root \
  -O /path/to/results \
  -o run_prefix
```

See [analysis_code/compton_edge/README.md](analysis_code/compton_edge/README.md) for details.

## RAT-PAC Simulation

The MD detector Monte Carlo chain installs its locked dependencies
automatically and runs any compatible user macro over one or more independently
seeded RAT processes. It merges and validates the ROOT shards and writes a
reproducibility manifest. Its simplified baseline is a 170 × 170 × 1000 mm
Gd-LS target in a 2 mm stainless vessel, with diameter-143 mm end windows,
174 × 174 × 5 mm acrylic plates, explicit RTV27905 optical-gel coupling
layers, and two 5-inch H6527 assemblies. Each photosensor model combines an
R1250 optical surrogate (diameter-133 mm glass face and diameter-120 mm
photocathode) with the H6527's diameter-142 mm magnetic-shield case and
diameter-74 mm rear housing, preserving the specified 356 mm overall envelope.
Its inward-facing stainless boundary uses an effective PTFE
optical coating while non-target-facing steel retains the base stainless
surface. The detector rests on the HDPE floor of a
2000 × 200 × 200 mm air cavity, with 100 mm of HDPE and then 50 mm of lead.

```bash
# Desktop GUI (includes a managed detector 3D viewer)
./simulation/run_gui.sh

# Ten-event end-to-end run (also performs one-time dependency setup)
./simulation/run.sh \
  --macro simulation/macros/examples/gamma_662kev.mac \
  --events 10 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# Parallel positron example
./simulation/run.sh \
  --macro simulation/macros/examples/eplus_1mev.mac \
  --events 10000 --jobs 8 --seed 20260716 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# Explicit Geant4 overlap check
./simulation/check_geometry.sh

# Publication-quality SVG and vector PDF generated from MD.geo
./simulation/render_schematic.sh simulation/ratdb/MD/MD.geo \
  --output-prefix results/simulation/schematics/MD_schematic \
  --force
```

See [simulation/README.md](simulation/README.md) for detector provenance,
dependency pins, the no-`/run/beamOn` macro contract, validation modes, and
output semantics.
