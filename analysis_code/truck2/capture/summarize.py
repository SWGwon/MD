import csv,datetime,json
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from common import *
from selection import DT,G2,PROFILES

def covariance(blocks):return len(blocks)*np.cov(blocks,rowvar=False,ddof=1)

def main():
 rr=json.loads((OUT/'field_selection_inventory.json').read_text());ss=json.loads((OUT/'source_selection_inventory.json').read_text());inv=json.loads((OUT/'inventory.json').read_text());assert {r['file'] for r in rr}=={r['file'] for r in inv}
 groups={'field':rr}
 for group in sorted({r['group'] for r in rr}):groups[group]=[r for r in rr if r['group']==group]
 groups.update({r['name']:[r] for r in ss});agg={};results={}
 fast=((DT[:-1]>=2.08)&(DT[1:]<=30)).astype(float);wide=((DT[:-1]>=2.08)&(DT[1:]<=100)).astype(float);near=((DT[:-1]>=100)&(DT[1:]<=379.2)).astype(float)
 fast_net=fast-.1*near;wide_net=wide-(100-2.08)/279.2*near
 for group,rows in groups.items():
  E=sum(r['exposure_s'] for r in rows);results[group]={};agg[group+'__exposure_s']=E
  for profile in PROFILES:
   h2={k:0 for k in ['on','near','far','wide']};dt=np.zeros(len(DT)-1);cov=np.zeros((len(dt),len(dt)));count=np.zeros(4);ccov=np.zeros((4,4))
   for r in rows:
    z=arrays(OUT/'cache'/('selection_'+r['name']+'.npz'))
    for k in h2:h2[k]=h2[k]+z[profile+'_G2_'+k]
    dt+=z[profile+'_dt_blocks'].sum(0);cov+=covariance(z[profile+'_dt_blocks']);count+=z[profile+'_counts_blocks'].sum(0);ccov+=covariance(z[profile+'_counts_blocks'])
   for k,v in h2.items():agg[group+'__'+profile+'_G2_'+k]=v
   agg[group+'__'+profile+'_dt']=dt;agg[group+'__'+profile+'_dt_cov']=cov;agg[group+'__'+profile+'_counts']=count;agg[group+'__'+profile+'_counts_cov']=ccov
   v=np.array([1,-.1,0,0]);assert np.isclose(v@count,fast_net@dt)
   results[group][profile]=dict(observation_s=E,on_fast=int(count[0]),near_raw=int(count[1]),near_scaled=float(.1*count[1]),net_fast=float(v@count),net_fast_SE=float(np.sqrt(max(v@ccov@v,0))),net_fast_Hz=float(v@count/E),net_fast_SE_Hz=float(np.sqrt(max(v@ccov@v,0))/E),wide_on=int(count[3]),far_scaled=float(count[2]*.02792))
 # Source-free background subtraction only for source runs, never the truck.
 for group in [r['name'] for r in ss if r['name']!='background']:
  for profile in PROFILES:
   r=results[group][profile];b=results['background'][profile];r['background_subtracted_net_fast_Hz']=r['net_fast_Hz']-b['net_fast_Hz'];r['background_subtracted_SE_Hz']=float(np.hypot(r['net_fast_SE_Hz'],b['net_fast_SE_Hz']))
   k=group+'__'+profile;e=agg[group+'__exposure_s'];be=agg['background__exposure_s'];y=agg[k+'_dt']/e-agg['background__'+profile+'_dt']/be;cv=agg[k+'_dt_cov']/e**2+agg['background__'+profile+'_dt_cov']/be**2
   a=fast_net@y;den=wide_net@y;gradient=(fast_net*den-wide_net*a)/den**2
   r['fast_fraction_of_2p08_to_100us']=float(a/den) if den>0 else None;r['fast_fraction_SE']=float(np.sqrt(max(gradient@cv@gradient,0))) if den>0 else None
 model=arrays(OUT/'CAPTURE_MODEL.npz');accepted=model['accepted'];validation={}
 for name,indices in [('Cf',np.arange(1,20,2)),('AmBe',np.arange(20))]:
  h=model['raw_'+name][indices];n=h[:,0]-h[:,1:].mean(1);E=model['duration_'+name][indices].sum();b=model['raw_background'][1::2];bn=b[:,0]-b[:,1:].mean(1);BE=model['duration_background'][1::2].sum();s=n.sum(0)/E-bn.sum(0)/BE
  validation[name]=dict(retained_signed_excess_fraction=float(s[accepted].sum()/s.sum()),unselected_signed_excess_Hz=float(s.sum()),selected_signed_excess_Hz=float(s[accepted].sum()),scope='Independent high-tail-tagged unique delayed source reference; not IBD efficiency')
 np.savez_compressed(OUT/'aggregate.npz',**agg,DT_edges=DT,G_edges=G2)
 tz=datetime.timezone(datetime.timedelta(hours=9));stamp=lambda t:datetime.datetime.fromtimestamp(t,tz).isoformat()
 scope=dict(files=len(inv),new_files=sum(not r['reused'] for r in inv),records=sum(r['entries'] for r in inv),recorded_hours=sum(r['elapsed_s'] for r in inv)/3600,start_KST=stamp(min(r['start_unix'] for r in inv)),end_KST=stamp(max(r['start_unix']+r['elapsed_s'] for r in inv)),groups={g:dict(files=sum(r['group']==g for r in inv),hours=sum(r['elapsed_s'] for r in inv if r['group']==g)/3600) for g in sorted({r['group'] for r in inv})},config_hashes=sorted({r['metadata']['config_sha256'] for r in inv}),source_records=sum(r['records'] for r in ss),source_validation='Cf, Co60 and background: held-out odd 30s blocks; other sources: full runs. Training uses separate even blocks.',extra_files_since_snapshot=sorted(p.name for p in (BASE/'data/truck2').glob('*.root') if p.name not in {r['file'] for r in inv}))
 save(OUT/'results.json',dict(scope=scope,profiles=results,capture_reference_validation=validation,selection=json.loads((OUT/'CAPTURE_SELECTION.json').read_text()),notes=['Capture score depends on delayed G and PSD only, not dt or prompt G.', 'Primary figures use gamma_capture: no all-record isolation; false near-sideband source residual appears with isolation (Co60). Isolated counts and raw histograms are diagnostic only.', 'Near 100–379.2us time sideband may contain slow correlated field events; residual is capture-sensitive, not a pure neutron or IBD count.', 'Uncertainties are joint per-file block fluctuations conditional on fixed source training. Training and transport systematics not included.', 'DAQ short-time acceptance and neutron moderation prevent equating an arbitrary single-exponential slope with a measured Gd capture lifetime.']))
 for profile in ['gamma_capture','gamma_capture_isolated']:
  table=pa.concat_tables([pq.read_table(OUT/'cache'/('candidates_'+r['name']+'_'+profile+'.parquet')) for r in rr]);assert len(table)==results['field'][profile]['on_fast'];pq.write_table(table,OUT/(profile+'_candidates.parquet'),compression='zstd')
 with (OUT/'rates.csv').open('w',newline='',encoding='utf-8-sig') as f:
  writer=csv.writer(f);writer.writerow(['group','selection','on_fast','near_scaled','net_fast_Hz','stat_SE_Hz','source_minus_background_Hz','source_minus_background_SE_Hz'])
  for group,profiles in results.items():
   for label,r in profiles.items():writer.writerow([group,label,r['on_fast'],r['near_scaled'],r['net_fast_Hz'],r['net_fast_SE_Hz'],r.get('background_subtracted_net_fast_Hz'),r.get('background_subtracted_SE_Hz')])
 print(json.dumps(dict(scope=scope,source_reference_validation=validation,main={g:r['gamma_capture'] for g,r in results.items()}),indent=2))

if __name__=='__main__':main()
