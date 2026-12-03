# MD optical-systematics scan

This isolated study scans the optical response of the exact-2-L underfilled MD
geometry against the existing Cs-137 and Co-60 data. It does not modify the
shared detector RATDB files. Each point gets generated RAT macros, a parameter
record, and—when needed—a complete point-local `OPTICS[GdLS_RENE]` override.

## What is varied

- Wet and dry effective reflector response, either wavelength-dependent or a
  flat effective reflectivity.
- GdLS absorption length, light yield, global PMT PDE, per-PMT efficiency
  corrections, and RTV absorption length.
- PTFE coverage through an area-averaged PTFE/stainless response.
- Source position along the detector's long x axis.

An effective flat reflector value is not an intrinsic PTFE measurement. It can
absorb missing coating coverage, seams, wet/dry boundary behavior, scattering,
PMT efficiency, and other unmodeled losses. Likewise, GdLS light yield and PMT
PDE are close to globally degenerate in total NPE.

The GdLS attenuation override is a full RATDB record. It deliberately avoids
`/rat/db/set ... array[index]`, which is not a functional array-element update
in the installed RAT-PAC 2.1.3 DB messenger.

## Reusable working hypotheses

The symmetric Cs-137 measurements at x=-400, 0, and +400 mm remove the old
source-offset ambiguity. `grid_working_presets.json` now contains one centered
effective calibration and one dry-surface systematic:

1. Nominal response: wet=dry R=0.60, current GdLS attenuation, x=0, and
   PMT efficiency corrections [1.261, 0.946].
2. Dry-surface systematic: the same point with dry R=0.90.

Generate and run them with:

```bash
FRESH_SEED=100000001  # Replace if this range has already been used.

simulation/studies/data_mc_optical_scan/optical_scan.py design \
  --grid simulation/studies/data_mc_optical_scan/grid_working_presets.json \
  --output-dir simulation/studies/data_mc_optical_scan/generated/working_presets

simulation/studies/data_mc_optical_scan/optical_scan.py run \
  --design simulation/studies/data_mc_optical_scan/generated/working_presets/design.json \
  --events 20000 --jobs 16 --seed "$FRESH_SEED" \
  --output-dir results/simulation/data_mc_optical_scan/working_presets_20000evt

simulation/studies/data_mc_optical_scan/optical_scan.py summarize \
  --design simulation/studies/data_mc_optical_scan/generated/working_presets/design.json \
  --output-dir results/simulation/data_mc_optical_scan/working_presets_20000evt
```

Neither preset is a detector default. The PMT factors include tube PDE,
collection, coupling, and any channel-response nuisance left after the stated
gain calibration; they are not manufacturer QE measurements. The nominal
point was independently rerun at 10k events/source and reproduced the three
Cs-137 total P90 values within 4.3%. The former x=+50 mm preset is superseded:
the mirrored endpoints imply a centered-source residual of only about 4--6 mm
and a stable PMT1/PMT0 relative response near 0.75--0.80.

## General workflow

```bash
FRESH_SEED=110000001  # Replace if this range has already been used.

# Generate immutable point artifacts and a schema-v2 SHA-locked design.
simulation/studies/data_mc_optical_scan/optical_scan.py design \
  --grid simulation/studies/data_mc_optical_scan/grid_phase2_r_abs.json \
  --output-dir simulation/studies/data_mc_optical_scan/generated/example

# Run both sources. Seeds are separated by point and source automatically.
simulation/studies/data_mc_optical_scan/optical_scan.py run \
  --design simulation/studies/data_mc_optical_scan/generated/example/design.json \
  --events 6000 --jobs 16 --seed "$FRESH_SEED" \
  --output-dir results/simulation/data_mc_optical_scan/example

# Verify ROOT/RAT manifests, extract metrics, enforce event/PMT QA, and rank.
simulation/studies/data_mc_optical_scan/optical_scan.py summarize \
  --design simulation/studies/data_mc_optical_scan/generated/example/design.json \
  --output-dir results/simulation/data_mc_optical_scan/example
```

Do not edit a generated design or any generated macro after `design`. Schema-v2
locks the grid, generator, MD RATDB files, surface DB, initializer, source
macros, parameter file, and GdLS override by SHA-256. Regenerate into a fresh
directory after any intentional input change.

## Validation

```bash
python3 -m unittest -v \
  simulation/studies/data_mc_optical_scan/test_optical_scan.py
```

The runner accepts a completed run only when the validation event count,
events/jobs/seeds, ROOT hash, declared input hashes, design hash, and fatal-log
diagnostics all agree. The summarizer additionally rejects stale metric caches,
duplicate run specifications, output-path substitution, wrong generated-entry
counts, malformed PMT vectors, unknown PMT IDs, and PMT-sum mismatches.

MC P90 is the exact type-7 empirical quantile for events with `mcpecount>0`.
The existing data anchor comes from a background-subtracted, positive-clipped,
0.5-PE histogram. This intentionally inherited estimator difference should be
remembered when interpreting differences at roughly the one-PE level.

See `RESULTS_20260819.md` for the executed grids, hashes, and conclusions.
