import csv,datetime,json
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from analyze import *

METRICS=['clean_G50','clean_G90','tagged_G50','tagged_G90','clean_G50_after5min','clean_u50','tagged_u50','record_rate_hz','tagged_rate_hz','clean_P40_4000_8000']
KST=datetime.timezone(datetime.timedelta(hours=9))
def stamp(t):return datetime.datetime.fromtimestamp(t,KST).isoformat()
def weights(n,rng,length,rep=5000):
 starts=rng.integers(0,n,size=(rep,int(np.ceil(n/length))));idx=((starts[:,:,None]+np.arange(length))%n).reshape(rep,-1)[:,:n]
 return np.array([np.bincount(x,minlength=n) for x in idx])

def compare(a,b,seed=20261006):
 rng=np.random.default_rng(seed);ans={}
 ww={l:(weights(len(a),rng,l),weights(len(b),rng,l)) for l in [2,4]}
 for key in METRICS:
  aa=np.array([r['response'][key] for r in a]);bb=np.array([r['response'][key] for r in b]);unit='absolute difference' if key.endswith('u50') or 'P40' in key else 'percent change'
  f=(lambda x,y:y-x) if unit=='absolute difference' else (lambda x,y:100*(y/x-1))
  result=dict(reference_mean=float(aa.mean()),comparison_mean=float(bb.mean()),difference=float(f(aa.mean(),bb.mean())),unit=unit,reference_files=len(a),comparison_files=len(b))
  for l,(wa,wb) in ww.items():
   draws=f(wa@aa/len(a),wb@bb/len(b));result[f'circular_{l}h_95CI']=np.quantile(draws,[.025,.975])
  ans[key]=result
 return ans

def main():
 rr=json.loads((OUT/'inventory.json').read_text());inv=json.loads((OLD/'inventory.json').read_text());assert len(rr)==len(inv)
 groups={s:[r for r in rr if r['group']==s] for s in ['early','A','driving','B']};groups['all']=rr;groups['all_A']=groups['early']+groups['A']
 scope=dict(files=len(rr),records=sum(r['records'] for r in rr),observed_hours=sum(r['T_s'] for r in rr)/3600,start_KST=stamp(min(r['start_unix'] for r in rr)),end_KST=stamp(max(r['start_unix']+r['T_s'] for r in rr)),stationary_sites_observed=['A','B'],stationary_sites_planned=['A','B','C'],C_observed=False,planned_days_approx=14,more_days_planned_approx=7,snapshot_date='2026-10-06',all_config_hashes=sorted({r['metadata']['config_sha256'] for r in inv}),groups={s:dict(files=len(rows),records=sum(r['records'] for r in rows),hours=sum(r['T_s'] for r in rows)/3600) for s,rows in groups.items() if s!='all'})
 motion=groups['driving'][0];scope['motion']=dict(file=motion['file'],seconds=motion['T_s'],records=motion['records'],start_KST=stamp(motion['start_unix']),end_KST=stamp(motion['start_unix']+motion['T_s']),next_record_start_KST=stamp(groups['B'][0]['start_unix']),next_record_gap_s=groups['B'][0]['start_unix']-inv[motion['index']]['metadata']['acquisition_end_unix_time'],boundary_source='User identifies this approximately 10-minute file as motion. GPS boundary unavailable.')
 comps={'late_A_to_B':compare(groups['A'],groups['B']),'all_A_to_B':compare(groups['all_A'],groups['B']),'early_A_to_late_A':compare(groups['early'][:-1],groups['A']),'local_6h_before_after_move':compare(groups['A'][-6:],groups['B'][:6])}
 stats={};aggregates={};cutflows={}
 for name,rows in groups.items():
  T=sum(r['T_s'] for r in rows);zrows=[arrays(OUT/'cache'/(Path(r['file']).stem+'.npz')) for r in rows];stats[name]={}
  for profile,*_ in PROFILES:
   counts=np.concatenate([z[profile+'_counts'] for z in zrows]);tot=counts.sum(0);net=counts[:,0]-counts[:,1:].mean(1)
   var=sum(next(p['net_block_se']**2 for p in r['profiles'] if p['name']==profile) for r in rows)
   # Shared on/off source records are retained in a joint block covariance.
   cov=sum(len(z[profile+'_counts'])*np.cov(z[profile+'_counts'],rowvar=False,ddof=1) for z in zrows)
   contrast=np.r_[1,np.full(4,-.25)];assert np.isclose(contrast@cov@contrast,var)
   stats[name][profile]=dict(on=int(tot[0]),off_by_shift=tot[1:],off_mean=float(tot[1:].mean()),diagnostic_excess=float(net.sum()),joint_block_stat_SE=float(np.sqrt(var)),on_pairs_per_hour=float(tot[0]/T*3600),observed_hours=T/3600,interpretation='Selected IBD-like candidates, background dominated. Equal-shift diagnostic excess is NOT an IBD count.',joint_block_covariance=cov)
   aggregates[name+'__'+profile+'_2d']=sum(z[profile+'_2d'] for z in zrows);aggregates[name+'__'+profile+'_dt']=sum(z[profile+'_dt'] for z in zrows)
   cutflows[name+'__'+profile]=[dict(stage=s['stage'],count=sum(next(p for p in r['profiles'] if p['name']==profile)['cutflow'][k]['count'] for r in rows)) for k,s in enumerate(next(p for p in rows[0]['profiles'] if p['name']==profile)['cutflow'])]
  for k in ['clean_spectrum','tagged_spectrum']:aggregates[name+'__'+k]=sum(z[k] for z in zrows)
 np.savez_compressed(OUT/'aggregate.npz',**aggregates,G_edges=GE,broad_G_edges=GB,dt_edges_ns=DE,spectrum_edges=SE)
 for profile in ['gamma_like','broad']:
  tables=[pq.read_table(OUT/'cache'/(Path(r['file']).stem+'_'+profile+'.parquet')) for r in rr]
  table=pa.concat_tables(tables);pq.write_table(table,OUT/(profile+'_on_and_shifted_candidates.parquet'),compression='zstd')
  on=table.filter(pa.compute.equal(table['shift_ns'],0));pq.write_table(on,OUT/(profile+'_on_candidates.parquet'),compression='zstd')
  assert len(on)==stats['all'][profile]['on']
 save(OUT/'results.json',dict(scope=scope,response_comparisons=comps,candidates=stats,cutflows=cutflows,source_calibration=CAL,
  reference_IBD=dict(user_selected_rate_per_day=.6,at_initial_site_only=True,rough_14day_count_if_rate_and_efficiency_held=8.4,rough_current_recording_span_count_if_rate_and_efficiency_held=scope['observed_hours']/24*.6,note='These are scale illustrations, NOT a prediction for the present new G/PSD/isolation cuts. Their IBD efficiency is unmeasured.'),
  response_definition='Arithmetic mean of per-file charge quantiles; full roughly-hourly files only in main A/B comparison. 5000 circular moving-block bootstrap replicates, 2 and 4 files; site and date remain confounded. No a-priori equivalence margin.',
  limitations=['Only two stationary sites and 136 hours currently observed; planned third site / two weeks not yet demonstrated.', 'Natural-background charge spectra are response proxies, not an isolated detector-gain calibration.', 'No MeV mapping or measured IBD selection efficiency for these cuts.', 'Recorded-veto history is conditional on main trigger; hardware busy-time unknown.', 'Equal time-shift mean corrects deterministic edge coverage but not isolation/veto acceptance; correlated residual is not an IBD signal.']))
 with (OUT/'response_comparisons.csv').open('w',newline='',encoding='utf-8-sig') as f:
  writer=csv.writer(f);writer.writerow(['comparison','observable','change','unit','CI95_4h_low','CI95_4h_high'])
  for name,values in comps.items():
   for key,v in values.items():writer.writerow([name,key,v['difference'],v['unit'],*v['circular_4h_95CI']])
 print(json.dumps(dict(scope=scope,response=comps['late_A_to_B'],candidates=stats['all']),default=lambda v:v.tolist(),indent=2))

if __name__=='__main__':main()
