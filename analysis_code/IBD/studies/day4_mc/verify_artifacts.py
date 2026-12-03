#!/usr/bin/env python3
"""Check the published S09 bundle and write a catalog of final artifacts."""
from pathlib import Path
import json
import re
from run import BASE, STUDY, fingerprint


def check_fp(item):
    assert fingerprint(item['path'])==item, item['path']


def main():
    bundle=json.loads((BASE/'response_efficiency.json').read_text())
    dispositions=json.loads((BASE/'run_dispositions.json').read_text())
    assert bundle['status']=='conditional' and bundle['enable_gui_correction'] is False
    assert bundle['systematic_total'] is None
    accepted={e['run'] for e in dispositions['runs'] if e['role']=='accepted_production'}
    assert set(bundle['scenarios'])==accepted and len(accepted)==6
    assert sum(a['source_event_count'] for a in bundle['scenarios'].values())==15000
    checked=0
    for name,a in bundle['scenarios'].items():
        path=BASE/'runs'/name
        config=json.loads((path/'config.json').read_text())
        assert a==json.loads((path/'analysis.json').read_text())
        assert a['status']=='conditional' and all(a['checks'].values())
        assert config['settings']['capture_model']=='recomputed_hp_static'
        assert config['settings']['stacking_policy']=='named_enum'
        check_fp(config['executable'])
        for item in config['files']+config['libraries']:
            check_fp(item);checked+=1
        for item in config['code']:
            if Path(item['path']).name in ['day4_rat.cc','run.py','CMakeLists.txt']:
                check_fp(item)
        for item in bundle['run_evidence'][name].values():
            check_fp(item);checked+=1
        assert json.loads((path/'isotope_verification.json').read_text())['status']=='validated'
    for e in dispositions['runs']:
        check_fp(e['config']);check_fp(e['analysis'])
        if e['role']=='rejected_diagnostic_only':
            assert json.loads(Path(e['analysis']['path']).read_text())['status']=='unvalidated'
    for group in ['artifacts','analysis_code_fingerprints','study_evidence']:
        for item in bundle[group]:
            check_fp(item);checked+=1
    for p in STUDY.glob('*.py'):
        compile(p.read_text(),str(p),'exec')
    project=STUDY.parent.parent
    docs=[project/'docs/research/S09_report_KO.md',project/'docs/handoff/S09.md']
    for p in docs:
        for target in re.findall(r'\]\(([^)]+)\)',p.read_text()):
            if target.startswith(('http:','https:')):
                continue
            assert (p.parent/target).exists(), (p,target)
    assert json.loads((BASE/'preservation_after.json').read_text())['status']=='pass'
    assert json.loads((BASE/'gui_export_verify.json').read_text())['status']=='pass'
    for name in ['pilot_static_200','accepted_baseline_w01_full_5000']:
        assert json.loads((BASE/'runs'/name/'root_verification.json').read_text())['status']=='validated'
    result={'status':'pass','scope':'artifact consistency, source/config/loaded-output fingerprints, publication status and local report links',
        'accepted_runs':len(accepted),'accepted_events':15000,'fingerprints_checked':checked,
        'GUI_correction_enabled':False,'DAY4_physical_efficiency_validated':False,
        'limitations':'Does not add detector calibration or nuclear-model validation; prior full preservation audit recorded separately'}
    (BASE/'final_verification.json').write_text(json.dumps(result,indent=2))
    paths=set(docs)
    paths.update(p for p in STUDY.glob('*') if p.is_file())
    paths.update(p for p in BASE.glob('*.json') if p.name!='artifact_catalog.json')
    paths.update(p for p in (BASE/'comparison').glob('*') if p.is_file())
    paths.add(BASE/'build/day4_rat')
    for name in accepted|{'pilot_static_200','pilot_static_replay_200'}:
        paths.update(p for p in (BASE/'runs'/name).glob('*.json') if p.is_file())
    paths.update((BASE/'reference_sources').glob('*'))
    catalog={'schema':'S09_artifact_catalog_v1','status':'conditional',
        'scope':'Final study sources, reports, summaries and accepted-run JSON; raw MC/config-file/library hashes additionally nested in response_efficiency.json and per-run config/run_result',
        'files':[fingerprint(p) for p in sorted(paths) if p.is_file()]}
    (BASE/'artifact_catalog.json').write_text(json.dumps(catalog,indent=2))
    print(json.dumps(result,indent=2));print('Catalog entries:',len(catalog['files']))


if __name__=='__main__':
    main()
