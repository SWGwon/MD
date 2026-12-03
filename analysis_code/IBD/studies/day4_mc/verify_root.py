#!/usr/bin/env python3
"""Read the untouched RAT DS output independently of the research processor."""
import argparse
import json
from pathlib import Path
import ROOT

ROOT.gSystem.Load('/home/sgwon/MD/.deps/ratpac/install/lib/libRATEvent.so')

def verify(path):
    events=[json.loads(l) for l in (path/'events.jsonl').read_text().splitlines()]
    captures=[json.loads(l) for l in (path/'captures.jsonl').read_text().splitlines()]
    cs={(c['event_id'],c['neutron_track_id']):c for c in captures}
    f=ROOT.TFile.Open(str(path/'truth.root'),'READ'); tree=f.Get('T')
    assert tree.GetEntries()==len(events)
    target={'target_GdLS','target_GdLS_port_plus','target_GdLS_port_minus'}
    max_diff=0.; cap_count=0; nsteps=0; ntracks=0
    for eid in range(tree.GetEntries()):
        tree.GetEntry(eid); mc=tree.ds.GetMC(); expected=events[eid]
        assert mc.GetID()==eid and mc.GetMCParticleCount()==2
        assert mc.GetMCTrackCount()==expected['track_count']
        deposit=0.; ids=set(); parents=set()
        for i in range(mc.GetMCTrackCount()):
            tr=mc.GetMCTrack(i); ntracks+=1; ids.add(tr.GetID()); parents.add(tr.GetParentID())
            for j in range(tr.GetMCTrackStepCount()):
                s=tr.GetMCTrackStep(j); nsteps+=1
                if str(s.GetVolume()) in target:
                    deposit+=s.GetDepositedEnergy()
                if j and tr.GetPDGCode()==2112 and s.GetProcess()=='nCapture':
                    cap=cs[(eid,tr.GetID())];cap_count+=1
                    assert abs(cap['time_ns']-s.GetGlobalTime())<1e-7
                    assert str(s.GetVolume())==cap['volume']
        assert parents-{0} <= ids
        diff=abs(deposit-expected['total_target_edep_MeV']);max_diff=max(max_diff,diff)
        assert diff<1e-8, (eid,diff)
    assert cap_count==len(captures)
    result={'status':'validated','scope':'raw RAT DS count, parentage, capture process/time/volume and total target step edep versus independent output tables',
            'events':len(events),'tracks':ntracks,'steps':nsteps,'captures':cap_count,
            'max_edep_difference_MeV':max_diff,'edep_tolerance_MeV':1e-8,
            'capture_time_tolerance_ns':1e-7,'limitations':'transport/data calibration correctness not established by serialization closure'}
    (path/'root_verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);verify(ap.parse_args().run)
