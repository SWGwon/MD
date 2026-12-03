#!/usr/bin/env python3
"""Declared 50/60/100/120 Hz phase tests; approximate Poisson null only."""
import csv,json
from pathlib import Path
import numpy as np
from scipy.stats import chi2
OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')
rows=json.loads((OUT/'inventory.json').read_text());results=[]
for row in rows:
    stem=Path(row['path']).stem
    with np.load(OUT/'cache'/f'{stem}_scalar.npz') as z:
        t=(z['SyncTime_TTT'].astype('i8')-int(z['SyncTime_TTT'][0]))*8e-9
        q=z['Charge_CH0']+z['Charge_CH1']
        tag=(z['PulseHeight_CH2']>=30)|(z['PulseHeight_CH3']>=30)
    for freq in [50,60,100,120]:
        phase=np.exp(2j*np.pi*np.remainder(t*freq,1))
        for key,mask in [('all',np.ones(len(t),bool)),('low_charge',(~tag)&(q<4000)),('high_charge',(~tag)&(q>=10000)&(q<60000))]:
            n=int(mask.sum());z=abs(phase[mask].sum())**2/n
            results.append(dict(file=row['file'],group=row['group'],frequency_hz=freq,population=key,n=n,
                                rayleigh_z=float(z),sinusoidal_amplitude_percent=float(200*np.sqrt(z/n)),p_poisson=float(chi2.sf(2*z,2))))
    print(row['file'],flush=True)
for r in results:r['p_bonferroni']=min(1,r['p_poisson']*len(results))
with (OUT/'phase_tests.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
print('STRONGEST',sorted(results,key=lambda x:x['p_poisson'])[:5],flush=True)
