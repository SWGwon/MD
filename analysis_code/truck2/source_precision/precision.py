import concurrent.futures,sys,json,time
from types import SimpleNamespace
import numpy as np
from common import *
from autocorrelation import holdoff
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices

DT=np.unique(np.r_[2.08,np.arange(3,31),np.arange(35,105,5),np.arange(125,525,25),np.arange(550,2050,50)])
GE=np.arange(0,52000,2000);PE=np.linspace(-.15,.45,61);UE=np.linspace(-2,2,81)
RGE=np.array([2000,4000,8000,16000,32000,50000.])
ON=(2080,30000);WIDTH=ON[1]-ON[0]
OFF={key:[(int(start+k*WIDTH),int(start+(k+1)*WIDTH)) for k in range(10)] for key,start in [('near',100000),('mid',500000),('far',5000000)]}

def histblock(b,v,e,nb,weight=None):return np.histogram2d(b,v,[np.arange(nb+1),e],weights=weight)[0]

def nearest(t,lo,hi):
 # Each delayed record is counted once. Nearest available prompt in each
 # identically sized interval; same operation is applied in every control.
 left=np.searchsorted(t,t-hi,side='right');right=np.searchsorted(t,t-lo,side='right')
 return right>left,np.maximum(right-1,0),right-left

def packblock(out,prefix,b):
 out[prefix]=b.sum(0);out[prefix+'_cov']=np.atleast_2d(np.cov(b,rowvar=False,ddof=1))*len(b)
 out[prefix+'_fold0']=b[::2].sum(0);out[prefix+'_fold1']=b[1::2].sum(0)

def process(row):
 name=row['name'];dest=OUT/'cache'/('precision_'+name+'.npz');jp=dest.with_suffix('.json')
 if dest.exists() and jp.exists():return json.loads(jp.read_text())
 start=time.monotonic();w=load(row['path']);g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]/1e9
 tag=strong_tag(w);common_hold=holdoff(t) if row['source'] else np.ones(len(t),bool)
 selected=good&(g>=2000)&(g<50000)&~tag&common_hold
 ids=np.flatnonzero(selected);tt=t[ids];gg=g[ids];uu=u[ids]
 ps=(1-w['q60'][ids].astype(float)/w['q220'][ids]).mean(1)
 qwidth=(w['q220'][ids].astype(float)/w['height'][ids,:2]).mean(1)*2
 nb=20 if row['source'] else max(2,int(np.ceil(T/60)));bn=int(np.ceil(T/nb*1e9));b=tt//bn
 anchor=tt-b*bn>=60000000
 E=T-.06*nb
 out={'T_s':T,'exposure_s':E,'DT_edges':DT,'G_edges':GE,'P_edges':PE,'U_edges':UE,'range_G_edges':RGE}
 # Ordered-pair distribution, normalized later to the common delayed-anchor
 # exposure. No shifted subtraction is imposed on the fit's baseline.
 p,d=pair_indices(tt,SimpleNamespace(dt_min_ns=2080,dt_max_ns=2000000))
 ok=anchor[d]&(b[p]==b[d]);p=p[ok];d=d[ok];dt=(tt[d]-tt[p])*.001
 out['pair_on_count']=len(p)
 for label,m in [('base',np.ones(len(p),bool)),('both4k',(gg[p]>=4000)&(gg[d]>=4000)),('close_u',abs(uu[d]-uu[p])<.2)]:
  hb=histblock(b[d[m]],dt[m],DT,nb);packblock(out,'dt_'+label,hb)
  if label=='base':out['dt_base_blocks']=hb
 for i,(a,c) in enumerate(zip(RGE[:-1],RGE[1:])):
  m=(gg[d]>=a)&(gg[d]<c);packblock(out,f'dt_G{i}',histblock(b[d[m]],dt[m],DT,nb))
 del p,d,dt
 # Unique delayed records, using three alternative localities for accidental
 # controls. Preserve signed weights; on-minus-off is not a per-event label.
 on,pr,partners=nearest(tt,*ON);on&=anchor
 def variables(prompt):return {'Gd':(gg,GE),'Gp':(gg[prompt],GE),'Pd':(ps,PE),'Pp':(ps[prompt],PE),'du':(uu-uu[prompt],UE),'Wd':(qwidth,np.linspace(0,100,51))}
 von=variables(pr);hon={key:histblock(b[on],v[on],edge,nb) for key,(v,edge) in von.items()}
 for k in hon:out['unique_on_'+k]=hon[k].sum(0)
 for label,windows in OFF.items():
  off={k:np.zeros_like(v) for k,v in hon.items()};off_hits=np.zeros(len(tt))
  for lo,hi in windows:
   hit,pp,_=nearest(tt,lo,hi);hit&=anchor;off_hits+=hit/len(windows)
   for key,(v,edge) in variables(pp).items():off[key]+=histblock(b[hit],v[hit],edge,nb)/len(windows)
  ww=on.astype(float)-off_hits
  for key in hon:packblock(out,'unique_'+label+'_'+key,hon[key]-off[key])
  cnt=np.bincount(b,weights=ww,minlength=nb);packblock(out,'unique_'+label+'_count',cnt[:,None])
  out['unique_'+label+'_on']=on.sum();out['unique_'+label+'_off']=off_hits.sum()
  # Joint G and pulse-shape distributions permit charge-matched source tests.
  out['unique_'+label+'_GdPd']=np.histogram2d(gg,ps,[RGE,PE],weights=ww)[0]
  if row['source']:
   out['unique_'+label+'_weights']=ww
   out['unique_'+label+'_prompt_index']=pr
 # Store auditable source identifiers; truck output retains complete histograms.
 if row['source']:
  out['selected_raw_index']=ids;out['selected_t_ns']=tt
  out['selected_G']=gg;out['selected_P']=ps;out['selected_u']=uu
 np.savez_compressed(dest,**out)
 summary=dict(name=name,group=row['group'],source=row['source'],records=len(t),selected=len(ids),T_s=T,exposure_s=E,unique_on=int(on.sum()),raw_path=str(row['path']),seconds=time.monotonic()-start)
 savejson(jp,summary);print(name,len(ids),'unique on',on.sum(),'sec',round(time.monotonic()-start,2),flush=True);return summary

def main():
 inv=json.loads((TRUCK/'inventory.json').read_text());rows=[]
 for r in inv:
  i=r['index'];group='early' if i<49 else 'A' if i<95 else 'driving' if i==95 else 'B'
  rows.append(dict(name=Path(r['path']).stem,path=TRUCK/'cache'/(Path(r['path']).stem+'.npz'),source=False,group=group))
 rows +=[dict(name=s,path=OUT/'cache'/(s+'.npz'),source=True,group=s) for s in SOURCES]
 with concurrent.futures.ProcessPoolExecutor(3) as p:result=list(p.map(process,rows))
 savejson(OUT/'precision_inventory.json',result)
 if len(result)!=144:raise ValueError('Unexpected file count')
 aggregate={}
 for group in ['early','A','B','driving','all_truck',*SOURCES]:
  rr=[r for r in result if (not r['source'] if group=='all_truck' else r['group']==group)];h={}
  for r in rr:
   z=load(OUT/'cache'/('precision_'+r['name']+'.npz'))
   for k,v in z.items():
    if k.endswith('_edges') or k.endswith('_weights') or k.endswith('_index') or k.startswith('selected_') or k.endswith('_blocks'):continue
    h[k]=h.get(k,0)+v
  aggregate.update({group+'__'+k:v for k,v in h.items()})
 np.savez_compressed(OUT/'precision_aggregate.npz',**aggregate,DT_edges=DT,G_edges=GE,P_edges=PE,U_edges=UE)

if __name__=='__main__':main()
