#!/usr/bin/env python3
"""Read-only planning audit; uses installed PyROOT, not the future GUI backend.

Run: PYTHONPATH=/usr/local/lib python3 tools/inspect_day4.py
All-file metadata and timing scan; full feature scan on parts 01, 29, 58 only.
No cuts here constitute an IBD selection or a calibrated veto definition.
"""
import datetime as dt
import json
from pathlib import Path
import ROOT

BASE = Path(__file__).resolve().parents[1]
DATA = Path('/home/sgwon/MD/data/field_test/DAY4')
OUT = BASE / 'docs/inspection'
OUT.mkdir(parents=True, exist_ok=True)
ROOT.gROOT.SetBatch(True)
ROOT.gInterpreter.Declare(r'''
#include <TTree.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <sstream>
#include <iomanip>
#include <vector>
std::string day4_scan(TTree* t, bool features) {
  ULong64_t tt=0,prev=0,first=0,last=0;
  UInt_t id=0,counter=0,len=0,prev_id=0,prev_counter=0;
  UShort_t mask=0;
  double q[4]={},s[4]={},h[4]={},p[4]={},b[4]={};
  t->SetBranchStatus("*",0);
  auto bind=[&](const std::string& n,void* a){t->SetBranchStatus(n.c_str(),1);t->SetBranchAddress(n.c_str(),a);};
  bind("SyncTime_TTT",&tt); bind("EventID",&id); bind("BoardEventCounter",&counter);
  bind("RecordLength",&len); bind("ChannelMask",&mask);
  if(features) for(int c=0;c<4;c++) {
    std::string k="_CH"+std::to_string(c);
    bind("Charge"+k,&q[c]);bind("ShortCharge"+k,&s[c]);bind("PulseHeight"+k,&h[c]);
    bind("PulseStart_T0"+k,&p[c]);bind("Baseline"+k,&b[c]);
  }
  Long64_t neg=0,eq=0,id_bad=0,counter_bad=0,read_errors=0;
  std::map<unsigned long long,Long64_t> masks,lens;
  std::array<Long64_t,8> dcounts{};
  const double edges[]={0,1,2,5,10,100,200,1000}; // us, adjacent records only
  std::vector<double> deltas;
  std::array<std::vector<double>,4> qs,hs,ps,bs;
  Long64_t unequal[4]={},nonfinite[4]={},nonpositive[4]={},negative_t[4]={};
  Long64_t h30[4]={},h123[4]={},h500[4]={},rail[4]={};
  Long64_t veto30=0,veto123=0,veto500=0,both123=0,timing20=0;
  Long64_t n=t->GetEntries();
  for(Long64_t i=0;i<n;i++) {
    if(t->GetEntry(i)<=0){read_errors++; continue;}
    if(i==0)first=tt;
    else {
      if(tt<prev)neg++; else if(tt==prev)eq++;
      if(id!=prev_id+1)id_bad++;
      if(counter!=((prev_counter+1)&0xffffffu))counter_bad++;
      if(tt>=prev){double d=(tt-prev)*0.008; for(int j=0;j<8;j++)if(d<edges[j])dcounts[j]++;
        if(i%101==0)deltas.push_back(d);}
    }
    prev=tt;last=tt;prev_id=id;prev_counter=counter;masks[mask]++;lens[len]++;
    if(features){
      for(int c=0;c<4;c++){
        if(s[c]!=q[c])unequal[c]++;
        if(!std::isfinite(q[c])||!std::isfinite(s[c])||!std::isfinite(h[c])||!std::isfinite(p[c])||!std::isfinite(b[c]))nonfinite[c]++;
        if(q[c]<=0)nonpositive[c]++; if(p[c]<0)negative_t[c]++;
        if(h[c]>30)h30[c]++; if(h[c]>123)h123[c]++; if(h[c]>500)h500[c]++;
        if(b[c]-h[c]<=1)rail[c]++;
        if(i%101==0){qs[c].push_back(q[c]);hs[c].push_back(h[c]);ps[c].push_back(p[c]);bs[c].push_back(b[c]);}
      }
      if(h[2]>30||h[3]>30)veto30++;
      if(h[2]>123||h[3]>123)veto123++;
      if(h[2]>500||h[3]>500)veto500++;
      if(h[2]>123&&h[3]>123)both123++;
      if(std::abs(p[0]-p[1])<=20)timing20++;
    }
  }
  t->ResetBranchAddresses();t->SetBranchStatus("*",1);
  auto quant=[](std::vector<double>& v){std::sort(v.begin(),v.end()); std::ostringstream z;z<<std::setprecision(12)<<"[";
    const double fr[]={0,.01,.1,.5,.9,.99,1}; for(int i=0;i<7;i++){if(i)z<<",";if(v.empty())z<<"null";else z<<v[(size_t)(fr[i]*(v.size()-1))];}z<<"]";return z.str();};
  std::ostringstream o;o<<std::setprecision(14);
  o<<"{\"entries\":"<<n<<",\"first_ttt\":"<<first<<",\"last_ttt\":"<<last
   <<",\"ttt_decreases\":"<<neg<<",\"ttt_equal\":"<<eq<<",\"event_id_nonconsecutive\":"<<id_bad
   <<",\"counter_nonconsecutive_mod24\":"<<counter_bad<<",\"read_errors\":"<<read_errors;
  o<<",\"channel_masks\":{";bool sep=false;for(auto kv:masks){if(sep)o<<",";sep=true;o<<"\""<<kv.first<<"\":"<<kv.second;}o<<"}";
  o<<",\"record_lengths\":{";sep=false;for(auto kv:lens){if(sep)o<<",";sep=true;o<<"\""<<kv.first<<"\":"<<kv.second;}o<<"}";
  o<<",\"adjacent_dt_us_sample_quantiles\":"<<quant(deltas)<<",\"adjacent_dt_lt_us\":{";
  for(int j=0;j<8;j++){if(j)o<<",";o<<"\""<<edges[j]<<"\":"<<dcounts[j];}o<<"}";
  if(features){o<<",\"feature_scan\":{\"stride_for_quantiles\":101,\"channels\":[";
    for(int c=0;c<4;c++){if(c)o<<",";o<<"{\"channel\":"<<c<<",\"short_charge_unequal\":"<<unequal[c]
      <<",\"nonfinite\":"<<nonfinite[c]<<",\"charge_nonpositive\":"<<nonpositive[c]<<",\"negative_peak_time\":"<<negative_t[c]
      <<",\"height_gt30\":"<<h30[c]<<",\"height_gt123\":"<<h123[c]<<",\"height_gt500\":"<<h500[c]
      <<",\"low_rail_proxy\":"<<rail[c]<<",\"charge_quantiles\":"<<quant(qs[c])<<",\"height_quantiles\":"<<quant(hs[c])
      <<",\"peak_time_quantiles\":"<<quant(ps[c])<<",\"baseline_quantiles\":"<<quant(bs[c])<<"}";}
    o<<"],\"veto_or_height_gt30\":"<<veto30<<",\"veto_or_height_gt123\":"<<veto123
     <<",\"veto_or_height_gt500\":"<<veto500<<",\"veto_and_height_gt123\":"<<both123
     <<",\"main_abs_peak_dt_le20\":"<<timing20<<"}";
  }
  o<<"}";return o.str();
}
''')

rows = []
for i, path in enumerate(sorted(DATA.glob('*.root'))):
    f = ROOT.TFile.Open(str(path), 'READ')
    if not f or f.IsZombie():
        raise RuntimeError(f'Cannot open {path}')
    tree = f.Get('phys_tree')  # highest cycle only
    obj = f.Get('RunMetadata')
    meta = json.loads(str(obj.GetString()))
    params = {}
    strings = {}
    for key in f.GetListOfKeys():
        name = str(key.GetName())
        cls = str(key.GetClassName())
        if cls.startswith('TParameter<'):
            params[name] = f.Get(name).GetVal()
        elif cls == 'TObjString' and name != 'RunMetadata':
            strings[name] = str(f.Get(name).GetString())
    features = i in (0,28,57)
    scan = json.loads(str(ROOT.day4_scan(tree, features)))
    row = {'file': str(path), 'size_bytes':path.stat().st_size,
           'mtime_ns':path.stat().st_mtime_ns,
           'schema': {str(b.GetName()):str(b.GetListOfLeaves().At(0).GetTypeName()) for b in tree.GetListOfBranches()},
           'tree_cycles': [int(k.GetCycle()) for k in f.GetListOfKeys() if k.GetName()=='phys_tree'],
           'parameters': params, 'strings': strings, 'run_metadata':meta, 'scan': scan}
    rows.append(row)
    f.Close()
    print(f'{i+1:02d}/58 {path.name}: {scan["entries"]} entries; features={features}',flush=True)

def unique_param(k):
    return sorted({r['parameters'].get(k) for r in rows},key=str)

summary = {
 'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
 'root_version':ROOT.__version__,
 'scope':'All 58 file metadata + full timestamp/mask/counter scan; features fully scanned only parts 01,29,58; quantiles sampled every 101st entry.',
 'quantile_probabilities':[0,.01,.1,.5,.9,.99,1],
 'veto_threshold_note':'Height thresholds 30,123,500 ADC are diagnostic probes only; no calibrated hit/timing acceptance. Global peak may not coincide with main pulse.',
 'file_count':len(rows), 'total_bytes':sum(r['size_bytes'] for r in rows),
 'total_entries':sum(r['scan']['entries'] for r in rows),
 'sum_elapsed_sec':sum(r['parameters']['RealTime_sec'] for r in rows),
 'sum_recorded_windows_sec':sum(r['parameters']['RecordedWindowSum_sec'] for r in rows),
 'sum_lost_events':sum(r['parameters']['LostEvents_count'] for r in rows),
 'metadata_start_unix':min(r['run_metadata']['acquisition_start_unix_time'] for r in rows),
 'metadata_end_unix':max(r['run_metadata']['acquisition_end_unix_time'] for r in rows),
 'interpart_wall_gaps_sec':[rows[i]['run_metadata']['acquisition_start_unix_time']-rows[i-1]['run_metadata']['acquisition_end_unix_time'] for i in range(1,len(rows))],
 'boundary_ttt_decreases':sum(rows[i]['scan']['first_ttt']<rows[i-1]['scan']['last_ttt'] for i in range(1,len(rows))),
 'within_file_ttt_decreases':sum(r['scan']['ttt_decreases'] for r in rows),
 'within_file_ttt_equal':sum(r['scan']['ttt_equal'] for r in rows),
 'within_file_event_id_nonconsecutive':sum(r['scan']['event_id_nonconsecutive'] for r in rows),
 'within_file_counter_nonconsecutive_mod24':sum(r['scan']['counter_nonconsecutive_mod24'] for r in rows),
 'read_errors':sum(r['scan']['read_errors'] for r in rows),
 'schema_identical':all(r['schema']==rows[0]['schema'] for r in rows),
 'unique_parameters':{k:unique_param(k) for k in ['RunNumber','WaveformDspSchema','DspChargeWindowPreNs','DspChargeWindowPostNs','TriggerTimeTagRawLsb_ns','TriggerTimeTagObservableResolution_ns','ADCSamplePeriod_ns','DeadTimeMeasurementAvailable']},
 'unique_config_sha256':sorted({r['strings'].get('RunConfigSha256') for r in rows}),
}
(OUT/'day4_inventory.json').write_text(json.dumps({'summary':summary,'files':rows},indent=2,ensure_ascii=False)+'\n')
(OUT/'day4_summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(summary,indent=2,ensure_ascii=False))
