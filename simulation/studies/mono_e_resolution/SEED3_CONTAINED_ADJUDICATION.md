# Prospective seed-3 truth-contained adjudication

## Status and scope

This is a separate, versioned adjudication created after the immutable seed-1/seed-2
truth-contained quality-gate failure and before any seed-3 ROOT file was generated or
inspected. It does not alter the all-event analysis, the failed contained analysis, the
fixed `a=0.11` sensitivity, or the 500 fitted-`a` draws.

The immutable primary remains the seed-1 fixed-position truth-contained result and its
existing raw-`a` propagation envelope. The equal-statistics seed-2+seed-3 pool is only a
validation reference when every prospective gate below passes. Its raw-`a` output is a
diagnostic and cannot replace the primary.

Frozen sources:

- `adjudicate_truth_contained_seed3.cpp`: `d48f1e422b4e2c50ed7ca78b559d051714b3eea7f7e17d66c2aab5675a1d5a42`
- `run_seed3_contained_adjudication.py`: `9bbbd473ba55b8fa03428ddd5a8adc89386d4da0d8f53fcb47316792809df132`
- seed-3 schema-3 design: `4cb2f86d9da326af90649c3f7e2288540b056944910ac47333017d831b17429e`
- seed-3 preparation: `2e5055752dd55f012579c134b8cba872594414f0ef1cc07e59e17b53c9fc1a52`
- seed-3 dry manifest: `d4e9868a3eea087425e57d7d360894e16b5f6b33b91a09b2de5a1115c2ba3297`

## Frozen statistical contract

The event selection is exactly
`abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV`. It was inherited
without a threshold scan. Every sample must have 100,000 events and zero PMT-vector,
NPE, energy, `mcke`, accounting, or negative-deficit failures.

For each fixed position, signed curvature is
`(mu_high - 2*mu_center + mu_low)/(mu_high - mu_low)`, with a required positive
denominator. Ten thousand independent histogram-multinomial replicates are used.
Seed-2/seed-3 homogeneity requires all of the following:

- the type-7 central `[0.008333333333333333, 0.9916666666666667]` interval for the
  seed-3 minus seed-2 signed curvature contains zero at all three positions;
- probability-ordering two-sided Fisher exact tests pass Holm step-down FWER 0.05 over
  all nine containment coordinates, and every coordinate also passes the pre-existing
  unpooled three-standard-error rule;
- independently evaluated own-slope RMS and central-68 resolutions close at all three
  positions under `relative difference <= max(1%, 2*combined bootstrap SE/seed2)`;
- at least 9,990 of 10,000 replicates succeed.

Fisher weights are evaluated with an exact integer hypergeometric recurrence. The tie
rule is `weight <= observed_weight*(1+1e-12)`, represented exactly as integers. The
frozen large-table regression gives `0.002655027194031943` in either row order.

Only after homogeneity passes is the exact binwise, equal-statistics seed-2+seed-3 pool
eligible as a validation reference. The pool must additionally satisfy point
`|curvature| <= 0.05` and type-7 `q0.9916666666666667 <= 0.05` at all three positions,
the same Fisher-Holm plus three-SE containment comparison against seed 1, and all six
own-slope resolution closures against seed 1. Pool diagnostics are still computed when
homogeneity fails, but are marked ineligible and unquoted. No absolute containment
efficiency threshold is applied.

## Execution and provenance

Before seed-3 generation, create the no-overwrite preflight once:

```bash
python3 simulation/studies/mono_e_resolution/run_seed3_contained_adjudication.py preflight
```

Record the printed SHA-256. The seed-3 production command is:

The one-time frozen preflight SHA-256 is
`d3114045f20bc3ae14d97dc3025b00b15ebfc2bc40e3f02e4835b852d67a8ceb`.

```bash
python3 simulation/studies/mono_e_resolution/mono_e_study.py run \
  --design simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_exactcs_seed3_schema3/design.json \
  --output-dir results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed3 \
  --events 100000 --jobs 24 --seed 66082001
```

After strict MC validation, run adjudication with the exact printed preflight hash:

```bash
python3 simulation/studies/mono_e_resolution/run_seed3_contained_adjudication.py run \
  --preflight-sha256 d3114045f20bc3ae14d97dc3025b00b15ebfc2bc40e3f02e4835b852d67a8ceb
```

The wrapper stages all files, refuses overwrite, hashes all 27 ROOT/runtime inputs
before and after analysis, reruns the backend in a fresh process, requires byte-identical
10,000-row and 500-row raw outputs, and rechecks sources and the preflight immediately
before publication. A failed prospective gate is preserved as a versioned failed
artifact and is never promoted.
