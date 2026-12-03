#!/usr/bin/env python3
"""Independent raw G4NDL table check of H/Gd capture-isotope probabilities."""
import json
from pathlib import Path
import zlib
import numpy as np
from run import BASE

def verify(path):
    draws=[json.loads(l) for l in (path/'isotope_draws.jsonl').read_text().splitlines()]
    steps=[json.loads(l) for l in (path/'capture_steps.jsonl').read_text().splitlines()]
    assert len(draws)==len(steps)>0, 'capture draw/step count mismatch'
    runtime=json.loads((path/'runtime.json').read_text())
    elements={int(e['Z']):e for v in runtime['volumes'] if v['name']=='target_GdLS' for e in v['elements']}
    tables={}
    for z,word in [(1,'Hydrogen'),(64,'Gadolinium')]:
        for iso in elements[z]['isotopes']:
            a=iso['A'];p=Path(f'/usr/local/share/Geant4/data/G4NDL4.7.1/Capture/CrossSection/{z}_{a}_{word}.z')
            raw=np.fromstring(zlib.decompress(p.read_bytes()).decode(),sep=' ')
            tables[z,a]=raw[3:].reshape(-1,2)
    max_error=0;checked=0;expected=0.;variance=0.;observed=0
    for d,s in zip(draws,steps):
        assert d['Z']==s['Z'], 'capture element mismatch'
        if d['Z'] not in [1,64]:continue
        assert d['event_id']==s['event_id'] and d['chosen_A']==s['A']
        z=d['Z'];energy=s['neutron_pre_ke_MeV']*1e6
        values={iso['A']:iso['abundance']*np.interp(energy,tables[z,iso['A']][:,0],tables[z,iso['A']][:,1]) for iso in elements[z]['isotopes']}
        total=sum(values.values());pred={a:v/total for a,v in values.items()}
        error=max(abs(p-pred[a]) for a,p in d['probabilities']);max_error=max(max_error,error);checked+=1
        if z==64:
            p=pred[155]+pred[157];expected+=p;variance+=p*(1-p);observed+=int(s['A'] in [155,157])
    # Independent interpolation can differ slightly from G4 log-bin table lookup.
    assert checked>0 and max_error<1e-3, max_error
    result={'status':'validated','scope':'stationary target XS probabilities only, H and Gd',
      'checked_capture_draws':checked,'max_probability_difference':max_error,'absolute_probability_tolerance':1e-3,
      'Gd_A155_A157_observed':observed,'Gd_A155_A157_expected':expected,'expected_count_sd':float(np.sqrt(variance)),
      'limitations':'not a thermal Doppler calculation or neutron-calibration validation'}
    (path/'isotope_verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);verify(ap.parse_args().run)
