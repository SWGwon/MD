# Upper-surface calibration sources

All macros in this directory place an ideal point source at global
`(x, y, z) = (0, 0, 87.1) mm`: 0.1 mm above the center of the stainless
vessel's upper face. Emission is unconstrained in direction. The source body,
encapsulation, self-attenuation, and any mechanical holder are not yet part of
the geometry.

| Macro | Physics model | Meaning of one requested event |
|---|---|---|
| `cs137_top_surface.mac` | Explicit 661.657 keV gamma approximation | One gamma; beta, branching, and delayed Ba-137m are omitted |
| `co60_top_surface.mac` | RAT Decay0 | One Co-60 decay, including beta and prompt gamma cascade |
| `ba133_top_surface.mac` | Geant4 RadioactiveDecay, prompt parent | One Ba-133 decay with branching and de-excitation |
| `co57_top_surface.mac` | Geant4 RadioactiveDecay, prompt parent | One Co-57 decay with branching and de-excitation |
| `eu152_top_surface.mac` | RAT Decay0 | One Eu-152 EC/beta-minus decay and prompt cascade |
| `ge68_top_surface.mac` | Geant4 RadioactiveDecay, prompt equilibrium daughter | One Ga-68 daughter decay from a mature Ge-68/Ga-68 source |
| `na22_top_surface.mac` | RAT Decay0 | One Na-22 beta-plus/EC decay; positrons annihilate in transport |

The prompt-parent RDM macros set only the selected parent ion's mean lifetime
to 1 ps. This removes the unobservable wait before a calibration decay and
keeps PMT hits inside RAT's DAQ time window; Geant4 still samples the installed
nuclear branching, emission energies, de-excitation, and atomic-relaxation
data. It is a conditional one-decay-per-event model, not an activity clock;
conversion from events to Bq and exposure time requires separate
normalization. Geant4's correlated-gamma option remains at its Shielding-list
default (disabled) for the Ba-133 and Co-57 RDM cascades. Co-60 uses Decay0's
own cascade correlation.

`ge68_top_surface.mac` generates Ga-68 directly because a Ge-68 electron
capture and the subsequent Ga-68 decay are separated by minutes and are two
different detector events. It targets the usual positron/annihilation response
of an equilibrium source and omits the separate low-energy Ge-68 EC event.
Because the current source point is in air, Ga-68 and Na-22 positrons can travel
away from `(0, 0, 87.1) mm` before annihilation. Quantitative sealed-source
511 keV work therefore requires the real active-pellet and capsule dimensions
and materials; until those are added, these two macros are bare-source
first-order models.

Decay0 data and implementation are supplied by the pinned RAT-PAC 2.1.3 fork.
The RDM macros use the RadioactiveDecay, PhotonEvaporation, and ENSDF-state
datasets installed with Geant4. The current project installation reports
`RadioactiveDecay6.1.2`, `PhotonEvaporation6.1.2`, and `G4ENSDFSTATE3.0`.
Every new run records the actual directory names under
`software.geant4_nuclear_datasets` in its manifest.

Run any source from the repository root, for example:

```bash
./simulation/run.sh \
  --macro simulation/macros/sources/co60_top_surface.mac \
  --events 10000 --jobs 8 --seed 20260720 \
  --validation outntuple \
  --input simulation/macros/md_detector.mac \
  --input simulation/ratdb/MD
```

Here `--events` counts isotope decays, not emitted gammas or triggered DAQ
events. The standard outntuple's first `mcpdg`/`mcke` entry is not a reliable
gamma-line check for multi-particle Decay0 events or parent-ion RDM events; use
secondary-track truth when validating a decay spectrum.
