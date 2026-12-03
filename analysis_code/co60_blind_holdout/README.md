# Center Co-60 blind holdout

This analysis is intentionally independent of the Cs-137 calibration fit.  It
takes a finalized direct-node optical condition and stochastic charge-width
coefficient `a`, freezes `R_eff`, the GdLS attenuation scale, GM-normalized PMT
relative corrections, `a`, and gain `g=1`, and tests the center Co-60 spectrum
without transferring any fitted Co parameter back into the prediction.

Primary contract:

- raw center Co-60 on data and the common off/background run;
- exact on/off W-stat with one profiled source normalization and one profiled
  off mean per NPE bin;
- fixed `R_eff`, `a`, and gain `g=1`;
- fixed 65--150 NPE fit window;
- finite-template sumw2 Pearson pulls, JS divergence, and maximum CDF distance;
- outer Poisson bootstrap of on bins, off bins, and `Pois(1)` MC-event weights
  aggregated by integer NPE before smearing.

A separate gain scan is diagnostic only. Its best `g` and likelihood
improvement are reported, but the gain-morphed spectrum is never used for the
primary prediction, overlay, or holdout metrics.

`R_eff` is a direct-node identity, not a post-hoc scale applied by the fitter.
The supplied Co ROOT must therefore have been generated at exactly that frozen
reflectivity; the production wrapper verifies this against its parameters file.

Run one window after a matching high-statistics center Co-60 MC node exists:

```bash
python3 analysis_code/co60_blind_holdout/run_co60_holdout.py \
  --mc-root results/.../R_NODE/Co60.root \
  --cs-reference-manifest results/.../FINAL_CENTER_CS_NODE/Cs137.manifest.json \
  --R-eff 0.56 --a-extra POOLED_CS_VALUE \
  --expected-gdls-attenuation-scale 2 \
  --expected-pmt0-efficiency-corr 1.1545479515879176 \
  --expected-pmt1-efficiency-corr 0.8661398590025138 \
  --window-preset primary --bootstrap-replicates 300 --gof-toys 500 \
  --output-dir results/data_mc/co60_blind_holdout/DATE_candidate
```

The command above must not be run until the pooled Cs fit and transferred `a`
are frozen. The currently prepared optical point `(Lscale,R)=(2,0.56)` is the
finite-grid common-H0 conditional minimum; the attenuation/R ridge prevents it
from being described as a unique unconditional optical solution.

Run the frozen primary and all three window variants with
`run_co60_window_sensitivity.py`. The variants are 60--145, 70--155, and
45--170 NPE. They are sensitivity checks, not alternative ways to select the
most favorable result.

The nonparametric bootstrap propagates uncertainty around the observed on/off
histograms and finite MC; it is not a goodness-of-fit calibration.  The
separate `--gof-toys` ensemble generates plug-in on/off samples under the
frozen transferred model, independently resamples the MC template, and reports
empirical upper-tail probabilities for W-stat, Pearson, JS, and KS diagnostics.

The two-shoulder transfer check defines its split without looking at Data: it
uses the midpoint of the frozen Co MC mean responses in +/-5-keV truth bands at
the 963.419- and 1118.101-keV Compton edges. It reports the low/high yield ratio
and separate diagnostic gains. The predeclared `|g_low-g_high| <= 0.03` gate is
diagnostic, and neither gain is applied to the primary prediction.

The production wrapper rejects MC with fewer than 300,000 generated events and
checks the RAT validation/manifest hashes, worker event sum and unique seeds,
center source coordinate, tied wet/dry `R_eff`, the explicitly supplied GdLS
attenuation scale, the explicitly supplied PMT correction pair, and all fixed
light-yield/PDE/PTFE/RTV override settings. The PMT pair is required to have
geometric mean one. A non-unit attenuation scale must declare a generated
complete `GdLS_RENE` override. It also requires the full parameter dictionary,
role-normalized RATDB content hashes, compatibility patch, and software lock to
match the final center-Cs reference manifest. The path-independent role for the
generated GdLS override permits independently generated Cs/Co designs only when
their full-record bytes are identical. Co and center-Cs worker seed sets must
also be disjoint. If Cs and Co outputs share a directory, that reference is
found automatically. The
`--allow-unvalidated-mc` switch exists only for synthetic/development inputs.
It also refuses a non-empty output directory so a previous unblinding cannot be
silently mixed with a new run.

`--background-alpha-scale` multiplies the TTT live-time ratio used for the off
run. Its default is exactly 1. The sideband-derived 0.988 value and its +/-1.2%
variants are sensitivity runs; the 160--300 NPE region is not used to estimate
this factor because it can contain source tail.

Regression smoke test:

```bash
analysis_code/co60_blind_holdout/tests/run_synthetic_test.sh
```
