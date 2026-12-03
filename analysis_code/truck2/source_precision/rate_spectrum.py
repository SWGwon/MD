import json
import numpy as np
from scipy.signal import welch,find_peaks
from common import *
from autocorrelation import holdoff

def main():
 inv=json.loads((TRUCK/'inventory.json').read_text());jobs=[(s,OUT/'cache'/(s+'.npz')) for s in SOURCES]+[(f'truck_{i}',TRUCK/'cache'/(Path(inv[i]['path']).stem+'.npz')) for i in [49,95,96,137]]
 rows=[];arrays={}
 for name,path in jobs:
  w=load(path);g,u,good=geometry(w);t=((w['ttt']-w['ttt'][0])*8).astype('i8');sel=good&(g>=2000)&(g<50000)&~strong_tag(w)&holdoff(t)
  ts=t[sel]*1e-9;T=t[-1]*1e-9;bw=.00025;n=int(T/bw);counts=np.bincount(np.floor(ts/bw).astype(int),minlength=n+1)[:n]
  f,p=welch(counts,fs=1/bw,nperseg=40000,noverlap=0,detrend='constant',scaling='density')
  mask=(f>=20)&(f<=500);inds=np.flatnonzero(mask);pk=inds[np.argmax(p[mask])];floor=2*np.mean(counts)*bw
  # Integrate narrow excess band to quote fractional RMS modulation, not a
  # single-bin amplitude which depends on spectral resolution/windowing.
  peakfreq=f[pk];band=abs(f-120)<1.5;adjacent=(abs(f-120)>=4)&(abs(f-120)<10);continuum=np.mean(p[adjacent]);signed_power=np.trapezoid(p[band]-continuum,f[band]);frac=np.sqrt(max(0,signed_power))/counts.mean()
  rows.append(dict(name=name,selected=int(sel.sum()),T_s=T,dominant_20_500_Hz=float(peakfreq),peak_over_shot_floor=float(p[pk]/floor),fixed_120Hz_fractional_rms=float(frac),fixed_120Hz_signed_band_power=float(signed_power),local_continuum_over_shot=float(continuum/floor),mean_selected_Hz=float(sel.sum()/T),spectrum_method='Welch 10s segments, 250us bins. Signed integrated power in a 3Hz band centered at 120Hz minus adjacent 4–10Hz-offset continuum; RMS clipped only after integration. Weak/zero values are not limits. Peak search is descriptive.'))
  arrays[name+'_f']=f;arrays[name+'_p_over_shot']=p/floor
  print(rows[-1],flush=True)
 savejson(OUT/'rate_spectrum.json',rows);np.savez_compressed(OUT/'rate_spectrum.npz',**arrays)
if __name__=='__main__':main()
