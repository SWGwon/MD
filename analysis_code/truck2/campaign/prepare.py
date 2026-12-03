import json,hashlib,re,shutil
import uproot
from common import *
rows=[]
old={r['file']:r for r in json.loads((OLD/'inventory.json').read_text())}
for path in sorted((BASE/'data/truck2').glob('*.root')):
 stem=path.name.removesuffix('_prod.root');side=RAW/(stem+'.dat.run.json');conf=RAW/(stem+'.dat.config.conf')
 with uproot.open(path) as f:
  mode='embedded' if 'RunMetadata' in f else 'external_sidecar'
  meta=json.loads(str(f['RunMetadata'])) if mode=='embedded' else json.loads(side.read_text())
  cfg=str(f['RunConfigExact']) if mode=='embedded' else conf.read_text()
  assert hashlib.sha256(cfg.encode()).hexdigest()==meta['config_sha256']
  t=f['phys_tree'];assert t.num_entries==meta['recorded_events']
  native=int(f['DspBaselineSamples'].member('fVal'))
  if mode=='external_sidecar':
   basic=json.loads(str(f['BasicConversion']))
   assert basic['raw_sha256_at_conversion']==meta['raw_output_sha256']
   assert basic['raw_size_bytes']==meta['raw_output_size_bytes']
  first=int(t['SyncTime_TTT'].array(entry_stop=1,library='np')[0]);last=int(t['SyncTime_TTT'].array(entry_start=t.num_entries-1,library='np')[0]);tim=meta['timing_summary']
  assert first==tim['first_extended_ttt'] and last==tim['last_extended_ttt']
  epoch=re.match(r'(parking_\d+(?:_mod)?_run\d+)',path.name).group(1)
  r=dict(file=path.name,path=str(path),bytes=path.stat().st_size,mtime_ns=path.stat().st_mtime_ns,entries=t.num_entries,tree_cycle=t.object_path,epoch=epoch,site='parking_2' if path.name.startswith('parking_2') else 'parking_1',metadata=meta,metadata_origin=mode,native_baseline_samples=native,start_unix=meta['acquisition_start_unix_time'],elapsed_s=(last-first)*8e-9)
  if path.name in old:
   assert all(r[k]==old[path.name][k] for k in ['bytes','mtime_ns','entries','tree_cycle']);r['old_cache_reusable']=True
  else:r['old_cache_reusable']=False
  rows.append(r)
 (OUT/'metadata'/f'{stem}.run.json').write_text(json.dumps(meta,indent=2))
 (OUT/'metadata'/f'{stem}.config.conf').write_text(cfg)
rows.sort(key=lambda r:r['start_unix'])
for i,r in enumerate(rows):r['index']=i
(OUT/'inventory.json').write_text(json.dumps(rows,indent=2))
notstarted=[]
for p in RAW.glob('*.dat.run.json'):
 m=json.loads(p.read_text())
 if m.get('acquisition_start_unix_time') is None:notstarted.append(dict(file=p.name,status=m.get('acquisition_status'),failure=m.get('failure_reason')))
(OUT/'nonacquisition_attempts.json').write_text(json.dumps(notstarted,indent=2))
print('files',len(rows),'events',sum(r['entries'] for r in rows),'hours',sum(r['elapsed_s'] for r in rows)/3600)
for r in rows:
 if r['index'] in [0,62,94,95,96,137]:print(r['index'],r['file'],stamp(r['start_unix']),r['elapsed_s'])
print('config hashes',set(r['metadata']['config_sha256'] for r in rows))
