"""Physics observables using event-wise geometric-mean charge, without sum cuts."""
import concurrent.futures,hashlib,json,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
BASE=Path('/home/sgwon/MD');PREV=BASE/'results/truck2/20261006_campaign';OUT=BASE/'results/truck2/20261006_physics';REF=BASE/'data/container_a/comparison_0p1_vs_0p6'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices
from ibd_analysis.selection.veto import window_membership
SHIFTS=[0,5000000,10000000,20000000,50000000]
DT=np.r_[5,np.arange(10,205,5),np.arange(225,1025,25),np.arange(1100,2100,100)]
GE=np.arange(0,102000,2000);UE=np.linspace(-2,2,81);DU=np.linspace(-2,2,81);PE=np.linspace(-.25,.75,81)
WINDOWS={'short':(5,30),'medium':(30,200),'long':(200,1000)}

def features(w):
 q=w['q220'].astype(float);qs=w['q60'].astype(float);positive=(q>0).all(1);good=w['good220']&positive
 g=np.full(len(q),np.nan);u=np.full(len(q),np.nan);psd=np.full(len(q),np.nan)
 g[good]=np.sqrt(q[good,0]*q[good,1]);u[good]=.5*np.log(q[good,0]/q[good,1]);psd[good]=(1-qs[good]/q[good]).mean(1)
 return g,u,psd,good

def block_hist(bid,x,edges,nb):return np.histogram2d(bid,x,[np.arange(nb+1),edges])[0]

def correlations(t,g,u,psd,select,T,block_s=60):
 ids=np.flatnonzero(select);tt=t[ids];gg=g[ids];uu=u[ids];pp=psd[ids]
 nb=max(2,int(np.ceil(T/block_s)));bn=int(np.ceil(T/nb*1e9));cfg=SimpleNamespace(dt_min_ns=5000,dt_max_ns=2000000)
 allh={'dt':np.zeros((nb,5,len(DT)-1))}
 for win in WINDOWS:
  for key,edges in [('gdelayed',GE),('gprompt',GE),('du',DU),('psddelayed',PE),('dp',PE),('gclose',GE),('dtclose',DT)]:allh[win+'_'+key]=np.zeros((nb,5,len(edges)-1))
 joint=np.zeros((5,len(GE)-1,len(GE)-1));position=np.zeros((5,len(UE)-1,len(UE)-1));counts=np.zeros((nb,5,6))
 for k,shift in enumerate(SHIFTS):
  p,d=pair_indices(tt,cfg,shift);dt=(tt[d]-tt[p]-shift)*1e-3;b=tt[p]//bn
  ok=(tt[d]//bn==b)&(tt[p]<(b+1)*bn-52000000)&(tt[p]<int(T*1e9)-52000000);p=p[ok];d=d[ok];dt=dt[ok];b=b[ok]
  allh['dt'][:,k]=block_hist(b,dt,DT,nb)
  joint[k]=np.histogram2d(gg[p][dt<200],gg[d][dt<200],[GE,GE])[0]
  position[k]=np.histogram2d(uu[p][dt<200],uu[d][dt<200],[UE,UE])[0]
  for wi,(win,(lo,hi)) in enumerate(WINDOWS.items()):
   m=(dt>=lo)&(dt<hi);close=abs(uu[d]-uu[p])<.2
   values={'gdelayed':(gg[d],GE),'gprompt':(gg[p],GE),'du':(uu[d]-uu[p],DU),'psddelayed':(pp[d],PE),'dp':(pp[d]-pp[p],PE),'gclose':(gg[d],GE),'dtclose':(dt,DT)}
   for key,(v,edges) in values.items():
    sel=m&close if key in ['gclose','dtclose'] else m
    allh[win+'_'+key][:,k]=block_hist(b[sel],v[sel],edges,nb)
   counts[:,k,wi]=np.bincount(b[m],minlength=nb);counts[:,k,wi+3]=np.bincount(b[m&close],minlength=nb)
 out={}
 for key,h in allh.items():
  net=h[:,0]-h[:,1:].mean(1)
  out[key+'_on']=h[:,0].sum(0);out[key+'_off']=h[:,1:].sum((0,1))/4;out[key+'_off_each']=h[:,1:].sum(0);out[key+'_net']=net.sum(0)
  out[key+'_cov']=np.atleast_2d(np.cov(net,rowvar=False,ddof=1))*nb
 for key,h in [('jointG',joint),('jointU',position)]:out[key+'_net']=h[0]-h[1:].mean(0)
 out['counts_on']=counts[:,0].sum(0);out['counts_off']=counts[:,1:].sum((0,1))/4;out['counts_off_each']=counts[:,1:].sum(0);out['counts_net']=out['counts_on']-out['counts_off'];out['counts_cov']=np.cov(counts[:,0]-counts[:,1:].mean(1),rowvar=False)*nb
 return out

def tag_correlations(t,g,good,tag,T):
 # Isolated observed tags avoid double attribution; this is a selected-tag
 # yield, not a yield per incident muon or a production cross section.
 tags=t[tag];nearprev=np.r_[np.inf,np.diff(tags)];nearnext=np.r_[np.diff(tags),np.inf]
 tags=tags[(nearprev>4000000)&(nearnext>4000000)];tags=tags[(tags>2000000)&(tags<int(T*1e9)-52000000)]
 ev=t[good&~tag];gv=g[good&~tag];edges=DT;nb=max(2,int(np.ceil(T/60)));bn=int(np.ceil(T/nb*1e9))
 h=np.zeros((nb,6,len(edges)-1));gh=np.zeros((nb,6,len(GE)-1));mult=np.zeros((6,7));eligible_tags=0
 for k,shift in enumerate([0,5000000,10000000,20000000,50000000,-1]):
  anchor=tags+(0 if shift==-1 else shift);lo=anchor-1000000 if shift==-1 else anchor+5000;hi=anchor-5000 if shift==-1 else anchor+2000000
  left=np.searchsorted(ev,lo);right=np.searchsorted(ev,hi);nn=right-left
  tagidx=np.repeat(np.arange(len(tags)),nn);di=np.repeat(left,nn)+np.arange(nn.sum())-np.repeat(np.cumsum(nn)-nn,nn)
  dt=(ev[di]-anchor[tagidx])*.001
  if shift==-1:dt=-dt
  b=tags[tagidx]//bn;h[:,k]=block_hist(b,dt,edges,nb)
  sel=(dt>=5)&(dt<200);gh[:,k]=block_hist(b[sel],gv[di][sel],GE,nb)
  m=np.bincount(tagidx[sel],minlength=len(tags));mult[k]=np.bincount(np.minimum(m,6),minlength=7)
  eligible_tags=len(tags)
 out={'tags':np.int64(eligible_tags),'multiplicity':mult}
 for name,v in [('dt',h),('g',gh)]:
  net=v[:,0]-v[:,1:5].mean(1);out[name+'_on']=v[:,0].sum(0);out[name+'_off']=v[:,1:5].sum((0,1))/4;out[name+'_off_each']=v[:,1:5].sum(0);out[name+'_pre']=v[:,5].sum(0);out[name+'_net']=net.sum(0);out[name+'_cov']=np.cov(net,rowvar=False)*nb
 return out

def process(row):
 name=row['name'];dest=OUT/'per_file'/(name+'.npz');info=dest.with_suffix('.json')
 if dest.exists() and info.exists():
  with np.load(dest) as z:
   if 'pair_dt_off_each' in z.files:return json.loads(info.read_text())
 with np.load(row['cache']) as z:w={k:z[k] for k in ['ttt','q60','q220','good220','height','peak']}
 t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]*1e-9;g,u,psd,good=features(w)
 if row['source']:
  with np.load(REF/'background_corrected/common_holdoff_masks.npz') as z:good&=z['0.6_'+name]
 tag=np.zeros(len(t),bool)
 if not row['source']:
  pk=w['peak'].astype(float);tag=((w['height'][:,2:]>=300)&(abs(pk[:,2:]-pk[:,:2].mean(1)[:,None])<=50)).any(1)
 no_tag=good&~tag
 selected=no_tag&(g>=2000)&(g<50000)
 out={'G_edges':GE,'U_edges':UE,'DU_edges':DU,'PSD_edges':PE,'DT_edges':DT}
 for key,mask in [('all_good',good),('no_tag',no_tag),('tagged',good&tag)]:
  out[key+'_G']=np.histogram(g[mask],GE)[0];out[key+'_GU']=np.histogram2d(g[mask],u[mask],[GE,UE])[0];out[key+'_GP']=np.histogram2d(g[mask],psd[mask],[GE,PE])[0]
 out.update({'pair_'+k:v for k,v in correlations(t,g,u,psd,selected,T,block_s=T/20 if row['source'] else 60).items()})
 if not row['source']:
  out.update({'tag_'+k:v for k,v in tag_correlations(t,g,selected,tag,T).items()})
  veto=window_membership(t,t[tag],20000,200000)
  out.update({'veto_pair_'+k:v for k,v in correlations(t,g,u,psd,selected&~veto,T).items()})
 summary=dict(name=name,source=row['source'],index=row.get('index'),group=row['group'],T_s=float(T),records=len(t),good=int(good.sum()),selected=int(selected.sum()),tagged=int(tag.sum()),G_median=float(np.median(g[no_tag])),G_p90=float(np.quantile(g[no_tag],.9)),G60_median=float(np.median(np.sqrt(w['q60'][no_tag,0].astype(float)*w['q60'][no_tag,1]))),selected_u_mean=float(np.mean(u[selected])),selected_G_mean=float(np.mean(g[selected])))
 if not row['source']:summary.update(start_unix=row['start_unix'])
 np.savez_compressed(dest,**out);info.write_text(json.dumps(summary,indent=2));return summary

def main():
 inventory=json.loads((PREV/'inventory.json').read_text());rows=[]
 for r in inventory:
  group='A_early' if r['epoch'] in ['parking_1_run001','parking_1_mod_run004'] else 'A' if r['index']<95 else 'driving' if r['index']==95 else 'B'
  rows.append(dict(name=Path(r['file']).stem,cache=str(PREV/'cache'/(Path(r['file']).stem+'.npz')),source=False,index=r['index'],group=group,start_unix=r['start_unix']))
 for src in ['background','AmBe','Cf','Cs','Co60']:rows.append(dict(name=src,cache=str(REF/'cache'/('0.6_'+src+'.npz')),source=True,group=src))
 results=[]
 with concurrent.futures.ProcessPoolExecutor(3) as pool:
  for r in pool.map(process,rows):results.append(r);print(r['name'],r['records'],r['G_median'],flush=True)
 (OUT/'file_summary.json').write_text(json.dumps(results,indent=2))
 (OUT/'method.json').write_text(json.dumps(dict(observable='G220 = sqrt(Q220_CH0 * Q220_CH1), computed event-wise; both channel charges positive',gate='First 100 sample baseline; peak-aligned [-20,+200) ns, 220 ns total. Not the manuscript fixed 520 ns gate or its calibration.',position_proxy='u = 0.5 ln(Q0/Q1); delta_u = u_delayed - u_prompt. No conversion to cm.',pulse_shape='P = mean over two channels of (1-Q60/Q220); no particle-ID cut.',pair_selection='common good220, G220 in [2000,50000) ADC sample; same-record strong timed tag excluded for truck; source holdoff 2.08us',shifts_ns=SHIFTS,pair_windows_us=WINDOWS,tag='height >=300 ADC in CH2 or CH3 and within 100ns of main mean peak. Conditional observed tag, not full muon history.',tag_normalization='Isolated observed tags with no other observed strong tag within +/-4ms; endpoint data available to +52ms; all controls same anchors.',source_controls='0.6 AmBe/Cf and Cs/Co60; physical no-source background and shifted coincidences both subtracted',limitations=['G not calibrated in MeV or photoelectrons here.','Neither timing constants nor source similarity alone identify neutron capture, muon decay, or Bi-Po.','Selection thresholds are descriptive, not an optimized IBD selection.']),indent=2))
if __name__=='__main__':main()
