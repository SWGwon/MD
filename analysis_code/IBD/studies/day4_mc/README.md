# S09 DAY4 MC 연구

독립 연구용 실행·검증 도구다. GUI 패키지, simulation 기본 파일과 S07/S08 결과를 수정하지 않는다. 산출물 루트는 `/home/sgwon/MD/results/ibd/gui/S09`다. 상세 결과와 채택/폐기 판단은 `../../docs/research/S09_report_KO.md`를 따른다.

## 적용 범위

- 사용자 확정: 0.1% Gd-LS, HDPE 100 mm + Pb 50 mm, 차폐 뒤 나란한 veto, main ch0/1, veto ch2 OR ch3.
- 연구 가정: **원소 Gd 0.1 wt%**, reference full-fill 28.964242428 L, 밀도 0.860 kg/L, 폐쇄 중첩 차폐. 실제 농도 기준·fill·차폐면/틈·veto 치수는 미확정이다.
- `IBD[default]`의 generic spectrum × cross section, isotropic neutrino direction, liquid volume에 균일 생성. 원자로 고유 모델·절대 flux가 아니다. 각 event weight=1.
- 광학·PMT·ADC·trigger·recording·재구성·veto·S03 전체 선택 효율은 계산하지 않는다. deposited MeV는 DAY4의 ADC charge가 아니다.

## 실행

환경 probe 로그도 S09에 기록하려면 아래 wrapper를 사용한다. 기존 run 이름은 덮어쓰지 못한다. 코드 변경 후 실행하는 경우 binary를 먼저 다시 build한다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
studies/day4_mc/with_env.sh cmake -S /home/sgwon/MD/analysis_code/IBD/studies/day4_mc -B /home/sgwon/MD/results/ibd/gui/S09/build -DCMAKE_PREFIX_PATH=/home/sgwon/MD/.deps/ratpac/install/cmake
studies/day4_mc/with_env.sh cmake --build /home/sgwon/MD/results/ibd/gui/S09/build -j 2
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name new_pilot --events 200 --seed 20260917 --overlap-check
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/analyze.py /home/sgwon/MD/results/ibd/gui/S09/runs/new_pilot
studies/day4_mc/with_env.sh env PYTHONPATH=/usr/local/lib python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/verify_root.py /home/sgwon/MD/results/ibd/gui/S09/runs/new_pilot
```

각 run의 `run.mac`, `config.json`, `runtime.json`, `loaded_db.json`, `run_result.json`을 함께 보관한다. `MD/`와 `ratshare/ratdb/`는 실행 당시 사본이다. installed model files/공유 라이브러리/Geant4 data는 읽기 전용 참조이며 `environment_fingerprints.json`에 hash가 있다. `truth.root`는 full RAT DS, `events/tracks/captures/capture_steps/boundary_steps/isotope_draws.jsonl`은 source/event/parentage 및 교차 검증용 출력이다. 전역 source key는 `(run config SHA256,event_id)`다.

## 물리 설정과 상태

기본 `--capture-model recomputed_hp_static --stacking-policy named_enum`은 **조건부 연구 설정**이다.

1. 설치된 RAT `PhysicsList : Shielding`의 EM/neutron transport, thermal scattering, `nRadCaptureHP` final state와 Gd-157 DICEBOX를 사용한다.
2. isotope capture XS를 G4NDL에서 읽는 `G4NeutronHPCaptureXS` API로 계산하고, 원소별 단면적 및 포획 동위원소를 존재비×동위원소 단면적으로 명시적으로 계산한다.
3. 이 wrapper 내부 capture XS에는 **정지 표적 가정**을 둔다. 설치된 확률적 Doppler 계산이 H-1 XS=0을 반환한 재현 사례 때문에 그 경로를 사용하지 않는다. neutron elastic scattering과 final-state thermal 처리는 기존 값을 유지한다. 실제 온도/정밀 Doppler systematic은 미평가다.
4. RAT의 legacy 숫자 `5` 대신 `fPostponeToNextEvent` enum으로 DICEBOX가 대체하는 원래 γ/e를 제거한다. Geant4 11.4의 해당 enum 값은 6이다. 원본 source/library는 변경하지 않는다.

`installed`, `classic_hp`, `classic_hp_pe`, `recomputed_hp` 모드는 결함 재현용이며 이 연구의 최종 효율에 채택하지 않는다. 이전의 `final_*` 이름도 최종 채택을 보장하지 않는다. **현재 채택 목록은 `run_dispositions.json`과 `response_efficiency.json`이 기준이고 production은 `accepted_*`다.** ROOT 연결 검사 통과는 측정된 효율 검증과 다르다.

## 효율·단위 정의

- 생성 IBD → primary neutron target capture → truth 시간창 `[5,200) us` → 명시한 deposited-energy threshold를 각각 조건부 분모와 함께 계산한다.
- prompt energy는 positron ancestry의 target step 침적 합이다.
- delayed energy는 capture로 생긴 자식과 그 후손이 `[capture,capture+1000) ns` 동안 target에 침적한 unquenched MeV다. 100/1000/10000 ns를 비교한다. 이는 global peak 기준 `[-20,+40) ns` ADC 적분을 모사한 값이 아니다.
- target 밖으로 나간 뒤 다시 들어온 neutron과 world escape를 구분한다. capture gamma의 target/world 경계 통과도 별도로 센다.
- unit weight의 binomial SE와 Wilson z=1 구간을 저장한다. 서로 다른 시나리오 차이는 통계 변동을 포함하며 측정된 systematic confidence interval이 아니다.

`response_efficiency.json`은 GUI 계약용 calibration 파일이 아니다. `enable_gui_correction=false`이며 기존 scalar 분석을 수정하지 않는다. 큰 광학 실행이나 ADC 선택 효율 연구는 실측 gain/광학/trigger·기록/DSP 검증 후 별도 수행한다.

## 검증·재분석

```bash
studies/day4_mc/with_env.sh /home/sgwon/MD/analysis_code/IBD/.venv/bin/python /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/audit_inputs.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/compare.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/verify_artifacts.py
```

`compare.py`는 보고된 `accepted_*` 6개 run의 분석 파일이 있어야 한다. 모든 table/figure를 S09에 만들고 S07/S08을 읽기 전용으로 비교한다. data와 MC의 선택·시간 기준 차이 때문에 단일 capture-time fit이나 순수 IBD rate 추출은 수행하지 않는다.

`finalize.py`는 기존 모든 run의 채택/제외 판정과 isotope 검사·비교·원본 보존 검사를 갱신한다. `verify_artifacts.py`는 최종 bundle의 설정/출력 연결과 로컬 문서 링크를 검사하고 `artifact_catalog.json`을 만든다. 보고서나 연구 코드를 바꾸면 비교 bundle 및 catalog를 다시 생성해야 한다.
