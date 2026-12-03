import hashlib,json,zipfile
from pathlib import Path
from analyze import BASE,OUT,PREV,REF

def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
 assert json.loads((OUT/'verification.json').read_text())['status']=='passed'
 rows=json.loads((OUT/'file_summary.json').read_text());inputs=[]
 for r in rows:
  p=(REF/'cache'/('0.6_'+r['name']+'.npz')) if r['source'] else (PREV/'cache'/(r['name']+'.npz'))
  inputs.append(dict(name=r['name'],path=str(p),bytes=p.stat().st_size,sha256=sha(p)))
 dependencies=[REF/'background_corrected/common_holdoff_masks.npz',PREV/'inventory.json',PREV/'verification.json',BASE/'analysis_code/IBD/src/ibd_analysis/background/core.py',BASE/'analysis_code/IBD/src/ibd_analysis/selection/veto.py']
 code=Path(__file__).parent
 provenance=dict(input_features=inputs,dependencies=[dict(path=str(p),sha256=sha(p)) for p in dependencies],code=[dict(path=str(p),sha256=sha(p)) for p in code.iterdir() if p.is_file()],raw_provenance=str(PREV/'input_fingerprints.json'),calibration_audit='MC_CALIBRATION_AUDIT.json',source='Measured truck waveforms and existing source controls; archived MC shown separately, not used as an energy calibration')
 (OUT/'reproducibility.json').write_text(json.dumps(provenance,indent=2))
 keys='''수정 분석의 핵심 — 단순합에서 G로, 안정성에서 상관 배경으로

현재 발표용 물리 결과는 PHYSICS_REPORT.html / PHYSICS_FIGURES.pdf 기준.
전하와 선택은 사건별 G=sqrt(Q0*Q1). 현재 gate220ns, baseline100samples;
논문의 fixed520ns와 동일한 교정이라고 주장하지 않는다. 전하합cut없음.

1) 강한 시간 일치 veto-tag 뒤5–200us에 추가 활동이 관측됨.
   1000개의 선택된 관측tag당14.838±0.064개 추가사건(통계SE).
   같은tag 이전 및네shift를 대조. 입사뮤온당 neutron yield는 아님.
2) 같은창에2개 이상 사건: 1000tag당3.136개, shifted대조0.218개.
   tag뒤 다중 사건 군집은 관측되며 물리입자 종류는 미식별.
3) 100–1000us 상관꼬리의 τ: A148.50±2.39us, B149.24±2.46us.
   G하한/적분창대조에서도 약148–150us; fit범위/veto에 따라137–150us.
   경험적상관시간이며 중성자포획시간/핵종수명으로 확정하지 않는다.
4) 두 사건의 채널전하비가 우연일치보다 더 비슷함.
   u=.5ln(Q0/Q1), |delta_u|<.2의 상관초과 비율약25–30%, 우연대조약12%.
   위치에 민감한 상관이며 cm단위 위치/분해능은 미교정.
5) source AmBe/Cf/Cs/Co60/무선원도같은G정의로 처리했다.
   gamma대조에도 잔차가 있어 순수neutron 수 또는 IBD로 단정하지 않는다.

따라서 KPS에는 실제주행취득 + 현장상관배경의 시간·다중성·전하비 구조를
주내용으로 제시한다. 작은 baseline/RMS 변화는 보조자료로 낮춘다.
08안정성은같은0.8–1.2축,01G스펙트럼은같은0시작축에A/B중첩.

MC탐색결과는실제로찾아확인함:
중앙Cs k_MC약33.70PE/MeV, 중앙전자0.1–10MeV 곡선이존재.
원결과physical_calibration=NOT_VALIDATED. 0.1%조정모형과0.6GdLS,
gain/적분창의연결이검증되지않아트럭자료MeV축에바로적용하지않았다.
MC_CALIBRATION_AUDIT.json에수치·원본경로·해시가있음.

Claude는CLAUDE_HANDOFF.txt와figure_manifest.csv를먼저읽을것.
이전S기반전하및IBD선택수치를이G표본으로재활용하지말것.
'''
 (OUT/'KEY_RESULTS.txt').write_text(keys,encoding='utf-8')
 members=[p for p in OUT.iterdir() if p.is_file() and p.suffix in ['.json','.csv','.html','.txt','.npz','.pdf']]+list((OUT/'figures').iterdir())
 members=[p for p in members if p.name!='artifact_sha256.json']
 checks={str(p.relative_to(OUT)):sha(p) for p in members};(OUT/'artifact_sha256.json').write_text(json.dumps(checks,indent=2));members.append(OUT/'artifact_sha256.json')
 zpath=OUT/'KPS_PHYSICS_HANDOFF.zip'
 with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for p in members:z.write(p,str(p.relative_to(OUT)))
  for p in code.iterdir():
   if p.is_file():z.write(p,'analysis_code/'+p.name)
  for name in ['input_fingerprints.json','motion_context.json','verification.json']:z.write(PREV/name,'previous_campaign_provenance/'+name)
 with zipfile.ZipFile(zpath) as z:
  assert z.testzip() is None
  for name,digest in checks.items():assert hashlib.sha256(z.read(name)).hexdigest()==digest
 print(json.dumps(dict(zip=str(zpath),bytes=zpath.stat().st_size,sha256=sha(zpath),input_feature_files=len(inputs),verification='passed'),indent=2))
if __name__=='__main__':main()
