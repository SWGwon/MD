import concurrent.futures,time,json,sys
import numpy as np
import uproot
from common import *
INDICES=[0,49,94,95,96,137]

def process(i):
 row=json.loads((TRUCK/'inventory.json').read_text())[i];name=Path(row['path']).stem;dest=OUT/'cache'/('wave_'+name+'.npz');jp=dest.with_suffix('.json')
 if dest.exists() and jp.exists():return json.loads(jp.read_text())
 ref=load(TRUCK/'cache'/(name+'.npz'));pieces={};offset=0;start=time.monotonic()
 with uproot.open(row['path'],array_cache=None) as f:
  for a in f['phys_tree'].iterate(['Waveform_CH0','Waveform_CH1','SyncTime_TTT','EventID'],step_size=8192,library='np'):
   wave=np.stack([np.stack(a['Waveform_CH0']),np.stack(a['Waveform_CH1'])],axis=1);r=extract(wave,row['native_baseline_samples']);n=len(wave)
   for k in ['q60','q220','baseline','rms','height','peak','good220']:
    rr=ref[k][offset:offset+n];rr=rr[:,:2] if rr.ndim==2 else rr
    assert np.array_equal(r[k],rr),(i,k)
   assert np.array_equal(a['SyncTime_TTT'],ref['ttt'][offset:offset+n])
   assert np.array_equal(a['EventID'],np.arange(offset,offset+n))
   for k,v in pulse_features(wave,r).items():pieces.setdefault(k,[]).append(v)
   offset+=n
 assert offset==row['entries'];assert Path(row['path']).stat().st_mtime_ns==row['mtime_ns']
 np.savez_compressed(dest,**{k:np.concatenate(v) for k,v in pieces.items()})
 info=dict(index=i,name=name,path=row['path'],records=offset,all_common_features_exact_match=True,root_fingerprint_file=str(TRUCK/'input_fingerprints.json'),input_bytes=row['bytes'],input_mtime_ns=row['mtime_ns'],seconds=time.monotonic()-start)
 savejson(jp,info);print(info,flush=True);return info

if __name__=='__main__':
 indices=range(len(json.loads((TRUCK/'inventory.json').read_text()))) if '--all' in sys.argv else INDICES
 with concurrent.futures.ProcessPoolExecutor(3) as p:rows=list(p.map(process,indices))
 savejson(OUT/('waveform_audit_all.json' if '--all' in sys.argv else 'waveform_audit.json'),rows)
