import csv,json,zipfile,hashlib
import pyarrow.parquet as pq
from common import *

def main():
 assert json.loads((OUT/'verification.json').read_text())['status']=='passed'
 inv=json.loads((OUT/'inventory.json').read_text());current={p.name for p in (BASE/'data/truck2').glob('*.root')};known={r['file'] for r in inv}
 scope=json.loads((OUT/'results.json').read_text())['scope'];assert sorted(current-known)==scope['extra_files_since_snapshot'],'Inputs changed since summary: refresh before packaging.'
 tab=pq.read_table(OUT/'gamma_capture_candidates.parquet').slice(0,100)
 with (OUT/'candidate_examples.csv').open('w',newline='',encoding='utf-8-sig') as f:
  wr=csv.DictWriter(f,fieldnames=tab.column_names);wr.writeheader();wr.writerows(tab.to_pylist())
 feature_provenance=[]
 for r in inv:
  if not r['reused']:
   p=OUT/'cache'/(Path(r['file']).stem+'.json');feature_provenance.append(json.loads(p.read_text()))
 save(OUT/'reproducibility.json',dict(root_inputs=[dict(file=r['file'],bytes=r['bytes'],mtime_ns=r['mtime_ns'],root_sha256=r['root_sha256'],entries=r['entries'],raw_sha256=r['metadata']['raw_output_sha256']) for r in inv],new_feature_extraction=feature_provenance,old_feature_provenance=str(OLD/'input_fingerprints.json'),prior_all_waveform_audit=str(SRC/'waveform_audit_all.json'),source_feature_provenance=json.loads((SRC/'source_inventory.json').read_text()),code=[dict(path=str(p),sha256=sha(p)) for p in CODE.iterdir() if p.is_file()],shared_IBD_code=[dict(path=str(p),sha256=sha(p)) for p in [BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py',BASE/'analysis_code/IBD/src/ibd_analysis/selection/veto.py']],candidate_tables=[dict(path=str(p),bytes=p.stat().st_size,sha256=sha(p)) for p in OUT.glob('*candidates.parquet')]))
 excluded={'artifact_sha256.json','inventory.json'}
 members=[p for p in OUT.iterdir() if p.is_file() and p.suffix in ['.json','.csv','.npz','.txt','.html','.pdf'] and p.name not in excluded]+list((OUT/'figures').glob('*'))
 checks={str(p.relative_to(OUT)):sha(p) for p in members};save(OUT/'artifact_sha256.json',checks);members.append(OUT/'artifact_sha256.json')
 target=OUT/'CAPTURE_ANALYSIS_HANDOFF.zip'
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in members:z.write(p,str(p.relative_to(OUT)))
  for p in CODE.iterdir():
   if p.is_file():z.write(p,'analysis_code/'+p.name)
  for name in ['measurement_context.json','verification.json','source_inventory.json']:z.write(SRC/name,'prior_source_provenance/'+name)
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None
  for k,v in checks.items():assert hashlib.sha256(z.read(k)).hexdigest()==v
 print(json.dumps(dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target),verification='passed'),indent=2))

if __name__=='__main__':main()
