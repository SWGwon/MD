# Joint attenuation / position-R nested scan validation

Status: implementation validated on a dynamic five-scale known-truth synthetic
sample and on the final five-scale, uniformly R-extended observed audit.  The
final direct-node grid contains 120 auxiliaries at
`Lscale=[0.25,0.5,1,2,4]`, `R=[0.44,0.48,...,0.72]`, and three positions.  Its
conditional `Lscale=0.25` H1 minimum remains on the lower center-R endpoint.
Under the predeclared stop after `R=0.44`, this is an unresolved attenuation/R
ridge rather than a boundary-safe joint fit.  No attenuation-profiled toy or
p-value is authorized.

## Statistical contract

- `gdls_attenuation_scale` multiplies the complete nominal GdLS spectral
  `ABSLENGTH` curve.  The completed base audit coordinates were
  `[0.25, 0.5, 1.0, 2.0]`; the boundary-safe follow-up declares
  `[0.25, 0.5, 1.0, 2.0, 4.0]` explicitly through `--expected-scales`.
- Every scale must have the identical sorted direct `R_eff` support and equal MC
  statistics at every `(scale,R,position)` node.  Repeated base/extension
  manifests are normalized separately within each scale and then checked for
  an identical union.  Unequal scale-specific R domains are not a formal joint
  test.
- H0 is `min_(scale,R diagonal,a) D`; H1 is
  `min_(scale,R_m400,R_0,R_p400,a) D`.  One scale and one `a` are common across
  all three positions within either hypothesis, but the H0 and H1 MLE scale and
  `a` may differ.
- Scale is selected independently by minimum `D_H0(scale)` and minimum
  `D_H1(scale)`.  The reported statistic is
  `min_scale D_H0(scale) - min_scale D_H1(scale)`.  It is never
  `min_scale [D_H0(scale)-D_H1(scale)]`; a scale with a small conditional delta
  but poor absolute deviance must not win.
- Each `(scale,R tuple)` uses the frozen full latent integer-NPE likelihood and
  exact common-a scan from `position_r_test_cs137.cpp`.  The deterministic tie
  rule is `(scale,R_m400,R_0,R_p400,a)` ascending for deviances tied within
  `1e-12` relative.
- Strict every-point convergence gates remain relative deviance change `<2e-9`
  and scaled KKT `<1e-5`.  H0 is extracted from the exact diagonal subset of
  the same H1 tuple evaluations.
- A global H0/H1 attenuation endpoint, or any per-scale conditional H0/H1 R
  endpoint or artificial `a` upper endpoint, fails finite-grid bracketing and
  requires a uniform extension plus a complete rerun.  A nonwinning scale can
  conceal a lower deviance outside its support and later overtake the apparent
  global minimum.  Direct-node L/R results never authorize continuous
  interpolation, even when all minima are interior.  Physical `a=0` is allowed
  only under a later constrained full-refit toy calibration.
- The current 100k/node scan is explicitly a coarse audit.  Its JSON always
  keeps `toy_calibration_allowed=false` and `p_value=null`; boundary safety is
  recorded separately as eligibility for a future frozen production contract.

## Input/provenance gates

The wrapper requires exact scales, exact user-declared common R support, equal
100,000-event nodes, the frozen geometric-mean-one PMT corrections, identical
fixed parameters except `gdls_attenuation_scale`, and globally unique worker
seeds across every scale/R/position auxiliary.  It hashes all manifests,
normalized grids, ROOT/parameter/validation auxiliaries, data files, sources,
the built binary, and outputs.  Source hashes are rechecked after compilation
and again after the observed scan.

## Known-truth synthetic recovery

`tests/run_joint_attenuation_position_r_test_synthetic.sh` generates five
families with identical R support and injects the scale-1 family at common
`R=0.55`, `a=0.45`.  The other four scale families are intentionally
misspecified without changing their R search domain.

Observed recovery:

| quantity | recovered |
|---|---:|
| H0 `(scale,R,a)` | `(1.0,0.55,0.475)` |
| H1 `(scale,Rm,R0,Rp,a)` | `(1.0,0.55,0.55,0.55,0.475)` |
| H0 deviance | `139.824131045868` |
| H1 deviance | `139.824131045868` |
| delta D | `0` |
| diagonal-subset mismatch | `0` |

The jobs=1 and jobs=4 surface and tuple-profile TSV files were byte-identical;
all JSON scientific fields were identical after removing wall time.  All
profile points passed the strict convergence gates.

## Real-data two-scale smoke

Using completed scale 0.25 and 0.5 coarse grids, the joint scanner returned:

| scale | conditional H0 `(R,a,D)` | conditional H1 `(Rm,R0,Rp,a,D)` |
|---:|---|---|
| 0.25 | `(0.64,0,369.439142718686)` | `(0.64,0.64,0.64,0,369.439142718686)` |
| 0.5 | `(0.60,0.12,166.148044750502)` | `(0.60,0.60,0.64,0.125,153.749531338919)` |

The conditional H0 deviances agree with separate frozen-core common-R fits to
`3.2e-10` and `5.0e-10`, respectively.  The joint two-scale result selected
scale 0.5 for both hypotheses and gave delta D `12.398513411583`, with exact
diagonal nesting.  This is only a method smoke because the scale set and R
domain are incomplete.

## Complete four-scale coarse audit

Artifact:
`results/20260820_gm1_joint_attenuation4_position_r_coarse_w0_alpha0988_b26`.

| scale | conditional H0 D | conditional H1 D | conditional delta D |
|---:|---:|---:|---:|
| 0.25 | 369.439142718686 | 369.439142718686 | 0 |
| 0.5 | 166.148044750502 | 153.749531338919 | 12.398513411583 |
| 1 | 250.224692370791 | 196.071214089753 | 54.153478281038 |
| 2 | 152.324894521394 | 144.505489971985 | 7.819404549410 |

The global H0 winner is scale 2, diagonal `R=0.56`, `a=0.11`; the global H1
winner is scale 2, `(R_m400,R_0,R_p400)=(0.56,0.56,0.60)`, `a=0.11`.  The
global delta D is `7.819404549410` with zero diagonal-subset mismatch.  All
12,418 evaluations passed, with maximum scaled KKT `9.88139e-6` and maximum
relative deviance change `1.99976e-9`.

Both hypotheses choose scale 2, the upper scale endpoint.  The finite candidate
result is defined, but finite-grid bracketing and future-toy eligibility are
false until scale 4 is added.  Continuous L/R interpolation remains disallowed
for any direct-node result.  This table also demonstrates why
scale cannot be chosen by minimum conditional delta: scale 0.25 has conditional
delta zero but an overwhelmingly worse H0/H1 deviance.

## Final five-scale R=0.44--0.72 observed audit

Artifact:
`results/20260820_gm1_joint_attenuation5_r044_r072_position_r_final_ridge_observed_w0_alpha0988_b26`.

The input gate verified 120 distinct 100,000-event auxiliaries (12.0 million
events total), 2,880 globally unique worker seeds, complete ROOT/parameter/RAT
manifest/validation hashes, GM-one PMT corrections, and identical fixed
parameters except `gdls_attenuation_scale`.

| scale | conditional H0 `(R,a,D)` | conditional H1 `(Rm,R0,Rp,a,D)` |
|---:|---|---|
| 0.25 | `(0.68,0,312.883594227991)` | `(0.68,0.44,0.68,0,150.971917462866)` |
| 0.5 | `(0.60,0.12,166.148044750502)` | `(0.60,0.60,0.64,0.125,153.749531338919)` |
| 1 | `(0.56,0,250.224692370791)` | `(0.56,0.56,0.60,0,196.071214089753)` |
| 2 | `(0.56,0.11,152.324894521394)` | `(0.56,0.56,0.60,0.11,144.505489971985)` |
| 4 | `(0.52,0,223.797997545025)` | `(0.52,0.52,0.56,0,216.601674489693)` |

The finite-grid global H0 winner is the conditional common-R point
`(Lscale,R,a)=(2,0.56,0.11)`.  The finite-grid global H1 winner is
`(Lscale,Rm,R0,Rp,a)=(2,0.56,0.56,0.60,0.11)`.  Their observed difference is
`delta D=7.819404549410`, with exact diagonal-subset mismatch zero.  All 123,020
profile evaluations passed: maximum scaled KKT `9.986433451e-6`, maximum
relative deviance change `1.999991112e-9`, and maximum 53 profiler iterations.

These global coordinates are interior, but that does not make the joint scan
adequate.  At scale 0.25, H1 moves to `(0.68,0.44,0.68)` and hits the declared
lower R endpoint at the center.  Extending the center node from 0.48 to 0.44
reduced this conditional H1 deviance from `223.756308888234` to
`150.971917462866`, only `6.466427491` above the apparent global H1 minimum.
An unscanned continuation can therefore overtake the current global result.
The strict aggregate boundary gate correctly reports
`boundary_eligible_for_future_full_refit_toys=false`,
`toy_calibration_allowed=false`, and `p_value=null`.

The predeclared study contract stops at `R=0.44`; no `R=0.40` grid is generated.
The `Lscale=2,R=0.56,a=0.11` common-H0 point may be used for a clearly labelled
**conditional** mono-electron response study, but it is not a finalized unique
optical solution and cannot by itself produce an unconditional detector energy
resolution.

Frozen source hashes for this artifact:

- core fitter: `b26c550c5a9913af0fb1ebde9c3046c5523b2885b5ea4c6cedc1b0f2bc55334f`;
- position-R scanner: `f9371398bc225d2c1fd39ce56504c9796228183b1535044cf54fc3d2f2c3fef9`;
- joint scanner: `6dea61d81eae46a1b691a1e48055de8a32c5a3dce1080c9db1c7add3f5ec464b`;
- wrapper: `a5a552328a2a50373e4aaffadae6b0498769abdd88d7af5327335b3266e9fe8c`.

Artifact hashes are JSON `e1607ac20024c0f5263b3e4ea47f204086eaef9c6b091f278bcf3dab1a1cb333`,
full profile TSV `1aa82c240faad20b62e8bced803dfa8e75cbf0c59d96b5b711299a8b7194a7ea`,
tuple profile TSV `bb9a38221bbd1cdd9bed5393a247703201d4380f2dcb1ed0bfcec890372c2a61`,
and provenance JSON `f0bd795feb999f236ba93c6cfb2b4549e6cc1eb2121025373da6deeff82f8c2a`.

## Files

- `attenuation_position_r_test_cs137.cpp`: discrete-scale outer profiler and
  stable per-scale/global surfaces.
- `run_joint_attenuation_position_r_test.py`: normalization, exact input
  contract, source-race gates, provenance, and output validation.
- `tests/make_joint_attenuation_synthetic_grids.cpp`: known-scale synthetic
  family builder.
- `tests/run_joint_attenuation_position_r_test_synthetic.sh`: recovery and
  thread-count determinism regression.

The final five-scale source hashes are pinned above. Independent artifact QA
rechecked 258,774 conditions and 6.859 GB of inputs with zero failures,
including direct TSV reselection of every global/per-scale minimum, the R=0.44
ridge endpoint, all convergence/nesting counts, and all 120-node provenance
hashes.  Tuples shared with the preceding R>=0.48 artifact were field-exact.
