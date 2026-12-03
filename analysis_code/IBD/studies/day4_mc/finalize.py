#!/usr/bin/env python3
"""Refresh run dispositions and independent checks without changing raw MC files."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
from analyze import analyze
from run import BASE, STUDY, fingerprint
from verify_isotopes import verify


def unvalidate(value):
    if isinstance(value, dict):
        if 'status' in value:
            value['status']='unvalidated'
        for child in value.values():
            unvalidate(child)
    elif isinstance(value, list):
        for child in value:
            unvalidate(child)


def main():
    entries=[]
    for path in sorted((BASE/'runs').iterdir()):
        if not (path/'config.json').exists():
            continue
        config=json.loads((path/'config.json').read_text())
        settings=config['settings']
        eligible=(settings.get('capture_model')=='recomputed_hp_static'
                  and settings.get('stacking_policy')=='named_enum')
        try:
            a=analyze(path)
        except (FileNotFoundError,KeyError) as exc:
            if eligible:
                raise
            a={'status':'unvalidated','technical_checks_pass':False,
               'reason':'Early instrumentation lacks complete audit fields',
               'missing_field_or_file':str(exc)}
        if eligible:
            assert a['technical_checks_pass'] and a['status']=='conditional', path
            verify(path)
            role='accepted_production' if path.name.startswith('accepted_') else 'accepted_pilot'
            reason='Passed recorded checks; conditional stationary-target capture XS study only'
        else:
            unvalidate(a)
            role='rejected_diagnostic_only'
            reason={
                'installed':'Installed isotope assignment fails sanity; original stacking also duplicates Gd157 EM output',
                'classic_hp':'Rejected after Gd capture EM energy audit',
                'classic_hp_pe':'Rejected after nonphysical H capture gamma multiplicity audit',
                'recomputed_hp':'Observed Doppler-path H1 XS=0; stationary-target variant used instead',
            }.get(settings.get('capture_model','installed'),'Not accepted for final study')
            a['exclusion_reason']=reason
        (path/'analysis.json').write_text(json.dumps(a,indent=2))
        entries.append({'run':path.name,'events':settings['events'],'seed':settings['seed'],
            'role':role,'status':a['status'],'reason':reason,
            'config':fingerprint(path/'config.json'),'analysis':fingerprint(path/'analysis.json')})
    result={'schema':'S09_run_dispositions_v1','authoritative_production_prefix':'accepted_',
        'warning':'Earlier final_* names and archived summaries do not identify accepted physics.',
        'total_executed_events':sum(e['events'] for e in entries),
        'accepted_production_events':sum(e['events'] for e in entries if e['role']=='accepted_production'),
        'accepted_pilot_events':sum(e['events'] for e in entries if e['role']=='accepted_pilot'),
        'replay_caveat':'Identical-seed window replay is not independent statistics; pilot events excluded from production ratios',
        'runs':entries}
    (BASE/'run_dispositions.json').write_text(json.dumps(result,indent=2))
    subprocess.run([sys.executable,str(STUDY/'compare.py')],check=True)
    # Check every file captured before S09, including all original simulation/S07/S08 files.
    before=json.loads((BASE/'preservation_before.json').read_text())
    changed=[];missing=[];after={}
    for name,old in before.items():
        p=Path(name)
        if not p.is_file():
            missing.append(name);continue
        now=fingerprint(p);after[name]={'bytes':now['bytes'],'sha256':now['sha256']}
        if after[name]!=old:
            changed.append(name)
    preservation={'status':'pass' if not changed and not missing else 'fail',
        'checked_original_files':len(before),'changed':changed,'missing':missing,'files':after,
        'scope':'Original simulation, S07/S08 and pre-existing IBD source/tests/configs/handoff/validation inventory; new S09 files excluded',
        'before_manifest':fingerprint(BASE/'preservation_before.json')}
    (BASE/'preservation_after.json').write_text(json.dumps(preservation,indent=2))
    assert preservation['status']=='pass', (changed,missing)
    print(json.dumps({k:v for k,v in result.items() if k!='runs'}))
    print('Preservation:',preservation['status'],len(before),'files')


if __name__=='__main__':
    main()
