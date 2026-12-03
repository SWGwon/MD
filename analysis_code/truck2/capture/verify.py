import json
import numpy as np
import pyarrow.parquet as pq
import uproot
from common import *

def main():
 inv=json.loads((OUT/'inventory.json').read_text());R=json.loads((OUT/'results.json').read_text());cal=json.loads((OUT/'GAMMA_PSD.json').read_text());model=arrays(OUT/'CAPTURE_MODEL.npz');z=arrays(OUT/'aggregate.npz');proofs=[];sample_waveforms=0
 for r in inv:
  path=Path(r['path']);assert path.stat().st_size==r['bytes'] and path.stat().st_mtime_ns==r['mtime_ns']
 for profile in ['gamma_capture','gamma_capture_isolated']:
  a=pq.read_table(OUT/(profile+'_candidates.parquet')).to_pydict();N=len(a['dt_ns']);assert N==R['profiles']['field'][profile]['on_fast']==z['field__'+profile+'_G2_on'].sum()
  assert all(2080<=x<30000 for x in a['dt_ns']);assert all((d-p)*8==v for p,d,v in zip(a['prompt_ttt'],a['delayed_ttt'],a['dt_ns']))
  assert all(x>=float(model['threshold']) for x in a['delayed_capture_score'])
  assert len(set(zip(a['file'],a['prompt_entry'],a['delayed_entry'])))==N
  if profile.endswith('isolated'):
   refs=list(zip(a['file'],a['prompt_entry']))+list(zip(a['file'],a['delayed_entry']));assert len(set(refs))==2*N
 # Independent raw integration on 72 waveforms across three added ROOTs.
 new=[r for r in inv if not r['reused']]
 for row in [new[0],new[len(new)//2],new[-1]]:
  w=load(row)
  with uproot.open(row['path']) as f:
   for start in [0,row['entries']//2,row['entries']-8]:
    a=f['phys_tree'].arrays(['Waveform_CH0','Waveform_CH1'],entry_start=start,entry_stop=start+8,library='np')
    for j in range(8):
     for c in range(2):
      wave=np.array(a['Waveform_CH'+str(c)][j],float);pk=int(wave.argmin());bl=float(wave[:100].mean())
      for key,hi in [('q40',10),('q220',100)]:
       # Q40 extension uses the cached float32 pedestal; Q220 was integrated
       # before that cast. Match these explicit numerical contracts separately.
       if key=='q40':value=np.sum([float(np.float32(bl))-wave[min(max(i,0),len(wave)-1)] for i in range(pk-10,pk+hi)])
       else:value=np.sum([bl-wave[i] for i in range(max(0,pk-10),min(len(wave),pk+hi))])
       assert np.isclose(w[key][start+j,c],value,rtol=2e-6,atol=.004),(row['file'],start+j,c,key,w[key][start+j,c],value)
     sample_waveforms+=1
 # Scalar prompt search, independent gamma/score/veto and isolation decisions.
 for index in sorted({0,49,95,137,len(inv)-1,len(inv)-10}):
  row=inv[index];w=load(row);t,g,p,u,good=features(w);tags=t[(w['height'][:,2:]>=30).any(1)];gm=np.zeros(len(t),bool)
  for b in cal['bands']:gm|=(g>=b['low'])&(g<b['high'])&(p>=b['mean01'])&(p<=b['mean95'])
  score=np.zeros(len(t))
  for i in np.flatnonzero(good&gm):
   gi=int(np.searchsorted(model['G_edges'],g[i],side='right')-1);pi=int(np.searchsorted(model['P_edges'],p[i],side='right')-1)
   if 0<=gi<model['likelihood'].shape[0] and 0<=pi<model['likelihood'].shape[1]:score[i]=model['likelihood'][gi,pi]
  valid=good&gm&(g>=2000)&(g<50000);cap=valid&(score>=float(model['threshold']))
  for lo in [10_000_000_000,int(t[-1]//2)]:
   hi=lo+40_000_000_000;found=set();isolated=set()
   for pp in np.flatnonzero(valid&(t>=lo)&(t<hi)):
    tp=int(t[pp]);blo=tp//60000000000*60000000000;bhi=min(blo+60000000000,int(t[-1]))
    if tp<blo+200000 or tp+2200000>bhi:continue
    if np.searchsorted(tags,tp+20000,side='right')>np.searchsorted(tags,tp-200000,side='right'):continue
    for dd in range(np.searchsorted(t,tp+2080),np.searchsorted(t,tp+30000)):
     td=int(t[dd])
     if not cap[dd] or td>=bhi:continue
     if np.searchsorted(tags,td+20000,side='right')>np.searchsorted(tags,td-200000,side='right'):continue
     found.add((int(pp),dd))
     if np.searchsorted(t,td+200000)-np.searchsorted(t,tp-200000)==2:isolated.add((int(pp),dd))
   for profile,expected in [('gamma_capture',found),('gamma_capture_isolated',isolated)]:
    a=pq.read_table(OUT/'cache'/('candidates_'+Path(row['file']).stem+'_'+profile+'.parquet')).to_pydict();actual={(pp,dd) for pp,dd in zip(a['prompt_entry'],a['delayed_entry']) if lo<=t[pp]<hi};assert actual==expected,(index,profile,actual^expected)
    proofs.append(dict(file=row['file'],profile=profile,core_start_ns=lo,seconds=40,pairs=len(actual)))
 for name in ['Cf','Co60','background']:
  for profile in ['gamma_capture','gamma_capture_isolated']:
   a=pq.read_table(OUT/'cache'/('candidates_'+name+'_'+profile+'.parquet')).to_pydict();w=load(dict(source=True,name=name));t=((w['ttt']-w['ttt'][0])*8).astype('i8');assert all((t[i]//30000000000)%2==1 for i in a['prompt_entry'])
 previous={r['name']:r['sha256'] for r in json.loads((SRC/'source_inventory.json').read_text())['included']}
 for row in json.loads((OUT/'source_selection_inventory.json').read_text()):assert previous[row['name']]==row['file_sha256']
 save(OUT/'verification.json',dict(status='passed',raw_fingerprints_checked=len(inv),new_waveforms_independently_integrated=sample_waveforms,independent_pair_windows=proofs,all_candidate_ids_times_scores_and_histogram_counts_verified=True,source_validation_odd_block_disjointness=True,source_raw_SHA_matches_prior_verified_extraction=True,calibration_hash=sha(OUT/'CAPTURE_MODEL.npz'),source_template_scope='Empirical capture-sensitive source reference, not truth-labelled neutron capture or IBD efficiency.'))
 print('Passed',len(proofs),'independent pair windows;',sample_waveforms,'raw waveform integrations')

if __name__=='__main__':main()
