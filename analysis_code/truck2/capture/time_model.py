"""Descriptive source-template + slow + constant fit; no pure capture lifetime."""
import numpy as np
from scipy.optimize import least_squares
from scipy.linalg import solve_triangular
from scipy.stats import chi2
from common import *

def main():
 z=arrays(OUT/'aggregate.npz');dt=z['DT_edges'];coarse=np.array([3,5,8,12,20,30,50,75,100,150,200,300,500,750,1000.]);control=((dt[:-1]>=100)&(dt[1:]<=379.2))/279.2;rows=[];saved={}
 def rate(n):return z[n+'__gamma_capture_dt']/z[n+'__exposure_s']
 def covariance(n):return z[n+'__gamma_capture_dt_cov']/z[n+'__exposure_s']**2
 for low in [3,5,8]:
  edges=coarse[coarse>=low];width=np.diff(edges);W=np.array([((dt[:-1]>=a)&(dt[1:]<=b)).astype(float) for a,b in zip(edges[:-1],edges[1:])]);M=W-width[:,None]*control;M[edges[:-1]>=100]=0
  y=W@rate('field');V=W@covariance('field')@W.T
  for source in ['Cf','AmBe']:
   h=M@(rate(source)-rate('background'));C=M@(covariance(source)+covariance('background'))@M.T;norm=h.sum();J=np.eye(len(h))/norm-h[:,None]/norm**2;h=h/norm;C=J@C@J.T
   def components(p):
    fast,slow,tau,const=p;return fast*h,slow*(np.exp(-edges[:-1]/tau)-np.exp(-edges[1:]/tau)),const*width
   def residual(p):
    pred=sum(components(p));L=np.linalg.cholesky(V+p[0]**2*C);return solve_triangular(L,y-pred,lower=True)
   fit=least_squares(residual,[.06,.2,150,.001],bounds=([0,0,20,0],[5,10,1000,.05]),max_nfev=3000);stat=float(fit.fun@fit.fun);ndf=len(y)-4;pcov=np.linalg.inv(fit.jac.T@fit.jac)
   row=dict(source_template=source,fit_low_us=low,fit_high_us=1000,template_support_us=[low,100],chi2=stat,ndof=ndf,p=float(chi2.sf(stat,ndf)),fast_template_amplitude_Hz=float(fit.x[0]),fast_template_amplitude_SE=float(np.sqrt(pcov[0,0])),slow_tau_us=float(fit.x[2]),converged=bool(fit.success),interpretation='Conditional empirical mixture test, including template statistical covariance. Fast amplitude is not a pure neutron or IBD rate. Slow tau is not Gd capture lifetime.')
   rows.append(row)
   if low==5:
    fast,slow,bg=components(fit.x);saved.update({source+'_edges':edges,source+'_data':y,source+'_SE':np.sqrt(np.diag(V)),source+'_fast':fast,source+'_slow':slow,source+'_background':bg,source+'_total':fast+slow+bg})
 save(OUT/'time_model_results.json',rows);np.savez_compressed(OUT/'time_model_fits.npz',**saved);print(rows)

if __name__=='__main__':main()
