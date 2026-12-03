import json,time,sys
import numpy as np
from common import *
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
sys.path.insert(0,str(BASE/'analysis_code/truck2/time_stability'))
from ibd_analysis.selection.veto import window_membership
from source_comparison import calculate,EDGES

DEST=OUT/'per_file';DEST.mkdir(exist_ok=True)
QEDGES=np.arange(0,151000,1000)
HEDGES=np.geomspace(3,20000,101)
REDGES=np.arange(0,15.1,.1)

def analyze(row):
 stem=Path(row['path']).stem;dest=DEST/f'{stem}.json'
 if dest.exists():return json.loads(dest.read_text())
 src=OUT/'cache'/f'{stem}.npz';meta=src.with_suffix('.json')
 while not meta.exists():time.sleep(1)
 with np.load(src) as z:a={k:z[k] for k in z.files}
 t=((a['ttt']-a['ttt'][0])*8).astype('i8');sec=t*1e-9;T=sec[-1];q=a['q60'].sum(axis=1);n=len(t)
 h=a['height'];pk=a['peak'].astype('f8');mid=pk[:,:2].mean(axis=1)
 tag30=(h[:,2:]>=30).any(axis=1);tag300=(h[:,2:]>=300).any(axis=1)
 near=abs(pk[:,2:]-mid[:,None])<=50
 timed300=((h[:,2:]>=300)&near).any(axis=1);timed30=((h[:,2:]>=30)&near).any(axis=1)
 strong1000=(h[:,2:]>=1000).any(axis=1)
 good=a['good'];clean=good&~tag30;tail=1-q/np.maximum(a['q220'].sum(axis=1),1)
 previous=np.r_[np.inf,np.diff(sec)];quiet=(previous>.001)&(q>=4000)&(q<60000);quiet[0]=False
 masks=dict(all=np.ones(n,bool),good=good,clean30=clean,clean_strong=good&~timed300,saturated=a['saturation'],bad_timing=~a['coinc'],veto30=tag30,veto300=tag300,veto1000=strong1000,timed300=timed300,timed30=timed30,untimed30=tag30&~timed30,lowtag=tag30&~tag300,shortgap5=previous<5e-6,both_timed300=(h[:,2]>=300)&(h[:,3]>=300)&(abs(pk[:,2]-pk[:,3])<=10)&near.all(axis=1))
 for lo,hi in [(0,4000),(4000,10000),(10000,30000),(30000,60000),(60000,100000),(100000,1e9)]:masks[f'q{lo}_{int(hi)}']=clean&(q>=lo)&(q<hi)
 for c in range(4):masks[f'rms{c}_gt5']=a['rms'][:,c]>5;masks[f'rms{c}_gt10']=a['rms'][:,c]>10
 native30=(a['native_veto_height']>=30).any(axis=1)
 masks['native_veto30']=native30;masks['native_common_veto_disagree']=native30!=tag30
 channel_temp=row['metadata']['runtime_counters']['max_temperature_c']
 def get(lo,hi):
  l,r=np.searchsorted(sec,[lo,hi]);r=n if hi>=T else r;s=slice(l,r);ng=int(clean[s].sum())
  d=dict(file=row['file'],index=row['index'],site=row['site'],epoch=row['epoch'],start_unix=row['start_unix']+lo,age_s=lo,exposure_s=hi-lo,entries=r-l,temp_max0=channel_temp[0],temp_max2=channel_temp[2])
  d.update({k:int(v[s].sum()) for k,v in masks.items()})
  for c in range(4):
   d[f'baseline{c}']=float(np.median(a['baseline'][s,c]));d[f'rms{c}']=float(np.median(a['rms'][s,c]));d[f'rms{c}_p99']=float(np.quantile(a['rms'][s,c],.99))
   qs=a['rms'][s,c][quiet[s]];d[f'quiet_rms{c}']=float(np.median(qs)) if len(qs) else float('nan')
  d['effective_threshold0_adc']=d['baseline0']-row['metadata']['channels'][0]['readback_threshold_adc'];d['effective_threshold1_adc']=d['baseline1']-row['metadata']['channels'][1]['readback_threshold_adc']
  if ng:
   qs=q[s][clean[s]];d['q50']=float(np.median(qs));d['q90']=float(np.quantile(qs,.9));d['asymmetry']=float(np.median((a['q60'][s,0]-a['q60'][s,1])[clean[s]]/np.maximum(qs,1)))
  else:d.update(q50=float('nan'),q90=float('nan'),asymmetry=float('nan'))
  tails=tail[s][clean[s]&a['good220'][s]];d['tail_median']=float(np.median(tails)) if len(tails) else float('nan')
  return d
 one=get(0,T);minute=[get(lo,min(lo+60,T)) for lo in np.arange(0,T,60)];five=[get(lo,min(lo+300,T)) for lo in np.arange(0,T,300)]
 # Higher time resolution at the relocation boundary, with no inferred motion label.
 ten=[get(lo,min(lo+10,T)) for lo in np.arange(0,T,10)] if row['index'] in [94,95,96,97] else []
 hist={'q_edges':QEDGES,'height_edges':HEDGES,'rms_edges':REDGES}
 for name,mask in [('good',good),('clean30',clean),('clean_strong',good&~timed300)]:hist['q_'+name]=np.histogram(q[mask],QEDGES)[0]
 for c in range(4):hist[f'height{c}']=np.histogram(h[:,c],HEDGES)[0];hist[f'rms{c}']=np.histogram(a['rms'][:,c],REDGES)[0]
 hist['peak_delta_edges_ns']=np.arange(-202,204,4);hist['peak_delta_counts']=np.histogram((pk[:,0]-pk[:,1])*2,hist['peak_delta_edges_ns'])[0]
 # Existing framework's all-pair and shifted-control implementation, common waveform DSP.
 pairs={}
 for name,tag in [('all',None),('veto30',tag30),('veto300timed',timed300)]:
  veto=None if tag is None else window_membership(t,t[tag],20000,200000)
  result=calculate(a,T,vetoed=veto)
  pairs[name]={k:v for k,v in result.items() if np.isscalar(v)}
  for k,v in result.items():hist[f'{name}_{k}']=v
 hist.update({f'pair_{k}_edges':v for k,v in EDGES.items()})
 # Fixed-frequency count modulation checks, within-record timestamps, not a general EMI exclusion.
 phase=[]
 for frequency in [50,60,100,120]:
  for population,mask in [('all',masks['all']),('lowq',clean&(q<4000)),('timed300',timed300)]:
   tt=sec[mask];phasor=np.exp(2j*np.pi*np.remainder(tt*frequency,1)).sum();N=len(tt);power=float(abs(phasor)**2/max(N,1));phase.append(dict(frequency_hz=frequency,population=population,n=N,rayleigh_z=power,p_poisson=float(np.exp(-power))))
 np.savez_compressed(DEST/f'{stem}_hist.npz',**hist)
 result=dict(file_summary=one,minute=minute,five=five,ten=ten,pairs=pairs,phase=phase)
 dest.write_text(json.dumps(result,default=lambda x:x.item()));return result

def main():
 allrows=[];mins=[];fives=[];tens=[];pair=[];phase=[]
 for row in inventory():
  r=analyze(row);allrows.append(r['file_summary']);mins.extend(r['minute']);fives.extend(r['five']);tens.extend(r['ten'])
  for key,value in r['pairs'].items():pair.append(dict(file=row['file'],index=row['index'],site=row['site'],epoch=row['epoch'],selection=key,**value))
  for v in r['phase']:phase.append(dict(file=row['file'],index=row['index'],site=row['site'],**v))
  print(row['index']+1,row['file'],flush=True)
 for name,rows in [('file_summary',allrows),('time_60s',mins),('time_300s',fives),('transition_10s',tens),('pair_counts',pair)]:writecsv(OUT/f'{name}.csv',rows)
 for r in phase:r['p_bonferroni']=min(1,r['p_poisson']*len(phase))
 writecsv(OUT/'phase_tests.csv',phase)
if __name__=='__main__':main()
