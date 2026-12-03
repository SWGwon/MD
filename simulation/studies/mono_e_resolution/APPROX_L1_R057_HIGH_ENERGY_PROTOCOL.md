# Approximate L1/R=.57 center high-energy pilot

Status: the simulation design, dry manifest, and ROOT0 audit were frozen before
RAT generation. Under the 20-minute time limit RAT generation began while the
analysis source audit was finishing. This statistical contract and its V2
preflight are frozen before the analysis opens any ROOT physics tree or branch;
the V2 preflight records the in-flight RAT state using metadata only and does
not hash partial ROOT files. This is an approximate, unvalidated, single-seed
MC diagnostic. It is not measured Data and not a final detector resolution.

The fixed conditional model is x=0, GdLS attenuation scale 1, wet and dry
`R_eff=0.57`, light yield 8000 photons/MeV, the exact GM1 PMT pair
`[1.1545479515879176, 0.8661398590025138]`, no GdLS full-record override,
gain 1, and response-smearing parameter `a=0`. The four nominal electron
energies are 1, 2, 4, and 8 MeV. Each uses direct 0.95, 1.00, and 1.05 energy
nodes with 5000 generated events, for 12 nodes and one fresh simulation seed
family.

The primary event selection is inclusive
`finite scintEdep && abs(scintEdep-Ekin/1000)<=0.001 MeV`; contained zero-PE
events remain in the integer-PE histogram. For each nominal energy the own
local slope is `(mean_high-mean_low)/(0.10*E)`. The quoted diagnostic is the
population RMS of the nominal contained histogram divided by `E*slope`.
The type-7 central-68 half-width is reported separately. All-event response,
containment with exact Clopper-Pearson 95% bounds, and excluded-event energy
deficits are diagnostics only.

Exactly 1000 independent event-multinomial histogram bootstrap replicates use
seed 2026082501. Type-7 q16/q84 propagation bars are shown; they are not
calibrated confidence intervals. There is no raw-a propagation, seed pooling,
homogeneity, closure, curvature-performance, containment-performance, Data,
or systematic-uncertainty gate. Computability requires exact 5000-event and
branch/vector/mcke accounting, no negative PE or energy overshoot, at least
1000 contained events at every node, positive slopes, 1000/1000 finite
bootstrap replicates, and a byte-identical fresh-process replay.

The plot contains four open RMS markers, q16/q84 bars, and one solid visual
guide. It must state that the curve is approximate single-seed MC only. The
prior strict L2/R=.56 global-pooling failure remains immutable and unrelated;
this pilot is not a rescue, replacement, retune, or threshold relaxation.
