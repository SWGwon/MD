# Conditional three-point MC position resolution

This analysis reports a **three-point conditional MC diagnostic**, not a global
or interpolation-validated detector position resolution.  It is locked to the
exact-Cs optical node

- GdLS attenuation scale = 2,
- flat wet/dry `R_eff = 0.56`,
- PMT correction pair = `[1.1545479515879176, 0.8661398590025138]`, and
- 477.334-keV mono-electrons generated at x = -400, 0, and +400 mm.

The joint Cs-137 optical scan has a spatial ridge, so these values identify a
conditional benchmark only; they do not establish a unique physical
attenuation scale or reflector efficiency.

## Frozen estimator and validation split

For each event,

```text
u = 0.5 ln[(NPE_PMT1 + 0.5)/(NPE_PMT0 + 0.5)]
xhat = intercept + slope * u
```

The fixed `0.5` pseudocount keeps events with zero PE on one PMT finite.  Events
with zero total PE have no reconstructable asymmetry and are excluded from the
resolution distribution; their fraction is reported as the reconstruction
inefficiency.

The three mean-`u` centroids from seed1 are fit with an equal-weight straight
line.  The line is then frozen.  Only the independent seed2 samples are quoted
as validation results.  At each of the three positions the report contains:

- bias: `mean(xhat) - x_true`,
- RMS spread: population standard deviation about `mean(xhat)`,
- RMSE: RMS of `xhat - x_true`, and
- central-68 half-width: `(q84.135 - q15.865)/2`.

Five hundred or more histogram-multinomial bootstrap replicates resample all
three seed1 calibration samples and all three seed2 validation samples.  The
calibration is refit in every replicate.  At least 99% of replicates must pass
the strict monotonic-calibration gate.

The estimator uses integer photoelectrons from MC.  It does not add a fitted
charge/SPE/electronic-noise term.  Consequently the reported widths are
conditional intrinsic-MC quantities and should not be presented as measured
detector performance.

## Production command

Run only after both exact-Cs nine-point mono-electron runs have completed and
their RAT manifests pass the driver provenance checks:

```bash
python3 simulation/studies/mono_e_resolution/analyze_position_resolution.py \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3/design.json \
  --calibration-output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1 \
  --validation-output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2 \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_position_seed1_to_seed2 \
  --bootstrap-replicates 500 \
  --bootstrap-seed 2026082201
```

The wrapper refuses incomplete or reused runs, overlapping worker seeds,
changed design/runtime inputs, fewer than 100,000 events per point, and a
nonempty result directory.  It records hashes for both run manifests and all
six central-energy ROOT/manifest/validation triplets.

For this frozen production pair it additionally requires exactly 100,000 events
and 24 workers per point, seed1 base `46082001`, and seed2 base `56082001`;
swapping the calibration and validation directories is therefore rejected.

## Requirement before a global claim

Fresh mono-electron MC at x = -200 and +200 mm is required to test the frozen
three-anchor calibration between its training points.  Corresponding source
data at ±20 cm, analyzed with the same PMT-asymmetry observable and selection,
is required to test Data/MC transfer.  Until those checks pass, quote the three
positions separately and retain the label **“three-point conditional MC; not a
global/interpolation resolution.”**
