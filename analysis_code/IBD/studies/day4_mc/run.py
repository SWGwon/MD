#!/usr/bin/env python3
"""Create a fresh, auditable RAT overlay and run one conditional truth scenario."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

STUDY = Path(__file__).resolve().parent
BASE = Path('/home/sgwon/MD/results/ibd/gui/S09')
SIM = Path('/home/sgwon/MD/simulation')
RAT = Path('/home/sgwon/MD/.deps/ratpac/install')

def fingerprint(path):
    p = Path(path)
    return {'path': str(p.resolve()), 'bytes': p.stat().st_size,
            'sha256': hashlib.file_digest(p.open('rb'), 'sha256').hexdigest()}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--name', required=True)
    ap.add_argument('--events', type=int, default=100)
    ap.add_argument('--seed', type=int, default=20260912)
    ap.add_argument('--gd-wt-percent', type=float, default=0.1)
    ap.add_argument('--underfill-liters', type=float, choices=[0., 2.], default=0.)
    ap.add_argument('--shield', choices=['closed_reference', 'air_control'], default='closed_reference')
    ap.add_argument('--event-window-ns', type=float, default=1e9)
    ap.add_argument('--overlap-check', action='store_true')
    ap.add_argument('--capture-model', choices=['installed', 'classic_hp', 'classic_hp_pe', 'recomputed_hp', 'recomputed_hp_static'], default='recomputed_hp_static')
    ap.add_argument('--stacking-policy', choices=['installed', 'named_enum'], default='named_enum')
    args = ap.parse_args()
    if Path(args.name).name != args.name or args.name in ['.', '..']:
        ap.error('name must be one directory component')
    if not (0 < args.gd_wt_percent < 1 and args.events > 0 and 0 < args.seed < 2147483647):
        ap.error('invalid concentration, events, or seed')
    if not 0 < args.event_window_ns < 1e10:
        ap.error('window must be positive and smaller than source spacing (10 s)')
    out = BASE / 'runs' / args.name
    out.mkdir(parents=True, exist_ok=False)
    shutil.copytree(SIM / 'ratdb/MD', out / 'MD')
    shutil.copytree(RAT / 'share/RAT/ratdb', out / 'ratshare/ratdb')
    # RAT uses RATSHARE/models too. These files remain read-only and fingerprinted.
    (out / 'ratshare/models').symlink_to(RAT / 'share/RAT/models', target_is_directory=True)
    w = args.gd_wt_percent / 100
    ppo, bis = 0.00149775, 2.99550e-7
    commands = [
        '/control/verbose 1', '/run/verbose 1',
        f'/rat/db/load {out}/MD',
        f'/rat/db/set DETECTOR geo_file "{out}/MD/MD.geo"',
        f'/rat/db/set MATERIAL[GdLS_RENE] matprop [{w:.17g},{ppo:.17g},{bis:.17g},{1-w-ppo-bis:.17g}]',
        '/rat/physics/enableCerenkov false',
    ]
    if args.underfill_liters:
        commands += [
            '/rat/db/set GEO[target_GdLS] size [500.0,85.0,79.1176470588235]',
            '/rat/db/set GEO[target_GdLS] position [0.0,0.0,-18.8823529411765]',
            '/rat/db/set GEO[air_headspace_underfill_2L] enable 1',
            '/rat/db/set GEO[ptfe_headspace_to_vessel] enable 1',
        ]
    if args.shield == 'air_control':
        commands += ['/rat/db/set GEO[lead_shield] material "air"',
                     '/rat/db/set GEO[hdpe_shield] material "air"']
    commands += ['/run/initialize']
    if args.capture_model == 'classic_hp':
        commands += ['/day4/useClassicHPCapture']
    if args.capture_model == 'classic_hp_pe':
        commands += ['/day4/useClassicHPCapturePE']
    if args.capture_model == 'recomputed_hp':
        commands += ['/day4/recomputeCaptureIsotopes']
    if args.capture_model == 'recomputed_hp_static':
        commands += ['/day4/recomputeCaptureIsotopesStatic']
    if args.stacking_policy == 'named_enum':
        commands += ['/day4/fixStacking']
    commands += [
        '/day4/installStepping',
        '/rat/physics/scintillation/off',
        '/tracking/storeTrajectory 1',
        '/tracking/setMaxGlobalTime 0',
        '/generator/clear',
        f'/generator/event_window {args.event_window_ns:.17g}',
        '/generator/add combo ibd:regexfill:uniform',
        '/generator/ibd/spectrum default',
        '/generator/ibd/neutron true',
        '/generator/ibd/positron true',
        '/generator/rate/set 0.1',
        '/generator/pos/set ^target_GdLS(_port_(plus|minus))?$',
        '/generator/vtx/set 0.0 0.0 0.0',
        '/rat/proc day4truth',
        '/rat/proc count', '/rat/procset update 100',
        '/rat/proclast outroot',
    ]
    if args.overlap_check:
        commands += ['/geometry/test/resolution 10000', '/geometry/test/run']
    commands += [f'/run/beamOn {args.events}', '/day4/flush']
    macro = out / 'run.mac'
    macro.write_text('\n'.join(commands) + '\n')
    exe = BASE / 'build/day4_rat'
    cmd = [str(exe), '-s', str(args.seed), '-o', str(out/'truth.root'),
           '-l', str(out/'rat.log'), str(macro)]
    config = {'schema': 'day4_mc_study_v1', 'status': 'conditional' if args.capture_model=='recomputed_hp_static' and args.stacking_policy=='named_enum' else 'unvalidated', 'settings': vars(args),
        'capture_XS_assumption': 'Stationary-target capture isotope cross sections, no Doppler integration inside capture XS wrapper only; neutron elastic scattering and final-state thermal treatment retain installed defaults',
        'applicability': 'Assumed elemental Gd mass fraction; reference detector; no DAY4 ADC or veto efficiency',
        'generator': {'spectrum': 'RAT IBD[default], cross-section sampled, generic not site reactor',
                      'direction': 'isotropic assumption', 'position': 'volume-weighted uniform liquid including end ports',
                      'event_weight': 1, 'spacing_s': 10, 'rate_interpretation': 'isolated MC event scheduling, not physical flux'},
        'response': {'optical': 'disabled', 'PMT': 'not evaluated', 'trigger_recording': 'not modeled',
                     'reconstruction': 'not modeled', 'S03_ADC_selection': 'unvalidated', 'veto_efficiency': 'unvalidated'},
        'delayed_edep_definition': 'capture-born descendants, deposited at [capture,capture+1000) ns; unquenched MeV, not DSP charge',
        'physics': 'RAT PhysicsList : Shielding + thermal neutron scattering; RAT DICEBOX on Gd157 capture; capture_model='+args.capture_model,
        'command': cmd,
        'files': [fingerprint(p) for p in sorted(out.rglob('*')) if p.is_file()],
        'code': [fingerprint(p) for p in sorted(STUDY.glob('*')) if p.is_file()],
        'executable': fingerprint(exe),
        'libraries': [fingerprint(p) for p in (RAT/'lib').glob('*.so')],
    }
    (out/'config.json').write_text(json.dumps(config, indent=2))
    env = dict(os.environ, RATSHARE=str(out/'ratshare'))
    start = time.monotonic()
    with (out/'stdout.log').open('w') as log:
        r = subprocess.run(['/usr/bin/time', '-v', '-o', str(out/'resource_usage.txt'), *cmd],
                           cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT)
    result = {'returncode': r.returncode, 'wall_seconds': time.monotonic()-start,
              'environment': {k:v for k,v in env.items() if k.startswith('G4') or k in ['RATROOT','RATSHARE','LD_LIBRARY_PATH']},
              'config': fingerprint(out/'config.json'),
              'artifacts': [fingerprint(p) for p in sorted(out.glob('*')) if p.is_file()]}
    (out/'run_result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({'run': str(out), 'returncode': r.returncode, 'wall_seconds': result['wall_seconds']}))
    raise SystemExit(r.returncode)

if __name__ == '__main__':
    main()
