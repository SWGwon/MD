import json
import numpy as np
from scipy.optimize import least_squares
from scipy.linalg import solve_triangular
from scipy.stats import chi2
from common import *
from precision import DT
from fit_results import COARSE,exponential

def main():
 z=load(OUT/'psd_aggregate.npz');rows=[];fits=[];stored={}
 def data(n,k):
  y=z[n+'__'+k]/z[n+'__exposure_s'];C=z[n+'__'+k+'_cov']/z[n+'__exposure_s']**2
  if n in ['AmBe','Cf','Cs','Co60','Ba133']:
   y=y-z['background__'+k]/z['background__exposure_s'];C=C+z['background__'+k+'_cov']/z['background__exposure_s']**2
  return y,C
 for n in ['background','AmBe','Cf','Cs','Co60','Ba133','early','A','B','driving','all_truck']:
  if n+'__HL' not in z:continue
  for lo,hi,label in [(2.08,30,'fast'),(30,100,'intermediate'),(100,1000,'slow')]:
   for control,(clo,chi) in [('near',(100,200)),('remote',(1000,2000))]:
    if label!='fast' and control=='near':continue
    on=((DT[:-1]>=lo)&(DT[1:]<=hi)).astype(float);off=((DT[:-1]>=clo)&(DT[1:]<=chi)).astype(float);w=on-(hi-lo)/(chi-clo)*off
    for k in ['LL','LH','HL','HH','HL_both','LH_both','direction','direction_both','direction_close_u']:
     y,C=data(n,k);net=float(w@y);se=float(np.sqrt(max(0,w@C@w)));E=float(z[n+'__exposure_s'])
     rows.append(dict(group=n,category=k,window=label,control=control,on_us=[lo,hi],off_us=[clo,chi],net_pairs_Hz=net,stat_SE_Hz=se,exposure_h=E/3600,raw_on_pairs=float(on@z[n+'__'+k]),own_accidental_estimate_pairs=float((hi-lo)/(chi-clo)*off@z[n+'__'+k]),normalization='Pairs / common delayed-anchor observation time, not dead-time-corrected neutron flux'))
 # Compare the directional HL-LH distribution with an empirical neutron-source
 # directional template and a freely fitted slow component. Both covariance
 # matrices are propagated; this is an exploratory transfer-consistency test.
 edges=COARSE[(COARSE>=3)&(COARSE<=1000)];x=np.array([edges[:-1],edges[1:]]);W=np.array([((DT[:-1]>=a)&(DT[1:]<=b)).astype(float) for a,b in zip(*x)])
 ctrl=((DT[:-1]>=100)&(DT[1:]<=200)).astype(float)/100;M=W-np.diff(edges)[:,None]*ctrl;M[x[0]>=100]=0
 for src in ['Cf','AmBe']:
  sy,sc=data(src,'direction');h=M@sy;S=M@sc@M.T;norm=h.sum();J=np.eye(len(h))/norm-h[:,None]/norm**2;h=h/norm;S=J@S@J.T
  for group in ['A','B','all_truck']:
   if group+'__direction' not in z:continue
   fy,fc=data(group,'direction');y=W@fy;C=W@fc@W.T
   def res(p):
    a,b,tau,c=p;pred=a*h+exponential(x,b,tau,c);L=np.linalg.cholesky(C+a*a*S);return solve_triangular(L,y-pred,lower=True)
   opt=least_squares(res,[.01,.01,150,0],bounds=([0,-1,40,-.01],[1,1,1000,.01]),max_nfev=5000);stat=float(opt.fun@opt.fun);ndof=len(y)-4
   fits.append(dict(group=group,source=src,chi2=stat,ndof=ndof,p=float(chi2.sf(stat,ndof)),parameters=opt.x,fast_directional_excess_Hz=float(opt.x[0]),slow_tau_us=float(opt.x[2]),success=bool(opt.success),limitations='Empirical time-shape comparison; fitted amplitude is not a pure neutron rate and systematic transfer uncertainties are not included.'))
   if group=='all_truck':stored[src+'_edges']=edges;stored[src+'_data']=y;stored[src+'_stat_SE']=np.sqrt(np.diag(C));stored[src+'_model']=opt.x[0]*h+exponential(x,*opt.x[1:])
 inventory=json.loads((OUT/'psd_inventory.json').read_text());result=dict(scope=dict(truck_files=sum(not r['source'] for r in inventory),truck_records=sum(r['records'] for r in inventory if not r['source']),truck_exposure_h=sum(r['exposure_s'] for r in inventory if not r['source'])/3600),rates=rows,directional_template_fits=fits)
 savejson(OUT/'PSD_RESULTS.json',result);np.savez_compressed(OUT/'PSD_DIRECTION_FITS.npz',**stored)
 print(json.dumps(result['scope']));
 for r in rows:
  if r['window']=='fast' and r['control']=='near' and r['category'] in ['HL','LH','direction','direction_both']:print(r,flush=True)
 for r in fits:print(r,flush=True)
if __name__=='__main__':main()
