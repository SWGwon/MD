#!/usr/bin/env python3
"""Snapshot input evidence and test isotope sanity against installed nuclear data."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import zlib
import numpy as np
from run import BASE, RAT, SIM, STUDY, fingerprint

rows=[
 ('gd_reported','user_confirmed','0.1% Gd-LS','current user','concentration basis still unknown'),
 ('shield_thickness','user_confirmed','HDPE 100 mm + Pb 50 mm','current user','actual faces/order/gaps unknown'),
 ('veto_layout','user_confirmed','two veto counters side by side behind shielding','current user','dimensions/material/distance/orientation unknown'),
 ('channel_roles','user_confirmed','main ch0/1; veto ch2 OR ch3','current user','MC has no veto volumes or ch2/3 response'),
 ('gd_mass_fraction','assumption','0.001; alternate 0.0005,0.002','S09 scenarios','not a user-confirmed mass fraction'),
 ('fill','assumption','full 28.964242428 L; -2 L alternative','reference geometry','actual fill/mass missing'),
 ('density','local_reference','0.860 kg/L','simulation/ratdb/MD/MATERIALS.ratdb','actual batch density/composition uncertain'),
 ('nominal_gain','local_record_of_prior_user_information','target main gain 1e7; DAY3 to DAY4 HV unchanged','source_comparison/source_report.md','run-specific measured SPE gains and uncertainty not established'),
 ('energy_calibration','unconfirmed','no validated DAY4 MeV calibration found','S07/S08 and source report','source features and nominal NPE do not establish ADC to MeV'),
 ('optical_coupling','local_reference','RTV27905 effective gel, provisional PTFE/H6527 models','simulation geometry/optics','DAY4 equivalence unknown'),
 ('trigger','local_data_verified','main AND mask3,15 mV,123 ADC; veto record-only','S07 verified DAY4 metadata','turn-on/busy/short-dt efficiency missing'),
 ('record','local_data_verified','1030 samples,2 ns/sample,all ch0-3 recorded','DAY4 inventory','waveform full RAW unavailable'),
 ('dsp','local_data_verified','schema3 signed peak [-20,+40) ns; short=charge alias','DAY4 metadata and producer','not implemented in truth MC; saturation not modeled'),
 ('reactor_spectrum','assumption','RAT IBD[default],1.85-8.15 MeV,apply_xs=1','RAT IBD.ratdb','not site reactor power/burnup/baseline/oscillation'),
 ('positions_directions','assumption','uniform liquid volume including ports, isotropic neutrino direction','S09 run.mac','not actual directional flux or surveyed proton distribution'),
 ('shield_geometry','assumption','all-face nested HDPE/Pb reference; air endpoint as sensitivity','reference MD.geo and S09 run.mac','actual faces/order/gaps not established; air endpoint is not DAY4'),
 ('capture_XS','assumption','recomputed_hp_static: stationary-target capture cross sections only','S09 wrapper and isotope_verification.json','temperature/Doppler systematic and neutron-source validation remain open'),
 ('bound_scattering','local_runtime_verified','thermal scattering process loaded; registered material mapping count 0','accepted baseline stdout.log','no validated material-specific S(a,b) mapping; includes installed isotope-data substitutions'),
 ('muon_history','unavailable','no independent veto trigger','DAY4 metadata','IBD MC cannot reconstruct missing external muons'),
]
BASE.mkdir(exist_ok=True)
(BASE/'input_register.json').write_text(json.dumps([dict(zip(['input','status','value','evidence','limit'],r)) for r in rows],indent=2))
files=[
 SIM/'env.sh', SIM/'versions.env', RAT.parent/'install.lock',
 Path('/home/sgwon/MD/data/field_test/analysis_20260909/source_comparison/source_report.md'),
 Path('/home/sgwon/MD/data/field_test/analysis_20260909/source_comparison/common_charge_summary_npe.csv'),
 Path('/home/sgwon/MD/analysis_code/data_mc_systematics/trigger/README.md'),
 Path('/home/sgwon/MD/analysis_code/data_mc_comparison/README.md'),
]
src=RAT.parent/'src/src'
for pattern in ['**/PhysicsList.cc','**/GLG4SteppingAction.cc','**/StackingAction.cc','**/Dicebox158Gd.cc','**/IBDgen.cc','**/VertexGen_IBD.cc','**/PosGen_RegexFill.cc','**/GLG4PrimaryGeneratorAction.cc','**/Gsim.cc','**/Trajectory.cc','**/OutROOTProc.cc','**/OutNtupleProc.cc','**/Materials.cc']:
    files.extend(src.glob(pattern))
ldd=subprocess.check_output(['ldd',str(BASE/'build/day4_rat')],text=True)
(BASE/'linked_libraries.txt').write_text(ldd)
for line in ldd.splitlines():
    match=re.search(r'=> (/\S+)',line)
    if match: files.append(Path(match[1]))
files.extend((RAT/'share/RAT/models').rglob('*'))
evidence=[fingerprint(p) for p in sorted(set(files)) if p.is_file()]
datasets={}
dataset_paths={line.split()[1]:line.split()[2] for line in subprocess.check_output(['geant4-config','--datasets'],text=True).splitlines()}
dataset_paths.update({k:v for k,v in os.environ.items() if k.startswith('G4') and k.endswith('DATA')})
for key,value in dataset_paths.items():
    if Path(value).is_dir():
        entries=[fingerprint(p) for p in sorted(Path(value).rglob('*')) if p.is_file()]
        datasets[key]={'path':value,'count':len(entries),'files':entries}
env={'evidence':evidence,'datasets':datasets,'versions':{
    'rat':subprocess.check_output(['rat','--version'],text=True,cwd=BASE),
    'root':subprocess.check_output(['root-config','--version'],text=True).strip(),
    'geant4':subprocess.check_output(['geant4-config','--version'],text=True).strip()},
    'note':'G4 dataset catalogs cover all installed files in declared data environments; runtime process/model and loaded RATDB snapshots are per-run.'}
(BASE/'environment_fingerprints.json').write_text(json.dumps(env,indent=2))

# A diagnostic consistency test, not an efficiency reweighting or a Doppler-exact oracle.
ndl=Path(dataset_paths['G4NEUTRONHPDATA'])
abund={152:.002,154:.0218,155:.148,156:.2047,157:.1565,158:.2484,160:.2186}
tables={}
for a in abund:
    p=ndl/f'Capture/CrossSection/64_{a}_Gadolinium.z'
    data=np.fromstring(zlib.decompress(p.read_bytes()).decode(),sep=' ')
    assert len(data[3:])==int(data[2])*2
    tables[a]=data[3:].reshape(-1,2)
test={}
for name in ['pilot_v3_w01_full_200','pilot_classic_hp_200','pilot_final_200','pilot_static_200']:
    steps=[json.loads(s) for s in (BASE/'runs'/name/'capture_steps.jsonl').read_text().splitlines()]
    gd=[s for s in steps if s['Z']==64 and s['neutron_pre_ke_MeV']*1e6<.1]
    expected=[]
    for s in gd:
        e=s['neutron_pre_ke_MeV']*1e6
        xs={a:abund[a]*np.interp(e,t[:,0],t[:,1]) for a,t in tables.items()}
        expected.append((xs[155]+xs[157])/sum(xs.values()))
    obs=sum(s['A'] in [155,157] for s in gd)
    test[name]={'thermal_Gd_captures':len(gd),'observed_A155_or_A157':obs,
                'expected_sum_static_G4NDL_probability':sum(expected),
                'scope':'Gd captures with incident neutron E<0.1 eV; abundance times tabulated isotope capture XS, no Doppler convolution',
                'passed_gross_sanity':obs/len(gd)>.9}
(BASE/'isotope_sanity.json').write_text(json.dumps({'results':test,
    'conclusion':'Installed nRadCaptureHP isotope assignment fails gross sanity. recomputed_hp_static with named enum stacking selected for conditional studies. Root cause not established; no upstream library modified.',
    'sources':'Geant4 v11.4.0 source snapshots in reference_sources and installed G4NDL4.7.1'},indent=2))
print('Input evidence, runtime dependency hashes, and isotope sanity saved')
