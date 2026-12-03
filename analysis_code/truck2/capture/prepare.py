"""Freeze completed inputs and extract only added ROOT waveforms."""
import concurrent.futures,hashlib,json,re,time
import numpy as np
import uproot
from common import *

def inventory():
 old={r['file']:r for r in json.loads((OLD/'inventory.json').read_text())};rows=[];excluded=[]
 paths=sorted((BASE/'data/truck2').glob('*.root'))
 for path in paths:
  if path.name in old:
   r=dict(old[path.name]);assert path.stat().st_size==r['bytes'] and path.stat().st_mtime_ns==r['mtime_ns']
   r.update(reused=True,root_sha256=json.loads((OLD/'cache'/(path.stem+'.json')).read_text())['root_sha256']);rows.append(r);continue
  try:
   stat=path.stat()
   with uproot.open(path) as f:
    stem=path.name.removesuffix('_prod.root');side=RAW/(stem+'.dat.run.json');conf=RAW/(stem+'.dat.config.conf')
    meta=json.loads(str(f['RunMetadata'])) if 'RunMetadata' in f else json.loads(side.read_text());cfg=str(f['RunConfigExact']) if 'RunConfigExact' in f else conf.read_text()
    assert meta['raw_output_finalized'] and meta['acquisition_status']=='completed'
    assert hashlib.sha256(cfg.encode()).hexdigest()==meta['config_sha256']
    tree=f['phys_tree'];assert tree.num_entries==meta['recorded_events']
    first=int(tree['SyncTime_TTT'].array(entry_stop=1,library='np')[0]);last=int(tree['SyncTime_TTT'].array(entry_start=tree.num_entries-1,library='np')[0]);tim=meta['timing_summary']
    assert first==tim['first_extended_ttt'] and last==tim['last_extended_ttt']
    if 'RunMetadata' not in f:
     bc=json.loads(str(f['BasicConversion']));assert bc['raw_sha256_at_conversion']==meta['raw_output_sha256'] and bc['raw_size_bytes']==meta['raw_output_size_bytes']
    epoch=re.match(r'(parking_\d+(?:_mod)?_run\d+)',path.name).group(1);site=re.match(r'(parking_\d+)',path.name).group(1)
    assert path.stat().st_mtime_ns==stat.st_mtime_ns
    rows.append(dict(file=path.name,path=str(path),bytes=stat.st_size,mtime_ns=stat.st_mtime_ns,entries=tree.num_entries,tree_cycle=tree.object_path,epoch=epoch,site=site,metadata=meta,metadata_origin='embedded' if 'RunMetadata' in f else 'external_sidecar',native_baseline_samples=int(f['DspBaselineSamples'].member('fVal')),start_unix=meta['acquisition_start_unix_time'],elapsed_s=(last-first)*8e-9,reused=False))
  except Exception as e:excluded.append(dict(file=path.name,reason=repr(e)))
 rows.sort(key=lambda r:r['start_unix']);seen=set()
 for i,r in enumerate(rows):
  r['index']=i;digest=r['metadata']['raw_output_sha256'];assert digest not in seen,'Duplicate raw data';seen.add(digest)
  r['group']='driving' if r['file']=='parking_1_mod_run005_part47_prod.root' else r['site']
 for a,b in zip(rows[:-1],rows[1:]):assert b['start_unix']>=a['start_unix']+a['elapsed_s']-.01,'Overlapping acquisition intervals'
 save(OUT/'inventory.json',rows);save(OUT/'excluded_at_snapshot.json',excluded)
 print('snapshot',len(rows),'files',sum(not r['reused'] for r in rows),'new',sum(r['entries'] for r in rows),'records',flush=True)
 return rows

def process(r):
 if r['reused']:return r['file']+' reused'
 start=time.monotonic();path=Path(r['path']);dest=OUT/'cache'/(path.stem+'.npz');jp=dest.with_suffix('.json')
 signature=dict(bytes=r['bytes'],mtime_ns=r['mtime_ns'],code=sha(Path(__file__)),dsp=sha(BASE/'analysis_code/gdls_comparison/analyze.py'),pulse=sha(BASE/'analysis_code/truck2/source_precision/common.py'))
 if dest.exists() and jp.exists() and json.loads(jp.read_text()).get('signature')==signature:return r['file']+' cached'
 parts={};off=0;maxerr=0
 branches=['SyncTime_TTT','EventID','BoardEventCounter','RecordLength','ChannelMask','Charge_CH0','Charge_CH1']+[f'Waveform_CH{i}' for i in range(4)]
 with uproot.open(path,array_cache=None) as f:
  for a in f['phys_tree'].iterate(branches,step_size=4096,library='np'):
   n=len(a['EventID']);assert np.array_equal(a['EventID'],np.arange(off,off+n));assert (a['RecordLength']==1030).all() and (a['ChannelMask']==15).all()
   wave=np.stack([np.stack(a[f'Waveform_CH{i}']) for i in range(4)],axis=1);m=dsp.extract(wave[:,:2],r['native_baseline_samples']);v=dsp.extract(wave[:,2:],r['native_baseline_samples']);extra=dsp.pulse_features(wave[:,:2],m)
   native=np.column_stack([a['Charge_CH0'],a['Charge_CH1']]);maxerr=max(maxerr,float(abs(m['native_q60']-native).max()));assert np.allclose(m['native_q60'],native,rtol=2e-6,atol=.03)
   z={k:m[k] for k in ['q60','q220','good','good220','saturation','coinc']}
   for k in ['baseline','rms','height','peak']:z[k]=np.column_stack([m[k],v[k]])
   z.update(extra);z.update(ttt=a['SyncTime_TTT'],event_id=a['EventID'],counter=a['BoardEventCounter'])
   for k,x in z.items():parts.setdefault(k,[]).append(x)
   off+=n
 assert off==r['entries'];z={k:np.concatenate(v) for k,v in parts.items()};assert (np.diff(z['ttt'].astype('i8'))>0).all() and (np.diff(z['counter'].astype('i8'))==1).all()
 assert path.stat().st_size==r['bytes'] and path.stat().st_mtime_ns==r['mtime_ns'];digest=sha(path)
 np.savez_compressed(dest,**z);save(jp,dict(signature=signature,root_sha256=digest,records=off,native_charge_max_error=maxerr,ttt_and_counter_verified=True,seconds=time.monotonic()-start))
 return f"{r['file']} {off} records {time.monotonic()-start:.1f}s"

if __name__=='__main__':
 rows=inventory()
 with concurrent.futures.ProcessPoolExecutor(2) as pool:
  for message in pool.map(process,rows):print(message,flush=True)
 for r in rows:
  if not r['reused']:r['root_sha256']=json.loads((OUT/'cache'/(Path(r['path']).stem+'.json')).read_text())['root_sha256']
 save(OUT/'inventory.json',rows)
