import numpy as np
from scipy.optimize import least_squares
from scipy.linalg import solve_triangular
from scipy.stats import chi2
from common import *
from fit_results import DT,COARSE,exponential

def main():
 z=load(OUT/'precision_aggregate.npz');results=[];saved={}
 def rate(n):return z[n+'__dt_base']/z[n+'__exposure_s']
 def cov(n):return z[n+'__dt_base_cov']/z[n+'__exposure_s']**2
 for lo in [3,5,10]:
  edges=COARSE[(COARSE>=lo)&(COARSE<=1000)];x=np.array([edges[:-1],edges[1:]])
  W=np.array([((DT[:-1]>=a)&(DT[1:]<=b)).astype(float) for a,b in zip(*x)])
  control=((DT[:-1]>=100)&(DT[1:]<=200)).astype(float)/100
  M=W-np.diff(edges)[:,None]*control[None,:];M[x[0]>=100]=0
  for src in ['AmBe','Cf']:
   h=M@(rate(src)-rate('background'));C=M@(cov(src)+cov('background'))@M.T
   norm=h.sum();J=np.eye(len(h))/norm-h[:,None]/norm**2;h=h/norm;C=J@C@J.T
   for group in ['A','B','all_truck']:
    y=W@rate(group);V=W@cov(group)@W.T
    def residual(p):
     af,ass,tau,c=p;pred=af*h+exponential(x,ass,tau,c);cc=V+af**2*C
     L=np.linalg.cholesky(cc);return solve_triangular(L,y-pred,lower=True)
    fit=least_squares(residual,[.2,2,150,.006],bounds=([0,0,40,0],[5,20,1000,.05]),max_nfev=5000)
    stat=float(fit.fun@fit.fun);ndf=len(y)-4;pc=np.linalg.inv(fit.jac.T@fit.jac)
    r=dict(source_template=src,field=group,fit_window_us=[lo,1000],template_support_us=[lo,100],template_local_control_us=[100,200],fast_component_Hz=float(fit.x[0]),fast_component_stat_SE_Hz=float(np.sqrt(pc[0,0])),slow_tau_us=float(fit.x[2]),chi2=stat,ndof=ndf,p=float(chi2.sf(stat,ndf)),converged=bool(fit.success),interpretation='Descriptive source-shape mixture test. Template statistics included; no neutron rate inferred when the model fails or geometry/response transfer is unvalidated.')
    results.append(r)
    if group=='all_truck' and lo==5:
     key=src;saved[key+'_edges']=edges;saved[key+'_observed']=y;saved[key+'_model']=fit.x[0]*h+exponential(x,*fit.x[1:]);saved[key+'_fast']=fit.x[0]*h;saved[key+'_slow']=exponential(x,fit.x[1],fit.x[2],0);saved[key+'_constant']=fit.x[3]*np.diff(edges)
    print(r,flush=True)
 savejson(OUT/'empirical_template_results.json',results);np.savez_compressed(OUT/'empirical_template_fits.npz',**saved)
if __name__=='__main__':main()
