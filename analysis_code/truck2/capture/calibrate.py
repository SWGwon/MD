"""Source-only gamma PSD bands and a delayed-capture enrichment likelihood.

No field events and no evaluated event's delay enter the capture score. Source
tags are empirical high-tail prompts, not neutron truth labels. Signed training
histograms are preserved before smoothing / non-negative density regularization.
"""
import json
import numpy as np
from scipy.ndimage import gaussian_filter
from common import *
GSTR=np.array([2000,4000,8000,16000,32000,50000.])
GE=np.arange(2000,50001,2000.)
PE=np.linspace(-.10,.40,26)
WIDTH=27920
WINDOWS=[(2080,30000)]+[(100000+k*WIDTH,100000+(k+1)*WIDTH) for k in range(10)]

def holdoff(t):
 keep=np.ones(len(t),bool);last=int(t[0])
 for i in range(1,len(t)):
  if int(t[i])-last<2080:keep[i]=False
  else:last=int(t[i])
 return keep

def source(name):
 w=load(dict(source=True,name=name));t,g,p,u,good=features(w);keep=holdoff(t)
 return w,t,g,p,u,good&keep

def gamma_flags(w,g,cal):
 q=w['q220'].astype(float)
 with np.errstate(divide='ignore',invalid='ignore'):pp=1-w['q40'].astype(float)/q
 p=pp.mean(1);gamma=np.zeros(len(g),bool);high=np.zeros(len(g),bool)
 for v in cal['bands']:
  m=(g>=v['low'])&(g<v['high']);gamma[m]=(p[m]>=v['mean01'])&(p[m]<=v['mean95'])
  # The high-tail source tag also requires a tail above each channel's median.
  high[m]=(p[m]>v['mean95'])&(pp[m,0]>v['ch0_median'])&(pp[m,1]>v['ch1_median'])
 return gamma,high

def tagged_template(name,cal):
 w,t,g,p,u,good=source(name);gamma,high=gamma_flags(w,g,cal);prompt=np.flatnonzero(good&high);delayed=np.flatnonzero(good&gamma);tt=t[prompt];dd=t[delayed];block=dd//30000000000
 # Common delayed core for all windows; each delayed event counted once/window.
 anchor=(dd%30000000000>=400000)&(dd+1000<t[-1]);h=np.zeros((20,11,len(GE)-1,len(PE)-1));hits=[]
 for j,(lo,hi) in enumerate(WINDOWS):
  left=np.searchsorted(tt,dd-hi,side='right');right=np.searchsorted(tt,dd-lo,side='right');m=(right>left)&anchor;ids=delayed[m];bb=block[m]
  for b in range(20):h[b,j]=np.histogram2d(g[ids[bb==b]],p[ids[bb==b]],bins=(GE,PE))[0]
  hits.append(int(m.sum()))
 # Actual duration of each source block, not a presumed ten-minute acquisition.
 durations=np.maximum(0,np.minimum(np.arange(1,21)*30,t[-1]/1e9)-np.arange(20)*30-.0004)
 return h,durations,hits

def capture_score(g,p,model):
 i=np.searchsorted(model['G_edges'],g,side='right')-1;j=np.searchsorted(model['P_edges'],p,side='right')-1
 score=np.zeros(len(g));valid=(i>=0)&(i<model['likelihood'].shape[0])&(j>=0)&(j<model['likelihood'].shape[1]);score[valid]=model['likelihood'][i[valid],j[valid]];return score

def main():
 w,t,g,p,u,good=source('Co60');train=good&((t//30000000000)%2==0);bands=[]
 pp=1-w['q40'].astype(float)/w['q220'].astype(float)
 for lo,hi in zip(GSTR[:-1],GSTR[1:]):
  m=train&(g>=lo)&(g<hi);assert m.sum()>1000
  bands.append(dict(low=lo,high=hi,N=int(m.sum()),mean01=float(np.quantile(p[m],.01)),mean95=float(np.quantile(p[m],.95)),ch0_median=float(np.median(pp[m,0])),ch1_median=float(np.median(pp[m,1]))))
 cal=dict(bands=bands,training='Co60 even 30s blocks only',gamma_rule='mean(P40_CH0,P40_CH1) between training 1st and 95th percentiles in G stratum',high_tail_tag='Mean P40 above gamma 95th percentile AND each channel above its gamma median',charge='G=sqrt(Q220_CH0*Q220_CH1), ADC sample; no sum or MeV')
 save(OUT/'GAMMA_PSD.json',cal);validation=[]
 for name in ['Co60','Cs','Ba133','background','AmBe','Cf']:
  ww,tt,gg,ppp,uu,gd=source(name);gm,high=gamma_flags(ww,gg,cal)
  if name=='Co60':gd&=(tt//30000000000)%2==1
  for lo,hi in zip(GSTR[:-1],GSTR[1:]):
   m=gd&(gg>=lo)&(gg<hi);validation.append(dict(source=name,G_low=lo,G_high=hi,records=int(m.sum()),gamma_fraction=float(gm[m].mean()),high_tail_fraction=float(high[m].mean())))
 save(OUT/'GAMMA_VALIDATION.json',validation)
 raw={};durations={}
 for name in ['Cf','AmBe','background','Co60','Cs','Ba133']:
  hh,E,hits=tagged_template(name,cal);raw[name]=hh;durations[name]=E;print(name,'tagged delayed',hits[0],flush=True)
 train_idx=np.arange(0,20,2);folds={}
 for name in raw:
  hh=raw[name];net=hh[:,0]-hh[:,1:].mean(1)
  for fold,ix in [('train',train_idx),('test',np.arange(1,20,2)),('all',np.arange(20))]:
   folds[name+'_'+fold]=net[ix].sum(0)/durations[name][ix].sum()
 signal_signed=folds['Cf_train']-folds['background_train']
 smoothed=gaussian_filter(signal_signed,sigma=(1,1),mode='nearest');negative_mass=float(-smoothed[smoothed<0].sum());signal=np.maximum(smoothed,0);signal/=signal.sum()
 ww,tt,gg,ppp,uu,gd=source('background');gam,_=gamma_flags(ww,gg,cal);m=gd&gam&((tt//30000000000)%2==0)
 bg=np.histogram2d(gg[m],ppp[m],bins=(GE,PE))[0];bg=gaussian_filter(bg,sigma=(1,1),mode='nearest')+.5;bg/=bg.sum();likelihood=signal/bg
 order=np.argsort(likelihood.ravel())[::-1];cumulative=np.cumsum(signal.ravel()[order]);k=int(np.searchsorted(cumulative,.5));threshold=float(likelihood.ravel()[order[k]])
 accepted=likelihood>=threshold
 np.savez_compressed(OUT/'CAPTURE_MODEL.npz',G_edges=GE,P_edges=PE,signal_signed=signal_signed,signal_smoothed=smoothed,signal_density=signal,background_density=bg,likelihood=likelihood,accepted=accepted,threshold=threshold,**{'raw_'+k:v for k,v in raw.items()},**{'duration_'+k:v for k,v in durations.items()})
 model=dict(training='Cf even 30s blocks; independently gamma-trained PSD; high-tail prompt -> gamma-like delayed, unique delayed per window, 2.08–30us minus ten near equal-width controls 100–379.2us, minus source-free background at matching exposure.',test='Cf odd blocks; independent AmBe; gamma controls Co60 odd, Cs, Ba133',features=['delayed G220','delayed mean P40'],time_used_in_event_score=False,field_data_used_in_training=False,threshold=threshold,target_training_capture_mass=.5,smoothed_training_capture_mass=float(signal[accepted].sum()),training_background_fraction=float(bg[accepted].sum()),negative_smoothed_mass_before_clipping_Hz=negative_mass,negative_mass_note='Signed source excess retained; only smoothed density for ranking is non-negative regularized. This score is not a calibrated neutron probability.',binning=dict(G_edges=GE,P_edges=PE),smoothing_sigma_bins=[1,1],background_pseudocount_per_bin=.5,source_position='central detector top, lead only, no HDPE (user-confirmed)')
 save(OUT/'CAPTURE_SELECTION.json',model);print(json.dumps(model,default=lambda x:x.tolist(),indent=2))

if __name__=='__main__':main()
