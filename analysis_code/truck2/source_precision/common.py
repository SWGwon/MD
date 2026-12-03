from pathlib import Path
import importlib.util,json,hashlib
import numpy as np

BASE=Path('/home/sgwon/MD')
CODE=BASE/'analysis_code/truck2/source_precision'
OUT=BASE/'results/truck2/20261006_source_precision'
RAW=BASE/'data/container_a/0.6GdLS'
OLD=BASE/'data/container_a/comparison_0p1_vs_0p6'
TRUCK=BASE/'results/truck2/20261006_campaign'
PHYS=BASE/'results/truck2/20261006_physics'
SOURCES={'background':'without_PE_background_run001','Cs':'without_PE_Cs137_10min_run002','Ba133':'without_PE_Ba133_10min_run006','Co60':'without_PE_Co60_10min_run007','AmBe':'without_PE_AmBe_10min_run008','Cf':'without_PE_Cf_10min_run009'}
spec=importlib.util.spec_from_file_location('verified_extraction',BASE/'analysis_code/gdls_comparison/analyze.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
extract=mod.extract

def savejson(path,x):
 path.write_text(json.dumps(x,indent=2,ensure_ascii=False,default=lambda v:v.tolist() if isinstance(v,np.ndarray) else v.item() if isinstance(v,np.generic) else str(v)),encoding='utf-8')

def sha(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def load(path):
 with np.load(path) as z:return {k:z[k] for k in z.files}

def geometry(w):
 q=w['q220'].astype(float);good=w['good220']&(q>0).all(1)
 g=np.sqrt(np.maximum(q[:,0],0)*np.maximum(q[:,1],0))
 u=np.full(len(q),np.nan);u[good]=.5*np.log(q[good,0]/q[good,1])
 return g,u,good

def strong_tag(w):
 if w['peak'].shape[1]<4:return np.zeros(len(w['ttt']),bool)
 return ((w['height'][:,2:]>=300)&(abs(w['peak'][:,2:].astype(float)-w['peak'][:,:2].mean(1)[:,None])<=50)).any(1)

def read_source(name):return load(OUT/'cache'/f'{name}.npz')

def pulse_features(w,r):
 n,_,length=w.shape;pk=r['peak'].astype(int);bl=r['baseline'].astype(float)
 def gate(lo,hi):
  ix=pk[:,:,None]+np.arange(lo,hi)[None,None,:]
  valid=((ix>=0)&(ix<length)).all(2)
  vals=bl[:,:,None]-np.take_along_axis(w,np.clip(ix,0,length-1),2)
  return vals.sum(2).astype('f4'),valid
 out={}
 for name,lo,hi in [('q40',-10,10),('q100',-10,40),('q300',-10,140)]:
  q,valid=gate(lo,hi);out[name]=q;out['valid_'+name]=valid.all(1)
 ix=pk[:,:,None]+np.arange(-15,61)[None,None,:]
 vals=bl[:,:,None]-np.take_along_axis(w,np.clip(ix,0,length-1),2)
 out['width50_ns']=(2*(vals>r['height'][:,:,None]*.5).sum(2)).astype('f4')
 ix=pk[:,:,None]+np.arange(-100,-30)[None,None,:]
 pre=np.take_along_axis(w,np.clip(ix,0,length-1),2)
 out['local_baseline_offset']=(pre.mean(2)-bl).astype('f4')
 out['local_rms']=pre.std(2).astype('f4')
 out['baseline_slope']=(w[:,:,50:100].mean(2)-w[:,:,:50].mean(2)).astype('f4')
 out['pre_height']=(bl-pre.min(2)).astype('f4')
 return out
