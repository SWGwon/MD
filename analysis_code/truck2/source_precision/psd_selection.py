import argparse,concurrent.futures,json,sys,time
from types import SimpleNamespace
import numpy as np
from common import *
from precision import DT,histblock,packblock
from autocorrelation import holdoff
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices
G_BINS=np.array([2000,4000,8000,16000.])
CAT=['LL','LH','HL','HH','HL_both','LH_both','direction']

def pvalues(w):
 with np.errstate(divide='ignore',invalid='ignore'):return 1-w['q40'].astype(float)/w['q220'].astype(float)

def train():
 w=read_source('Co60');g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]/1e9;good&=holdoff(t);p=pvalues(w);block=np.floor(t/(T/20*1e9)).astype(int);rows=[]
 for a,b in zip(G_BINS[:-1],G_BINS[1:]):
  sel=good&(g>=a)&(g<b)&(block%2==0);p0,p1=p[sel].T
  rows.append(dict(G_low=a,G_high=b,training_records=int(sel.sum()),mean95=float(np.quantile((p0+p1)/2,.95)),ch0_95=float(np.quantile(p0,.95)),ch1_95=float(np.quantile(p1,.95))))
 result=dict(definition='P40=1-Q40/Q220 per channel; Q40 is peak [-20,+20)ns, Q220 [-20,+200)ns. Primary high-tail flag: channel-mean P40 above Co60 training 95th percentile in G stratum.',training='Even-numbered 30s blocks of Co60; full source records in each bin, without truth-neutron labels. No truck data used to choose the thresholds.',validation='Odd Co60 blocks and independent Cs. Background content in Co60 makes this a gamma-dominated empirical threshold, not an exact gamma misidentification efficiency.',G_bins=G_BINS,thresholds=rows,source_sha256=sha(RAW/(SOURCES['Co60']+'.dat')))
 savejson(OUT/'PSD_THRESHOLDS.json',result)
 validation=[]
 for src in ['Co60','Cs','background','AmBe','Cf']:
  ww=read_source(src);gg,uu,gd=geometry(ww);tt=((ww['ttt']-ww['ttt'][0])*8).astype('i8');gd&=holdoff(tt)
  if src=='Co60':gd&=(np.floor(tt/((tt[-1]/20)))%2==1)
  flag,both,valid=flags(ww,gg,result)
  for a,b in zip(G_BINS[:-1],G_BINS[1:]):
   m=gd&valid&(gg>=a)&(gg<b);validation.append(dict(source=src,G_low=a,G_high=b,records=int(m.sum()),mean_high_fraction=float(flag[m].mean()),both_high_fraction=float(both[m].mean()),scope='Held-out odd blocks' if src=='Co60' else 'Independent full run; singles, not truth-labelled particles'))
 savejson(OUT/'PSD_VALIDATION.json',validation)

def flags(w,g,cal):
 p=pvalues(w);n=len(g);flag=np.zeros(n,bool);both=np.zeros(n,bool);valid=np.zeros(n,bool)
 for r in cal['thresholds']:
  m=(g>=r['G_low'])&(g<r['G_high']);valid|=m;flag[m]=p[m].mean(1)>r['mean95'];both[m]=(p[m,0]>r['ch0_95'])&(p[m,1]>r['ch1_95'])
 return flag,both,valid

def process(row):
 name=row['name'];dest=OUT/'cache'/('psd_'+name+'.npz');jp=dest.with_suffix('.json')
 if dest.exists() and jp.exists():
  with np.load(dest) as existing:
   if 'direction_close_u' in existing.files:return json.loads(jp.read_text())
 w=load(row['path'])
 if not row['source']:
  extra=OUT/'cache'/('wave_'+name+'.npz')
  if not extra.exists():raise FileNotFoundError(extra)
  w.update(load(extra))
 cal=json.loads((OUT/'PSD_THRESHOLDS.json').read_text());g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]/1e9;flag,both,valid=flags(w,g,cal)
 good&=valid&~strong_tag(w)
 if row['source']:good&=holdoff(t)
 ids=np.flatnonzero(good);tt=t[ids];F=flag[ids];B=both[ids];U=u[ids];G=g[ids]
 nb=20 if row['source'] else max(2,int(np.ceil(T/60)));bn=int(np.ceil(T/nb*1e9));bid=tt//bn;anchor=tt-bid*bn>=60000000;out={'exposure_s':T-.06*nb,'T_s':T,'selected_records':len(ids),'DT_edges':DT};blocks={}
 p,d=pair_indices(tt,SimpleNamespace(dt_min_ns=2080,dt_max_ns=2000000));ok=anchor[d]&(bid[p]==bid[d]);p=p[ok];d=d[ok];dt=(tt[d]-tt[p])*.001;cat=2*F[p].astype(int)+F[d].astype(int)
 for k,label in enumerate(CAT[:4]):
  m=cat==k;h=histblock(bid[d[m]],dt[m],DT,nb);blocks[label]=h;packblock(out,label,h)
 for label,m in [('HL_both',B[p]&~F[d]),('LH_both',~F[p]&B[d])]:
  h=histblock(bid[d[m]],dt[m],DT,nb);blocks[label]=h;packblock(out,label,h)
 packblock(out,'direction',blocks['HL']-blocks['LH'])
 packblock(out,'direction_both',blocks['HL_both']-blocks['LH_both'])
 close=abs(U[d]-U[p])<.2
 ch=histblock(bid[d[close&(cat==2)]],dt[close&(cat==2)],DT,nb)
 cr=histblock(bid[d[close&(cat==1)]],dt[close&(cat==1)],DT,nb)
 packblock(out,'direction_close_u',ch-cr)
 # Predefined time windows; local equal-density subtraction is reported as a
 # fast excess, with residual slow activity explicitly retained in the model.
 weights={}
 for label,lo,hi in [('fast',2.08,30),('slow',100,1000)]:
  v=((DT[:-1]>=lo)&(DT[1:]<=hi)).astype(float);off=((DT[:-1]>=1000)&(DT[1:]<=2000)).astype(float);weights[label]=v-(hi-lo)/1000*off
 for label,h in blocks.items():
  counts=np.column_stack([h@v for v in weights.values()]);packblock(out,label+'_windows',counts)
 np.savez_compressed(dest,**out)
 info=dict(name=name,group=row['group'],source=row['source'],records=len(t),selected=len(ids),exposure_s=float(out['exposure_s']),mean_high_fraction=float(F.mean()),both_high_fraction=float(B.mean()))
 savejson(jp,info);print(name,'PSD selected',len(ids),flush=True);return info

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--train',action='store_true');parser.add_argument('--available',action='store_true');args=parser.parse_args()
 if args.train:train();return
 if not (OUT/'PSD_THRESHOLDS.json').exists():raise FileNotFoundError('Train source-only thresholds first')
 inv=json.loads((TRUCK/'inventory.json').read_text());rows=[]
 for r in inv:
  name=Path(r['path']).stem
  if args.available and not (OUT/'cache'/('wave_'+name+'.npz')).exists():continue
  i=r['index'];rows.append(dict(name=name,path=TRUCK/'cache'/(name+'.npz'),source=False,group='early' if i<49 else 'A' if i<95 else 'driving' if i==95 else 'B'))
 rows +=[dict(name=s,path=OUT/'cache'/(s+'.npz'),source=True,group=s) for s in SOURCES]
 with concurrent.futures.ProcessPoolExecutor(3) as p:rr=list(p.map(process,rows))
 savejson(OUT/'psd_inventory.json',rr);agg={}
 for group in ['early','A','B','driving','all_truck',*SOURCES]:
  zrows=[r for r in rr if (not r['source'] if group=='all_truck' else r['group']==group)];h={}
  for r in zrows:
   z=load(OUT/'cache'/('psd_'+r['name']+'.npz'))
   for k,v in z.items():
    if k.endswith('_edges'):continue
    h[k]=h.get(k,0)+v
  agg.update({group+'__'+k:v for k,v in h.items()})
 np.savez_compressed(OUT/'psd_aggregate.npz',**agg,DT_edges=DT)

if __name__=='__main__':main()
