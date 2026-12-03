import concurrent.futures,time,hashlib,json
import numpy as np
from common import *

def process(item):
 name,stem=item;p=RAW/(stem+'.dat');mp=RAW/(stem+'.dat.run.json');m=json.loads(mp.read_text());dest=OUT/'cache'/(name+'.npz');jp=dest.with_suffix('.json')
 if dest.exists() and jp.exists():return json.loads(jp.read_text())
 length=m['hardware']['record_length'];mask=m['hardware']['record_mask'];nc=mask.bit_count()
 dt=np.dtype([('ttt','<u8'),('id','<u4'),('length','<u4'),('mask','<u2'),('pattern','<u2'),('counter','<u4'),('wave','<u2',(nc,length))])
 assert dt.itemsize==m['raw_event_bytes'] and p.stat().st_size==dt.itemsize*m['recorded_events']
 pieces={};digest=hashlib.sha256();offset=0;start=time.monotonic()
 with p.open('rb') as f:
  while data:=f.read(dt.itemsize*8192):
   digest.update(data);a=np.frombuffer(data,dtype=dt);wave=a['wave'][:,:2]
   assert (a['length']==length).all() and (a['mask']==mask).all()
   assert np.array_equal(a['id'],np.arange(offset,offset+len(a)))
   r=extract(wave,m['hardware']['dsp_baseline_samples']);r.update(pulse_features(wave,r));r.update(ttt=a['ttt'].copy(),event_id=a['id'].copy(),counter=a['counter'].copy())
   for k,v in r.items():pieces.setdefault(k,[]).append(v)
   offset+=len(a)
 assert digest.hexdigest()==m['raw_output_sha256']
 z={k:np.concatenate(v) for k,v in pieces.items()}
 assert (np.diff(z['ttt'].astype('i8'))>0).all() and (np.diff(z['counter'].astype('i8'))==1).all()
 maxerr=0.;old=OLD/'cache'/f'0.6_{name}.npz'
 if old.exists():
  ref=load(old)
  for k in ['q60','q220','baseline','rms','height','peak','good220','ttt']:
   assert np.array_equal(z[k],ref[k]),(name,k)
 T=(int(z['ttt'][-1])-int(z['ttt'][0]))*8e-9
 assert np.isclose(T,m['timing_summary']['elapsed_time_sec'],atol=1e-8)
 np.savez_compressed(dest,**z)
 summary=dict(name=name,path=str(p),sha256=digest.hexdigest(),metadata_sha256=sha(mp),records=offset,T_s=T,record_length=length,record_mask=mask,hardware_serial=m['hardware']['serial_number'],trigger='CH0 AND CH1, 15 mV',raw_digest_verified=True,old_features_exact_match=old.exists(),counter_contiguous=True,seconds=time.monotonic()-start)
 savejson(jp,summary);print(name,summary,flush=True);return summary

if __name__=='__main__':
 with concurrent.futures.ProcessPoolExecutor(2) as pool:rows=list(pool.map(process,SOURCES.items()))
 excluded=[]
 for p in RAW.glob('*.partial'):
  m=json.loads(Path(str(p).replace('.dat.partial','.dat.run.json')).read_text());excluded.append(dict(path=str(p),reason=m['acquisition_status'],records=m['recorded_events'],seconds=m['timing_summary']['elapsed_time_sec']))
 savejson(OUT/'source_inventory.json',dict(included=rows,excluded=excluded))
