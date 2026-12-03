import concurrent.futures,hashlib,json,sys,time
import numpy as np
import uproot
from common import *
sys.path.insert(0,str(BASE/'analysis_code/gdls_comparison'))
from analyze import extract

def process(row):
 start=time.monotonic();dest=OUT/'cache'/f"{Path(row['path']).stem}.npz";meta=dest.with_suffix('.json')
 signature=dict(input_size=row['bytes'],input_mtime_ns=row['mtime_ns'],code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),dsp_sha256=hashlib.sha256((BASE/'analysis_code/gdls_comparison/analyze.py').read_bytes()).hexdigest())
 if dest.exists() and meta.exists() and json.loads(meta.read_text())['signature']==signature:return row['file']+' cached'
 old=None
 if row['old_cache_reusable']:
  with np.load(OLD/'cache'/f"{Path(row['path']).stem}_wave.npz") as z:old={k:z[k] for k in z.files}
 pieces={};offset=0;maxerr=0.
 scalar=['SyncTime_TTT','EventID','BoardEventCounter','RecordLength','ChannelMask','Charge_CH0','Charge_CH1','PulseHeight_CH2','PulseHeight_CH3']
 branches=scalar+[f'Waveform_CH{c}' for c in ([2,3] if old is not None else range(4))]
 with uproot.open(row['path'],array_cache=None) as f:
  for a in f['phys_tree'].iterate(branches,step_size=8192,library='np'):
   n=len(a['EventID']);end=offset+n;assert np.array_equal(a['EventID'],np.arange(offset,end));assert np.all(a['RecordLength']==1030) and np.all(a['ChannelMask']==15)
   if old is None:
    wave=np.stack([np.stack(a[f'Waveform_CH{c}']) for c in range(4)],axis=1)
    m=extract(wave[:,:2],row['native_baseline_samples']);v=extract(wave[:,2:],row['native_baseline_samples'])
   else:
    m={k:old[k][offset:end] for k in ['q60','q220','native_q60','good','good220','saturation','coinc','baseline','rms','height','peak']}
    assert np.array_equal(old['ttt'][offset:end],a['SyncTime_TTT'])
    v=extract(np.stack([np.stack(a[f'Waveform_CH{c}']) for c in [2,3]],axis=1),row['native_baseline_samples'])
   native=np.column_stack([a['Charge_CH0'],a['Charge_CH1']]);err=float(np.max(np.abs(m['native_q60']-native)));maxerr=max(maxerr,err)
   assert np.allclose(m['native_q60'],native,rtol=2e-6,atol=.03),err
   z={k:m[k] for k in ['q60','q220','good','good220','saturation','coinc']}
   for k in ['baseline','rms','height','peak']:z[k]=np.column_stack([m[k],v[k]])
   z.update(ttt=a['SyncTime_TTT'],event_id=a['EventID'],counter=a['BoardEventCounter'],native_qsum=native.sum(axis=1).astype('f4'),native_veto_height=np.column_stack([a['PulseHeight_CH2'],a['PulseHeight_CH3']]).astype('f4'))
   for k,x in z.items():pieces.setdefault(k,[]).append(x)
   offset=end
 assert offset==row['entries'];z={k:np.concatenate(v) for k,v in pieces.items()}
 gap=np.diff(z['ttt'].astype('i8'));cgap=np.diff(z['counter'].astype('i8'))
 assert np.all(gap>0) and np.all(cgap==1)
 assert int(z['ttt'][0])==row['metadata']['timing_summary']['first_extended_ttt'] and int(z['ttt'][-1])==row['metadata']['timing_summary']['last_extended_ttt']
 assert Path(row['path']).stat().st_mtime_ns==row['mtime_ns']
 np.savez_compressed(dest,**z)
 with open(row['path'],'rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
 meta.write_text(json.dumps(dict(signature=signature,root_sha256=sha,entries=offset,metadata_origin=row['metadata_origin'],native_charge_all_events_max_error=maxerr,event_id_and_counter_contiguous=True,strictly_increasing_TTT=True,min_record_gap_ns=int(gap.min())*8,max_record_gap_ms=float(gap.max())*8e-6,main_cache_reused=old is not None),indent=2))
 return f"{row['index']+1} {row['file']} {offset} events {time.monotonic()-start:.1f}s"
if __name__=='__main__':
 with concurrent.futures.ProcessPoolExecutor(4) as pool:
  pending=[pool.submit(process,r) for r in inventory()]
  for f in concurrent.futures.as_completed(pending):print(f.result(),flush=True)
