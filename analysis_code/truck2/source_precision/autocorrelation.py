import sys,json,concurrent.futures
from types import SimpleNamespace
import numpy as np
from common import *
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices
EDGES=np.unique(np.r_[2.08,np.arange(3,31,1),np.arange(35,205,5),np.arange(220,2020,20),np.arange(2250,60250,250)])

def holdoff(t):
 mask=np.ones(len(t),bool);last=int(t[0])
 for i in range(1,len(t)):
  if int(t[i])-last<2080:mask[i]=False
  else:last=int(t[i])
 return mask

def run(item):
 name,path=item;dest=OUT/'cache'/('ac_'+name+'.npz')
 if dest.exists():return name
 w=load(path);g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]/1e9
 s=good&(g>=2000)&(g<50000)&~strong_tag(w)&holdoff(t)
 tt=t[s];nb=max(10,int(np.ceil(T/10)));block=T/nb;hist=[];ns=[]
 for k in range(nb):
  lo=int(k*block*1e9);hi=int((k+1)*block*1e9);a=tt[(tt>=lo)&(tt<hi)]
  p,d=pair_indices(a,SimpleNamespace(dt_min_ns=2080,dt_max_ns=60000000));ok=a[p]<hi-60000000
  hist.append(np.histogram((a[d[ok]]-a[p[ok]])*.001,EDGES)[0]);ns.append((a<hi-60000000).sum())
 hist=np.array(hist);exposure=nb*(block-.06)
 np.savez_compressed(dest,edges=EDGES,hist=hist,exposure=exposure,block_exposure=block-.06,selected=s.sum(),records=len(t),T_s=T)
 dens=hist.sum(0)/exposure/np.diff(EDGES)
 print(name,'selected',s.sum(),'density at 1,2,5,10,20,50ms',[float(dens[np.searchsorted(EDGES,v)-1]) for v in [1000,2000,5000,10000,20000,50000]],flush=True)
 return name

if __name__=='__main__':
 inv=json.loads((TRUCK/'inventory.json').read_text())
 jobs=[(s,OUT/'cache'/(s+'.npz')) for s in SOURCES]
 jobs +=[(f'truck_{i}',TRUCK/'cache'/(Path(inv[i]['path']).stem+'.npz')) for i in [0,49,72,94,95,96,116,137]]
 with concurrent.futures.ProcessPoolExecutor(2) as p:list(p.map(run,jobs))
