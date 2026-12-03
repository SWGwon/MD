# Optical-gel calibration data/MC study

This study generates current-geometry RAT-PAC templates for the measured
Cs-137 and Co-60 runs in `data/final_module/optical_gel`.  It keeps two fill
configurations separate:

- `*_mc.root`: full-fill reference;
- `*_underfill_2L_mc.root`: the canonical exact 2 L-underfill condition
  (11.764705882353 mm ideal horizontal headspace).

Both source models place an isotropic point source at `(0, 0, 87.1) mm`, 0.1
mm above the outer stainless top face.  Cs-137 is represented by one 661.657
keV gamma.  Co-60 uses Decay0 so the two prompt gammas and their angular
correlation remain in the same event.  Neither model contains the physical
source capsule or holder.

Generate all four samples with:

```bash
./simulation/studies/data_mc_optical_gel/run_mc.sh \
  results/simulation/data_mc_optical_gel/my_run 20000 16 12260819
```

The four seed ranges are offset by one million and every run writes its own
validation JSON, input/software manifest, and worker logs.  The current data
files do not record fill level, source activity/position, capsule, HV, trigger
threshold, dead time, or run-specific SPE gains.  Therefore the generated
samples support normalized spectral-shape and response-scale comparisons, not
an absolute event-rate comparison.  The exact 2 L-underfill sample is treated
as the primary match only because that condition was supplied separately for
this detector; full fill is retained as a fill-level systematic.
