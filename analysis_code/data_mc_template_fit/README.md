# Common Cs-137 template fit

This is an isolated replacement for fitting three independent empirical
Compton-edge functions.  It fits the measured center and `+-400 mm` spectra
simultaneously to RAT-PAC Cs-137 templates.

The two shared parameters are:

- tied wet/dry effective PTFE reflectivity `R_eff`, evaluated at independently
  simulated nodes in the primary fit (no interpolation);
- an additional stochastic charge-response width
  `Q|n ~ Normal(n, r^2 n)`. The latent mean is the physical integer PE count
  and never depends on the analysis histogram width.

`R_eff` is an effective calibration conditional on every fixed convention in
the supplied grid. The legacy grid used per-PMT efficiency corrections
`[1.261, 0.946]`; their ratio encodes spatial asymmetry, but their common
normalization was derived from the same Cs endpoint data and is degenerate with
`R_eff`. The finalized grid convention is therefore geometric-mean-one at the
same ratio (`[1.1545479516, 0.8661398590]`). The fitter records whichever fixed
convention is present in the input manifests, and the result must not be called
an intrinsic PTFE reflectivity.

Each source position has an independent source-area nuisance. The one measured
background histogram is represented by a single shared latent Poisson mean per
NPE bin and jointly profiled with the three fixed live-time ratios. The primary
window is predeclared as `0.75--1.25` times the pilot edge marker; that marker is
never re-fitted inside the likelihood. The objective is an on/off W-stat
deviance, not a fit to a pre-extracted edge coordinate.

Finite MC is included directly in the primary likelihood. At position `p`, the
observed unsmeared MC count `m[p,n]` constrains a latent expectation through
`m[p,n] ~ Poisson(lambda[p,n])`; raw data bin `i` receives
`t[p] sum_n K[i,n](r) lambda[p,n]`. Thus one latent integer-NPE fluctuation moves
all output bins through the same kernel and the induced off-diagonal covariance
is retained. The three source exposures `t[p]`, all `lambda[p,n]`, and one
shared raw-off mean per active charge bin are profiled. The fit is restricted to
direct simulated `R_eff` nodes.

An outer Poisson bootstrap propagates repeated-experiment variability.
Integer-NPE count resampling is exactly the aggregation of independent
`Pois(1)` event weights before the common Gaussian kernel is applied. The same
resampled off histogram is shared by all three positions. Bootstrap percentiles are
Poisson-around-observed propagation, not coverage-calibrated confidence limits,
and direct-node `R_eff` percentiles are necessarily quantized. A transformed
template-sumw2 Pearson statistic is also written only as a plotting diagnostic;
its p-value is not calibrated. The primary deviance already contains the full
latent MC auxiliary and shared on/off likelihood.

Each bootstrap row contains both the joint `(R_eff,r)` maximum and a second
`r_extra_fixed_R_eff` fit in which `R_eff` is locked to the selected nominal
direct node. With at least 500 replicates,
`bootstrap_r_extra_fixed_R_eff.txt` is the raw one-value-per-line input required
by the mono-electron study. Do not substitute the joint-fit `r_extra` column.
The bootstrap summary reports joint-fit and fixed-`R_eff` `a` scan-boundary
fractions separately; in fixed-R-only replay mode the joint fraction is null.

## Required MC grid

Generate the design from the checked-in grid:

```bash
python3 simulation/studies/data_mc_optical_scan/optical_scan.py design \
  --grid simulation/studies/data_mc_optical_scan/grid_cs137_template_r_eff.json \
  --output-dir simulation/studies/data_mc_optical_scan/runs/cs137_template_r_eff
```

Run Cs-137 only with at least 100k events at each of the 18 points:

```bash
python3 simulation/studies/data_mc_optical_scan/optical_scan.py run \
  --design simulation/studies/data_mc_optical_scan/runs/cs137_template_r_eff/design.json \
  --source Cs137 --events 100000 --jobs 16 \
  --output-dir results/simulation/data_mc_optical_scan/DATE_cs137_template_r_eff_100000evt
```

The nodes are `R_eff = 0.40, 0.45, ..., 0.65` at `x = -400, 0, +400 mm`.
If the fitted minimum or its 68% profile interval touches 0.40 or 0.65, extend
the grid before quoting the result.

## Fit

```bash
python3 analysis_code/data_mc_template_fit/run_template_fit.py \
  --run-manifest results/simulation/data_mc_optical_scan/DATE_cs137_template_r_eff_100000evt/run_manifest.json \
  --output-dir results/data_mc/template_fit/DATE_common_fit \
  --window-preset w0 --bootstrap-replicates 300
```

Repeat `--run-manifest` to combine coarse and fine direct nodes. For duplicate
`(x,R_eff)` points, the wrapper deterministically retains the higher-statistics
ROOT file. It verifies the run hash, ROOT validation entries, RAT manifest,
worker event sum, and unique seed range before fitting, compiles the ROOT C++
fitter into `/tmp`, and writes a content-hashed provenance manifest. It does not
overwrite the older P90 or standalone-edge studies.

The frozen window variants are `w0` (`0.75--1.25`, primary), `w1` (lower bound
`0.70`), `w2` (lower bound `0.80`), `w3` (upper bound `1.20`), and `w4` (upper
bound `1.30`). The `broad` `0.65--1.35` window is global-model validation only.
Run all six without changing data-dependent boundaries using:

```bash
python3 analysis_code/data_mc_template_fit/run_window_sensitivity.py \
  --run-manifest COARSE/run_manifest.json \
  --run-manifest FINE/run_manifest.json \
  --output-dir results/data_mc/template_fit/DATE_window_envelope
```

## Calibrated parametric GOF toys (opt in)

`deviance/ndf` is descriptive and is not by itself a calibrated absolute-GOF
p-value. After completing and freezing the nominal full-latent fit, run:

```bash
python3 analysis_code/data_mc_template_fit/run_parametric_gof.py \
  --fit-dir results/data_mc/template_fit/DATE_common_fit \
  --output-dir results/data_mc/template_fit/DATE_common_fit_gof \
  --toys 500 --jobs 16 --seed 2026082026
```

At the selected H0 node, each toy draws every integer-NPE MC auxiliary from its
profiled `lambda[p,n]`, draws the shared off histogram once from profiled
`b[i]`, and independently draws all three on spectra from the fitted source plus
background means. Other direct-R MC nodes fluctuate around their own observed
auxiliary MLEs so that node competition is replayed. Each toy is refit with the
same direct nodes and full coarse/fine `a` scan. The nominal
`background_alpha_scale` (production primary `0.988`) is read from the hashed
fit contract and locked for both generation and refit; `alpha=1` remains a
sensitivity fit, not the primary GOF.

The reported add-one estimate is
`(1 + count(D_toy,min >= D_observed,min))/(N + 1)`. It is emitted as final only
when every requested toy succeeds; failures, convergence metrics, scan-boundary
hits, per-toy deterministic seeds, the profiled H0 state, and full provenance
are retained in JSON/TSV artifacts. Use at least 200--500 toys for a production
statement. The deterministic method smoke is:

```bash
analysis_code/data_mc_template_fit/tests/run_parametric_gof_smoke.sh
```

## Observed common-vs-position-specific R test

After the equal-statistics GM-one grids are complete, test whether one common
direct-node `R_eff` can describe all three source positions with:

```bash
python3 analysis_code/data_mc_template_fit/run_position_r_test.py \
  --run-manifest results/simulation/data_mc_optical_scan/DATE_gm1_fine_300000evt/run_manifest.json \
  --run-manifest results/simulation/data_mc_optical_scan/DATE_gm1_extension_300000evt/run_manifest.json \
  --grid-contract extended8-production \
  --output-dir results/data_mc/template_fit/DATE_position_r_test \
  --jobs 16
```

The production wrapper accepts only the extended frozen nodes `0.56--0.63`,
300,000 events at every one of the 24 position/node points, globally unique
worker seeds, the geometric-mean-one PMT convention, W0 windows, and
`background_alpha_scale=0.988`. The `fine5-audit` contract preserves the
initial `0.56--0.60` boundary-discovery scan but is not a final result if it
hits a boundary. One tuple profiler enumerates all `N^3` triples with a shared
`a`, three source exposures, position-specific latent integer-NPE means, and
one shared raw-off mean per bin.
`H0` is the minimum of the `N` diagonal tuples and `H1` is the minimum of all
`N^3` tuples, so nesting is exact. `POSITION_R_TEST.json` and both surface TSVs
record strict convergence, boundary checks, hashes, and provenance.

The observed `delta_D` has no chi-square p-value. An R min/max or `a=1`/
artificial upper fine-edge hit requires extending the design and rerunning. In
contrast, `a=0` is the physical lower width boundary—negative smearing is not a
missing range. It is allowed only through a constrained parametric calibration
that uses the same boundary under both hypotheses:

```bash
python3 analysis_code/data_mc_template_fit/run_parametric_position_r_toys.py \
  --observed-dir results/data_mc/template_fit/DATE_position_r_test \
  --output-dir results/data_mc/template_fit/DATE_position_r_toys \
  --toys 1000 --jobs 8 --inner-jobs 8 --seed 2026082027
```

The production toy gate requires 1,000 refits, zero failed/nonconverged fits,
no artificial `a` upper hit, and a predeclared R-endpoint toy fraction at most
1% for continuous-R interpretation. The output reports the add-one tail
estimate and an exact Clopper-Pearson interval for the underlying raw binomial
tail fraction. Toy zero is automatically replayed in a fresh process. Physical
`a=0` fractions are recorded and allowed; no asymptotic chi-square result is
ever substituted.

## Joint GdLS-attenuation / position-R audit

If `gdls_attenuation_scale` is selected from MC grids, a fixed-scale position-R
toy p-value is conditional and cannot be promoted. Profile the same discrete
attenuation coordinate in both hypotheses first:

```bash
python3 analysis_code/data_mc_template_fit/run_joint_attenuation_position_r_test.py \
  --scale-manifest 0.25=PATH_0P25/run_manifest.json \
  --scale-manifest 0.5=PATH_0P5/run_manifest.json \
  --scale-manifest 1=PATH_1/run_manifest.json \
  --scale-manifest 2=PATH_2/run_manifest.json \
  --expected-scales 0.25,0.5,1,2 \
  --expected-r-nodes 0.52,0.56,0.60,0.64 \
  --output-dir results/data_mc/template_fit/DATE_joint_attenuation_r \
  --jobs 16
```

Repeat `--scale-manifest SCALE=...` at the same scale when base and extension
manifests are combined, and pass their exact common sorted node union through
`--expected-r-nodes`. If the attenuation coordinate itself is extended (for
example by adding scale 4), add its manifest and declare the full sorted support
with `--expected-scales 0.25,0.5,1,2,4`. Every scale must have identical R support and equal
100,000-event statistics at every position/R node; scale-specific search
ranges are diagnostic only and are rejected by the formal wrapper.

The formal observed definitions are
`H0=min_(scale,R diagonal,a) D` and
`H1=min_(scale,R tuple,a) D`. Scale is selected independently by the minimum H0
and H1 deviances; it is never selected by the smallest conditional
`delta_D(scale)`. Thus the reported statistic is
`min_scale D_H0(scale)-min_scale D_H1(scale)`, not
`min_scale[D_H0(scale)-D_H1(scale)]`.

This 100k/node scan is a coarse audit: it reports all per-scale and global
minima, strict convergence, boundaries, hashes, and surfaces, but explicitly
sets `p_value=null` and `toy_calibration_allowed=false`. A global attenuation
endpoint or any per-scale conditional H0/H1 R endpoint requires a uniform
extension at every declared scale; checking only the global winning scale is
insufficient. A later production
toy calibration must draw one shared on/off dataset, fluctuate all
`(scale,R,position)` MC auxiliary spectra independently, and reprofile scale in
both H0 and H1.

`--include-tilt-variant` adds a diagnostic per-position exponential template
tilt. It is never the primary calibration because it is strongly degenerate
with `R_eff` and can substantially warp the Compton shoulder.

Run the deterministic end-to-end regression test with:

```bash
analysis_code/data_mc_template_fit/tests/run_synthetic_test.sh
```

The regression checks recovery and point-estimate invariance at 0.5, 1, and 2
NPE bin widths, as well as the `r=0` versus `r=1e-6` kernel limit.
