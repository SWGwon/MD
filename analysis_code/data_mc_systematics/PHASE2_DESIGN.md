# Phase-2 optical calibration design

## Pilot decision

The 4k-event-per-source pilot establishes the response crossing between flat
PTFE reflectivity 0.50 and 0.60. The shape analyzer gives:

| point | Cs response `s` | absolute pass | Co q50/q75/q90 RMS | Co JS | Co P90 residual |
|---|---:|:---:|---:|---:|---:|
| bare stainless control | 1.000 | yes | 12.22% | 0.0101 | -4.78% |
| flat PTFE R=0.60 | 0.938 | yes | 13.82% | 0.0105 | -6.58% |
| flat PTFE R=0.50 | 1.246 | no, marginal | 14.86% | 0.0031 | -3.80% |

The bare-stainless point is the numerical pilot winner, but it is a control, not
the preferred physical hypothesis for a detector known to contain PTFE. Linear
interpolation in `ln(s)` between R=0.50 and R=0.60 puts the PTFE response crossing
near R=0.58. The current R about 0.898 model remains much too bright.

No pilot point fully describes Co. Co q50 is underpredicted by roughly 20--29%
after the Cs calibration even where P90 agrees within a few percent. Therefore
reflectivity must not be selected from P90 alone, and the pilot chi-square/shape
ordering should not be presented as a final optical measurement.

## PTFE reflectivity by attenuation grid

Keep wet and dry PTFE tied in this stage. Use:

- flat reflectivity at 420 nm: `0.56, 0.58, 0.60, 0.62, 0.64, 0.66, 0.68`;
- Gd-LS spectral attenuation scale: `0.25, 0.50, 1.0, 2.0`.

The attenuation values correspond to approximately 0.585, 1.17, 2.34, and
4.68 m at 420 nm. This is 28 Cs/Co pairs. Retain one bare-stainless point at the
current attenuation as a control, but do not let it stand in for PTFE in the
physical conclusion.

Hold light yield, global PDE, RTV transmission, coverage, fill, and source
coordinates fixed. Varying those simultaneously would make the response
crossing uninterpretable.

## Ranking contract

For the 4k-event screening pass:

1. Cs-only response gate: `|s-1| <= 0.20`.
2. Among passing points, minimize the frozen-Co fractional residual RMS of
   q50/q75/q90.
3. Break close cases with Co Jensen--Shannon divergence, then KS distance.
4. Inspect `abs(ln(s))`, Co P90 residual, and the two PMT response factors as
   separate Pareto coordinates; do not combine them into an undocumented
   weighted score.

Re-run no more than three finalists with at least 20k events/source, preferably
with two independent seeds. Tighten the absolute gate to `|s-1| <= 0.10`.
Small ordering changes below the seed-to-seed spread are ties. A final point
should be on the Pareto front of absolute response, Co quantile transfer, Co JS,
and Co KS.

For the completed 6k grid, retain four named representatives rather than
promoting rank 1 to a unique solution: `B = (R=0.56, attenuation x2)` for the
best absolute/Co balance, `N = (0.60, x1)` as the nominal-material anchor,
`S = (0.62, x2)` as the deterministic Co-shape-ranked point, and
`H = (0.68, x0.25)` as the short-attenuation/high-reflectivity endpoint. These
are ridge representatives for follow-up statistics, not four parameter
measurements and not necessarily four members of a strict all-metric Pareto
front.

## Minimum source-position/PMT-asymmetry grid

Apply this only to two or three optical finalists. Parameterize PMT imbalance by
`rho = PDE1/PDE0`, holding the geometric-mean PDE fixed. The minimum union is five
settings per optical point:

| purpose | source x [mm] | rho |
|---|---:|---:|
| source left | -250 | 1.0 |
| common center | 0 | 1.0 |
| source right | +250 | 1.0 |
| PMT0-favored | 0 | 0.75 |
| PMT1-favored | 0 | 1/0.75 |

Run both Cs and Co. Analyze the signed channel log-ratio. A source displacement
changes sign under `x -> -x`; a fixed PMT-efficiency ratio does not. Similar Cs
and Co asymmetries favor a channel effect, while energy/source dependence favors
transport or source placement. The physical measured-channel mapping is unknown,
so both `rho` directions are required.

If `+-250 mm` brackets the observed CH1/CH0 ratio, add only the appropriate
`+-125 mm` point for interpolation. Add the four off-center by non-unit-rho
corners only if the first five settings show a material interaction. The current
scan generator has only a global `pmt_pde_scale`; it needs separate PMT0/PMT1 or
`rho` control before this grid can be executed faithfully.
