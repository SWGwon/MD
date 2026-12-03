import json,sys
import numpy as np
from scipy.optimize import curve_fit
from scipy.stats import chi2
from common import *

def val(rows,key):return np.array([float(r[key]) for r in rows])
def rate(rows,key):return val(rows,key)/val(rows,'exposure_s')
def block_weights(n,rng,length=2):
 idx=np.concatenate([(start+np.arange(length))%n for start in rng.integers(0,n,int(np.ceil(n/length)))])[:n]
 return np.bincount(idx,minlength=n)
def meanrate(rows,key,weights=None):
 w=np.ones(len(rows)) if weights is None else weights
 return float(np.sum(val(rows,key)*w)/np.sum(val(rows,'exposure_s')*w))
def main():
 rows=inventory();fs=readcsv(OUT/'file_summary.csv');five=readcsv(OUT/'time_300s.csv')
 epochs=list(dict.fromkeys(r['epoch'] for r in rows));full={ep:[r for r in fs if r['epoch']==ep and float(r['exposure_s'])>3500] for ep in epochs}
 A=full['parking_1_mod_run005'];B=full['parking_2_mod_run007'];assert len(A)==46 and len(B)==42
 metrics=['all','good','clean30','clean_strong','saturated','veto30','veto300','timed300','timed30','untimed30','lowtag','shortgap5','q0_4000','q4000_10000','q10000_30000','q30000_60000','q60000_100000','both_timed300']
 compare={};rng=np.random.default_rng(20261006)
 weights={length:([block_weights(len(A),rng,length) for _ in range(2000)],[block_weights(len(B),rng,length) for _ in range(2000)]) for length in [2,4]}
 def cell(r):return (int(float(r['temp_max0']))//2*2,int(((float(r['start_unix'])+float(r['exposure_s'])/2)/3600+9)%24)//6*6)
 ca={cell(r) for r in A};cb={cell(r) for r in B};cells=ca&cb;support=[]
 for c in sorted(cells):
  aa=[r for r in A if cell(r)==c];bb=[r for r in B if cell(r)==c];support.append(dict(temperature_bin_C=c[0],clock_bin_KST=c[1],A_files=len(aa),B_files=len(bb),common_weight_s=min(val(aa,'exposure_s').sum(),val(bb,'exposure_s').sum())))
 for key in metrics:
  ra=meanrate(A,key);rb=meanrate(B,key);ci={}
  for length,(wa,wb) in weights.items():
   ratios=np.array([meanrate(B,key,w2)/meanrate(A,key,w1)-1 for w1,w2 in zip(wa,wb)])*100;ci[f'circular_{length}file_bootstrap_95pct']=np.quantile(ratios,[.025,.975]).tolist()
  aa=[];bb=[];ww=[]
  for c in cells:
   a=[r for r in A if cell(r)==c];b=[r for r in B if cell(r)==c];aa.append(meanrate(a,key));bb.append(meanrate(b,key));ww.append(min(val(a,'exposure_s').sum(),val(b,'exposure_s').sum()))
  ma=float(np.average(aa,weights=ww));mb=float(np.average(bb,weights=ww))
  compare[key]=dict(A_hz=ra,B_hz=rb,B_over_A_change_percent=(rb/ra-1)*100,matched_A_hz=ma,matched_B_hz=mb,matched_change_percent=(mb/ma-1)*100,**ci)
 fold={};curves={};temperature={}
 for ep,hh in full.items():
  if len(hh)<10:continue
  names={r['file'] for r in hh};rr=[r for r in five if r['file'] in names and float(r['exposure_s'])>250 and float(r['age_s'])<3600]
  assert len(rr)==12*len(hh)
  epresult={};curves[ep]={};temperature[ep]={}
  for key in ['baseline0','baseline1','baseline2','baseline3','rms0','rms1','rms2','rms3','quiet_rms0','quiet_rms1']:
   m=np.array([[float(s[key]) for s in rr if s['file']==r['file']] for r in hh]);within=m-m.mean(axis=1,keepdims=True);phase=within.mean(axis=0);delta=m[:,-1]-m[:,0];explained=1-np.sum((within-phase)**2)/np.sum(within**2)
   epresult[key]=dict(first5_median=float(np.median(m[:,0])),last5_median=float(np.median(m[:,-1])),paired_change_median=float(np.median(delta)),paired_change_mean=float(delta.mean()),paired_change_SE=float(delta.std(ddof=1)/np.sqrt(len(delta))),within_run_fraction_explained=float(explained),full_files=len(hh))
   curves[ep][key]=dict(mean=m.mean(axis=0).tolist(),median=np.median(m,axis=0).tolist(),p10=np.quantile(m,.1,axis=0).tolist(),p90=np.quantile(m,.9,axis=0).tolist())
   t=val(hh,'temp_max0');y=val(hh,key) if key in hh[0] else None
   if y is not None:temperature[ep][key]=dict(r=float(np.corrcoef(t,y)[0,1]),difference_r=float(np.corrcoef(np.diff(t),np.diff(y))[0,1]),slope_per_C=float(np.polyfit(t,y,1)[0]),minimum=float(y.min()),maximum=float(y.max()))
  x=np.arange(12)*5+2.5
  def decay(x,c,a,tau):return c+a*np.exp(-x/tau)
  fit,cov=curve_fit(decay,x,curves[ep]['baseline0']['median'],p0=[14680,16,15],bounds=([14000,-100,1],[16000,100,120]))
  epresult['CH0_descriptive_tau_min']=float(fit[2]);fold[ep]=epresult
  for key in ['all','veto30','timed300','lowtag','shortgap5']:
   y=rate(hh,key);t=val(hh,'temp_max0');temperature[ep][key]=dict(r=float(np.corrcoef(t,y)[0,1]),difference_r=float(np.corrcoef(np.diff(t),np.diff(y))[0,1]))
 # Campaign chronology and acquisition integrity; no live-time claim.
 operations={};lastend=None;gaps=[]
 for ep in epochs:
  rr=[r for r in rows if r['epoch']==ep];T=sum(r['elapsed_s'] for r in rr);start=min(r['start_unix'] for r in rr);end=max(r['metadata']['acquisition_end_unix_time'] for r in rr)
  operations[ep]=dict(files=len(rr),records=sum(r['entries'] for r in rr),recorded_hours=T/3600,start_unix=start,end_unix=end,start_KST=stamp(start),end_KST=stamp(end),recording_coverage_fraction=T/(end-start),temp_range_C=[min(r['metadata']['runtime_counters']['max_temperature_c'][0] for r in rr),max(r['metadata']['runtime_counters']['max_temperature_c'][0] for r in rr)])
 for prev,row in zip(rows[:-1],rows[1:]):gaps.append(dict(previous=prev['file'],following=row['file'],gap_s=row['start_unix']-prev['metadata']['acquisition_end_unix_time']))
 checks=[json.loads((OUT/'cache'/f"{Path(r['path']).stem}.json").read_text()) for r in rows]
 validity=dict(files=len(rows),records=sum(r['entries'] for r in rows),recorded_hours=sum(r['elapsed_s'] for r in rows)/3600,all_config_hashes=sorted({r['metadata']['config_sha256'] for r in rows}),digitizer_serial_numbers=sorted({r['metadata']['hardware']['serial_number'] for r in rows}),metadata_external_count=sum(r['metadata_origin']=='external_sidecar' for r in rows),conversion_baseline_counts={str(k):sum(r['native_baseline_samples']==k for r in rows) for k in [150,411]},accepted_counter_gap_files=sum(not r['event_id_and_counter_contiguous'] for r in checks),readout_errors=sum(r['metadata']['runtime_counters']['readout_errors'] for r in rows),health_read_errors=sum(r['metadata']['runtime_counters']['health_read_errors'] for r in rows),max_native_charge_reconstruction_error=max(r['native_charge_all_events_max_error'] for r in checks),min_inter_record_ns=min(r['min_record_gap_ns'] for r in checks),max_inter_record_ms=max(r['max_record_gap_ms'] for r in checks),wall_hours=(rows[-1]['metadata']['acquisition_end_unix_time']-rows[0]['start_unix'])/3600)
 # Pair controls and their source-reference comparisons: retained as all-pair diagnostics.
 aggregates={};sources=np.load(OLD/'source_comparison/histograms.npz');pair_stats={};fits={}
 for label,selection_rows in [('A_mod005_stationary',A),('B_mod007',B),('driving',[r for r in fs if int(r['index'])==95])]:
  T=val(selection_rows,'exposure_s').sum();hh=[np.load(OUT/'per_file'/f"{Path(r['file']).stem}_hist.npz") for r in selection_rows]
  for selection in ['all','veto30','veto300timed']:
   name=label+'_'+selection;agg={}
   for key in ['dt','q','q_prompt','tail']:
    for suffix in ['on','off','net','cov']:
     kk=f'{selection}_{key}_{suffix}';agg[key+'_'+suffix]=sum(h[kk]*(float(r['exposure_s'])/T)**(2 if suffix=='cov' else 1) for h,r in zip(hh,selection_rows))
   aggregates[name]=agg
   on=sum(int(h[f'{selection}_on_count']) for h in hh);off=sum(float(h[f'{selection}_off_mean']) for h in hh)
   pair_stats[name]=dict(exposure_s=float(T),on=on,off_mean=off,excess=on-off,excess_hz=(on-off)/T,stat_se_hz=float(np.sqrt(np.sum(agg['q_cov']))),note='All pairs, common waveform cuts, equal-shift diagnostic; not isolated IBD profile or corrected neutron flux.')
   if label!='driving':
    edges=sources['dt_edges'];sel=(edges[:-1]>=5)&(edges[1:]<=100);xx=np.array([edges[:-1][sel],edges[1:][sel]]);yy=agg['dt_net'][sel];cov=agg['dt_cov'][np.ix_(sel,sel)]
    def model(x,area,tau,c,slope):
     lo,hi=x;return area*(np.exp(-lo/tau)-np.exp(-hi/tau))+c*(hi-lo)+slope*((hi-50)**2-(lo-50)**2)/2
    try:
     par,pcov=curve_fit(model,xx,yy,p0=[.4,7,.008,0],sigma=cov,absolute_sigma=True,bounds=([0,1,-np.inf,-np.inf],[np.inf,100,np.inf,np.inf]),maxfev=20000)
     e=yy-model(xx,*par);chi=float(e@np.linalg.solve(cov,e));ndf=len(yy)-4;fits[name]=dict(parameters=par.tolist(),tau_us=float(par[1]),tau_stat_SE_us=float(np.sqrt(pcov[1,1])),chi2=chi,ndof=ndf,p_gof=float(chi2.sf(chi,ndf)),interpretation='Empirical short component; continuum, selection, and DAQ acceptance systematics unquantified.')
    except Exception as e:fits[name]={'fit_error':str(e)}
  for h in hh:h.close()
 output=dict(validity=validity,operations=operations,site_comparison=compare,matching_support=support,matching_common_weight_hours=sum(r['common_weight_s'] for r in support)/3600,matching_support_A_files=sum(r['A_files'] for r in support),matching_support_B_files=sum(r['B_files'] for r in support),run_age=fold,temperature=temperature,pair_statistics=pair_stats,empirical_pair_fits=fits,gaps=gaps,motion_status='User identifies the immediately preceding approximately 10-minute file as driving data. File part47 (541.661 seconds) is classified as driving on that basis; no GPS-timed boundaries or continuous coverage across the following gap are claimed.',comparison_definition='Primary A: 46 full mod005 files before transition; B: 42 full mod007 files. Other A epochs remain in campaign and stability plots.',caveats=['Sequential site and date confounding persists after matching.','No absolute energy/gain calibration from background spectrum shape.','No measured live time or continuous muon veto history.','Raw common-waveform reprocessing corrects conversion differences, not lost trigger efficiency.'])
 (OUT/'results.json').write_text(json.dumps(output,indent=2));(OUT/'run_age_curves.json').write_text(json.dumps(curves,indent=2))
 np.savez_compressed(OUT/'pair_aggregate.npz',**{f'{name}_{key}':value for name,agg in aggregates.items() for key,value in agg.items()})
 writecsv(OUT/'site_comparison.csv',[dict(metric=k,**{kk:vv for kk,vv in v.items() if not isinstance(vv,list)}) for k,v in compare.items()])
 print(json.dumps(dict(validity=validity,site_comparison={k:compare[k] for k in ['all','clean30','timed300','lowtag','shortgap5']},pair_statistics=pair_stats),indent=2))
if __name__=='__main__':main()
