#!/usr/bin/env python3
"""Create standalone study tables and plots; never convert MC MeV to data ADC."""
from pathlib import Path
import json
import csv
from collections import defaultdict, Counter
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pyarrow.parquet as pq
from run import BASE, STUDY, fingerprint
from analyze import read, summary, ratio

OUT=BASE/'comparison';OUT.mkdir(exist_ok=True)
baseline=BASE/'runs/accepted_baseline_w01_full_5000'
events=list(read(baseline/'events.jsonl'));caps=list(read(baseline/'captures.jsonl'))
steps={(s['event_id'],s['track_id']):s for s in read(baseline/'capture_steps.jsonl')}
ct=[c for c in caps if c['primary_neutron'] and c['in_target']]
edges=np.linspace(5,200,81)
time=[c['time_ns']/1000 for c in ct if 5<=c['time_ns']/1000<200]
mc_hist=np.histogram(time,edges)[0]
s07=Path('/home/sgwon/MD/results/ibd/gui/S07/all58_cli_verified')
s08=Path('/home/sgwon/MD/results/ibd/gui/S08/day4_export')
plot=json.loads((s08/'plot_data.json').read_text()); bg=json.loads((s07/'background.json').read_text())
controls=plot['controls']['data'];data_dt=plot['dt']['data']; charge=plot['charge']['data']
assert np.array_equal(edges,controls['edges_us'])
data=pq.read_table(s07/'candidates.parquet',columns=['dt_ns','prompt_qsum_adc_sample','delayed_qsum_adc_sample'])
assert data.num_rows==207215
assert np.array_equal(np.histogram(data['dt_ns'].to_numpy()/1000,data_dt['edges_us'])[0],data_dt['counts'])
for key,col in [('prompt','prompt_qsum_adc_sample'),('delayed','delayed_qsum_adc_sample')]:
    assert np.array_equal(np.histogram(data[col].to_numpy(),charge['edges_adc_sample'])[0],charge[key])
off=bg['backgrounds'][0]; alpha=off['alpha']
counts=controls['counts']; forward=np.array(counts['forward']);reverse=np.array(counts['reverse'])
shift_names=[s for s in counts if s.startswith('shift_')]
offsum=sum(np.array(counts[k]) for k in shift_names)
assert int(forward.sum())==off['on_count'] and int(offsum.sum())==off['off_count']
excess=forward-alpha*offsum
assert abs(excess.sum()-off['excess'])<1e-8
data_summary={
 'status':'conditional','scope':'descriptive comparison in common [5,200) us only; data trigger TTT vs MC primary-to-capture truth time, selection populations differ',
 'data_mean_se_scope':'naive iid descriptive SE; temporal covariance not assessed. Excess SE separately reuses S07 block bootstrap.',
 'forbidden_interpretations':['no data fitted single capture time','no IBD purity assumption','no absolute-rate normalization','no ADC to MeV mapping','no bin-wise significance without covariance'],
 'source_fingerprints':[fingerprint(p) for p in [s07/'candidates.parquet',s07/'config.json',s07/'background.json',s08/'plot_data.json']],
 's03_candidate_count':data.num_rows,'s04_matched_forward_count':int(forward.sum()),'s04_off_count':int(offsum.sum()),
 'alpha':alpha,'correlated_excess':float(excess.sum()),'excess_stat_se':np.sqrt(off['variance']),
 'excess_systematic':None,'s07_s08_histograms_exact':True,
 's03_dt_us':summary(data['dt_ns'].to_numpy()/1000),
 'mc_target_capture_dt_us_conditioned_5_200':summary(time),
 'data_prompt_qsum_ADC_sample':summary(data['prompt_qsum_adc_sample'].to_numpy()),
 'data_delayed_qsum_ADC_sample':summary(data['delayed_qsum_adc_sample'].to_numpy()),
 'mc_prompt_edep_MeV':summary([e['prompt_target_edep_MeV'] for e in events]),
 'mc_capture_edep_MeV':summary([c['capture_family_target_edep_MeV'] for c in ct]),
 'dt_histogram':{'edges_us':edges.tolist(),'forward':forward.tolist(),'off_scaled':(alpha*offsum).tolist(),'reverse':reverse.tolist(),'excess':excess.tolist(),'mc_target_capture':mc_hist.tolist()},
}
(OUT/'data_comparison.json').write_text(json.dumps(data_summary,indent=2))

fig,axs=plt.subplots(2,2,figsize=(12,8),constrained_layout=True)
axs[0,0].stairs(forward,edges,label='S04 matched forward (ADC selected)')
axs[0,0].stairs(alpha*offsum,edges,label='S07 alpha x off-time')
axs[0,0].stairs(reverse,edges,label='Reverse control',alpha=.6)
axs[0,0].set(ylabel='Observed pairs / bin',title='DAY4 data; background mixture');axs[0,0].legend(fontsize=8)
axs[1,0].stairs(excess,edges,color='tab:purple');axs[1,0].axhline(0,color='gray',lw=.6)
axs[1,0].set(xlabel='Trigger TTT difference (us)',ylabel='Forward - alpha x off',title='Correlated excess; IBD purity unvalidated')
for label,select in [('Target capture',ct),('Gd target capture',[c for c in ct if steps[(c['event_id'],c['neutron_track_id'])]['Z']==64]),('H target capture',[c for c in ct if steps[(c['event_id'],c['neutron_track_id'])]['Z']==1])]:
    h=np.histogram([c['time_ns']/1000 for c in select],edges)[0]
    axs[0,1].stairs(h/h.sum()/np.diff(edges),edges,label=label)
axs[0,1].set(ylabel='Conditional probability / us',title='MC truth; separately normalized in [5,200) us');axs[0,1].legend(fontsize=8)
axs[1,1].stairs(forward/forward.sum()/np.diff(edges),edges,label='Data selected candidates')
axs[1,1].stairs(mc_hist/mc_hist.sum()/np.diff(edges),edges,label='MC target-capture truth')
axs[1,1].set(xlabel='Time difference (us)',ylabel='Probability / us',title='Shape diagnostic; unequal acceptance, no fit');axs[1,1].legend(fontsize=8)
fig.suptitle('S09 conditional timing study | 0.1 wt% assumed | no detector-efficiency correction')
for ext in ['png','pdf']:fig.savefig(OUT/f'timing_comparison.{ext}',dpi=170)
plt.close(fig)

fig,axs=plt.subplots(1,2,figsize=(12,4),constrained_layout=True)
for role in ['prompt','delayed']:
    h=np.array(charge[role]);e=np.array(charge['edges_adc_sample'])
    axs[0].stairs(h/h.sum(),e,label=role)
axs[0].set(xlabel='Charge sum (ADC sample)',ylabel='Fraction / bin',title='DAY4 S03 accepted pairs');axs[0].legend()
eb=np.linspace(0,10,81)
axs[1].hist([e['prompt_target_edep_MeV'] for e in events],eb,density=True,histtype='step',label='Positron ancestry')
axs[1].hist([c['capture_family_target_edep_MeV'] for c in ct],eb,density=True,histtype='step',label='Capture ancestry, first 1 us')
axs[1].set(xlabel='Deposited energy (MeV, unquenched)',ylabel='Probability density / MeV',title='MC truth, role-specific denominators');axs[1].legend(fontsize=8)
fig.suptitle('Independent units and populations; no MeV-to-ADC conversion or scale fit')
for ext in ['png','pdf']:fig.savefig(OUT/f'response_distributions.{ext}',dpi=170)
plt.close(fig)

names=['accepted_baseline_w01_full_5000','accepted_sensitivity_w005_full_2000','accepted_sensitivity_w02_full_2000',
       'accepted_sensitivity_w01_underfill2L_2000','accepted_sensitivity_w01_airshield_2000','accepted_diagnostic_w049925_full_2000']
rows=[]; analyses={}
for name in names:
    p=BASE/'runs'/name;a=json.loads((p/'analysis.json').read_text());analyses[name]=a
    assert a['technical_checks_pass'] and a['status']=='conditional'
    e=a['efficiencies'];r=json.loads((p/'run_result.json').read_text())
    rows.append(dict(scenario=name,N=a['source_event_count'],capture_target=e['capture_in_target_per_generated']['value'],
       stat_se=e['capture_in_target_per_generated']['stat_se'],Gd_per_generated=e['Gd_capture_in_target_per_generated']['value'],
       time_given_capture=e['time_window_given_target_capture']['value'],capture_and_time=e['target_capture_and_time_per_generated']['value'],
       mean_capture_us=a['capture_time_us_given_target']['mean'],mean_delayed_MeV=a['delayed_edep_MeV_given_target']['mean'],
       neutron_target_exit=e['primary_neutron_ever_leaves_target']['value'],neutron_world_escape=e['primary_neutron_world_escape']['value'],
       wall_seconds=r['wall_seconds']))
with (OUT/'scenario_summary.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)

nominal=rows[0]
shifts={r['scenario']:{k:r[k]-nominal[k] for k in ['capture_target','Gd_per_generated','capture_and_time','mean_capture_us','mean_delayed_MeV']} for r in rows[1:]}
for name,deltas in shifts.items():
    for key,effkey in [('capture_target','capture_in_target_per_generated'),('Gd_per_generated','Gd_capture_in_target_per_generated'),('capture_and_time','target_capture_and_time_per_generated')]:
        deltas[key+'_stat_se']=float(np.hypot(analyses[names[0]]['efficiencies'][effkey]['stat_se'],analyses[name]['efficiencies'][effkey]['stat_se']))
fig,axs=plt.subplots(1,2,figsize=(12,4),constrained_layout=True)
labels=['0.1 wt% / full','0.05 wt% / full','0.2 wt% / full','0.1 wt% / -2 L','0.1 wt% / air shield','0.49925 wt% diagnostic']
ys=np.arange(len(rows))
axs[0].errorbar([r['capture_target'] for r in rows],ys,xerr=[r['stat_se'] for r in rows],fmt='o')
axs[0].set(yticks=ys,yticklabels=labels,xlabel='Target capture / generated (stat. SE)',xlim=(.55,.95))
axs[1].plot([r['mean_capture_us'] for r in rows],ys,'o');axs[1].set(yticks=ys,yticklabels=[],xlabel='Mean time given target capture (us)')
fig.suptitle('Sensitivity endpoints; no assigned probability or total systematic uncertainty')
for ext in ['png','pdf']:fig.savefig(OUT/f'scenario_sensitivity.{ext}',dpi=170)
plt.close(fig)

# Emission, crossings and response versus generated position/energy are truth observables.
capmap={c['event_id']:c for c in ct}
profiles=[]
for axis,bins in [('positron_ke_MeV',[0,1,2,3,4,6,8]),('x_mm',[-502,-300,-100,100,300,502])]:
    for lo,hi in zip(bins[:-1],bins[1:]):
        ev=[e for e in events if lo<=(e['primaries'][0]['ke_MeV'] if axis=='positron_ke_MeV' else e['primaries'][0]['position_mm'][0])<hi]
        k=sum(e['event_id'] in capmap for e in ev)
        profiles.append({'axis':axis,'low':lo,'high':hi,'efficiency':ratio(k,len(ev),'target primary capture / generated in this bin')})
emission={}
for nucleus in [(1,1),(64,155),(64,157)]:
    subset=[c for c in ct if (steps[(c['event_id'],c['neutron_track_id'])]['Z'],steps[(c['event_id'],c['neutron_track_id'])]['A'])==nucleus]
    emission[f'Z{nucleus[0]}_A{nucleus[1]}']={'count':len(subset),'direct_gamma_energy_MeV':summary([c['gamma_energy_MeV'] for c in subset]),
        'gamma_multiplicity':dict(Counter(c['gamma_count'] for c in subset)),
        'capture_time_us':summary([c['time_ns']/1000 for c in subset])}
# Identify gamma descendants by ancestry from stored IDs, then count actual target/world crossings.
families={}
import itertools
for eid,group in itertools.groupby(read(baseline/'tracks.jsonl'),key=lambda t:t['event_id']):
    ts=list(group); byid={t['track_id']:t for t in ts}; members=set()
    for t in ts:
        if t['pdg']!=22:continue
        cur=t
        while cur['parent_id'] and cur['parent_id'] in byid:
            if cur['start_process']=='nCapture':members.add(t['track_id']);break
            cur=byid[cur['parent_id']]
    families[eid]=members
gamma_left=set();gamma_world=set()
for b in read(baseline/'boundary_steps.jsonl'):
    if b['pdg']==22 and b['event_id'] in capmap and b['track_id'] in families[b['event_id']]:
        if b['from'].startswith('target_GdLS') and not b['to'].startswith('target_GdLS'):gamma_left.add(b['event_id'])
        if b['to']=='OUTSIDE_WORLD':gamma_world.add(b['event_id'])
extra={'generator_bin_profiles':profiles,'emission_by_capture_nucleus':emission,
       'capture_gamma_ever_leaves_target':ratio(len(gamma_left),len(ct),'at least one capture-descendant gamma crosses target boundary / primary target captures; no gamma energy threshold'),
       'capture_gamma_world_escape':ratio(len(gamma_world),len(ct),'at least one capture-descendant gamma leaves world / primary target captures; no energy threshold')}
(OUT/'truth_diagnostics.json').write_text(json.dumps(extra,indent=2))

bundle={'schema':'S09_response_efficiency_bundle_v1','status':'conditional','enable_gui_correction':False,
  'stages':[
    {'stage':'generated_IBD','denominator':'requested source events','definition':'one positron and one neutron at shared vertex; weight=1','status':'validated'},
    {'stage':'target_capture','denominator':'generated source events','definition':'primary neutron nCapture in target; counts and conditional ratios per scenario','status':'conditional'},
    {'stage':'energy_deposition','denominator':'target captures or generated events, explicitly separated in each scan entry','definition':'unquenched MeV of truth ancestry; ideal thresholds only','status':'conditional'},
    {'stage':'optical_PMT','denominator':'events with relevant energy deposition','value':None,'status':'unvalidated','reason':'optical transport disabled; measured optical/PMT response unavailable'},
    {'stage':'trigger_recording','denominator':'physical prompt/delayed signals at PMT/electronics','value':None,'status':'unvalidated','reason':'main AND comparator, busy, sampling and recording not simulated'},
    {'stage':'reconstruction','denominator':'recorded prompt/delayed waveforms','value':None,'status':'unvalidated','reason':'no waveforms/digitization; DSP 60 ns gate and saturation not modeled'},
    {'stage':'S03_selection','denominator':'reconstructed records/pairs after explicitly chosen previous stages','value':None,'status':'unvalidated','reason':'ADC calibration, stream multiplicity, trigger and veto response missing'},
    {'stage':'muon_veto','denominator':'specified external muon population and associated backgrounds','value':None,'status':'unvalidated','reason':'veto dimensions/placement and external muon generation/detection unconfirmed'}],
  'capture_XS_assumption':'stationary-target capture cross sections inside wrapper, thermal scattering and final states unchanged',
  'scope':'Only generated-source truth efficiencies under listed assumptions. No ADC, PMT, trigger, reconstruction, veto or absolute efficiency.',
  'data_config_hash':plot['dt']['config_hash'],'data_use':'scope reference only, not approved efficiency calibration',
  'source_id_definition':'(run config SHA256, event_id); prompt and neutron are primaries in same source event',
  'scenarios':analyses,'scenario_endpoint_shifts':shifts,'systematic_total':None,
  'systematic_interpretation':'scenario differences include independent MC statistics; endpoints are analyst-chosen, not confidence bounds or measured batch tolerances',
  'evaluated_systematics':['assumed elemental Gd mass fraction 0.05,0.1,0.2 wt%','full versus 2 L underfill','closed reference shielding versus air endpoint','truth capture deposition window 100,1000,10000 ns'],
  'unevaluated_systematics':['actual concentration basis/chemistry/density','veto geometry/material and actual shield gaps','bound thermal scattering material mapping','nuclear model/data and DICEBOX validation; stationary-target capture XS approximation','reactor spectrum/direction','optical/PMT/electronics','ADC saturation/60 ns DSP gate','trigger AND/busy/recording','reconstruction and all S03 selection cuts','background purity/selection acceptance'],
  'artifacts':[fingerprint(p) for p in sorted(OUT.glob('*')) if p.is_file()],
  'analysis_code_fingerprints':[fingerprint(p) for p in sorted(STUDY.glob('*')) if p.is_file()],
  'study_evidence':[fingerprint(BASE/f) for f in ['input_register.json','environment_fingerprints.json','statistics_plan.json','run_dispositions.json','accepted_time_window_replay.json']],
  'run_evidence':{name:{fn:fingerprint(BASE/'runs'/name/fn) for fn in ['config.json','run.mac','runtime.json','loaded_db.json','run_result.json','analysis.json','truth.root','events.jsonl','captures.jsonl','capture_steps.jsonl','tracks.jsonl','boundary_steps.jsonl','isotope_draws.jsonl','stacking_audit.json']} for name in names}}
(BASE/'response_efficiency.json').write_text(json.dumps(bundle,indent=2))
print(json.dumps(rows,indent=2))
