import csv,hashlib,json,zipfile
import pyarrow.parquet as pq
from analyze import OUT,OLD,SRC,BASE,CODE,save

def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
 assert json.loads((OUT/'verification.json').read_text())['status']=='passed'
 table=pq.read_table(OUT/'gamma_like_on_candidates.parquet').slice(0,100)
 with (OUT/'candidate_example.csv').open('w',newline='',encoding='utf-8-sig') as f:
  writer=csv.DictWriter(f,fieldnames=table.column_names);writer.writeheader();writer.writerows(table.to_pylist())
 raw=json.loads((OLD/'inventory.json').read_text());rr=json.loads((OUT/'inventory.json').read_text())
 save(OUT/'reproducibility.json',dict(raw_root_files=[dict(file=r['file'],bytes=r['bytes'],mtime_ns=r['mtime_ns'],sha256=s['root_sha256'],records=s['records']) for r,s in zip(raw,rr)],code=[dict(path=str(p),sha256=sha(p)) for p in CODE.iterdir() if p.is_file()],source_PSD_sha256=sha(SRC/'PSD_THRESHOLDS.json'),prior_all_waveform_audit=str(SRC/'waveform_audit_all.json'),prior_source_verification=str(SRC/'verification.json'),candidate_tables=[dict(path=str(p),bytes=p.stat().st_size,sha256=sha(p)) for p in OUT.glob('*candidates.parquet')],report_scope='Frozen snapshot, new acquisition files require inventory refresh and site classification before reuse.'))
 members=[p for p in OUT.iterdir() if p.is_file() and p.suffix in ['.json','.csv','.npz','.html','.txt','.pdf'] and p.name not in ['artifact_sha256.json','inventory_partial.json']]+list((OUT/'figures').glob('*'))
 checks={str(p.relative_to(OUT)):sha(p) for p in members};save(OUT/'artifact_sha256.json',checks);members.append(OUT/'artifact_sha256.json')
 target=OUT/'KPS_MOBILE_OPERATION_HANDOFF.zip'
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in members:z.write(p,str(p.relative_to(OUT)))
  for p in CODE.iterdir():
   if p.is_file():z.write(p,'analysis_code/'+p.name)
  for name in ['PSD_THRESHOLDS.json','PSD_VALIDATION.json','measurement_context.json','verification.json']:
   z.write(SRC/name,'source_validation/'+name)
  z.write(BASE/'results/truck2/20261006_physics/MC_CALIBRATION_AUDIT.json','source_validation/MC_CALIBRATION_AUDIT.json')
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None
  for n,digest in checks.items():assert hashlib.sha256(z.read(n)).hexdigest()==digest
 print(json.dumps(dict(zip=str(target),bytes=target.stat().st_size,sha256=sha(target),verification='passed'),indent=2))

if __name__=='__main__':main()
