# Provisional DAQ trigger emulation

This is a reusable sensitivity diagnostic for forwarding stored RAT-PAC
photoelectrons through the known parts of the local DT5730S trigger chain. It
does **not** claim to be a calibrated H6527 electronics simulation.

Run the default current-geometry, exact-2-L-underfill Cs-137 and Co-60 samples:

```bash
analysis_code/data_mc_systematics/trigger/run_trigger_emulation.sh
```

The runner compiles the C++ program under `/tmp`, reads only existing ROOT
files, writes JSON/TSV, and validates every output row. Default results are in
`results/current_geometry_20000evt` below this directory.

Custom samples and output directories are supported:

```bash
analysis_code/data_mc_systematics/trigger/run_trigger_emulation.sh \
  --sample my_sample=/path/to/mc.root \
  --output-dir /tmp/my-trigger-audit
```

Use `--help` for phase, threshold, baseline, register, gain, and timing options.

## Implemented semantics

- `mcPEFrontEndTime` and `mcPECharge` are grouped by `mcPMTID`/`mcPMTNPE`.
- Negative pulses are sampled at 2 ns (500 MS/s), using a 14-bit, 2 V range.
- A channel fires when its sampled negative drop crosses threshold; CH0 or CH1
  is sufficient. This matches the local `DAQManager.cpp`, which sends absolute
  threshold registers directly and enables standard channel-OR self-triggering.
- The default pulse is RAT's analytic lognormal fallback: sigma 0.4, median
  6 ns, 60 ns offset, and 50 ohm termination. The 60 ns offset is an exact
  multiple of the 2 ns sample period and therefore does not change the phase
  scan.
- Stored generic-RAT SPE charges are rescaled by their joint mean to the
  user-supplied target gain of `1e7`. Disable this with
  `--no-charge-rescale`.
- Eight digitizer phases cover one full 2 ns sampling period by default.

The simulation logs explicitly say that RAT could not find an H6527 pulse table
and used its generic default pulse. The charge distribution is also RAT's
generic `DEFAULT` PMT charge model. Consequently, all results are labeled
**provisional** and are suitable only for threshold sensitivity checks.

## Two threshold modes

`true_15mV` is the authoritative user-supplied negative threshold depth. At the
DT5730S scale, 15 mV is 122.88 counts and is represented by a 123-count
comparator depth. The emulator rounds sampled voltage drops to ADC counts.

`archived_gui_register_effective` is a deliberately separate alternative. The
May 2026 archived GUI/config wrote absolute register 14622 for both channels.
Combined with the existing Cs-run median baselines
`15388.9923076923`/`15244.5846153846`, this corresponds to effective depths
`93.62699`/`75.99910` mV. The config predates the August data and is not embedded
in those ROOT files, so it is not asserted to be the acquisition setting.

The discrepancy is understandable from the archived GUI: it computed 90% of
the nominal ADC range and used `0.122 mV/count`, whereas the physical DC-offset
to observed-baseline mapping did not place these runs at that nominal value.

## Outputs and limitations

- `trigger_emulation.json`: complete model, threshold provenance, per-phase
  acceptances, and NPE quantiles.
- `trigger_emulation.tsv`: one machine-readable row per sample, mode, and phase.
- `validation.json`: consistency checks plus SHA-256 for inputs and outputs.

No electronic noise, measured H6527 pulse/SPE response, cable or analog
bandwidth, baseline fluctuation, discriminator hysteresis, dead time, or trigger
latency is included. The tool selects existing MC events and generates no new
detector or source data.
