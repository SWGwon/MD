"""Interim mobile-operation and IBD-like candidate analysis; no MeV calibration.

Uses immutable waveform caches and the existing IBD pair evaluator. All cuts are
fixed here before inspecting these results. Shift subtraction is diagnostic;
its isolation/veto acceptance is NOT a validated IBD background prediction.
"""
from pathlib import Path
import argparse, concurrent.futures, hashlib, json, sys
from types import SimpleNamespace
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

BASE=Path('/home/sgwon/MD')
CODE=BASE/'analysis_code/truck2/kps'
OUT=BASE/'results/truck2/20261006_kps'
OLD=BASE/'results/truck2/20261006_campaign'
SRC=BASE/'results/truck2/20261006_source_precision'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.contracts import AnalysisConfig,Segment,TimeInterval,file_id,segment_id,CutFlag
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.background.core import pair_indices,finish_graph

SHIFTS=np.array([0,1000000,2000000,5000000,10000000],dtype='i8')
GE=np.linspace(2000,16000,29)
GB=np.linspace(2000,50000,49)
DE=np.linspace(5000,100000,20)
SE=np.geomspace(500,150000,101)
CAL=json.loads((SRC/'PSD_THRESHOLDS.json').read_text())
BASECFG=AnalysisConfig.read_json(BASE/'analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json')
PROFILES=[('broad',2000,50000,False,200000),('gamma_like',2000,16000,True,200000),('gamma_like_1ms',2000,16000,True,1000000)]
SIGNATURE=hashlib.sha256(Path(__file__).read_bytes()+(SRC/'PSD_THRESHOLDS.json').read_bytes()+BASECFG.model_dump_json().encode()+(BASE/'analysis_code/IBD/src/ibd_analysis/selection/pairs.py').read_bytes()+(BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py').read_bytes()).hexdigest()

def save(path,obj):
 path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,default=lambda v:v.tolist() if isinstance(v,np.ndarray) else v.item() if isinstance(v,np.generic) else str(v)))

def arrays(path):
 with np.load(path) as z:return {k:z[k] for k in z.files}

def getdata(row):
 stem=Path(row['path']).stem
 w=arrays(OLD/'cache'/(stem+'.npz'));w.update(arrays(SRC/'cache'/('wave_'+stem+'.npz')))
 q=w['q220'].astype(float);g=np.sqrt(np.maximum(q[:,0],0)*np.maximum(q[:,1],0));good=w['good220']&(q>0).all(1)
 with np.errstate(divide='ignore',invalid='ignore'):psd=(1-w['q40'].astype(float)/q).mean(1);u=.5*np.log(q[:,0]/q[:,1])
 low=np.zeros(len(g),bool)
 for r in CAL['thresholds']:
  m=(g>=r['G_low'])&(g<r['G_high']);low[m]=psd[m]<=r['mean95']
 strong=((w['height'][:,2:]>=300)&(abs(w['peak'][:,2:].astype(float)-w['peak'][:,:2].mean(1)[:,None])<=50)).any(1)
 return w,g,good,psd,u,low,strong

def config(profile):
 name,lo,hi,psd,post=profile
 cfg=BASECFG.validated_replace(profile_name='G220_'+name,dt_min_ns=5000,dt_max_ns=100000,
  prompt=BASECFG.prompt.validated_replace(low=lo,high=hi),delayed=BASECFG.delayed.validated_replace(low=lo,high=hi),
  multiplicity=BASECFG.multiplicity.validated_replace(population='all_source_records',main_like_window=None),
  veto=BASECFG.veto.validated_replace(post_ns=post),
  notes=('energy_value holds geometric mean G220 in ADC_sample, never summed charge or MeV.',
         'Gamma-like profile adds source-fixed mean-P40 cut to main_pass. External PSD rule is authoritative; psd_enabled remains false in generic evaluator.',
         'Recorded tag is CH2 OR CH3 peak >=30 ADC, not a complete external-muon history.'))
 # The repository's complete AnalysisConfig hard-codes a 60 ns DSP contract.
 # Reuse ONLY its pair evaluator via this explicit adapter; do not publish a
 # false official configuration claiming the input charge came from that DSP.
 definition=cfg.model_dump(mode='json');definition.pop('dsp');definition.pop('schema_version')
 definition['adapter']='Existing pair evaluator only; not an official end-to-end AnalysisConfig bundle'
 definition['external_dsp']=dict(gate_start_ns=-20,gate_stop_ns=200,baseline_samples=100,charge='sqrt(Q_CH0*Q_CH1)',unit='ADC_sample')
 adapted=SimpleNamespace(**{k:getattr(cfg,k) for k in type(cfg).model_fields if k not in ['dsp','schema_version']})
 adapted.model_dump=lambda **kwargs:definition
 return adapted

def process(row):
 stem=Path(row['path']).stem;dest=OUT/'cache'/stem
 if dest.with_suffix('.json').exists():
  old=json.loads(dest.with_suffix('.json').read_text())
  if old.get('signature')==SIGNATURE:return old
 raw=Path(row['path']);assert raw.stat().st_size==row['bytes'] and raw.stat().st_mtime_ns==row['mtime_ns']
 w,g,good,psd,u,low,strong=getdata(row);n=len(g);t=((w['ttt']-w['ttt'][0])*8).astype('i8');T=t[-1]/1e9
 meta=json.loads((OLD/'cache'/(stem+'.json')).read_text());sha=meta['root_sha256'];cycle=int(row['tree_cycle'].split(';')[-1])
 seg=Segment(segment_id=segment_id(sha,'phys_tree',cycle,0,n),file_sha256=sha,file_id=file_id(sha),tree_cycle=cycle,entry_start=0,entry_stop=n,first_ttt=int(w['ttt'][0]),last_ttt=int(w['ttt'][-1]),elapsed_ns=int(t[-1]),boundary_reason='part_restart',good_intervals=(TimeInterval(start_ns=0,stop_ns=int(t[-1]),reason='observed file span; DAQ busy time unknown'),))
 tag=(w['height'][:,2:]>=30).any(1)
 records=dict(entry_index=np.arange(n,dtype='i8'),local_ns=t,energy_status=np.where(good,0,1).astype('u1'),energy_value=g,main_pass=good,calibration_pass=np.ones(n,bool),tag=tag.astype('u1'))
 response={};hist={}
 for name,m in [('clean',good&~strong),('tagged',good&strong)]:
  qq=np.quantile(g[m],[.1,.5,.9]);response.update({name+'_G'+str(k):float(v) for k,v in zip([10,50,90],qq)})
  response[name+'_records']=int(m.sum());hist[name+'_spectrum']=np.histogram(g[m],SE)[0]
  response[name+'_u50']=float(np.median(u[m]))
  for a,b in [(2000,4000),(4000,8000),(8000,16000)]:
   mm=m&(g>=a)&(g<b);response[f'{name}_P40_{a}_{b}']=float(np.mean(psd[mm]))
 response['record_rate_hz']=n/T;response['tagged_rate_hz']=strong.sum()/T
 response['saturation_fraction']=float(w['saturation'].mean())
 # Run-age sensitivity exposes warm-up without discarding data in the primary analysis.
 for nm,mm in [('first5min',t<300e9),('after5min',t>=300e9)]:
  m=good&~strong&mm
  response['clean_G50_'+nm]=float(np.median(g[m])) if m.any() else None
 bid=t//60000000000;nb=int(bid[-1])+1;counts=[];selected={};summaries=[]
 for profile in PROFILES:
  name,lo,hi,require_low,post=profile;cfg=config(profile);a=dict(records,main_pass=good&(low if require_low else True));ev=PairEvaluator(a,seg,cfg)
  left,right=ev.context_margins();cc=np.zeros((nb,5),dtype='i8');h2=np.zeros((5,len(GE if require_low else GB)-1,len(GE if require_low else GB)-1),dtype='i8');dh=np.zeros((5,len(DE)-1),dtype='i8');flow=None
  for j,shift in enumerate(SHIFTS):
   p,d=pair_indices(t,cfg,int(shift));moved=t[d]-shift
   _,mask,_,_=ev.evaluate_indices(p,d,delayed_ns=moved if shift else None)
   # Exactly the same prompt core is used in every shift. This removes the
   # deterministic file/block-edge difference (not the veto/isolation bias).
   blo=bid[p]*60000000000;bhi=np.minimum(blo+60000000000,int(t[-1]))
   covered=(bid[p]==bid[d])&(t[p]>=blo+max(left,post))&(t[p]+int(SHIFTS.max())+cfg.dt_max_ns+right<=bhi)
   mask[~covered]|=int(CutFlag.CONTEXT_TRUNCATED)
   mask,_=finish_graph(mask,p,d,n,cfg)
   if j==0:
    alive=np.ones(len(mask),bool);flow=[dict(stage='time_window_pairs',count=int(len(mask)))]
    for bit in CutFlag:
     alive&=(mask&int(bit))==0;flow.append(dict(stage=bit.name,count=int(alive.sum())))
   keep=mask==0;p=p[keep];d=d[keep];dt=t[d]-shift-t[p]
   cc[:,j]=np.bincount(bid[p],minlength=nb);edges=GE if require_low else GB
   h2[j]=np.histogram2d(g[p],g[d],bins=(edges,edges))[0].astype('i8');dh[j]=np.histogram(dt,DE)[0]
   if name in ['gamma_like','broad']:
    selected[name,j]=dict(prompt_entry=p,delayed_entry=d,prompt_ttt=w['ttt'][p],delayed_ttt=w['ttt'][d],dt_ns=dt,prompt_G=g[p],delayed_G=g[d],prompt_P40=psd[p],delayed_P40=psd[d],delta_u=u[d]-u[p],shift_ns=np.full(len(p),shift,dtype='i8'))
  hist[name+'_counts']=cc;hist[name+'_2d']=h2;hist[name+'_dt']=dh
  net=cc[:,0]-cc[:,1:].mean(1)
  summaries.append(dict(name=name,counts=cc.sum(0),net=float(net.sum()),net_block_se=float(np.sqrt(nb*np.var(net,ddof=1))),cutflow=flow,config=cfg.model_dump(mode='json')))
 for name in ['gamma_like','broad']:
  data={k:np.concatenate([selected[name,j][k] for j in range(5)]) for k in selected[name,0]}
  data.update(file=np.full(len(data['dt_ns']),row['file']),file_sha256=np.full(len(data['dt_ns']),sha),tree_cycle=np.full(len(data['dt_ns']),cycle))
  pq.write_table(pa.table(data),OUT/'cache'/(stem+'_'+name+'.parquet'),compression='zstd')
 np.savez_compressed(dest.with_suffix('.npz'),**hist,G_edges=GE,broad_G_edges=GB,dt_edges_ns=DE,spectrum_edges=SE)
 result=dict(file=row['file'],index=row['index'],site=row['site'],epoch=row['epoch'],group=('early' if row['index']<49 else 'A' if row['index']<95 else 'driving' if row['index']==95 else 'B'),start_unix=row['start_unix'],T_s=T,records=n,signature=SIGNATURE,root_sha256=sha,response=response,profiles=summaries)
 save(dest.with_suffix('.json'),result);print(row['index'],row['file'],[s['counts'][0] for s in summaries],flush=True);return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--limit',type=int);args=p.parse_args();OUT.mkdir(exist_ok=True);(OUT/'cache').mkdir(exist_ok=True)
 inv=json.loads((OLD/'inventory.json').read_text());raw=set(BASE.joinpath('data/truck2').rglob('*_prod.root'));known={Path(r['path']) for r in inv}
 # Fail loudly on added data instead of silently reporting a stale full campaign.
 if raw!=known:raise RuntimeError(f'Inventory refresh required: new={len(raw-known)}, missing={len(known-raw)}. See README update protocol.')
 rows=inv[:args.limit] if args.limit else inv
 save(OUT/'analysis_definition.json',dict(signature=SIGNATURE,charge='sqrt(Q220_CH0 * Q220_CH1), ADC_sample; baseline first 100 samples; gates peak[-20,+200)ns',primary_profile='gamma_like',profiles=[config(p).model_dump(mode='json') for p in PROFILES],external_PSD_calibration=CAL,shifts_ns=SHIFTS,shift_normalization='Equal mean, common prompt-core geometry. No calibrated veto/isolation acceptance correction; diagnostic only.',planned_scope='User target: approximately 2 weeks at 3 sites; one further week planned, not yet present.'))
 with concurrent.futures.ProcessPoolExecutor(2) as pool:results=list(pool.map(process,rows))
 save(OUT/('inventory_partial.json' if args.limit else 'inventory.json'),results)

if __name__=='__main__':main()
