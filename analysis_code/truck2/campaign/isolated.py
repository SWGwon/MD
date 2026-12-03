"""Exploratory isolated-pair controls through the existing IBD PairEvaluator.

All channels use common first-100-sample DSP. Equal-shift subtraction is a
diagnostic, not an efficiency-corrected IBD result or official S04 bundle.
"""
import concurrent.futures,hashlib,json,sys
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from common import *
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.contracts import AnalysisConfig,Segment,TimeInterval,file_id,segment_id
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.background.core import pair_indices,finish_graph

DEST=OUT/'isolated';DEST.mkdir(exist_ok=True)
SHIFTS=[0,1000000,2000000,5000000,10000000]
PROFILES=[dict(name='common_isolated',dt_min=5000,post=200000,shower=False),dict(name='common_dt20us',dt_min=20000,post=200000,shower=False),dict(name='common_shower1ms',dt_min=5000,post=1000000,shower=True)]
BASECFG=AnalysisConfig.read_json(BASE/'analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json')
SIGNATURE=hashlib.sha256(Path(__file__).read_bytes()+BASECFG.model_dump_json().encode()).hexdigest()

def process(row):
 stem=Path(row['file']).stem;dest=DEST/(stem+'.json')
 if dest.exists():
  old=json.loads(dest.read_text())
  if old.get('code_sha256')==SIGNATURE:return old
 with np.load(OUT/'cache'/(stem+'.npz')) as z:w={k:z[k] for k in z.files}
 meta=json.loads((OUT/'cache'/(stem+'.json')).read_text());sha=meta['root_sha256']
 t=((w['ttt']-w['ttt'][0])*8).astype('i8');n=len(t);T=t[-1]*1e-9;cycle=int(row['tree_cycle'].split(';')[-1])
 seg=Segment(segment_id=segment_id(sha,'phys_tree',cycle,0,n),file_sha256=sha,file_id=file_id(sha),tree_cycle=cycle,entry_start=0,entry_stop=n,first_ttt=int(w['ttt'][0]),last_ttt=int(w['ttt'][-1]),elapsed_ns=int(t[-1]),boundary_reason='part_restart',good_intervals=(TimeInterval(start_ns=0,stop_ns=int(t[-1]),reason='observed recording span; hardware live time unknown'),))
 q=w['q60'].sum(axis=1).astype('f8');good=w['good'];bid=t//60000000000;nb=int(bid[-1])+1
 records=dict(entry_index=np.arange(n,dtype='i8'),local_ns=t,energy_status=np.where(good,0,1).astype('u1'),energy_value=q,main_pass=good,calibration_pass=np.ones(n,bool))
 selected=[];summary=[];hist={};edges=np.arange(5000,105000,5000)
 for profile in PROFILES:
  name=profile['name'];cfg=BASECFG.validated_replace(profile_name=name,dt_min_ns=profile['dt_min'],dt_max_ns=100000,prompt=BASECFG.prompt.validated_replace(low=4000),multiplicity=BASECFG.multiplicity.validated_replace(population='all_source_records',main_like_window=None),veto=BASECFG.veto.validated_replace(post_ns=profile['post']))
  tag=(w['height'][:,2:]>=30).any(axis=1)
  if profile['shower']:tag|=w['saturation']|(q>=100000)
  a=dict(records,tag=tag.astype('u1'));ev=PairEvaluator(a,seg,cfg);left,right=ev.context_margins();counts=np.zeros((nb,5),dtype='i8');dh=np.zeros((5,len(edges)-1),dtype='i8')
  for j,shift in enumerate(SHIFTS):
   p,d=pair_indices(t,cfg,shift);moved=t[d]-shift
   _,mask,_,_=ev.evaluate_indices(p,d,delayed_ns=moved if shift else None)
   blo=bid[p]*60000000000;bhi=np.minimum(blo+60000000000,int(t[-1])+1)
   covered=(bid[p]==bid[d])&(t[p]-left>=blo)&(moved+right<=bhi)
   if shift:covered&=(t[d]-cfg.veto.post_ns>=blo)&(t[d]+cfg.veto.pre_ns+1<=bhi)
   mask[~covered]|=2048;mask,_=finish_graph(mask,p,d,n,cfg);ok=mask==0;p=p[ok];d=d[ok];dt=t[d]-shift-t[p]
   counts[:,j]=np.bincount(bid[p],minlength=nb);dh[j]=np.histogram(dt,edges)[0]
   if name=='common_isolated':
    for pp,dd,dtval in zip(p,d,dt):selected.append(dict(file=row['file'],index=row['index'],file_sha256=sha,tree_cycle=cycle,shift_ns=shift,prompt_entry=int(pp),delayed_entry=int(dd),prompt_ttt=int(w['ttt'][pp]),delayed_ttt=int(w['ttt'][dd]),dt_ns=int(dtval),prompt_q=float(q[pp]),delayed_q=float(q[dd])))
  cc=counts.sum(axis=0);net=counts[:,0]-counts[:,1:].mean(axis=1)
  summary.append(dict(profile=name,on=int(cc[0]),off_total=int(cc[1:].sum()),off_mean=float(cc[1:].mean()),net=float(cc[0]-cc[1:].mean()),block_variance=float(nb*np.var(net,ddof=1)),config=cfg.model_dump(mode='json')))
  hist[name]=dh
 pq.write_table(pa.Table.from_pylist(selected),DEST/(stem+'.parquet'),compression='zstd')
 np.savez_compressed(DEST/(stem+'_hist.npz'),edges_ns=edges,**hist)
 result=dict(file=row['file'],index=row['index'],epoch=row['epoch'],elapsed_s=T,code_sha256=SIGNATURE,root_sha256=sha,profiles=summary,selected_rows=len(selected))
 dest.write_text(json.dumps(result));return result

def main():
 rows=inventory();results=[]
 with concurrent.futures.ProcessPoolExecutor(2) as pool:
  for r in pool.map(process,rows):results.append(r);print(r['index']+1,r['file'],flush=True)
 groups={'all_recorded':results,'A_mod005_stationary':[r for r in results if r['epoch']=='parking_1_mod_run005' and r['elapsed_s']>3500],'B_mod007':[r for r in results if r['epoch']=='parking_2_mod_run007'],'driving':[r for r in results if r['index']==95]}
 aggregate=[]
 for group,rr in groups.items():
  T=sum(r['elapsed_s'] for r in rr)
  for p in PROFILES:
   ss=[v for r in rr for v in r['profiles'] if v['profile']==p['name']];on=sum(v['on'] for v in ss);off=sum(v['off_total'] for v in ss)/4;se=np.sqrt(sum(v['block_variance'] for v in ss))
   aggregate.append(dict(group=group,profile=p['name'],files=len(rr),elapsed_s=T,on=on,off_mean=off,excess=on-off,stat_se=float(se),excess_hz=(on-off)/T,stat_se_hz=float(se/T)))
 writecsv(OUT/'isolated_pairs.csv',aggregate)
 (OUT/'isolated_results.json').write_text(json.dumps(dict(results=aggregate,profiles=PROFILES,shifts_ns=SHIFTS,notes=['Common waveform main and veto; different from previous native-veto wave_matched selection.','Existing IBD PairEvaluator and graph logic, all-record multiplicity ±200us, same 60s blocks and recorded-veto controls.','Equal-shift subtraction omits official S04 geometry/normalization corrections; exploratory correlated residual, not IBD or efficiency.','All retained baseline-profile on/off rows carry exact original SHA, tree cycle, entry and TTT.','All recording spans, including brief runs, are retained in campaign total; per-site full-run comparison is separate.']),indent=2))
 print(json.dumps(aggregate,indent=2))
if __name__=='__main__':main()
