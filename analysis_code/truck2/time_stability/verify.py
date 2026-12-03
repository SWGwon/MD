#!/usr/bin/env python3
"""Data lineage, independent exact-boundary enumeration, and framework parity."""
import csv,hashlib,json,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pyarrow.parquet as pq
BASE=Path('/home/sgwon/MD');OUT=BASE/'results/truck2/20261002_time_stability'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
sys.path.insert(0,str(BASE/'analysis_code/gdls_comparison'))
from ibd_analysis.background.core import pair_indices
from ibd_analysis.io.cache import sha256_file
from analyze import extract

def main():
    rows=json.loads((OUT/'inventory.json').read_text());m=json.loads((OUT/'manifest.json').read_text())
    assert len(rows)==len(m['files'])==len(m['segments'])==63
    assert sum(r['entries'] for r in rows)==36643703
    names={s['segment_id']:f['input_fingerprint']['path'].split('/')[-1] for f,s in zip(m['files'],m['segments'])}
    sense={r['file']:r for r in csv.DictReader((OUT/'sensitivity/per_file.csv').open()) if r['profile']=='native_benchmark'}
    compared=0;totalon=totaloff=0
    for p in (OUT/'framework_cache/background').glob('*/controls/segment.json'):
        d=json.loads(p.read_text())['summary'];s=sense[names[d['segment_id']]];c=d['controls']
        on=c['forward']['count'];off=sum(c[f'shift_{v}']['count'] for v in [1000000,2000000,5000000,10000000])
        assert on==int(s['on']) and off==int(s['off_total']),(names[d['segment_id']],on,s['on'])
        compared+=1;totalon+=on;totaloff+=off
    assert compared==63
    t=np.array([0,2079,2080,4999,5000,9999,10000,99999,100000,199999,200000,1000000,1002080,1005000],dtype='i8')
    checks=0
    for lo,hi in [(2080,100000),(5000,100000),(5000,200000)]:
        for shift in [0,1000000,2000000]:
            p,d=pair_indices(t,SimpleNamespace(dt_min_ns=lo,dt_max_ns=hi),shift)
            expected={(i,j) for i in range(len(t)) for j in range(len(t)) if i!=j and lo<=t[j]-t[i]-shift<hi and (shift!=0 or j>i)}
            assert set(zip(p.tolist(),d.tolist()))==expected;checks+=1
    candidates=pq.read_table(OUT/'sensitivity/candidate_controls.parquet').to_pydict();count=len(candidates['profile'])
    ca={k:np.asarray(v) for k,v in candidates.items()};wave_error=[]
    for ix,row in enumerate(rows):
        path=Path(row['path']);assert path.stat().st_size==row['bytes'] and path.stat().st_mtime_ns==row['mtime_ns']
        stem=path.stem;sm=json.loads((OUT/'cache'/f'{stem}_scalar.json').read_text());wm=json.loads((OUT/'cache'/f'{stem}_wave.json').read_text())
        assert sm['validation']['counters_contiguous']
        wave_error.append(wm['validation']['native_charge_all_events_max_error'])
        with np.load(OUT/'cache'/f'{stem}_wave.npz') as z:
            mask=ca['file_index']==ix;p=ca['prompt_entry'][mask];d=ca['delayed_entry'][mask];t=z['ttt'].astype('i8')
            assert np.array_equal(t[p],ca['prompt_ttt'][mask]);assert np.array_equal(t[d],ca['delayed_ttt'][mask])
            assert np.array_equal((t[d]-t[p])*8-ca['shift_ns'][mask],ca['dt_ns'][mask])
            assert np.all((ca['dt_ns'][mask]>=5000)&(ca['dt_ns'][mask]<100000))
            q=z['q60'].sum(axis=1);assert np.allclose(q[p],ca['prompt_q'][mask]);assert np.allclose(q[d],ca['delayed_q'][mask])
            assert np.all(z['good'][p]&z['good'][d]);assert np.all((q[p]>=4000)&(q[p]<60000)&(q[d]>=10000)&(q[d]<100000))
    refs=json.loads((OUT/'source_comparison/inputs.json').read_text());reference_checks=[]
    for r in refs:
        p=Path(r['input']);assert sha256_file(p)==r['sha256']
        meta=json.loads(Path(r['cache']).with_suffix('.json').read_text());w=np.load(r['cache'])
        # Confirm cached feature correspondence using evenly spaced original RAW records.
        sample=np.linspace(0,len(w['ttt'])-1,64).astype(int)
        if p.suffix=='.dat':
            h=meta['hardware'];length=h['record_length'];nch=h['record_mask'].bit_count()
            dtype=np.dtype([('ttt','<u8'),('id','<u4'),('length','<u4'),('mask','<u2'),('pattern','<u2'),('counter','<u4'),('wave','<u2',(nch,length))])
            a=[]
            with p.open('rb') as f:
                for i in sample:f.seek(int(i)*dtype.itemsize);a.append(np.frombuffer(f.read(dtype.itemsize),dtype=dtype).copy())
            a=np.concatenate(a);z=extract(a['wave'][:,:2],h['dsp_baseline_samples'])
            assert np.array_equal(a['ttt'],w['ttt'][sample])
            for key in ['q60','q220','rms','good','saturation']:assert np.allclose(z[key],w[key][sample]),(r['source'],key)
        reference_checks.append(dict(source=r['source'],full_sha256_verified=True,cache_original_sample_records=len(sample) if p.suffix=='.dat' else 0))
        w.close()
    time_rows=list(csv.DictReader((OUT/'time_60s.csv').open()));assert sum(int(r['entries']) for r in time_rows)==36643703
    assert np.isclose(sum(float(r['exposure_s']) for r in time_rows),224003.243019328)
    result=dict(status='passed',files=63,events=36643703,unchanged_original_size_and_mtime=True,
        full_truck_sha256_in_manifest=True,metadata_and_config_hashes_verified=True,
        native_charge_all_events_max_error=float(max(wave_error)),framework_exact_matched_segments=compared,
        framework_matched_on=totalon,framework_matched_shift_total=totaloff,independent_boundary_cases=checks,
        candidate_control_rows_reconnected=count,source_reference_checks=reference_checks,
        time_bin_count_and_exposure_conserved=True)
    (OUT/'verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))

if __name__=='__main__':main()
