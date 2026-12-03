#!/usr/bin/env python3
"""Read-only truck2 extraction. Native scalars plus common source waveform DSP."""
import argparse
import concurrent.futures
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import uproot

BASE = Path('/home/sgwon/MD')
OUT = BASE / 'results/truck2/20261002_time_stability'
sys.path.insert(0, str(BASE / 'analysis_code/gdls_comparison'))
from analyze import extract


def process(row, waveforms):
    started = time.monotonic()
    stem = Path(row['path']).stem
    suffix = 'wave' if waveforms else 'scalar'
    dest = OUT / 'cache' / f'{stem}_{suffix}.npz'
    meta = dest.with_suffix('.json')
    signature = dict(path=row['path'], size=row['bytes'], mtime_ns=row['mtime_ns'],
                     mode=suffix, extractor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     common_dsp_sha256=hashlib.sha256((BASE/'analysis_code/gdls_comparison/analyze.py').read_bytes()).hexdigest())
    if dest.exists() and meta.exists() and json.loads(meta.read_text())['signature'] == signature:
        return stem + ' cached ' + suffix
    pieces = {}
    with uproot.open(row['path'], array_cache=None) as f:
        tree = f['phys_tree']
        if waveforms:
            branches = ['Waveform_CH0', 'Waveform_CH1', 'SyncTime_TTT', 'EventID']
        else:
            branches = ['SyncTime_TTT','EventID','BoardEventCounter','RecordLength','ChannelMask']
            branches += [f'{b}_CH{c}' for c in range(4) for b in ['Charge','ShortCharge','PulseHeight','PulseStart_T0','Baseline']]
        for a in tree.iterate(branches, step_size=8192 if waveforms else 200000, library='np'):
            if waveforms:
                w = np.stack([np.stack(a[f'Waveform_CH{c}']) for c in [0,1]], axis=1)
                z = extract(w,row['metadata']['hardware']['dsp_baseline_samples'])
                z.update(ttt=a['SyncTime_TTT'], event_id=a['EventID'])
            else:
                z = a
            for key,value in z.items():
                pieces.setdefault(key,[]).append(value)
    z = {k:np.concatenate(v) for k,v in pieces.items()}
    t = z['ttt'] if waveforms else z['SyncTime_TTT']
    ids = z['event_id'] if waveforms else z['EventID']
    assert len(t)==row['entries'] and np.all(np.diff(t.astype('i8'))>0)
    assert np.array_equal(ids,np.arange(len(t)))
    timing = row['metadata']['timing_summary']
    assert int(t[0])==timing['first_extended_ttt'] and int(t[-1])==timing['last_extended_ttt']
    assert Path(row['path']).stat().st_mtime_ns==row['mtime_ns']
    if waveforms:
        native=np.load(OUT/'cache'/f'{stem}_scalar.npz')
        reference=np.stack([native[f'Charge_CH{c}'] for c in [0,1]],axis=1)
        error=float(np.max(np.abs(z['native_q60']-reference)))
        assert np.allclose(z['native_q60'],reference,rtol=2e-6,atol=.03),error
        check={'native_charge_all_events_max_error':error}
    else:
        assert np.all(np.diff(z['BoardEventCounter'].astype('i8'))==1)
        assert all(np.array_equal(z[f'Charge_CH{c}'],z[f'ShortCharge_CH{c}']) for c in range(4))
        check={'counters_contiguous':True,'short_charge_is_alias':True,
               'minimum_record_gap_ns':int(np.diff(t).min())*8}
    np.savez_compressed(dest,**z)
    meta.write_text(json.dumps(dict(signature=signature,validation=check),indent=2))
    return f'{stem} {suffix} {len(t)} events {time.monotonic()-started:.1f}s'


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--waveforms',action='store_true');p.add_argument('--jobs',type=int,default=2)
    args=p.parse_args()
    rows=json.loads((OUT/'inventory.json').read_text())
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        futures=[pool.submit(process,r,args.waveforms) for r in rows]
        for future in concurrent.futures.as_completed(futures):
            print(future.result(),flush=True)
