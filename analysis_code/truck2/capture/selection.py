"""Apply source-fixed roles to field and independent source validation data.

The first four profiles count all ordered pairs. An explicit final profile
additionally uses all-record isolation and simultaneous shared-event rejection.
Near sideband residuals remain capture-sensitive diagnostics, not IBD counts.
"""
import argparse,concurrent.futures,json,sys,time
from types import SimpleNamespace
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from common import *
from calibrate import gamma_flags,capture_score,holdoff
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.background.core import pair_indices,finish_graph
from ibd_analysis.selection.veto import window_membership
DT=np.unique(np.r_[2.08,np.arange(3,31),np.arange(35,105,5),np.arange(125,525,25),np.arange(550,2050,50),379.2])
G2=np.arange(2000,50001,2000.)
PROFILES=['time_only','gamma_gamma','gamma_capture','high_capture','gamma_capture_isolated']
CFG=SimpleNamespace(dt_min_ns=2080,dt_max_ns=2000000,multiplicity=SimpleNamespace(shared_event_policy='reject'))
CAL=json.loads((OUT/'GAMMA_PSD.json').read_text());MODEL=arrays(OUT/'CAPTURE_MODEL.npz')
SIGNATURE=sha(Path(__file__))+sha(OUT/'GAMMA_PSD.json')+sha(OUT/'CAPTURE_MODEL.npz')+sha(BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py')

def source_rows():
 names={'background':'without_PE_background_run001','Cs':'without_PE_Cs137_10min_run002','Ba133':'without_PE_Ba133_10min_run006','Co60':'without_PE_Co60_10min_run007','AmBe':'without_PE_AmBe_10min_run008','Cf':'without_PE_Cf_10min_run009'}
 return [dict(name=k,source=True,file=v+'.dat',path=str(BASE/'data/container_a/0.6GdLS'/(v+'.dat')),fold=1 if k in ['Cf','Co60','background'] else None,group=k) for k,v in names.items()]

def process(row):
 name=row.get('name',Path(row['file']).stem);dest=OUT/'cache'/('selection_'+name);jp=dest.with_suffix('.json')
 if jp.exists() and json.loads(jp.read_text()).get('signature')==SIGNATURE:return json.loads(jp.read_text())
 is_source=row.get('source',False);w=load(row);t,g,psd,u,good=features(w);n=len(t);T=t[-1]/1e9
 population=holdoff(t) if is_source else np.ones(n,bool);good&=population;gamma,high=gamma_flags(w,g,CAL);score=capture_score(g,psd,MODEL);capt=gamma&(score>=float(MODEL['threshold']))
 tag=(w['height'][:,2:]>=30).any(1) if not is_source else np.zeros(n,bool)
 veto=window_membership(t,t[tag],20000,200000)
 good&=(g>=2000)&(g<50000)&~veto
 block_ns=30000000000 if is_source else 60000000000;bid=t//block_ns;nb=int(bid[-1])+1
 durations=np.maximum(0,np.minimum((np.arange(nb)+1)*block_ns,t[-1])-np.arange(nb)*block_ns-2400000)/1e9
 include=np.ones(nb,bool)
 if is_source and row['fold'] is not None:include=(np.arange(nb)%2==row['fold'])
 E=durations[include].sum();prefix=np.r_[0,np.cumsum(population,dtype='i8')]
 p,d=pair_indices(t,CFG);blo=bid[p]*block_ns;bhi=np.minimum(blo+block_ns,t[-1]);keep=(bid[p]==bid[d])&include[bid[p]]&(t[p]>=blo+200000)&(t[p]+2200000<=bhi)&good[p]&good[d]
 p=p[keep];d=d[keep];delta=(t[d]-t[p])*.001;bb=bid[p]
 iso=(prefix[np.searchsorted(t,t[d]+200000)]-prefix[np.searchsorted(t,t[p]-200000)]-2)==0
 masks=dict(time_only=np.ones(len(p),bool),gamma_gamma=gamma[p]&gamma[d],gamma_capture=gamma[p]&capt[d],high_capture=high[p]&capt[d],gamma_capture_isolated=gamma[p]&capt[d]&iso)
 flags=np.where(masks['gamma_capture_isolated'],0,1).astype('u2');flags,_=finish_graph(flags,p,d,n,CFG);masks['gamma_capture_isolated']=flags==0
 out=dict(DT_edges=DT,G_edges=G2,exposure_s=E);results={};saved={}
 for label,m in masks.items():
  pp=p[m];dd=d[m];dv=delta[m];b=bb[m];dtblocks=np.histogram2d(b,dv,bins=(np.arange(nb+1),DT))[0][include]
  fast=dv<30;near=(dv>=100)&(dv<379.2);far=(dv>=1000)&(dv<2000);wide=dv<100
  for suffix,mask in [('on',fast),('near',near),('far',far),('wide',wide)]:out[label+'_G2_'+suffix]=np.histogram2d(g[pp[mask]],g[dd[mask]],bins=(G2,G2))[0]
  counts=np.column_stack([np.bincount(b[mask],minlength=nb)[include] for mask in [fast,near,far,wide]])
  out[label+'_dt_blocks']=dtblocks;out[label+'_counts_blocks']=counts
  results[label]=dict(on_fast=int(fast.sum()),near_count=int(near.sum()),far_count=int(far.sum()),on_wide=int(wide.sum()),near_scaled=float(near.sum()*.1),net_fast=float(fast.sum()-.1*near.sum()),all_dt_pairs=len(pp),net_fast_block_SE=float(np.sqrt(len(counts)*np.var(counts[:,0]-.1*counts[:,1],ddof=1))))
  if label in ['gamma_capture','gamma_capture_isolated']:
   pp=pp[fast];dd=dd[fast];saved[label]=dict(prompt_entry=pp,delayed_entry=dd,prompt_ttt=w['ttt'][pp],delayed_ttt=w['ttt'][dd],dt_ns=t[dd]-t[pp],prompt_G=g[pp],delayed_G=g[dd],prompt_P40=psd[pp],delayed_P40=psd[dd],delayed_capture_score=score[dd],delta_u=u[dd]-u[pp])
 digest=sha(Path(row['path'])) if is_source else row['root_sha256'];cycle='raw DAT' if is_source else row['tree_cycle']
 for label,data in saved.items():
  data.update(file=np.full(len(data['dt_ns']),row['file']),file_sha256=np.full(len(data['dt_ns']),digest),tree_cycle=np.full(len(data['dt_ns']),cycle))
  pq.write_table(pa.table(data),OUT/'cache'/('candidates_'+name+'_'+label+'.parquet'),compression='zstd')
 np.savez_compressed(dest.with_suffix('.npz'),**out)
 info=dict(name=name,source=is_source,fold=row.get('fold'),file=row['file'],file_sha256=digest,group=row['group'],records=n,observed_s=T,exposure_s=E,source_records_heldoff=int(n-population.sum()),gamma_records=int((good&gamma).sum()),capture_like_records=int((good&capt).sum()),veto_records=int(veto.sum()),profiles=results,signature=SIGNATURE)
 save(jp,info);print(name,'capture',results['gamma_capture']['on_fast'],'isolated',results['gamma_capture_isolated']['on_fast'],flush=True);return info

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--sources',action='store_true');args=parser.parse_args()
 rows=source_rows() if args.sources else json.loads((OUT/'inventory.json').read_text())
 with concurrent.futures.ProcessPoolExecutor(2) as pool:result=list(pool.map(process,rows))
 save(OUT/('source_selection_inventory.json' if args.sources else 'field_selection_inventory.json'),result)

if __name__=='__main__':main()
