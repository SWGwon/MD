from pathlib import Path
import importlib.util,json,hashlib
import numpy as np
BASE=Path('/home/sgwon/MD')
CODE=BASE/'analysis_code/truck2/capture'
OUT=BASE/'results/truck2/20261007_capture'
OLD=BASE/'results/truck2/20261006_campaign'
SRC=BASE/'results/truck2/20261006_source_precision'
RAW=Path('/media/sgwon/ed91ed45-edc5-4a79-8af1-290480619b03/truck2')
spec=importlib.util.spec_from_file_location('verified_source_common',BASE/'analysis_code/truck2/source_precision/common.py')
dsp=importlib.util.module_from_spec(spec);spec.loader.exec_module(dsp)
def save(path,x):path.write_text(json.dumps(x,indent=2,ensure_ascii=False,default=lambda v:v.tolist() if isinstance(v,np.ndarray) else v.item() if isinstance(v,np.generic) else str(v)))
def sha(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def arrays(path):
 with np.load(path) as z:return {k:z[k] for k in z.files}
def load(row):
 if row.get('source'):return arrays(SRC/'cache'/(row['name']+'.npz'))
 stem=Path(row['file']).stem
 if row['reused']:
  w=arrays(OLD/'cache'/(stem+'.npz'));w.update(arrays(SRC/'cache'/('wave_'+stem+'.npz')));return w
 return arrays(OUT/'cache'/(stem+'.npz'))
def features(w):
 q=w['q220'].astype(float);g=np.sqrt(np.maximum(q[:,0],0)*np.maximum(q[:,1],0));good=w['good220']&(q>0).all(1)
 with np.errstate(divide='ignore',invalid='ignore'):
  p=(1-w['q40'].astype(float)/q).mean(1);u=.5*np.log(q[:,0]/q[:,1])
 t=((w['ttt']-w['ttt'][0])*8).astype('i8')
 return t,g,p,u,good
