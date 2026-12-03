#!/usr/bin/env python3
"""Validate independent truth tables and compute conditional unweighted efficiencies."""
import argparse
from collections import Counter, defaultdict
import itertools
import json
from pathlib import Path
import re
import numpy as np

def read(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)

def ratio(k, n, definition):
    if n == 0:
        return dict(numerator=k, denominator=n, value=None, definition=definition, status='unvalidated')
    p=k/n
    # Wilson score interval with z=1, and ordinary binomial standard error.
    center=(p+1/(2*n))/(1+1/n)
    half=np.sqrt(p*(1-p)/n+1/(4*n*n))/(1+1/n)
    return dict(numerator=k, denominator=n, value=p, stat_se=np.sqrt(p*(1-p)/n),
                wilson_68=[center-half,center+half], definition=definition,
                weights='all 1; independent source events', status='conditional')

def summary(x):
    x=np.array(x, dtype=float)
    return {'n':len(x),'mean':float(x.mean()) if len(x) else None,
            'mean_se':float(x.std(ddof=1)/np.sqrt(len(x))) if len(x)>1 else None,
            'quantile_05_50_95':np.quantile(x,[.05,.5,.95]).tolist() if len(x) else []}

def analyze(path):
    config=json.loads((path/'config.json').read_text())
    runtime=json.loads((path/'runtime.json').read_text())
    events=list(read(path/'events.jsonl')); caps=list(read(path/'captures.jsonl'))
    steps=list(read(path/'capture_steps.jsonl'))
    n=config['settings']['events']; checks={}
    checks['event_count_and_ids']=len(events)==n and [e['event_id'] for e in events]==list(range(n))
    checks['two_shared_primaries']=all(e['primary_count']==2 and [p['pdg'] for p in e['primaries']]==[-11,2112]
        and e['primaries'][0]['position_mm']==e['primaries'][1]['position_mm']
        and e['primaries'][0]['time_ns']==e['primaries'][1]['time_ns']==0 for e in events)
    checks['positive_primary_energies']=all(p['ke_MeV']>0 for e in events for p in e['primaries'])
    checks['all_unit_weights']=all(e['weight']==1 for e in events)
    checks['parentage_complete']=all(e['missing_parents']==0 for e in events)
    checks['no_optical_tracks']=all(e['optical_tracks']==0 for e in events)
    checks['edep_ancestry_closure']=all(abs(e['prompt_target_edep_MeV']+e['neutron_family_target_edep_MeV']-e['total_target_edep_MeV'])<1e-8 for e in events)
    cs={(s['event_id'],s['track_id']):s for s in steps}
    checks['capture_step_join']=len(cs)==len(caps)==sum(e['capture_count'] for e in events)
    checks['capture_time_volume_join']=all((c['event_id'],c['neutron_track_id']) in cs
        and abs(c['time_ns']-cs[(c['event_id'],c['neutron_track_id'])]['time_ns'])<1e-7
        and c['volume']==cs[(c['event_id'],c['neutron_track_id'])]['volume'] for c in caps)
    checks['capture_nucleus_present']=all(s['Z']>0 and s['A']>0 and s['material'] for s in steps)
    excess_energy=[c.get('direct_capture_em_energy_MeV',float('inf'))-
        cs[(c['event_id'],c['neutron_track_id'])].get('capture_Q_MeV',0)-
        cs[(c['event_id'],c['neutron_track_id'])]['neutron_pre_ke_MeV'] for c in caps]
    checks['capture_EM_energy_upper_bound']=bool(excess_energy) and max(excess_energy)<.001
    deposited_excess=[c['capture_family_target_edep_MeV']+c['capture_family_outside_edep_MeV']-
        cs[(c['event_id'],c['neutron_track_id'])].get('capture_Q_MeV',0)-
        cs[(c['event_id'],c['neutron_track_id'])]['neutron_pre_ke_MeV'] for c in caps]
    checks['capture_deposited_energy_upper_bound']=bool(deposited_excess) and max(deposited_excess)<.001
    hydrogen=[c for c in caps if (cs[(c['event_id'],c['neutron_track_id'])]['Z'],cs[(c['event_id'],c['neutron_track_id'])]['A'])==(1,1)]
    checks['H_capture_single_gamma']=bool(hydrogen) and all(c['gamma_count']==1 for c in hydrogen)
    checks['nonnegative_delayed_energy']=all(c['capture_family_target_edep_MeV']>=0 for c in caps)
    checks['delayed_time_gate_order']=all(c['capture_target_edep_100ns_MeV']<=c['capture_family_target_edep_MeV']+1e-10
        and c['capture_family_target_edep_MeV']<=c['capture_target_edep_10000ns_MeV']+1e-10 for c in caps)
    checks['no_global_time_kill']=runtime['max_global_time_ns']==0
    tv=[v for v in runtime['volumes'] if v['name'] in ['target_GdLS','target_GdLS_port_plus','target_GdLS_port_minus']]
    vol=sum(v['solid_volume_mm3'] for v in tv)/1e6
    expected=28.964242428374252-config['settings']['underfill_liters']
    checks['target_volume']=abs(vol-expected)<1e-8
    checks['loaded_Gd_fraction']=all(abs(sum(e['mass_fraction'] for e in v['elements'] if e['Z']==64)-config['settings']['gd_wt_percent']/100)<1e-12 for v in tv)
    terminal=Counter(); left=set(); world=set(); gamma_escape=set(); track_count=0; track_checks=True
    for eid, group in itertools.groupby(read(path/'tracks.jsonl'), key=lambda t:t['event_id']):
        ts=list(group); byid={t['track_id']:t for t in ts}; track_count+=len(ts)
        track_checks &= len(byid)==events[eid]['track_count'] and all(t['parent_id']==0 or t['parent_id'] in byid for t in ts)
        neutron=byid[events[eid]['neutron_track_id']]; terminal[neutron['end_process']]+=1
        if neutron['target_exits']: left.add(eid)
    checks['track_ids_join']=bool(track_checks)
    for b in read(path/'boundary_steps.jsonl'):
        if b['pdg']==2112 and b['track_id']==events[b['event_id']]['neutron_track_id']:
            if b['to']=='OUTSIDE_WORLD': world.add(b['event_id'])
            if b['from'].startswith('target_GdLS') and not b['to'].startswith('target_GdLS'): left.add(b['event_id'])
    # Primary neutron capture is the denominator for the main efficiency cascade.
    primary=[c for c in caps if c['primary_neutron']]
    checks['one_primary_capture_per_source']=len({c['event_id'] for c in primary})==len(primary)
    cp={c['event_id']:c for c in primary}; ct=[c for c in primary if c['in_target']]
    cg=[c for c in ct if cs[(c['event_id'],c['neutron_track_id'])]['Z']==64]
    cw=[c for c in ct if 5000<=c['time_ns']<200000]
    anyw=[c for c in primary if 5000<=c['time_ns']<200000]
    eff={
      'capture_in_target_per_generated':ratio(len(ct),n,'primary neutron nCapture in target / generated IBD'),
      'capture_anywhere_per_generated':ratio(len(primary),n,'primary neutron nCapture in world / generated IBD'),
      'Gd_capture_in_target_per_generated':ratio(len(cg),n,'primary neutron capture on Z64 in target / generated IBD'),
      'Gd_fraction_given_target_capture':ratio(len(cg),len(ct),'capture on Z64 in target / all primary target captures'),
      'time_window_given_target_capture':ratio(len(cw),len(ct),'5 <= capture time - primary time < 200 us / primary target captures; truth times'),
      'target_capture_and_time_per_generated':ratio(len(cw),n,'primary target capture AND truth time in [5,200) us / generated IBD'),
      'primary_neutron_ever_leaves_target':ratio(len(left),n,'at least one target to nontarget crossing by primary neutron / generated IBD; returns allowed'),
      'primary_neutron_world_escape':ratio(len(world),n,'primary neutron crosses world boundary / generated IBD; not equivalent to target escape'),
      'capture_gamma_energy_outside_target':ratio(sum(c['capture_family_outside_edep_MeV']>0.001 for c in ct),len(ct),
         'capture descendants deposit >1 keV outside target within 1 us / primary target captures; includes recoil/conversion, not gamma count'),
    }
    response=[]
    for threshold in [.1,.5,1.,2.,4.,6.]:
        dtpass=[c for c in cw if c['capture_family_target_edep_MeV']>=threshold]
        pair=[c for c in dtpass if events[c['event_id']]['prompt_target_edep_MeV']>=.5]
        response.append({'delayed_threshold_MeV':threshold,
          'given_target_capture':ratio(sum(c['capture_family_target_edep_MeV']>=threshold for c in ct),len(ct),'delayed truth edep threshold / target captures'),
          'time_and_delayed_per_generated':ratio(len(dtpass),n,'target capture, [5,200) us, delayed deposited threshold / generated'),
          'prompt_time_delayed_per_generated':ratio(len(pair),n,'previous conditions AND prompt deposited >=0.5 MeV / generated; ideal response only')})
    log=(path/'stdout.log').read_text()
    exception_codes=re.findall(r'\*\*\* G4Exception : (\S+)',log)
    checks['only_known_optical_property_warnings']=all(code=='mat219' for code in exception_codes)
    checks['no_fatal_or_track_kill']=not any(s in log for s in ['COMMAND NOT FOUND','FatalException','Too many steps for this track','Too many zero steps','Aborting run','Segmentation'])
    checks['capture_tail_observed_no_transport_deferral']=all(c['time_ns']>=0 for c in caps) and not any('Defer' in p['name'] for p in runtime['neutron_processes'])
    # The installed model's isotope selection failed pilot sanity, so its physics is not accepted.
    model_ok=(config['settings'].get('capture_model','installed')=='recomputed_hp_static' and
              config['settings'].get('stacking_policy','installed')=='named_enum')
    checks['stationary_capture_XS_scope_recorded']=bool(runtime.get('capture_xs_stationary_target')) and not runtime.get('global_HP_neglect_Doppler',True)
    if (path/'isotope_draws.jsonl').exists():
        draws=list(read(path/'isotope_draws.jsonl'))
        checks['isotope_draw_join']=len(draws)==len(steps) and all(d['Z']==s['Z'] and d['chosen_A']==s['A'] and d['event_id']==s['event_id'] for d,s in zip(draws,steps))
        checks['H1_dominates_thermal_capture_sampling']=all(dict(d['probabilities']).get(1,0)>.999 for d in draws if d['Z']==1)
    else:
        checks['isotope_draw_join']=False
    result={'schema':'day4_mc_efficiency_v1','status':'conditional' if all(checks.values()) and model_ok else 'unvalidated',
        'checks':checks,'technical_checks_pass':all(checks.values()),'capture_model_accepted_for_conditional_study':model_ok,
        'known_optical_warning_codes':exception_codes,
        'maximum_direct_capture_EM_excess_over_Q_plus_neutron_ke_MeV':float(max(excess_energy)) if excess_energy and np.isfinite(max(excess_energy)) else None,
        'maximum_capture_deposited_excess_MeV':max(deposited_excess) if deposited_excess else None,
        'capture_energy_upper_bound_tolerance_MeV':.001,
        'all_neutron_capture_steps':len(caps), 'secondary_neutron_capture_steps':len(caps)-len(primary),
        'source_event_count':n,'track_count':track_count,'runtime_target_volume_L':vol,
        'runtime_target_mass_kg':sum(v['solid_volume_mm3']/1e6*v['density_kg_L'] for v in tv),
        'capture_nuclei':dict(Counter(f"Z{s['Z']}_A{s['A']}" for s in steps)),
        'capture_materials':dict(Counter(s['material'] for s in steps)),
        'primary_neutron_terminal_processes':dict(terminal),
        'efficiencies':eff,'ideal_deposited_response_scan':response,
        'capture_time_us_given_target':summary([c['time_ns']/1000 for c in ct]),
        'capture_time_us_given_target_Gd':summary([c['time_ns']/1000 for c in cg]),
        'delayed_edep_MeV_given_target':summary([c['capture_family_target_edep_MeV'] for c in ct]),
        'prompt_edep_MeV':summary([e['prompt_target_edep_MeV'] for e in events]),
        'gamma_emission_MeV_given_target_Gd':summary([c['gamma_energy_MeV'] for c in cg]),
        'max_capture_time_us':max(c['time_ns'] for c in caps)/1000 if caps else None,
        'max_all_track_time_ns':max(e['max_track_time_ns'] for e in events),
        'capture_gate_sensitivity_mean_MeV':{key:float(np.mean([c[key] for c in ct])) for key in
           ['capture_target_edep_100ns_MeV','capture_family_target_edep_MeV','capture_target_edep_10000ns_MeV','capture_target_edep_after_1000ns_MeV']},
        'systematic_total':None,
        'unvalidated_stages':['optical/PMT','trigger/recording','reconstruction','S03 ADC selection','muon veto','absolute rate'],
        'applicability':config['applicability'], 'config_sha256':json.loads((path/'run_result.json').read_text())['config']['sha256']}
    (path/'analysis.json').write_text(json.dumps(result,indent=2))
    print(path.name, result['status'], 'checks',all(checks.values()), 'capture',len(ct),'/',n,
          'Gd',len(cg),'mean_us',result['capture_time_us_given_target']['mean'])
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('runs',nargs='+',type=Path);a=ap.parse_args()
    for p in a.runs: analyze(p)
