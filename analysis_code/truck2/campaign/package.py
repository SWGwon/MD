import hashlib,json,zipfile
from common import *

def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
 R=json.loads((OUT/'results.json').read_text());V=json.loads((OUT/'verification.json').read_text());assert V['status']=='passed'
 key='''KPS 핵심 결과 — 2026-10-06 데이터 스냅샷

발표의 중심 결론
트럭 탑재 GdLS 검출기를 한빛 원자로 인근 두 주차 위치에서 실제 운용하고,
한 차례의 약 9분 주행 중에도 사건을 기록했다. 반복 재시작에 따른 응답,
장기 시간 변화와 이동 전후 응답·배경 차이를 구분해 정량화했다.
전체 기록률이 비슷하더라도 모든 검출기 응답이 같지는 않았다.

1. 실증 규모
2026-09-28 18:37:40부터 10-04 13:39:05 KST까지 138파일, 80,238,462사건.
기록 구간 합 136.373h, 벽시계 범위 139.024h, recording coverage 98.09%.
coverage는 DAQ live time이 아니다. 세 번째 주차 위치는 현재 자료에 없다.
주행 파일: parking_1_mod_run005_part47_prod.root, 10/02 19:01:49–19:10:50.
사용자가 주행으로 확인한 파일의 기록 span 541.661s =9.028min, 88,292사건,
전체 163.002Hz. parking_2 첫 시작은 19:27:25; 995s 기록 공백이 있다.

2. 주행 대조
run 시작 효과를 맞추려고 정차 A 46개/B 42개 run과 같은 첫 540s를 비교.
주행 전체 기록률 163.065Hz와 강한 시간 일치 tag율 35.794Hz는 정차 분포 안.
그러나 포화 비율은 25.235%로 A 중앙값 24.448%보다 높았고, main quality율
113.270Hz와 clean Q60 중앙값 14,117 ADC·sample은 A 대조보다 낮았다.
단 한 번의 구간이다. “주행 영향 없음”이나 진동 인과 효과로 확대하지 않는다.

3. CH0의 반복 재시작 응답
첫5분→마지막5분 paired median 변화:
A baseline −12.590 ADC / RMS +0.5258 ADC.
B baseline −12.186 ADC / RMS +0.5449 ADC.
CH1에는 같은 크기의 run-age RMS 변화가 없다. CH0 패턴은 두 장소에 반복되며
주행에만 생기는 현상이 아니다. 하드웨어 원인·특정 부품은 아직 특정하지 못한다.

4. 장소/기간 평균과 시간 경향을 따로 제시
정차 A mod005 46h vs B mod007 42h:
전체 기록률 163.131→163.421Hz: +0.178% [95% −0.083,+0.431].
강한 시간 일치 veto tag율 35.533→35.593Hz: +0.170% [−0.051,+0.397].
CH1 RMS 2.8314→2.8765 ADC (+1.59%); quiet 표본에서도 차이가 남음.
전하 비대칭 (Q0−Q1)/(Q0+Q1)의 파일 중앙값 평균 −0.07038→−0.08763.
포화 기록률 +2.61%, main quality율 −0.77%.
5us 이내 연속 기록률의 기간 평균 차이는 +16.76%지만, A 첫12h 1.665Hz에서
마지막12h 1.912Hz로 이동 전부터 상승했다. 직전4h/직후4h는 1.937/1.954Hz.
전하 비대칭도 주행 파일 앞의 마지막 정차 A 파일에서 이미 변화했다.
장소·날짜·환경이 섞여 있으므로 이러한 차이를 순수 위치 효과로 부르지 않는다.
온도는 run 중 digitizer 채널 최고값이며 트럭 공기/PMT 온도가 아니다.

5. IBD 탐색과 상관 배경
기존 중성자 source 비교 및 IBD PairEvaluator/graph 코드를 사용했다.
기본 고립 선택의 전체 on 214,701, shift 평균 154,577.25, 잔여 60,123.75쌍.
잔여는 상관 배경·대조 수용률 효과를 포함하며 IBD 수/유의성이 아니다.
시간 범위·veto를 바꾸면 잔여도 달라진다. 선원보다 긴 시간차 꼬리가 남는다.
사용자 제시 selected IBD 0.6/day를 모든 위치에 같게 가정하면 이 기록 기간의
nominal 기대는 약3.41개다. B의 실제 예상률과 이번 탐색 선택의 효율은 미확인.
IBD 검출이나 절대 상한을 제시할 근거는 확보하지 못했다.

6. 분석 신뢰성
새 ROOT 75개와 기존63개의 scalar baseline window가 150/411 samples로 달라
파형 첫100 samples를 전 채널에 통일했다. 취득 config/serial은 모두 일치.
전 파일의 event counter와 TTT 연속성, 시간 bin 보존, 원 charge를 검증했다.
재사용63파일의 전체 ROOT SHA 일치, 768개 분산 원파형 재계산, 선원3종 원본
RAW SHA 확인, 고립 on/off 833,010행 원본 참조 재연결 및 25독립 선택 검증 통과.
50/60/100/120Hz 고정 위상 1,656검사에서 다중 비교 보정 후 유의 항목 없음.
발전기 ON/OFF 로그가 없어 간헐적·비주기적 발전기 영향을 판정한 결과는 아니다.

Claude에게 전달
CLAUDE_HANDOFF.txt를 먼저 읽고 analysis_report.html 및 figure_manifest.csv를 사용.
12개 그림은 PNG 및 vector PDF, KPS_figures.pdf로 제공했다. 07(기간 평균)은
11(시간 경향)과 함께 설명해야 한다. 03에서 품질 변화 패널을 빠뜨리지 말 것.
슬라이드는 실제 운용 실적 → 주행 대조 → 반복 재시작 → 시간/환경·응답 변화 →
상관 배경 → 후속 개선 순서. 장치 사진·규격·Gd 함량 단위는 사용자 자료 필요.
최초/무영향/무중단/순수 뮤온율/IBD 검출이라는 검증되지 않은 표현을 피할 것.
'''
 (OUT/'KEY_RESULTS.txt').write_text(key,encoding='utf-8')
 abstract='''Suggested title
Field Deployment and Response Characterization of a Truck-Mounted Gd-Loaded Liquid Scintillator Detector

제목 제안
트럭 탑재 GdLS 검출기의 실제 현장 운용 및 응답 특성 분석

English abstract draft — update apparatus specifications from the operator
We report field operation of a truck-mounted gadolinium-loaded liquid scintillator detector near the Hanbit nuclear power plant. The analyzed campaign contains 80.24 million recorded events over 136.37 hours at two parking locations, including an operator-identified 9.03-minute driving segment with 88,292 events. A common waveform analysis was applied to control differences in ROOT conversion settings. Comparisons at equal elapsed times after acquisition start distinguish repeatable channel-dependent baseline relaxation from the driving interval. The overall recorded rate and strong time-matched veto-tag rate differed by less than 0.2% between the main stationary periods, while channel noise, charge asymmetry, saturation and short-interval event rates exhibited measurable variations. Several changes began before relocation, preventing a location-only interpretation. Existing neutron-source data and an inverse-beta-decay analysis framework were used to characterize correlated backgrounds and selection dependence. These results demonstrate mobile field data acquisition and identify response controls needed for subsequent antineutrino searches; no IBD detection is claimed.

The 0.2% values describe observed central differences, not a bound on instability,
an equivalence test, or a measurement of absolute muon flux. Exact device mass,
Gd concentration basis, shielding and source geometry require operator inputs.
'''
 (OUT/'KPS_ABSTRACT_DRAFT.txt').write_text(abstract,encoding='utf-8')
 code=Path(__file__).parent;dependencies=[BASE/'analysis_code/gdls_comparison/analyze.py',BASE/'analysis_code/truck2/time_stability/source_comparison.py']+sorted((BASE/'analysis_code/IBD/src/ibd_analysis').rglob('*.py'))
 hashes=[dict(path=str(p),sha256=digest(p)) for p in sorted(code.glob('*.py'))+list(code.glob('*.sh'))+dependencies]
 inputhashes=[]
 for row in inventory():
  meta=json.loads((OUT/'cache'/(Path(row['file']).stem+'.json')).read_text());inputhashes.append(dict(file=row['file'],bytes=row['bytes'],sha256=meta['root_sha256'],metadata_origin=row['metadata_origin'],native_baseline_samples=row['native_baseline_samples']))
 (OUT/'input_fingerprints.json').write_text(json.dumps(inputhashes,indent=2))
 repro=dict(snapshot='2026-10-06; 138 files',code=hashes,source_reference_histogram=dict(path=str(OLD/'source_comparison/histograms.npz'),sha256=digest(OLD/'source_comparison/histograms.npz')),input_fingerprints='input_fingerprints.json',verification='verification.json',run='bash /home/sgwon/MD/analysis_code/truck2/campaign/run.sh',large_files_not_in_transfer=['original ROOT/RAW files','cache/*.npz','isolated/*.parquet'],python_environment=str(BASE/'analysis_code/IBD/.venv-s08/bin/python'))
 (OUT/'reproducibility.json').write_text(json.dumps(repro,indent=2))
 include=['KEY_RESULTS.txt','CLAUDE_HANDOFF.txt','KPS_ABSTRACT_DRAFT.txt','analysis_report.html','KPS_figures.pdf','figure_manifest.csv','results.json','response_checks.json','isolated_results.json','isolated_pairs.csv','verification.json','reproducibility.json','input_fingerprints.json','inventory.json','motion_results.json','motion_context.json','motion_age_matched.csv','file_summary.csv','site_comparison.csv','spectrum_comparison.csv','local_time_windows.csv','pair_counts.csv','phase_tests.csv','run_age_curves.json','time_60s.csv','time_300s.csv','transition_10s.csv','pair_aggregate.npz','nonacquisition_attempts.json']
 paths=[OUT/f for f in include]+sorted((OUT/'figures').glob('*'))
 checksums={str(p.relative_to(OUT)):digest(p) for p in paths};(OUT/'artifact_sha256.json').write_text(json.dumps(checksums,indent=2));paths.append(OUT/'artifact_sha256.json')
 zpath=OUT/'KPS_CLAUDE_HANDOFF.zip'
 with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in paths:z.write(p,str(p.relative_to(OUT)))
  for p in sorted(code.iterdir()):
   if p.is_file():z.write(p,'analysis_code/truck2/campaign/'+p.name)
  for p in dependencies:z.write(p,str(p.relative_to(BASE)))
  for name in ['histograms.npz','inputs.json','fits.json','component_fits.json']:z.write(OLD/'source_comparison'/name,'reference_source_comparison/'+name)
  z.write(BASE/'analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json','analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json')
 with zipfile.ZipFile(zpath) as z:
  assert z.testzip() is None
  for name,sha in checksums.items():assert hashlib.sha256(z.read(name)).hexdigest()==sha
 print(json.dumps(dict(zip=str(zpath),size_bytes=zpath.stat().st_size,sha256=digest(zpath),figures=len(readcsv(OUT/'figure_manifest.csv')),verification=V['status']),indent=2))
if __name__=='__main__':main()
