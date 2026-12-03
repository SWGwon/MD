# Non-GdLS center OAT pilot protocol (v1)

Status: frozen-source candidate. Production ROOT physics branches must not be read
until the analyzer, wrapper, this protocol, and a one-time input preflight have
passed independent review.

## Scope

This is an exploratory one-at-a-time (OAT) center pilot at fixed project-nominal
GdLS_RENE optical properties (`gdls_attenuation_scale=1`, light yield 8000
ph/MeV, and the complete locked GdLS material record). It compares six axes:
global PMT PDE, the GM-one relative PMT correction ratio, dry reflectivity, tied
PTFE coverage, RTV absorption length, and source x at -10/0/+10 mm. It neither
fits combinations nor interpolates between direct simulated nodes.

The result is permanently `exploratory_pilot_only`. It cannot finalize a
material property, `R_eff`, a PMT efficiency, a source coordinate, or a detector
energy response. A preferred outer node is an unbracketed direction, not an
estimate. No global winner is formed across physically different axes.

## Primary Cs-137 comparison

For every direct MC node, the primary statistic is a one-position full latent
integer-NPE Poisson deviance. The terms are the raw on spectrum, the raw shared
off spectrum, and the integer-NPE MC auxiliary histogram. The fixed response is
`a=0` and `g=1`. Only the source exposure, one off mean per bin, and one latent
MC expectation per integer-NPE bin are profiled. The fixed center window is
35--58 NPE, bin width is 1 NPE, charge conversion is 0.003047797883 NPE/charge
unit, and the background-alpha multiplier is 0.988. The profiler must satisfy
relative deviance change below `2e-9` and maximum scaled KKT below `1e-5` for
every nominal and bootstrap fit.

Within each of the six axes, rows are ordered by the Cs deviance only. The
report gives signed `Delta D` relative to both the primary baseline and its
independent seed-2 baseline. These are nonnested direct templates: no Wilks,
chi-square p-value, confidence interval, or cross-axis score is permitted.

## Fixed diagnostics and MC-noise propagation

The all-generated mean includes zero-PE events. The zero-PE fraction uses the
same universe. P90 is a type-7 quantile of generated events with total NPE > 0
and is response-diagnostic only, never the selector.

Exactly 500 deterministic MC-only bootstrap replicates are required. Each
joint `(PMT0 NPE, PMT1 NPE)` cell receives an independent Poisson weight, which
is equivalent to independent `Pois(1)` event weights after aggregation. Data
on/off histograms are held fixed. Both the node and each baseline template are
independently resampled and the latent fit is repeated. Bootstrap spreads are
Monte Carlo propagation diagnostics, not coverage intervals.

The primary and seed-2 baselines are never pooled. For both Cs-137 and Co-60,
baseline closure requires

* the absolute log mean-response difference to be no larger than
  `max(0.01, 3*combined bootstrap SE)`, and
* the absolute channel-log-ratio difference to be no larger than
  `3*combined bootstrap SE`.

If either source fails either gate, all axis rankings are invalid. A node effect
may be labelled MC-resolved only when it has the same direction relative to
both baselines and clears the corresponding three-combined-SE criterion; no
node is promoted or finalized by this pilot.

## Channel and Co-60 diagnostics

For the PMT-ratio axis, the configured quantity is explicitly
`rho = efficiency(PMT1)/efficiency(PMT0)` and the correction-product GM-one
constraint is verified. The channel-response diagnostic is

`log(sum PMT1 NPE / sum PMT0 NPE)`

for events in the integer-centered 1-NPE bins whose centers lie in the fixed
total-NPE window. This is exactly the primary histogram-bin selection. For
Data, the numerator and denominator are raw source sums minus `alpha` times raw
background sums and must both be positive. This aggregate metric is not
event-level `u`, not a PMT efficiency fit, and remains conditional on the
DAQ-to-PMT mapping.

Co-60 uses fixed `a=0`, `g=1`, a 65--150 NPE window, and alpha multiplier 1.0.
Its OAT-node values are a separate diagnostic and never enter the optical-node
ordering. The independent Co baseline pair participates only in the technical
MC-realization closure gate defined above; it cannot favor one optical node over
another. Co is already unblinded and previously failed spectral-transfer
goodness of fit, so no holdout or physics-validation language is allowed.

The source-x nodes probe only a local +/-10 mm center sensitivity. They do not
validate the +/-40 cm response or replace the needed +/-20 cm Data and fresh
MC. PDE, coverage, effective reflectivity, and collection remain mutually
non-identifiable in this center-only OAT design.

## Required production gates and artifacts

Before opening production physics branches, the wrapper must verify the exact
frozen design and driver, 13 point IDs times two sources in the primary
manifest, one baseline times two sources in the seed-2 manifest, 20,000 events
per run, 24 workers per run, exact seed allocation, all run-side validation and
declared-input hashes, 28 unique ROOT files, and 672 unique/disjoint worker
seeds. Every parameter dictionary must equal the frozen design point, with the
baseline replicate exactly matching the primary baseline.

A one-time preflight pins every source, Data file, manifest, ROOT file, run
sidecar, macro, initializer, parameter file, RATDB asset, and design/driver
hash while the versioned output is absent. The 28 owned worker-seed ranges are
also checked against every non-dry run range in every repository simulation
`run_manifest.json`; the manifest inventory and hashes are part of the
preflight contract. Production is staged, no-overwrite, and checks the same
snapshot before and after analysis.

The versioned output directory is:

`results/data_mc/systematics/20260824_non_gdls_quick_l1_r057_oat_v1`

Required artifacts are the JSON synthesis, all-node metrics TSV, per-axis Cs
ordering TSV, Co diagnostic TSV, raw 500-replicate MC-noise TSV, Markdown
report, backend status, and provenance. Raw MC and all older artifacts remain
immutable.
