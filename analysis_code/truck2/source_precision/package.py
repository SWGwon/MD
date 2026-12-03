import json,hashlib,zipfile
from pathlib import Path
from common import *

def main():
 validation=json.loads((OUT/'verification.json').read_text());assert validation['status']=='passed'
 scope=json.loads((OUT/'PSD_RESULTS.json').read_text())['scope'];assert scope['truck_files']==138
 inv=json.loads((OUT/'precision_inventory.json').read_text());features=[]
 for r in inv:
  p=Path(r['raw_path']);features.append(dict(path=str(p),sha256=sha(p),bytes=p.stat().st_size))
 waves=[]
 for r in json.loads((OUT/'waveform_audit_all.json').read_text()):
  p=OUT/'cache'/('wave_'+r['name']+'.npz');waves.append(dict(path=str(p),sha256=sha(p),bytes=p.stat().st_size))
 provenance=dict(feature_inputs=features,new_truck_waveform_features=waves,source_raw_verified_manifest=json.loads((OUT/'source_inventory.json').read_text()),root_input_fingerprint_manifest=str(TRUCK/'input_fingerprints.json'),root_feature_all_records_verified=True,code=[dict(path=str(p),sha256=sha(p)) for p in CODE.iterdir() if p.is_file()],shared_IBD_pair_code=dict(path=str(BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py'),sha256=sha(BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py')),prior_MC_audit='previous_context/MC_CALIBRATION_AUDIT.json')
 savejson(OUT/'reproducibility.json',provenance)
 key='''이번 KPS 물리 결론: 중성자 선원으로 검증한 파형·시간순서의 현장 상관 초과

전체 트럭138파일80,238,462기록, 선원6완료파일4,291,886기록의 파형을 처리했다.
전하 축/선택은 G=sqrt(Q0Q1), MeV 교정 및 전하합 cut 없음.

1. 중성자 선원에서 확인한 긴 꼬리 앞 펄스 → 감마형 뒤 펄스 순서가 현장에도
   존재한다. 감마로 정하고 독립 검증한 PSD 문턱을 사용했다.
2. H→L 전현장 초과0.014851±0.000223쌍/s, 역순0.004048±0.000161쌍/s;
   순서 차이0.010803±0.000274쌍/s. 두 PMT 조건 및 전하비 일치에서도 남는다.
   이는 중성자에 민감한 상관 배경의 관측 지표이며 절대 neutron flux는 아니다.
3. A53.05±1.36쌍/h, B51.60±1.44쌍/h, B/A=.973±.037(stat)로 주 선택은 양립.
   엄격한 두 PMT 조건의 보조 표본은 더 차이 나므로 모든 표본 불변은 아님.
4. 사용자 확인 주행9.03분에서도 같은 H→L 기준 on16쌍, 가까운 대조3.91쌍.
   순수 중성자16개라는 뜻은 아니다. 다음 정차까지995초 기록 공백이 있다.
5. source의120Hz 변조 때문에 먼 대조창은 편향됨. 가까운 대조로 보정하면
   gamma(Cs/Co60/Ba)는0과 양립, neutron-source(AmBe/Cf) 초과는 유지된다.
6. source의 짧은 상관 초과는 2.08–100us 범위 중 약97%가30us 안에 있다.
   현장 약150us 꼬리 전체를 동일한 단일 Gd capture time으로 부르지 않는다.

중앙 윗면, 납 차폐, HDPE 없음은 사용자 확인 조건이다.
순수 입자 라벨/절대 효율/flux/반응 기원별 완전 분리는 아직 측정하지 않았다.
source 활동도로 정규화한 검출 효율도 아니다. 오차는 블록 통계 SE다.
IBD 기대는 이 배경 분석에서 무시 가능한 규모이며 IBD 탐색을 주결론으로 삼지 않는다.
120Hz는 source 측정의 현상이며 발전기·시간별 뮤온 변동의 원인 판정이 아니다.

읽을 파일: SOURCE_PHYSICS_REPORT.html, CLAUDE_HANDOFF.txt, figure_manifest.csv.
핵심 그림03/04/05/08/09, 방법 보충01/02/06/07. figures/*.pdf는 벡터 원본이다.
'''
 (OUT/'KEY_RESULTS.txt').write_text(key,encoding='utf-8')
 members=[p for p in OUT.iterdir() if p.is_file() and p.suffix in ['.json','.csv','.npz','.html','.txt','.pdf'] and p.name!='artifact_sha256.json']+list((OUT/'figures').iterdir())
 checks={str(p.relative_to(OUT)):sha(p) for p in members};savejson(OUT/'artifact_sha256.json',checks);members.append(OUT/'artifact_sha256.json')
 target=OUT/'KPS_SOURCE_PHYSICS_HANDOFF.zip'
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in members:z.write(p,str(p.relative_to(OUT)))
  for p in CODE.iterdir():
   if p.is_file():z.write(p,'analysis_code/'+p.name)
  for p in [TRUCK/'input_fingerprints.json',TRUCK/'motion_context.json',PHYS/'MC_CALIBRATION_AUDIT.json']:z.write(p,'previous_context/'+p.name)
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None
  for n,s in checks.items():assert hashlib.sha256(z.read(n)).hexdigest()==s
 print(json.dumps(dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target),verification='passed',truck_files=138,source_files=6),indent=2))
if __name__=='__main__':main()
