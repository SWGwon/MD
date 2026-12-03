import json,concurrent.futures
import numpy as np
from common import *
from precision import nearest,ON,OFF,RGE
from autocorrelation import holdoff
from truck_waveforms import INDICES
EDGES={'tail40':np.linspace(-.15,.65,81),'tail60':np.linspace(-.15,.45,61),'width50':np.arange(0,62,2),'q_over_height':np.arange(0,82,2),'local_baseline_over_height':np.linspace(-.1,.1,81),'local_rms_over_height':np.linspace(0,.1,51)}

def process(row):
 name,path,extra,source=row;dest=OUT/'cache'/('pulse_'+name+'.npz')
 if dest.exists():return name
 w=load(path)
 if extra:w.update(load(extra))
 t=((w['ttt']-w['ttt'][0])*8).astype('i8');g,u,good=geometry(w);tag=strong_tag(w)
 s=good&(g>=2000)&(g<50000)&~tag
 if source:s&=holdoff(t)
 ids=np.flatnonzero(s);tt=t[ids];G=g[ids];T=t[-1]*1e-9;nb=20 if source else max(2,int(np.ceil(T/60)));bn=int(np.ceil(T/nb*1e9));b=tt//bn;anchor=tt-b*bn>=60000000
 q=w['q220'][ids].astype(float);height=w['height'][ids,:2].astype(float)
 values={'tail40':(1-w['q40'][ids]/q).mean(1),'tail60':(1-w['q60'][ids]/q).mean(1),'width50':w['width50_ns'][ids].mean(1),'q_over_height':(q/height).mean(1)*2,'local_baseline_over_height':(w['local_baseline_offset'][ids]/height).mean(1),'local_rms_over_height':(w['local_rms'][ids]/height).mean(1)}
 bank={};gcounts={}
 def add(label,anchor_ids,value_ids,weights):
  bb=b[anchor_ids];gg=G[value_ids]
  gcounts[label]=gcounts.get(label,0)+np.histogram2d(bb,gg,[np.arange(nb+1),RGE],weights=weights)[0]
  for key,v in values.items():
   h=np.histogramdd(np.column_stack([bb,gg,v[value_ids]]),[np.arange(nb+1),RGE,EDGES[key]],weights=weights)[0]
   bank[label+'_'+key]=bank.get(label+'_'+key,0)+h
 allids=np.flatnonzero(anchor);add('singles',allids,allids,np.ones(len(allids)))
 for lo,hi,weight in [(*ON,1.)]+[(a,c,-.1) for a,c in OFF['near']]:
  hit,pp,_=nearest(tt,lo,hi);hit&=anchor;di=np.flatnonzero(hit)
  add('fast_delayed',di,di,np.full(len(di),weight));add('fast_prompt',di,pp[di],np.full(len(di),weight))
 # Long-delay records use an equal-width control beyond 2ms; shown only for
 # the truck subset, because the source runs have 120Hz modulation.
 if not source:
  for lo,hi,weight in [(100000,1000000,1.),(2000000,2900000,-1.)]:
   hit,pp,_=nearest(tt,lo,hi);hit&=anchor;di=np.flatnonzero(hit);add('slow_delayed',di,di,np.full(len(di),weight))
 np.savez_compressed(dest,**bank,**{k+'_Gcounts':v for k,v in gcounts.items()},exposure_s=T-.06*nb,source=source,records=len(t))
 print(name,'waveform observables',len(ids),flush=True);return name

def main():
 inv=json.loads((TRUCK/'inventory.json').read_text());jobs=[(s,OUT/'cache'/(s+'.npz'),None,True) for s in SOURCES]
 for i in INDICES:
  name=Path(inv[i]['path']).stem;jobs.append((name,TRUCK/'cache'/(name+'.npz'),OUT/'cache'/('wave_'+name+'.npz'),False))
 with concurrent.futures.ProcessPoolExecutor(2) as p:list(p.map(process,jobs))
 z={name:load(OUT/'cache'/('pulse_'+name+'.npz')) for name,*_ in jobs}
 truck_names=[name for name,*_ in jobs if name not in SOURCES];names=['AmBe','Cf','Co60','Cs','field_subset'];result=[];shapes={}
 # Match the G distribution in 2k–16k, where source and gamma controls overlap.
 # Equal 1/3 weights for predefined charge strata avoid optimizing separation.
 for feature,edges in EDGES.items():
  x=(edges[:-1]+edges[1:])/2
  for name in names:
   labels=['singles'] if name in ['Cs','Co60'] else ['fast_prompt','fast_delayed'] if name in ['Cf','AmBe'] else ['fast_prompt','fast_delayed','slow_delayed','singles']
   for label in labels:
    def block_rate(n):
     d=z[n];h=d[label+'_'+feature];g=d[label+'_Gcounts'];return h/(d['exposure_s']/len(h)),g/(d['exposure_s']/len(g))
    if name=='field_subset':
     yy=[];gg=[];cc=[];total_exposure=0.
     for n in truck_names:
      d=z[n];h=d[label+'_'+feature];g=d[label+'_Gcounts'];yy.append(h.sum(0));gg.append(g.sum(0));total_exposure+=float(d['exposure_s']);blocks=np.concatenate([h.reshape(len(h),-1),g],axis=1);cc.append(np.cov(blocks,rowvar=False)*len(blocks))
     y=sum(yy)/total_exposure;tot=sum(gg)/total_exposure;C=sum(cc)/total_exposure**2
    else:
     h,g=block_rate(name);hb,gb=block_rate('background');y=h.mean(0)-hb.mean(0);tot=g.mean(0)-gb.mean(0)
     hh=np.concatenate([h.reshape(len(h),-1),g],axis=1);bb=np.concatenate([hb.reshape(len(hb),-1),gb],axis=1);C=np.cov(hh,rowvar=False)/len(hh)+np.cov(bb,rowvar=False)/len(bb)
    # Delta-method covariance of the charge-matched normalized histogram.
    size=y.size;D=np.zeros((len(x),size+5));f=np.zeros(len(x))
    for j in range(3):
     f+=y[j]/tot[j]/3;D[:,j*len(x):(j+1)*len(x)]=np.eye(len(x))/tot[j]/3;D[:,size+j]=-y[j]/tot[j]**2/3
    vc=D@C@D.T;key=name+'_'+label+'_'+feature;shapes[key]=f;shapes[key+'_cov']=vc
    result.append(dict(group=name,label=label,feature=feature,charge_matching='Equal weights in G220 2–4k, 4–8k, 8–16k ADC sample; within-bin response differences remain.',mean_in_plotted_range=float(f@x),stat_SE=float(np.sqrt(max(0,x@vc@x))),fraction_in_plotted_range=float(f.sum()),net_Hz_per_G_stratum=tot[:3],scope='Six representative truck files, including one driving file' if name=='field_subset' else 'Full source run, measured no-source background subtracted'))
 savejson(OUT/'pulse_shape_results.json',result)
 np.savez_compressed(OUT/'pulse_shape_comparison.npz',**shapes,**{k+'_edges':v for k,v in EDGES.items()})
if __name__=='__main__':main()
