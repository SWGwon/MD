# Fixed-position mono-electron resolution study

This isolated study measures the simulated conditional energy response at the
Cs-137 Compton-edge energy without using an analytic edge fit.  It uses the
canonical exact-2-L-underfill MD geometry, the RTV27905/H6527 database records,
flat wet/dry effective PTFE reflectivity, an explicitly selected multiplicative
scale of the complete spectral GdLS absorption-length curve, and relative-only
PMT efficiency corrections. The selected non-unit attenuation scale is applied
through a generated copy of the complete `OPTICS[GdLS_RENE]` record; the design,
run manifest, and RAT declared-input list all hash-lock that override. The
measured raw factors `[1.261, 0.946]` define the relative correction. The
design copies the exact normalized pair used by the selected Cs grid,
`[1.1545479515879176, 0.8661398590025138]`, whose floating-point product is
exactly one. It is deliberately not recomputed from the rounded raw factors,
which would change PMT0 by `3e-16` and break exact cross-study provenance.
This removes the otherwise degenerate common efficiency scale; the design
records the raw factors, normalizer, PMT0/PMT1 relative ratio, frozen normalized
factors, target/observed geometric mean, and constraint explicitly.

The design always contains nine isotropic fixed-position electron points:

- kinetic energies: `452.334`, `477.334`, and `502.334 keV`;
- global vertices: `x = -400, 0, +400 mm`, `y = 0`, and
  `z = -5.882352941 mm`.

The nonzero global z is intentional. `lead_shield` is placed at global
`z=+13 mm`, while the exact-2-L target center is at local
`z=-18.882352941 mm`. The resulting liquid center and bounds are therefore
`z=-5.882352941 mm` and `[-85, +73.235294118] mm`. Design generation asserts
these values before writing any macro.

## Safe preparation

Generate a schema-v3 design after the conditional optical point has been
selected. The current conditional common-R point is `R_eff=0.56`,
`gdls_attenuation_scale=2`, with GM-normalized PMT corrections. The scale is a
required argument so the old implicit `Lscale=1` designs cannot be reused by
accident:

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py design \
  --r-eff 0.56 \
  --gdls-attenuation-scale 2 \
  --output-dir simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3
```

For `Lscale != 1`, the complete-record override is loaded automatically; the
selected design therefore keeps `gdls_force_full_record_override=false`, exactly
matching the Cs grid convention, while recording
`gdls_full_record_override_loaded=true` and hashing the generated full record.
The optional force flag exists only for cases such as `Lscale=1` where a full
record should be loaded despite otherwise default GdLS settings. Existing
schema-v2 `r053`/`final_r054` designs are obsolete for this conditional point
and fail schema/provenance validation.

This point is the finite-grid common-H0 conditional minimum, not a unique
finalized optical solution. The joint attenuation/position-R audit is blocked
by the `Lscale=0.25` H1 center-R ridge at the declared `R=0.44` lower endpoint.
Consequently the mono-electron result must remain labelled conditional on
`(Lscale,R)=(2,0.56)`. The pooled independent-seed Cs fit places `a` at its
physical lower boundary, so the nominal mono-electron curve uses `a=0` and the
unmodified fixed-R bootstrap draws provide its propagation envelope. The old
single-seed `a=0.11` value is not transferable. This is not an unconditional
detector-resolution measurement.

The design hashes the driver, analyzer, reused optical initializer builder,
surface table, complete MD database, and every generated macro/parameter file.
Changing any locked byte makes later run or analysis commands stop.

Inspect the exact RAT commands without running detector simulation:

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py run \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3/design.json \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1 \
  --events 100000 --jobs 24 --seed 46082001 --dry-run
```

Remove `--dry-run` only when the final `R_eff` has been chosen.  Every output is
checked against the worker event counts, unique seed allocation, ROOT SHA-256,
RAT manifest, validation JSON, generated macro, and declared runtime inputs.
`--events` is intentionally required, and production execution enforces at
least `100000` events per point. Smaller values are accepted only with
`--dry-run`. A second 100000-event-per-point independent-seed run is needed to
close the final stability gate, using a non-overlapping base seed and a
different output directory:

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py run \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3/design.json \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2 \
  --events 100000 --jobs 24 --seed 56082001
```

## Analysis after a completed run

For the frozen conditional production result, use the separate contract wrapper.
It refuses to run until both exact-Cs manifests are 9/9 complete, requires fresh
output targets, hashes all ROOT/RAT/validation inputs before and after analysis,
and keeps the fixed `a=0.11` sensitivity in a distinct diagnostic artifact:

```bash
python3 simulation/studies/mono_e_resolution/run_energy_resolution_contract.py preflight
python3 simulation/studies/mono_e_resolution/run_energy_resolution_contract.py run
```

The official branch is `a=0` plus the unmodified 500 fixed-`R_eff=0.56` draws.
The `a=0.11` branch is evaluated on both independent mono-electron runs with its
own seed-closure check and never replaces the official summary.

The underlying primary command executed by that wrapper is equivalent to:

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py analyze \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3/design.json \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1 \
  --fitted-a 0 \
  --bootstrap-replicates 500 \
  --replicate-output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2
```

Here `a` means

```text
sigma_additional_NPE = a * sqrt(integer_NPE).
```

Each of the nine samples is resampled independently at event level (implemented
exactly as a multinomial resample of its integer-PE histogram). At least 500
replicates are mandatory. The summary gives conditional MC-stat bootstrap
standard errors and central 68.27%/95% percentile intervals. Without any extra
input, all total-response intervals are explicitly conditional on the supplied
point value of `a`.

To propagate the fitted-`a` uncertainty jointly, supply at least 500 **raw
replicate-level draws from a Cs bootstrap fit with `R_eff` held at the selected
value**, one finite non-negative `a` per line (blank lines and `#` comments are
allowed). Do not supply a short set of reported quantiles as though they were
bootstrap rows:

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py analyze \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_schema3/design.json \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1 \
  --fitted-a 0 \
  --fitted-a-draws results/data_mc/template_fit/20260820_cs137_l2_pooled200k_common_w0_alpha0988_fixed_r056_bootstrap500_b26/bootstrap_r_extra_fixed_R_eff.txt \
  --bootstrap-replicates 500 \
  --replicate-output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2
```

One `a` draw is shared by all nine samples in each bootstrap replicate, so its
correlation is preserved. The output keeps conditional-MC and MC+`a` intervals
separate. Both remain conditional on the selected fixed `R_eff`; uncertainty in
the selection of `R_eff` is excluded. If the Cs bootstrap has material support
at multiple `R_eff` nodes, adjacent-`R_eff` mono-electron runs (or an explicitly
assigned response systematic) are required before calling the interval
unconditional; marginal `a` values copied from those joint `(R_eff, a)` rows do
not preserve the correlation by themselves.

`mono_e_resolution_summary.json` reports, for both intrinsic integer PE and the
response after applying `a`:

- mean and population RMS;
- type-7/mixture-CDF q16, median, q84, and central-68% half-width;
- skewness and lower/upper two-RMS tail fractions;
- deposited-energy containment checks;
- the local 452.334--502.334-keV light-response slope;
- RMS- and central-68%-based `sigma_E/E` at 477.334 keV for all three x values.

The local-slope definition is

```text
sigma_E/E = response_width(477.334 keV)
            / [0.477334 MeV * d<response>/dE].
```

This remains valid when the mean light response is mildly nonlinear.  The
central-68 result is retained because fixed-position optical responses can be
non-Gaussian.

The reported x-dependent values are **energy resolution at fixed x**, not a
reconstructed position resolution. No position estimator is built by this
study.

The summary records these acceptance gates without silently discarding a
failed result:

- full-energy deposition within 1 keV for at least 99.9% of every sample, for
  both the point estimate and the Wilson 95% lower confidence bound;
- `|mu_+ - 2 mu_0 + mu_-| / |mu_+ - mu_-| <= 5%` at every x, for both the point
  estimate and the event-bootstrap 95% upper confidence bound;
- at least 99% successful bootstrap replicates;
- for every x in the independent-seed run, RMS energy-resolution disagreement
  no larger than `max(1%, 2 * combined conditional-MC bootstrap SE / primary)`.

If `--replicate-output-dir` is omitted, seed closure is marked unevaluated and
the final quality gate cannot pass. Additional independent runs may be supplied
by repeating the option. RAT worker seed ranges and ROOT inputs must be disjoint.

## Non-physics smoke test

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py smoke
```

The smoke test compiles and self-tests the analyzer, verifies the global liquid
coordinate, proves that a one-byte generated-macro change is rejected, and
constructs nine unique-seed dry runs. It also regression-tests the 500-draw
minimum and seed-closure criterion. It does not execute RAT or create physics
results.
