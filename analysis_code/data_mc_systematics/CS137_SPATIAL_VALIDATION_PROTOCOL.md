# Cs-137 conditional spatial validation protocol

This is a separate, one-shot validation of the fixed conditional optical
benchmark `gdls_attenuation_scale=1`, direct `R_eff=0.57`, GM1, `a=0`, and
gain 1.  It does not modify or pool with the center non-GdLS OAT artifact and
does not finalize an optical parameter or detector resolution.

The transferred `R_eff=0.57, a=0` point is hash-locked to the nominal fit
`fit_result.json` SHA-256
`6c4a9ffb4f062ded6d5b4f7560802f656c267676f5fc1186aa209153e4b7d0d3`
and its `PROVENANCE.json` SHA-256
`35fa7f40bfbef549d0542978eaf9b857c56bd1fd6d1b1e848869d88eb1220a67`.
Every backend process also runs the frozen kernel's explicit `a=0` versus
`a->0+` normalization, mean, and L1 continuity regression on its direct node.

## Frozen roles and execution order

The `+200 mm` spectrum is the sole new-position primary validation.  It is
evaluated first, replayed in a fresh process, and its result plus every phase-1
file hash is persisted in `PRIMARY_P200_SEAL.json`.  Only after that seal has
been written and re-read may phase 2 open the other physics trees.

Phase 2 contains `-400, 0, +400 mm` as existing calibration-anchor context and
`-200 mm` as a lower-trust diagnostic.  None is a gate; none may select,
average, pool, retune, rescue, or replace the sealed `+200 mm` decision.

Every position uses exactly 500 full-latent plug-in parametric toys.  For the
fixed direct node and `a=0`, the nominal nuisance state profiles a local source
exposure, the latent integer-NPE expectations, and one raw-off mean per active
bin.  Each toy draws

```
m_n*   ~ Poisson(lambda_hat_n)
off_i* ~ Poisson(b_hat_i)
on_i*  ~ Poisson(t_hat sum_n K_i(n,a=0) lambda_hat_n + alpha b_hat_i)
```

and refits the same fixed-node model.  All 500 fits must pass
`max scaled KKT < 1e-5` and `relative deviance change < 2e-9`; no failed or
dropped toy is allowed.  Toy 0 must reproduce byte-for-byte in a fresh process.

The tail is `D_toy >= D_observed`.  The add-one value is `(k+1)/501`, and an
exact two-sided 95% Clopper-Pearson interval is also reported for the raw
binomial tail fraction `k/500`.  The sole primary rule is
`p_add_one >= 0.01`, exactly equivalent to `k >= 5`.  It is frozen before the
new-position physics read.  No `D/ndf`, Wilks approximation, or post-hoc rescue
is used.

## Fixed windows

All windows are half-open integer-NPE intervals:

- `-400 mm`: `[71,118)`
- `-200 mm`: `[53,88)`
- `0 mm`: `[35,58)`
- `+200 mm`: `[63,105)`
- `+400 mm`: `[91,151)`

The `+200 mm` endpoints came only from continuous midpoint interpolation of
the pre-existing endpoint windows, `[63,104.5)`, followed by outward integer
rounding `[floor(low),ceil(high))`.  This is window-only interpolation.  There
is no window scan and no MC template-shape interpolation.

The background exposure multiplier is raw live-time scaling times `0.988`.
The same raw background file is used, with one off draw per toy and position.
MC mean, zero-PE fraction, and nonzero P90 are retained only as response
diagnostics; they never enter the GOF gate or narrative conclusion.

## Provenance caveat

The `+/-200 mm` pre-RAT live manifest at the final path was independently
witnessed at dry/ROOT0 with SHA-256
`07d5b690f6178b68dee89b658b66ea3a0d296afa488c493243a22e0ce53b7775`.
No immutable copy of those dry bytes was retained; the live file later mutated
to the completed manifest.  The analysis therefore records that historical
evidence honestly and strictly revalidates and hashes the final manifest,
design, parameters, declared runtime inputs, seeds, validation records, and
ROOT outputs before the first physics read.
