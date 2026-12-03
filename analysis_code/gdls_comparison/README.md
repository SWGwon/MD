# 0.1GdLS / 0.6GdLS comparison

The default input is `/home/sgwon/MD/data/container_a`; outputs are in its
`comparison_0p1_vs_0p6` subdirectory. Original inputs are never modified.

Install `requirements.txt` in a Python environment, then run:

```bash
python analyze.py
python report.py
```

`analyze.py` processes all matched source records using a common 100-sample
baseline, 60 ns peak gate and two-channel selection. A 220 ns gate is also
extracted as a sensitivity check. SHA256, raw headers, counts and timestamps
are checked; available historical ROOT scalars validate the original gate
semantics. Run-specific metadata and fingerprints are stored with the cache.

An existing extracted NPZ/JSON cache is reused. If inputs or extraction
settings change, use a new `--out` directory for extraction (and adjust the
report's `OUT` constant), or remove only the corresponding generated cache.

`report.py` creates the comparison CSV and Markdown report, matplotlib
PNG/vector-PDF figures, and a two-slide PPTX with editable text and table
cells represented by native text boxes. PNG/PDF slide previews use the same
layout primitives; they are not Office-rendered screenshots.

The primary result is not background-subtracted because the identity of the
0.1GdLS background candidate is unconfirmed. Recorded event rate is normalized
to elapsed time, not measured DAQ live time. Charge medians are descriptive
statistics of selected, unsaturated events, not calibrated light yields.
