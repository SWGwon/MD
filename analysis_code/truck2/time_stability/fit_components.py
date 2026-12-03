#!/usr/bin/env python3
"""Exploratory short exponential + smooth continuum fit with block covariance.

The empirical continuum choice is a model assumption, not a measured background.
The short component is neither neutron truth nor an IBD count.
"""
import json
from pathlib import Path
import numpy as np
from scipy.optimize import curve_fit
from scipy.stats import chi2
OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')

def model(x,area,tau,c,slope):
    lo,hi=x
    return area*(np.exp(-lo/tau)-np.exp(-hi/tau))+c*(hi-lo)+slope*((hi-50)**2-(lo-50)**2)/2

def main():
    z=np.load(OUT/'source_comparison/histograms.npz');edges=z['dt_edges'];results=[]
    for name in ['truck_all','truck_veto']:
        for low,high in [(5,100),(10,100),(5,150)]:
            sel=(edges[:-1]>=low)&(edges[1:]<=high);x=np.array([edges[:-1][sel],edges[1:][sel]])
            y=z[name+'_dt_net'][sel];cov=z[name+'_dt_cov'][np.ix_(sel,sel)]
            b,v=curve_fit(model,x,y,p0=[.4,6,.003,0],sigma=cov,absolute_sigma=True,bounds=([0,1,-1,-1],[100,50,1,1]))
            residual=y-model(x,*b);chisq=float(residual@np.linalg.solve(cov,residual));df=len(y)-4
            A,tau,_,_=b;fraction=np.exp(-5/tau)-np.exp(-100/tau)
            gradient=np.array([fraction,A*(5*np.exp(-5/tau)-100*np.exp(-100/tau))/tau**2,0,0])
            results.append(dict(dataset=name,fit_range_us=[low,high],parameters=b.tolist(),parameter_covariance=v.tolist(),
                tau_us=float(tau),tau_se_us=float(np.sqrt(v[1,1])),chi2=chisq,ndof=df,p_gof=float(chi2.sf(chisq,df)),
                short_component_5_100_hz=float(A*fraction),short_component_5_100_se_hz=float(np.sqrt(gradient@v@gradient)),
                model='integrated A exp(-t/tau)/tau + c + slope*(t-50us)',
                interpretation='Empirical decomposition of all-pair residual; full time-block covariance. Not pure neutron/IBD; unknown continuum systematic.'))
    (OUT/'source_comparison/component_fits.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))

if __name__=='__main__':main()
