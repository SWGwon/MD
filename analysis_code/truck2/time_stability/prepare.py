#!/usr/bin/env python3
"""Inventory chronological acquisition segments and use the IBD manifest validator."""
import json,sys
from pathlib import Path
import uproot
BASE=Path('/home/sgwon/MD');OUT=BASE/'results/truck2/20261002_time_stability'
sys.path.insert(0,str(BASE/'analysis_code/IBD/src'))
from ibd_analysis.io.manifest import ManifestBuilder
from ibd_analysis.io.cache import FileHashCache

def main():
    OUT.mkdir(exist_ok=True);(OUT/'cache').mkdir(exist_ok=True);rows=[]
    for p in sorted((BASE/'data/truck2').glob('*.root')):
        with uproot.open(p) as f:
            m=json.loads(str(f['RunMetadata']));t=f['phys_tree'];assert t.num_entries==m['recorded_events']
            rows.append(dict(file=p.name,path=str(p),bytes=p.stat().st_size,mtime_ns=p.stat().st_mtime_ns,
                tree_cycle=t.object_path,entries=t.num_entries,metadata=m,config=str(f['RunConfigExact']),
                group='mod004' if 'run004' in p.name else 'mod005' if '_mod_' in p.name else 'run001'))
    rows.sort(key=lambda r:r['metadata']['acquisition_start_unix_time'])
    # This campaign has a fixed 63-file scope; changed inputs need a new study output.
    assert len(rows)==63 and sum(r['entries'] for r in rows)==36643703
    (OUT/'inventory.json').write_text(json.dumps(rows,indent=2))
    for g in ['run001','mod004','mod005']:(OUT/f'{g}_config.conf').write_text(next(r['config'] for r in rows if r['group']==g))
    paths=[r['path'] for r in rows]
    builder=ManifestBuilder(hash_cache=FileHashCache(OUT/'hash_cache.json'),
        progress=lambda r:print(r['part'],r['status'],Path(r['path']).name,flush=True))
    m=builder.build(paths,dataset_label='truck2 0.6GdLS 2026-09-28--10-01',parts={p:i+1 for i,p in enumerate(paths)})
    (OUT/'manifest.json').write_text(m.model_dump_json(indent=2));(OUT/'manifest_validation.json').write_text(json.dumps(builder.report,indent=2))

if __name__=='__main__':main()
