# Common-vs-position-specific R_eff test validation

Validated sources for the boundary-aware observed scan and toy calibration:

```text
b26c550c5a9913af0fb1ebde9c3046c5523b2885b5ea4c6cedc1b0f2bc55334f  fit_cs137_template.cpp
f9371398bc225d2c1fd39ce56504c9796228183b1535044cf54fc3d2f2c3fef9  position_r_test_cs137.cpp
dbe433fb22a1c80221f002766dc616b47b99551632b92d2cccb01d8819a28615  run_position_r_test.py
77f874c30b876319f3762dc25a109af5dc3233ef856d0e6d248fe8f448c0fee3  parametric_position_r_toys.cpp
67f45d9382a8876ee0068856931bd1c516af8f151c430aa2f9c697571601453d  run_parametric_position_r_toys.py
```

The standalone scanner includes but does not modify the frozen full-latent
fitter. For `N` common direct nodes it profiles every tuple with exactly the
same likelihood and common `a`: `H0` is the minimum of the `N` diagonal tuples
and `H1` is the minimum of all `N^3` tuples. Each tuple uses a full `[0,1]`
coarse `a` scan at step `0.05`, a tuple-local `+-0.125` scan at step `0.005`,
and an exact final re-evaluation. Deviance ties use ascending
`(R_m400,R_0,R_p400,a)`. Every evaluated point must satisfy relative deviance
change `<2e-9` and maximum scaled KKT `<1e-5`.

Synthetic common-truth data selected the exact diagonal tuple
`(0.55,0.55,0.55)`, `a=0.475`, under both hypotheses, giving `delta_D=0` and
no boundary. An injected position-specific sample selected the exact injected
tuple `(0.50,0.55,0.60)`, `a=0.44`; its deliberately inadequate diagonal fit
hit `a=0`, and the boundary gate correctly set `interpretation_allowed=false`.
The dynamic six-node run evaluated 216 tuples and 10,403 likelihood points,
again recovering the common diagonal minimum with `delta_D=0`. Its maximum KKT
was `9.94e-6` and maximum relative deviance change was `1.99982e-9`, both strictly
inside the declared gates. One-job and eight-job five-node surfaces were byte
identical, and their JSON was identical except for runtime metadata.

The initial five-node real-data audit (`R=0.56--0.60`, W0,
`background_alpha_scale=0.988`) found

```text
H0: (0.57,0.57,0.57), a=0.000, D=197.307778786
H1: (0.60,0.57,0.59), a=0.020, D=144.669626189
observed delta_D = 52.638152597
```

All 6,100 point evaluations passed, but `H0` hit the physical lower `a`
boundary and `H1 R_m400` hit the upper R node. Therefore this is a
boundary-discovery result only: it has no chi-square p-value and no calibrated
toy p-value. The observed scan must first be repeated on the predeclared
equal-statistics GM-one extension through `R=0.63`.

The extended production scan combined `R=0.56--0.60` and `0.61--0.63`: all 24
position/node samples had 300,000 events, all 576 worker seeds were unique, and
the GM-one convention was exact. It evaluated 512 tuples and 24,676 likelihood
points:

```text
H0: (0.57,0.57,0.57), a=0.000, D=197.307778786
H1: (0.60,0.57,0.61), a=0.000, D=138.097905026
observed delta_D = 59.209873760
```

The diagonal match was exactly zero; maximum KKT was `7.56e-6`, maximum
relative deviance change was `1.99903e-9`, and maximum profiler iterations was
13. Both R minima are interior to the extended grid. Both hypotheses select the
physical lower boundary `a=0` and the clipped lower fine edge. The boundary
policy was therefore amended explicitly: negative width is not a meaningful
range extension, asymptotic interpretation remains forbidden, and the same
constrained `a>=0` nuisance is calibrated by full parametric nested-refit toys.
R min/max or an artificial `a` upper edge still blocks calibration.

The toy generator reconstructs the selected H0 latent `lambda[p,n]`, shared
off means `b[i]`, and source exposures. It draws the selected-node MC
auxiliaries from fitted `lambda`, draws one shared off histogram, draws all
three on spectra from `t K(a=0) lambda + alpha b`, and fluctuates every unused
R-node MC auxiliary around its observed plug-in mean. Every toy is refit with
the identical dynamic direct-node H0/H1 scanner. A two-toy smoke and an
independent toy-zero replay passed with exact H0-state reconstruction, zero
nesting mismatch, no R or artificial `a` upper boundary, maximum KKT
`7.53e-6`, and maximum relative deviance change `1.99996e-9`. The production
contract uses 1,000 toys, an add-one tail estimate, an exact Clopper-Pearson
interval for the raw binomial tail fraction, zero failed fits, and a
predeclared <=1% R-endpoint toy fraction for continuous-R grid adequacy.
