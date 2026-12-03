"""Independent geometric-charge, pair-enumeration and tagged-window checks."""
import hashlib,json
from pathlib import Path
import numpy as np
from analyze import BASE,PREV,OUT,REF,DT,WINDOWS,features,correlations,tag_correlations

def main():
 inv=json.loads((PREV/'inventory.json').read_text());checks=[]
 for ix in [0,63,95,96,137]:
  row=inv[ix];name=Path(row['file']).stem
  with np.load(PREV/'cache'/(name+'.npz')) as zz:w={k:zz[k] for k in ['ttt','q60','q220','good220','height','peak']}
  # A short complete slice keeps the exhaustive independent scan small.
  sel=((w['ttt']-w['ttt'][0])*8)<5000000000;w={k:v[sel] for k,v in w.items()};t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]*1e-9;g,u,psd,good=features(w)
  for j in np.flatnonzero(good)[::max(1,int(good.sum())//50)]:
   a,b=map(float,w['q220'][j]);assert abs(g[j]-(a*b)**.5)<1e-9;assert abs(u[j]-.5*np.log(a/b))<1e-12
  pk=w['peak'].astype(float);tag=((w['height'][:,2:]>=300)&(abs(pk[:,2:]-pk[:,:2].mean(1)[:,None])<=50)).any(1);m=good&~tag&(g>=2000)&(g<50000)
  got=correlations(t,g,u,psd,m,T);tt=t[m];gg=g[m];uu=u[m];nb=2;bn=int(np.ceil(T/nb*1e9));allcounts=[];h=[]
  for shift in [0,5000000,10000000,20000000,50000000]:
   times=[];count=np.zeros(6)
   for i,ti in enumerate(tt):
    for j,tj in enumerate(tt):
     dt=(int(tj)-int(ti)-shift)*.001
     if i==j or not 5<=dt<2000:continue
     block=int(ti)//bn
     if int(tj)//bn!=block or not ti<(block+1)*bn-52000000 or not ti<int(T*1e9)-52000000:continue
     times.append(dt)
     for k,(lo,hi) in enumerate(WINDOWS.values()):
      if lo<=dt<hi:count[k]+=1;count[k+3]+=abs(uu[j]-uu[i])<.2
   allcounts.append(count);h.append(np.histogram(times,DT)[0])
  assert np.array_equal(got['counts_on'],allcounts[0]);assert np.array_equal(got['counts_off'],np.mean(allcounts[1:],axis=0));assert np.array_equal(got['dt_on'],h[0]);assert np.array_equal(got['dt_off'],np.mean(h[1:],axis=0))
  th=tag_correlations(t,g,m,tag,T);tags=t[tag];tags=np.array([tm for tm in tags if tm>2000000 and tm<int(T*1e9)-52000000 and np.sum(abs(tags-tm)<=4000000)==1]);assert len(tags)==th['tags']
  events=t[m];evg=g[m];thist=[];mult=[]
  for shift in [0,5000000,10000000,20000000,50000000,-1]:
   times=[];mi=[]
   for tm in tags:
    delay=(events-tm-(0 if shift==-1 else shift))*.001
    if shift==-1:delay=-delay;delay=delay[(delay>5)&(delay<=1000)]
    else:delay=delay[(delay>=5)&(delay<2000)]
    times.extend(delay);mi.append(np.sum((delay>=5)&(delay<200)))
   thist.append(np.histogram(times,DT)[0]);mult.append(np.bincount(np.minimum(mi,6),minlength=7))
  assert np.array_equal(th['dt_on'],thist[0]);assert np.array_equal(th['dt_off'],np.mean(thist[1:5],axis=0));assert np.array_equal(th['dt_pre'],thist[5]);assert np.array_equal(th['multiplicity'],mult)
  checks.append(dict(file=row['file'],records=len(t),ordered_pair_and_shift_parity=True,tagged_pre_on_shift_and_multiplicity_parity=True,geometric_eventwise_definition=True));print(row['file'],'passed',flush=True)
 # Conservation of source covariance, integrated-window statistics and tag counts.
 rows=json.loads((OUT/'file_summary.json').read_text());verified=0
 for r in rows:
  with np.load(OUT/'per_file'/(r['name']+'.npz')) as z:
   assert abs(float(z['pair_dt_on'].sum())-float(z['pair_dt_off'].sum()+z['pair_dt_net'].sum()))<1e-7
   for i,win in enumerate(WINDOWS):
    lo,hi=WINDOWS[win];m=(DT[:-1]>=lo)&(DT[1:]<=hi)
    assert np.isclose(z['pair_dt_net'][m].sum(),z['pair_counts_net'][i])
    assert np.isclose(z['pair_'+win+'_gdelayed_net'].sum(),z['pair_counts_net'][i])
   if not r['source']:
    assert np.all(z['tag_multiplicity'].sum(1)==z['tag_tags'])
   verified+=1
 report=dict(status='passed',all_per_file_conservation_checks=verified,independent_checks=checks,source_cache_provenance='Previous campaign verification.json fully verified three neutron/background RAW hashes and distributed waveforms; current run reads those same feature files.',full_previous_verification_sha256=hashlib.sha256((PREV/'verification.json').read_bytes()).hexdigest(),limitations='Implementation validation, not identification of a nuclear process or calibration transfer.')
 (OUT/'verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()
