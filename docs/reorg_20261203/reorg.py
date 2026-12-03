#!/usr/bin/env python3
"""Directory reorganisation of /home/sgwon/MD, 2026-12-03.

  python3 reorg.py plan     # write moves.tsv (old -> new, relative to MD root), move nothing
  python3 reorg.py move     # perform the moves listed in moves.tsv, write undo.sh
  python3 reorg.py rewrite FILE_OR_DIR...   # rewrite old path strings to new ones in text files

All moves are renames inside one filesystem (no copies). undo.sh reverses them.
"""
import os, re, sys
from pathlib import Path

MD = Path('/home/sgwon/MD')
HERE = Path(__file__).resolve().parent
TSV = HERE / 'moves.tsv'


def sample_of(name):
    if name.startswith('Co60_reflector_compare'):
        return 'Co60_reflector_compare'
    return re.split(r'_(?:prod|range|full|zoom|histograms|overlay|subtracted|compton)(?=[_.])', name)[0]


def build_plan():
    m = []  # (old, new) relative to MD
    R = MD / 'results'
    # 1. loose compton-edge outputs at results/ root -> results/compton_edge/by_sample/<sample>/
    for f in sorted(p.name for p in R.iterdir() if p.is_file()):
        if f == 'truck2_2d_story_20261007.zip':
            continue
        m.append((f'results/{f}', f'results/compton_edge/by_sample/{sample_of(f)}/{f}'))
    # 2. compton_edge outputs that lived inside the code folder
    for d in sorted((MD / 'analysis_code/compton_edge/results').iterdir()):
        m.append((f'analysis_code/compton_edge/results/{d.name}', f'results/compton_edge/{d.name}'))
    # 3. truck2 results
    for old, new in [
        ('truck2_20261002', '20261002_time_stability'),
        ('truck2_20261006', '20261006_campaign'),
        ('truck2_physics_20261006', '20261006_physics'),
        ('truck2_source_precision_20261006', '20261006_source_precision'),
        ('truck2_kps_20261006', '20261006_kps'),
        ('truck2_capture_20261007', '20261007_capture'),
        ('truck2_2d_story_20261007', '20261007_2d_story'),
        ('truck2_2d_story_20261007.zip', '20261007_2d_story.zip'),
        ('truck2_update_20261014', '20261014_update'),
        ('truck2_kps_full_20261014', '20261014_kps_full'),
        ('truck2_conference_figures_20261015', '20261015_conference_figures'),
        ('truck2_timeseries_20261015', '20261015_timeseries'),
    ]:
        m.append((f'results/{old}', f'results/truck2/{new}'))
    # 4. IBD results
    m += [('results/ibd_gui', 'results/ibd/gui'),
          ('results/ibd_gui_generalization_20261007', 'results/ibd/20261007_gui_generalization'),
          ('results/ibd_truck_integration_20261007', 'results/ibd/20261007_truck_integration')]
    # 5. data-vs-MC results (one from results/analysis, three from inside code folders)
    m += [('results/analysis/data_mc_optical_gel', 'results/data_mc/optical_gel'),
          ('analysis_code/data_mc_systematics/results', 'results/data_mc/systematics'),
          ('analysis_code/data_mc_template_fit/results', 'results/data_mc/template_fit'),
          ('analysis_code/co60_blind_holdout/results', 'results/data_mc/co60_blind_holdout'),
          ('analysis_code/data_mc_systematics/trigger/results', 'results/data_mc/trigger_emulation')]
    # 6. timestamped RAT runs -> results/simulation/runs/
    for d in sorted((R / 'simulation').iterdir()):
        if re.match(r'\d{8}T\d{6}Z_', d.name):
            m.append((f'results/simulation/{d.name}', f'results/simulation/runs/{d.name}'))
    # 7. truck2 analysis code -> analysis_code/truck2/<topic>/
    m.append(('analysis_code/truck2', 'analysis_code/truck2/time_stability'))
    for t in ['campaign', 'capture', 'kps', 'physics', 'source_precision']:
        m.append((f'analysis_code/truck2_{t}', f'analysis_code/truck2/{t}'))
    return m


def write_plan():
    m = build_plan()
    with open(TSV, 'w') as fh:
        fh.write('# old\tnew   (relative to /home/sgwon/MD)\n')
        for o, n in m:
            fh.write(f'{o}\t{n}\n')
    print(f'{len(m)} moves -> {TSV}')


def read_plan():
    return [tuple(l.rstrip('\n').split('\t')) for l in open(TSV) if l.strip() and not l.startswith('#')]


def do_moves():
    m = read_plan()
    for o, n in m:
        if not (MD / o).exists():
            sys.exit(f'missing source: {o}')
        if (MD / n).exists() and o != 'analysis_code/truck2':
            sys.exit(f'target exists: {n}')
    done = []
    tmp = 'analysis_code/.truck2_reorg_tmp'
    for o, n in m:
        src = MD / o
        if o == 'analysis_code/truck2':  # moving a folder into a child of its own name
            os.rename(src, MD / tmp)
            src = MD / tmp
        (MD / n).parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, MD / n)
        done.append((o, n))
    for d in ['results/analysis']:
        p = MD / d
        if p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    with open(HERE / 'undo.sh', 'w') as fh:
        fh.write('#!/usr/bin/env bash\n# Reverses the 2026-12-03 reorganisation (moves only; text rewrites are not undone).\nset -euo pipefail\ncd /home/sgwon/MD\nmkdir -p results/analysis\n')
        for o, n in reversed(done):
            if o == 'analysis_code/truck2':
                fh.write(f'mv "{n}" "{tmp}"\n')
                continue
            fh.write(f'mkdir -p "$(dirname "{o}")" && mv "{n}" "{o}"\n')
        fh.write(f'mv "{tmp}" analysis_code/truck2\n')
    os.chmod(HERE / 'undo.sh', 0o755)
    print(f'moved {len(done)}')


# ---------------------------------------------------------------- rewriting
def build_regex(external):
    pairs = read_plan()
    pairs.sort(key=lambda p: -len(p[0]))
    alt = '|'.join(re.escape(o) for o, _ in pairs)
    table = dict(pairs)
    if external:  # other projects: only absolute paths into MD
        pre = r'(?P<pre>/home/sgwon/MD/)'
    else:         # inside MD: absolute, $VAR/ or ${VAR}/ joined, or MD-root-relative
        pre = r'(?P<pre>/home/sgwon/MD/|\$\{?\w+\}?/|(?<![A-Za-z0-9_./$-]))'
    guard = r'(?!/(?:time_stability|campaign|capture|kps|physics|source_precision)(?![A-Za-z0-9_]))'
    rx = re.compile(pre + r'(?P<p>' + alt + r')(?![A-Za-z0-9_])' + guard)
    return rx, table


def rewrite(paths, external=False, dry=False):
    rx, table = build_regex(external)
    changed = 0
    for top in paths:
        top = Path(top)
        files = [top] if top.is_file() else [p for p in top.rglob('*') if p.is_file()]
        for f in files:
            if any(part in SKIP_DIRS for part in f.parts):
                continue
            ok = f.suffix in CODE_EXT or f.name in ('Makefile',) or (f.suffix == '.json' and 'configs' in f.parts)
            if external:
                ok = ok or f.suffix in ('.tex', '.txt')
            if not ok:
                continue
            try:
                if f.stat().st_size > 5_000_000:
                    continue
                s = f.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            t = rx.sub(lambda mm: mm.group('pre') + table[mm.group('p')], s)
            if t != s:
                n = sum(1 for _ in rx.finditer(s))
                print(f'{n:4d}  {f}')
                changed += 1
                if not dry:
                    f.write_text(t)
    print(f'{changed} files {"would change" if dry else "changed"}')


SKIP_DIRS = {'.git', '.venv', '.venv-s08', '__pycache__', '.pytest_cache', '.ruff_cache', 'cache', 'build',
             'node_modules', '.deps', 'reorg_20261203',
             # recorded outputs / evidence: keep byte-identical (some are hashed elsewhere)
             'results', 'generated', 'validation', 'runs', 'evidence'}
CODE_EXT = {'.py', '.sh', '.C', '.cpp', '.cc', '.h', '.hpp', '.mac', '.toml', '.md', '.cfg', '.ini', '.ratdb'}
SKIP_EXT = {'.root', '.png', '.pdf', '.jpg', '.jpeg', '.blend', '.blend1', '.so', '.pcm', '.d', '.npz', '.parquet',
            '.zip', '.stl', '.dxf', '.dat', '.log', '.jsonl', '.pyc'}

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'plan':
        write_plan()
    elif cmd == 'move':
        do_moves()
    elif cmd in ('rewrite', 'rewrite-dry', 'rewrite-ext', 'rewrite-ext-dry'):
        rewrite(sys.argv[2:], external='ext' in cmd, dry=cmd.endswith('dry'))
