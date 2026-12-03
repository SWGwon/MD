# Physics-oriented revision of the truck2 campaign

User-directed revision: use event-wise geometric-mean charge rather than summed
charge, prioritize physical background observables, and avoid magnifying small
stability changes with narrow plotting axes. Manuscript and archived exploratory
MC in `/home/sgwon/MD-single-module` were inspected read-only.

Outputs: `/home/sgwon/MD/results/truck2/20261006_physics/PHYSICS_REPORT.html` and
`KPS_PHYSICS_HANDOFF.zip`. These replace the summed-charge interpretation for
presentation purposes. Previous results and event provenance remain available.

## Reproduce this fixed snapshot

```bash
bash /home/sgwon/MD/analysis_code/truck2/physics/run.sh
```

The existing IBD Python environment is used. Required input feature caches are
the verified 138-file truck campaign and five 0.6 GdLS source/background caches.
Source metadata, common 2.08 us holdoff masks, the previous file-summary CSV, and
the manuscript's archived MC JSON files are also read. Paths are in the code.

Per-file outputs are cached for this frozen analysis. If definitions change,
use a new output directory; the cache is not a general automatic dependency
tracker. The input inventory remains 138 files regardless of subsequent arrivals.

## Definitions

- `G220 = sqrt(Q220_CH0 * Q220_CH1)` is calculated event by event after both
  charges are positive and existing waveform quality passes. It uses the existing
  first-100-sample baseline and peak-aligned [-20,+200) ns charge integral.
  No summed-charge threshold is used. The manuscript's fixed 520 ns integration,
  first-40-sample baseline, nominal PE scale, and 0.1% response calibration are
  not silently transferred to the current 0.6GdLS campaign.
- Main pair selection: G220 in [2000,50000) ADC sample at both endpoints, no
  same-record strong timed veto tag; all pairs over 5–2000 us. Four shifted
  controls (5/10/20/50 ms), same time block and common 52 ms end margin.
- Existing IBD `pair_indices`/veto code is reused. Covariances include joint
  on-minus-mean-off fluctuations in 60 s blocks. This is a correlation study,
  not a final IBD selection or an opportunity-corrected background measurement.
- Strong observed tag: CH2 or CH3 peak >=300 ADC within 100 ns of the main mean
  peak. Isolated anchors have no other observed strong tag within +/-4 ms.
  Tagged delayed yields divide by these anchors, not incident muons. The mirrored
  pre-tag window extends to 1000 us; the post and shifted windows extend to 2000 us.
- Position-sensitive proxy u = 0.5 ln(Q0/Q1). Delta u cancels a constant relative
  channel-gain offset; it is not a calibrated position in cm. Same-position
  tagging efficiency and spatial resolution are not measured here.
- Pulse-shape proxy: mean of the two channel values (1-Q60/Q220). No particle-ID
  cut or neutron purity is inferred. Source comparisons subtract each source's
  shifted background plus separately acquired no-source background.
- Long-tail fit is exponential + constant over 100–1000 us. Alternate fit ranges,
  veto selection, G220 lower bounds 1k/4k and the G60 integral are recorded.
  Two-exponential fits over the full range often fail goodness-of-fit; no fitted
  constant is automatically a nuclear lifetime or neutron-capture time.

`verify.py` independently enumerates actual short source snippets and checks all
five shifts, on/pre/shifted tagged windows, multiplicity, event-wise G, and the
143 per-file/source histogram conservation relations. `package.py` hashes every
input feature file and stores a portable report/figures/code bundle without the
large caches. The manuscript, raw files and older computations are unchanged.

The archived MC audit identifies k_MC=33.69785 PE/MeV for one central-Cs model
and a 0.1–10 MeV central-electron scan. Those outputs explicitly do not validate
an experimental calibration. `MC_CALIBRATION_AUDIT.json` records why no MeV axis
was transferred to the current data.
