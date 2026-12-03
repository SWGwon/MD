# Full latent integer-NPE likelihood validation

Validated fitter source SHA-256:

```
b26c550c5a9913af0fb1ebde9c3046c5523b2885b5ea4c6cedc1b0f2bc55334f  fit_cs137_template.cpp
```

The production objective is

```
m[p,n] ~ Poisson(lambda[p,n])
off[i] ~ Poisson(b[i])
on[p,i] ~ Poisson(t[p] sum_n K[i,n](a) lambda[p,n] + alpha[p] b[i])
```

at direct simulated `R_eff` nodes. The same `lambda[p,n]` enters every output
bin through `K[i,n](a)`, so kernel-induced off-diagonal MC covariance is retained.
The positive-count `lambda` block is profiled by safeguarded Newton-PCG; zero-MC
support is completed with a projected coordinate-Newton KKT polish. Every scan
point must reach relative deviance change `<2e-9` and maximum scaled KKT
violation `<1e-5` within 200 outer block iterations.

The on likelihood has an exact scale gauge
`lambda_n -> c lambda_n, t -> t/c`. After each lambda/exposure block the fitter
profiles that direction analytically with `c=sum(m_n)/sum(lambda_n)`: on means
remain unchanged, while the MC auxiliary likelihood is minimized along the
gauge. This removes the slow common-normalization mode without loosening either
convergence gate.

Relative to the preceding validated `dc80eeb...` source, `b26c550...` changes
only bootstrap-summary accounting: joint-fit `a` boundary hits and the
fixed-`R_eff` conditional-`a` boundary hits now have separate explicit JSON
fields. The likelihood, profiler, scan, and fitted outputs are unchanged. The
real GM1 W0/`alpha=0.988` fit result and profile surface were byte-identical
between the two sources.

## Deterministic high-statistics synthetic gates

Truth was `R_eff=0.55`, `a=0.45`, with 300,000 MC events per `(position,R)`
node, 540,000 source events per position, and an independent raw background.

| Input | fitted `R_eff` | fitted `a` | deviance/ndf | best KKT | relative D change | wall time |
|---|---:|---:|---:|---:|---:|---:|
| seed 1, 0.5-NPE bins | 0.55 | 0.47 | 361.139/363 | 2.82e-8 | 8.77e-11 | 12.1 s |
| seed 1, 1-NPE bins | 0.55 | 0.47 | 188.812/179 | 4.98e-8 | 5.51e-10 | 6.1 s |
| seed 1, 2-NPE bins | 0.55 | 0.47 | 94.383/87 | 5.54e-8 | 7.30e-10 | 3.8 s |
| independent MC seed 2, 1-NPE bins | 0.55 | 0.45 | 184.880/179 | 4.09e-8 | 2.07e-10 | 5.1 s |

The selected node is exact and `a` is exactly invariant under 0.5/1/2-NPE
analysis binning for seed 1. Changing every MC seed shifts `a` by 0.02 and
recovers the injected value exactly. A conditional-fixed-template diagnostic
returns the same point estimate for each seed (`0.47` and `0.45`), closing the
source-exposure profiling check. Each executable invocation also runs the
`a=0` versus `a=1e-6` kernel-continuity check at 0.5/1/2-NPE binning.

A stable-binary fixed-`R_eff=0.55` outer-bootstrap smoke test also completed:
one common Poisson-resampled on/off/MC pseudo-experiment refit to `a=0.48`, with
the declared `[0,1]` scan, no scan-boundary hit, and the raw one-column draw
artifact written. Wall time (nominal fit plus one fixed-R pseudo-fit) was 13.6 s.
Repeating the command with the same seed produced a byte-identical raw draw
file.

## Parametric absolute-GOF toy smoke

The opt-in GOF path reconstructed the nominal profiled `lambda[p,n]`, shared
`b[i]`, and source exposures, then generated and fully refit 20 deterministic
H0 toys. All 20 passed the strict profiler gates; no `R_eff` or `a` scan
boundary was hit. The maximum best-fit KKT residual was `1.30e-7` and maximum
relative deviance change was `1.91e-9`. Toy minimum deviances ranged from
`167.22` to `215.79` around `D_observed=188.81`; 7/20 exceeded the observation,
giving the illustrative add-one estimate `p=(1+7)/(20+1)=0.381`. This small-N
value is a smoke test, not a reported detector GOF. Replaying toy zero with the
same base seed reproduced every field except wall time exactly.

After the metadata-only core update to `b26c550...`, the current include-built
GOF executable was regenerated and the deterministic two-toy gate was rerun.
Both toys converged with no R or `a` boundary: toy 0 gave
`D=193.9275, R=0.55, a=0.49, KKT=5.46e-8`, and toy 1 gave
`D=179.3578, R=0.55, a=0.47, KKT=2.29e-8`. Toy-zero replay again matched every
field except wall time. The checked executable SHA-256 was
`8e4a8d34f03194463d34561a358a267c3cab8431352b5ddbaaa1a5d51df4bcb3`.

These are method gates, not evidence that the detector model fits real data.
Real-data finalization still requires acceptable absolute GOF, frozen-window
stability, holdout closure, and a PMT-efficiency convention independent of the
same Cs endpoint normalization.
