# MD RAT-PAC simulation

This directory contains a reproducible MD detector simulation from dependency
setup through parallel RAT execution, merged ROOT output, validation, and a
reproducibility manifest. The parallel runner is macro-driven: detector,
generator, particle, energy, and processor choices belong to the user macro.

## Quick start

From the repository root:

```bash
# Desktop GUI: remembers the last safe settings and defaults to the Cs-137 source
./simulation/run_gui.sh
```

The GUI selects the macro, event count, worker count, seed, validation mode,
working directory, optional output, and repeatable input paths. The **검출기
3D 보기** button opens the fixed MD baseline geometry in a separately managed
Geant4 OpenGL/Qt window; it does not depend on the selected source macro or its
event settings. Drag to rotate and use the mouse wheel to zoom. Simulation and
viewer logs are streamed into the GUI, and their complete process groups can
be stopped independently. Safe settings are stored under
`$XDG_CONFIG_HOME/md-ratpac/simulation-gui.json` (or
`~/.config/md-ratpac/`); explicit output paths and `--force` are deliberately
not restored on the next launch. A graphical desktop/X11 session and the
standard Python `tkinter` module are required. The GUI has no third-party
Python dependencies and delegates dependency setup to the same runners below.

The equivalent command-line interface remains available:

```bash
./simulation/run.sh \
  --macro simulation/macros/examples/gamma_662kev.mac \
  --events 10 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD
```

The first invocation installs the locked MD-compatible RAT-PAC under
`.deps/ratpac/`. On this workstation it reuses the installed ROOT and Geant4
stack and the neighboring `renesim` checkout as an offline Git mirror. On a
clean host, `setup.sh` uses the official `ratpac-setup` helper to install
CMake, ROOT, and Geant4 locally before building RAT-PAC.

The example generates ten isotropic 662 keV gammas uniformly in the GdLS
target. Unless `--output` is given, results go to a unique directory under
`results/simulation/`. The files alongside the selected ROOT output include:

```text
output.root                 merged RAT output
output.validation.json      selected structural validation result
output.manifest.json        macro, inputs, versions, seeds, and hashes
workers/                    macro snapshot, worker beamOn macros, and RAT logs
```

`--macro FILE` and `--events N` are required. The default validation mode is
`root`; `outntuple` is selected above because the supplied examples use RAT's
standard outntuple processor.

Ready-to-run upper-surface calibration macros are provided for Cs-137, Co-60,
Ba-133, Co-57, Eu-152, Ge-68/Ga-68, and Na-22. Their decay models and event
semantics are listed in [macros/sources/README.md](macros/sources/README.md).

## Detector baseline

`ratdb/MD/MD.geo` is a project-authored simplified geometry with the detector
long axis along global x. Global z is physical vertical and global y is the
remaining horizontal transverse direction:

| Component | Full dimensions / placement |
|---|---|
| Gd-LS target | 1000 (x) × 170 (y) × 170 (z) mm rectangular volume |
| Stainless vessel | 2 mm wall; 1004 (x) × 174 (y) × 174 (z) mm outside |
| Optical apertures | diameter 143 mm, normal to x and centered in both end caps |
| Acrylic windows | 5 (x) × 174 (y) × 174 (z) mm, matching the vessel outer face |
| Optical coupling | diameter 143 × 2 mm layer at each end; effective `optical_gel_rtv27905` by default; central diameter-133 mm glass contact |
| Inner reflector | paper-tuned effective R=0.50 (`ptfe_md_tuned_r050`, see [MC tuning defaults](#mc-tuning-defaults-since-2026-11-09)); zero geometric thickness |
| Photosensors | one centered H6527 assembly per end: R1250 optical surrogate, diameter-142 mm magnetic-shield case, and diameter-74 mm rear housing; 356 mm overall length |
| Shield cavity | 2000 (x) × 200 (y) × 200 (z) mm; center at global z = +13 mm |
| HDPE shield | 100 mm on every face; 2200 × 400 × 400 mm outside |
| Lead shield | 50 mm outside the HDPE; 2300 × 500 × 500 mm outside |

The 2 mm aperture passages are filled with Gd-LS so that the liquid directly
contacts the acrylic. Each acrylic outer face at x = ±507 mm is followed by an
explicit 2 mm coupling layer and then the H6527/R1250 glass at x = ±509 mm.
The coupling radius is 71.5 mm, covering the complete diameter-143 mm optical
aperture. Its central radius-66.5 mm region contacts the official
diameter-133 mm glass face. The remaining radius-66.5...71.5 mm annulus faces a
1 mm air recess before the mechanical case rather than being treated as glass
contact. Behind that recess the case occupies radius 70.2...71.0 mm; the
outermost 0.5 mm of gel radius and the other clearances remain open to cavity
air. A retaining gasket and the real gel meniscus are not modeled. The
coupling's default material is the effective `optical_gel_rtv27905` model; no
artificial optical surface is attached, so the
acrylic/coupling/glass interfaces use each material's refractive index and the
default Fresnel boundary. The stainless vessel retains RAT-PAC's reflective
bare-`stainless_steel` skin as a fallback, but directional border surfaces
override it only where the liquid (and, in the 2 L-underfill configuration, the
explicit 11.764706 mm upper air headspace) meets the vessel interior. Those
borders use the
paper-tuned `ptfe_md_tuned_r050` ground GLISUR optical model (flat R=0.50; until
2026-11-09 the captured `ptfe_500um` model, with about 0.898 reflectivity
at 420 nm). This is a zero-thickness effective coating: it changes optical
transport without displacing liquid or adding PTFE mass. Exterior steel and
acrylic contacts are not PTFE-coated. The string `ptfe_500um` is only a legacy
table identifier, not evidence that the installed coating is 0.5 mm thick. The
installed product and thickness, curve source, and wet/dry measurement
conditions are unknown, so this response is provisional. General example macros generate only in
the rectangular `target_GdLS`; the dedicated IBD fill study also samples both
liquid aperture passages with exact volume weighting.

The PMT dimensions follow Hamamatsu's
[H6527 assembly](https://www.hamamatsu.com/jp/en/product/optical-sensors/pmt/pmt-assembly/head-on-type/H6527.html)
outline: an R1250 with a diameter-133 mm borosilicate face and
diameter-120 mm photocathode, a diameter-142 mm magnetic-shield case with
0.8 mm nominal wall, a diameter-74 mm rear socket housing, and a 356 mm overall
envelope. The RAT revolution PMT remains the optical fast-model carrier. Its
face and photocathode radii are corrected to the published values, while its
legacy long-body internal profile is retained to avoid inventing an
undocumented dynode/vacuum decomposition. Separate sibling volumes add the
visible mechanical assembly. The modeled 140 mm case length, 56 mm rear-housing
length, and 1 mm case-front setback are conservative mappings of the published
outline, not additional manufacturer tolerances. Until the installed finishes
and alloy are measured, the magnetic case uses a steel material proxy, the
rear housing uses a black-acrylic proxy, and both receive an explicit
provisional `R=0` optical skin. The geometry does not simulate
magnetic fields or the case's magnetic shielding performance.

The three passive-shield boxes remain concentric with one another but their
common center is shifted to global z = +13 mm. The detector stays centered at
global z = 0, so the vessel and acrylic lower faces at z = -87 mm coincide with
the HDPE inner floor while 26 mm of air remains above them. The 2000 mm cavity
leaves 135 mm between each modeled H6527 rear end and the corresponding cavity
end. The case and rear housing are explicit, but cables, connectors, and
feedthroughs are not yet modeled. The
nested daughters give a continuous 100 mm HDPE shell and a continuous 50 mm
lead shell without Boolean subtraction.
The project-defined generic `hdpe` material uses density
0.95 g/cm³ and the C₂H₄ repeat-unit mass fractions (C 0.8563, H 0.1437); update
that record when the actual HDPE grade is known. `lead` comes from RAT-PAC's
locked base material database. The wireframe colors in the viewer are display
attributes only and do not change particle transport.

For the homogeneous nested-box model, the shield masses are:

| Material | Net volume | Density used | Mass |
|---|---:|---:|---:|
| HDPE | (2.2 × 0.4 × 0.4) − (2.0 × 0.2 × 0.2) = 0.272 m³ | 0.95 g/cm³ | 258.40 kg |
| Lead | (2.3 × 0.5 × 0.5) − (2.2 × 0.4 × 0.4) = 0.223 m³ | 11.35 g/cm³ | 2531.05 kg |

The combined modeled shield mass is 2789.45 kg. These values do not subtract
brick joints, cable penetrations, or supports. The HDPE value uses the
representative project density above and should be recalculated with the
supplier's density for fabrication estimates.

Both ends are instances of the single `GEO[optical_coupling]` logical volume.
For a per-run material study, put one override before the line that executes
`md_detector.mac` in the source macro. For example, this restores an air gap:

```text
/rat/db/set GEO[optical_coupling] material "air"
```

RAT-PAC's base database already provides `air` and `optical_grease` material
and optical-property records. The project baseline `optical_gel_rtv27905` uses
a density proxy of 0.97 g/cm³, a PDMS elemental surrogate, and constant
`n=1.405` over 200--800 nm. The refractive-index value is reported for RTV27905
in the [BUTTON-30 optical-module characterization](https://doi.org/10.1140/epjp/s13360-025-07266-0).
No defensible path-length-resolved transmission table is currently available,
so this record deliberately has no `ABSLENGTH`: the layer has Fresnel losses
but no modeled bulk absorption. This is an absolute-NPE systematic, not a
measurement of perfect transparency. The former effective
`optical_cement_ej500` record remains available for an explicit EJ-500
alternative. Any new coupling material must have matching `MATERIAL` and
`OPTICS` records, including `RINDEX` over the simulated wavelength range. The
persistent default is the single `material` field in `ratdb/MD/MD.geo`.

A reproducible prompt-IBD study comparing full Gd-LS fill against an exact
2 L underfill (an 11.764706 mm top headspace for the ideal level detector) is under
[`studies/ibd_fill_comparison`](studies/ibd_fill_comparison/README.md). It uses
the RTV27905-gel and PTFE-interior models above, generates one positron per
event uniformly in the liquid target from RAT-PAC's generic `IBD[default]`
spectrum, and reports both per-event total NPE and target-volume-normalized
response. NPE outputs made before the corrected H6527 case/window model are
historical; the geometry changes photon transport, so they require a new run
rather than relabeling or rescaling.

Run the explicit Geant4 overlap test at any time with:

```bash
./simulation/check_geometry.sh
```

It checks the complete physical-volume tree with 100,000 surface points per
volume and fails on overlaps larger than 0.001 mm.

For an interactive OpenGL view in a graphical desktop or X11-forwarded
session, use the GUI button or invoke the standalone launcher without sourcing
the environment first:

```bash
./simulation/view_geometry.sh
```

Drag to rotate and use the mouse wheel to zoom. The lead and HDPE boundaries
are shown as different-colored wireframes so the detector remains visible.
The macro also includes commented commands for hiding just the shields,
enabling a central cutaway plane, and zooming onto the positive-x coupling
layer.

## MC tuning defaults (since 2026-11-09)

The MD defaults now include the data-tuned optical parameters of the
MD-single-module paper (`/home/sgwon/MD-single-module`, tuned model
`wet050light125`; `main.tex` Table `tab:tuned_parameters`,
`mc/tuned-comparison.json`, publication run `20260914T142600+0900`).

| Parameter | Record | Previous MD default | Current MD default |
|---|---|---|---|
| Effective inner-reflector reflectivity, liquid and gas contact | `GEO[ptfe_*_to_vessel].surface` → `OPTICS[ptfe_md_tuned_r050]` | `ptfe_500um` curve, ≈0.898 at 420 nm | flat **0.50** (ground GLISUR, polish 0.01) |
| Gd-LS scintillation yield before quenching | `OPTICS[GdLS_RENE].LIGHT_YIELD` | 8000 photons/MeV | **10000** photons/MeV |
| CH0/CH1 PMT photon-detection-efficiency factors | `PMTINFO_MD_5inch.efficiency_corr` | none (1.0/1.0) | **1.15454795159 / 0.866139859003** |

The reflectivity and yield were tuned jointly to the paper's Cs-137
source-on/off data; R=0.50 is an effective boundary parameter, not a measured
coating reflectivity. The PMT factors are the paper's (unchanged) reference
values. Everything else (Birks constant, absorption and re-emission tables,
PMT photocathode response) is unchanged and matches the paper.

Not carried over, because they are measurement-setup geometry or waveform
response rather than optical tuning:

- the paper's configuration (2 L underfill, no HDPE, 3.5 mm gel). The MD
  default remains full fill, HDPE + Pb shielding, and 2 mm gel; the installed
  gel is estimated at 2--3 mm. The tuned R/yield were fitted *with* the paper
  configuration, so they are conditional on it;
- the ADC waveform-response parameters (w, κ, δ, α, β) — this RAT setup stops
  at photoelectrons.

The captured `ptfe_500um` record and the 8000 photons/MeV value are kept in
the RATDB comments and records for older studies. `data_mc_optical_scan` and
`mono_e_resolution` compare their own light-yield parameter to the current
base record and always write `efficiency_corr` explicitly, so their historical
scan points keep their original physics; their frozen designs hash the old
RATDB files and must be regenerated before being rerun.

### Publication schematic

Generate an A4-landscape, publication-ready vector schematic directly from a
geometry file:

```bash
./simulation/render_schematic.sh simulation/ratdb/MD/MD.geo \
  --output-prefix results/simulation/schematics/MD_schematic \
  --force
```

This writes `MD_schematic.svg` and `MD_schematic.pdf`. Both are true vector
artwork: the PDF is drawn directly with Cairo rather than embedding a rasterized
SVG. The page contains a true-scale longitudinal section, a central transverse
section, an enlarged 2/5/2 mm optical-interface detail, parsed dimensions, and
a composite input SHA-256 identifier. The renderer automatically resolves the
selected geometry's sibling RATDB files for `pos_table` instances and the
H6527 optical profile, mechanical case, and rear housing; those shapes are not
hard-coded into the drawing. The footer identifier is a
composite SHA-256 over `MD.geo` and every resolved sibling RATDB input, so a
PMT profile or position-table change also changes the figure provenance.

The visible 200 × 100 mm brick joints are a renderer-only decoration. They are
clipped to the lead and HDPE regions, never create Geant4 volumes, and are
explicitly identified as schematic in the figure footer. Use
`--brick-seams none` to omit them or `--theme grayscale` for monochrome output.
Useful inspection options include `--validate-only` and
`--dump-model resolved_geometry.json`. Run the parser/model/vector-output tests
with:

```bash
./simulation/test_schematic.sh
```

SVG generation needs only Python 3. PDF generation uses the already-installed
PyCairo on this workstation; if neither PyCairo nor cairocffi is available,
the launcher automatically prepares a small project-local cairocffi environment
under `.deps/schematic/`. That fallback needs the OS-provided Python venv
module and Cairo runtime (`python3-venv` and `libcairo2` on Debian/Ubuntu).
An optional Korean `--title` uses `Noto Sans CJK KR`; install that system font
if it is not already available. The default English figure does not require it.

The layout is intended as a full A4-landscape figure. Its smallest annotations
are sized for that page and should not be reduced directly to a single- or
double-column width without reflowing or cropping the panels. Prefer the PDF
for submission because its fonts are embedded; the SVG intentionally refers
to installed fonts so it remains editable.

The renderer deliberately reports numeric geometry instead of trusting prose
comments. Each acrylic window now resolves to 5 × 174 × 174 mm from its rotated
half-size `[87, 87, 2.5]`, matching the 174 × 174 mm stainless-vessel face.

## Common runs

```bash
# Cs-137 gamma source at the center of the detector's upper surface
./simulation/run.sh \
  --macro simulation/macros/sources/cs137_top_surface.mac \
  --events 10000 --jobs 8 --seed 20260716 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# Co-60 decays, including the beta and prompt gamma cascade
./simulation/run.sh \
  --macro simulation/macros/sources/co60_top_surface.mac \
  --events 10000 --jobs 8 --seed 20260720 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# 10,000 positrons split exactly over 8 independent processes
./simulation/run.sh \
  --macro simulation/macros/examples/eplus_1mev.mac \
  --events 10000 --jobs 8 --seed 20260716 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# Run from a chosen process working directory and select the output path
./simulation/run.sh \
  --macro simulation/macros/examples/gamma_662kev.mac \
  --events 1000 --jobs 4 \
  --workdir "$PWD" \
  --output results/simulation/mono_gamma_662keV.root \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD

# Dependency/geometry/output smoke test
./simulation/smoke_test.sh
```

Run `./simulation/run.sh --help` for all options. Event division uses
quotient/remainder allocation, so parallel jobs never generate more events than
requested. Each worker receives a distinct, recorded seed. The runner only
terminates its own child processes. Runs targeting the same output are locked,
and existing derived files are replaced only with `--force`.

The remaining options are `--jobs`, `--seed`, `--output`, `--workdir`,
repeatable `--input`, `--validation root|outntuple`, `--keep-parts`, and
`--no-auto-setup`. `--input` accepts a file or directory and records the
declared dependency files and their hashes in the manifest; it does not alter
how Geant4 resolves `/control/execute`. Relative includes and other relative
paths in a macro are evaluated from `--workdir`, which defaults to the directory
from which `run.sh` was invoked.

## Parallel macro contract

The input macro configures geometry and physics, initializes the run, selects
the generator, and installs all desired RAT processors. It must not contain an
active `/run/beamOn` command; the same restriction applies to macros it
includes. The runner snapshots the input macro and appends a worker-specific
`/run/beamOn` command, so the sum of worker counts is exactly `--events`.

For safe parallel execution, a macro must meet these requirements:

- Its output processor must honor RAT's command-line `-o` output path. Do not
  direct every worker to one fixed, shared output file.
- Every worker must produce a ROOT file with the same mergeable schema.
- Do not reset the random-number seed inside the macro. The runner assigns and
  records a distinct command-line seed for each worker.
- Any included macros or data files should be supplied with repeatable
  `--input` arguments so the manifest captures the complete external input set.

For multiple workers, successful shards are merged with `hadd`. `hadd` merges
objects but does not renumber event IDs, so a workflow that requires globally
unique or monotonic IDs must add that transformation separately after the run.
Use `--keep-parts` to retain worker ROOT files for inspection.

The two validation modes intentionally make different assumptions:

- `root` (default) checks that the merged file opens cleanly and contains ROOT
  keys. It is suitable for custom trees, histograms, and other user-defined
  processor output.
- `outntuple` additionally requires the standard RAT `output` and `meta` trees
  and their `evid` and `dsentries` branches. It verifies that the sum of
  `meta.dsentries` equals the requested number of simulated DS events. The
  number of `output` entries is not required to equal `--events`, because
  triggers and subevents can change that count.

## Dependency lock

The detector currently depends on the CPNR `RENE` fork:

- repository: `https://github.com/cpnr/ratpac-two.git`
- commit: `77524271ed1d26c9d5793280f541c89fe0ecc00f`
- RAT version: 2.1.3
- compatibility patch:
  `patches/ratpac-2.1.3-modern-stack.patch`
- dependency bootstrap helper: `rat-pac/ratpac-setup` commit
  `557f9de9fc3e556779f6057914adcc729e4bfa2a`

That fork supplies the legacy RATDB and H6527 PMT semantics used by the MD
detector. The new vessel uses its built-in `perfbox` solid to form the hollow
box and two end apertures. The tracked patch is the already-tested
compatibility update for Geant4 11.4 and current ROOT. The official upstream is now
[ratpac-two](https://github.com/rat-pac/ratpac-two), whose current 4.x releases
are explicitly not backward-compatible with this older detector package.
Migrating to 4.x should therefore be a separate, physics-validated change.

Native prerequisites are Git, a C++17 compiler, Python 3.10+, `flock`
(util-linux), CMake 3.22+, ROOT 6.34+, and Geant4 11.4+. If the simulation
libraries are missing, the automatic bootstrap is large and can take
substantial time and disk space. Use
`./simulation/setup.sh --no-bootstrap-deps` to request a fast prerequisite
check without downloading them.

## Output semantics

Output content is determined entirely by the selected macro. The supplied
gamma and positron examples install RAT's standard outntuple processor. That
format contains detailed MC truth and hit vectors, not calibrated detector DAQ;
for example, `mcPMTNPE` and `mcpecount` are simulated photoelectron truth, while
`scintEdep` and `scintEdepQuenched` are deposited-energy quantities. The
measured-data Compton workflow expects `phys_tree/Charge_CH*` and is
intentionally not fed synthetic charge values by this chain.

The standard outntuple is not a slim production format, and file size depends
strongly on the macro and event energy. Run a short pilot and measure the merged
ROOT file before requesting a large production sample. The generic runner does
not automatically create PMT-specific NPE plots or assume that PMT IDs 0 and 1
exist; `analyze_npe.C` remains available as an optional detector-specific
post-processing macro when that assumption is appropriate.

The imported detector tables and their hashes are recorded in
[ratdb/MD/PROVENANCE.md](ratdb/MD/PROVENANCE.md). RAT-PAC is GPL-3.0 licensed;
this repository fetches and patches its source during setup rather than
vendoring the framework.
