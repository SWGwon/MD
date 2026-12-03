# Source-informed truck background analysis

Source data requested by the user:
`/home/sgwon/MD/data/container_a/0.6GdLS`.
Output: `/home/sgwon/MD/results/truck2/20261006_source_precision`.
The source was on the detector's top center, with lead shielding and no HDPE
(user confirmation recorded in `measurement_context.json`).

This analysis builds on the frozen 138-file truck campaign and uses six completed
source/no-source RAW files, including Ba133 run006. The three failed Ba partials
are excluded. Source RAW digests are checked in full. All 80,238,462 truck main
waveforms are reread; their earlier charge, baseline, RMS, peak and quality values
must match exactly. Existing unrelated repository changes are left untouched.

## Reproduction

```bash
bash /home/sgwon/MD/analysis_code/truck2/source_precision/run.sh
```

Uses the existing `analysis_code/IBD/.venv-s08` environment. Frozen per-file caches
are reused; use a new output directory or explicitly invalidate the appropriate
derived caches if the analysis definition changes. No synthetic measurement data
or new MC is generated. The IBD framework's ordered-pair enumerator is reused.

## Observables and controls

* Event charge is **G220=sqrt(Q220_CH0*Q220_CH1)**. Both charges must be positive.
  No summed-charge cut or energy conversion is used. The first 100 samples define
  each baseline. Q40 integrates peak [-20,+20) ns and Q220 [-20,+200) ns.
* The primary source comparison uses G220 [2000,50000) ADC sample, a 2.08–30 us
  forward window and unique delayed-record counting. Ten identically sized control
  windows begin at 100 us, 500 us, or 5 ms. Each source's own accidental estimate
  and the separate measured no-source background are subtracted. Signed residuals
  are preserved. Rates are not normalized to neutron emission activity.
* The source timing has an observed 120 Hz modulation. Far shifted intervals can
  compare different phases. Local controls are therefore essential; the specific
  electrical/optical origin of the modulation is not identified.
* P40=1-Q40/Q220 is computed per channel. Its channel mean is a pulse-shape
  observable; it is not a charge sum or a particle truth label. Charge-matched
  source comparisons show longer prompt tails and gamma-like delayed tails.
* Co60 even 30 s blocks train 95th-percentile mean-P40 thresholds in three G
  strata (2–4k,4–8k,8–16k); odd Co60 blocks and independent Cs validate them.
  Co60 is gamma dominated, not a perfectly pure electron-recoil truth sample.
  No field data are used to optimize these thresholds. An exploratory field
  subset was examined before the source-only threshold rule was fixed.
* PSD pair counting uses both endpoints G220 [2k,16k), H/L pulse-shape categories,
  2.08–2000 us ordered pairs, and same-record timed veto-tag rejection for truck.
  H→L versus L→H time ordering and stricter both-PMT / |delta_u|<0.2 conditions
  are measured. Fast rates subtract the category-specific 100–200 us density
  from 2.08–30 us. Slow-window results and 1–2 ms controls are also retained.
  These are **pairs**, unlike the unique-delayed source comparison above.
* Source recorded-gap acceptance is matched to a 2.08 us nonparalyzable holdoff.
  Source records lack veto channels, so their full veto efficiency cannot be
  matched to the four-channel field recording.
* Covariances use joint fluctuations in about 60 s field blocks / 20 source
  blocks. Each block's first 60 ms is excluded for all delayed-anchor controls;
  rates divide by this common eligible observation time. This does not correct
  hardware busy/dead time. Shared no-source covariance is included in the
  AmBe-versus-Cf normalized-charge comparison.
* Empirical source-template time fits propagate template statistics. A fitted
  mixture amplitude is not a pure neutron yield. Single exponentials fail for
  parts of the source response, and a fast+slow template fails for the entire
  unclassified truck sample. The PSD ordering difference is tested separately.
* The detailed matched waveform-shape comparison uses six representative truck
  files, including driving. **PSD counts and time distributions use all 138.**

## Interpretation

Joint source validation, waveform shape, time ordering, both-PMT consistency and
charge-ratio consistency provide evidence for a neutron-induced correlated
background component. They do not establish every candidate's true identity,
neutron flux, absolute efficiency, or a precise capture lifetime. The roughly
150 us tail is not equated with the source's predominantly sub-30 us response.
The expected IBD contribution is negligible for this background study.

Operational exposure and the user-confirmed 9.03-minute driving record remain
valid. A and B are observed sequentially, so site and time effects are confounded.
A 995-second acquisition gap after the driving file prevents a claim of continuous
acquisition throughout the relocation. The 120 Hz source effect is not a diagnosis
of the generator or the earlier hour-scale muon-rate pattern.

`verify.py` checks independent RAW waveform integration, exhaustive source-snippet
window/pair categories, every truck waveform's previous feature values, and full
PSD aggregation. `package.py` includes figures, statistics, definitions, hashes,
source context, code, and a Claude handoff without copying the large data caches.
