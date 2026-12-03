import concurrent.futures,json
import numpy as np
from types import SimpleNamespace
from analyze import BASE,PREV,OUT,DT,SHIFTS,features,block_hist,REF
from ibd_analysis.background.core import pair_indices
from statistics import fitting,two_scale_fit,writecsv

def process(row):
 name=row['file'].removesuffix('.root');dest=OUT/'per_file'/(name+'_sensitivity.npz')
 if dest.exists():return name
 with np.load(PREV/'cache'/(name+'.npz')) as z:w={k:z[k] for k in ['ttt','q60','q220','good','good220','height','peak']}
 t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]*1e-9;nb=int(np.ceil(T/60));bn=int(np.ceil(T/nb*1e9));g,u,p,good=features(w);pk=w['peak'].astype(float);tag=((w['height'][:,2:]>=300)&(abs(pk[:,2:]-pk[:,:2].mean(1)[:,None])<=50)).any(1)
 g60=np.full(len(t),np.nan);m=w['good'];g60[m]=np.sqrt(w['q60'][m,0].astype(float)*w['q60'][m,1]);profiles={'G220_low1000':(g,good,1000),'G220_low4000':(g,good,4000),'G60_low2000':(g60,w['good'],2000)};out={}
 for name,(charge,qc,lower) in profiles.items():
  tt=t[qc&~tag&(charge>=lower)&(charge<50000)];h=np.zeros((nb,5,len(DT)-1));cfg=SimpleNamespace(dt_min_ns=5000,dt_max_ns=2000000)
  for k,shift in enumerate(SHIFTS):
   ip,jp=pair_indices(tt,cfg,shift);dt=(tt[jp]-tt[ip]-shift)*.001;b=tt[ip]//bn;ok=(tt[jp]//bn==b)&(tt[ip]<(b+1)*bn-52000000)&(tt[ip]<int(T*1e9)-52000000)
   h[:,k]=block_hist(b[ok],dt[ok],DT,nb)
  net=h[:,0]-h[:,1:].mean(1);out[name+'_net']=net.sum(0);out[name+'_cov']=np.cov(net,rowvar=False)*nb
 np.savez_compressed(dest,**out);return row['file']

def main():
 rows=[r for r in json.loads((PREV/'inventory.json').read_text()) if (r['epoch']=='parking_1_mod_run005' and r['elapsed_s']>3500) or r['epoch']=='parking_2_mod_run007']
 with concurrent.futures.ProcessPoolExecutor(3) as pool:
  for s in pool.map(process,rows):print(s,flush=True)
 results=[]
 for group in ['A','B']:
  rr=[r for r in rows if r['site']==('parking_1' if group=='A' else 'parking_2')];T=sum(r['elapsed_s'] for r in rr);h={}
  for r in rr:
   with np.load(OUT/'per_file'/(r['file'].removesuffix('.root')+'_sensitivity.npz')) as z:
    for k in z.files:h[k]=h.get(k,0)+z[k]
  for profile in ['G220_low1000','G220_low4000','G60_low2000']:
   fit=fitting(DT,h[profile+'_net']/T,h[profile+'_cov']/T**2,100,1000)
   results.append(dict(group=group,profile=profile,slow_fit=fit,two_scale=two_scale_fit(DT,h[profile+'_net']/T,h[profile+'_cov']/T**2)))
 (OUT/'sensitivity.json').write_text(json.dumps(results,indent=2,default=lambda x:x.item()));print(json.dumps(results,indent=2,default=lambda x:x.item()))
if __name__=='__main__':main()
