# S09 — DAY4 MC 및 검출 효율 연구

작성일: 2026-09-12. **S09 상태: 부분 완료. 독립 MC 구성, pilot, 후속 15,000개 IBD의 조건부 truth 분석과 데이터 대조를 수행했다. 실제 DAY4의 ADC 선택 효율·veto 효율·절대 IBD 효율은 미검증이다.** 기존 GUI v1의 S07/S08 완료 상태는 유지된다.

## 1. 수행 범위와 판정 기준

`IBD_GUI_DEVELOPMENT_PLAN_KO.md`, `CODEX_SESSION_TASKS_KO.md` S09, `docs/contracts.md`(schema 1.0.0), `docs/decisions.md`, geometry/existing-code/prior-DAY4 audit, S07/S08 인계와 결과를 읽었다. `/home/sgwon/MD/simulation`의 geometry, materials, optics, physics, generator, ROOT output 및 IBD study와 설치된 RAT 소스를 조사했다. 연구 코드는 [studies/day4_mc](../../studies/day4_mc/README.md), 결과 루트는 `/home/sgwon/MD/results/ibd/gui/S09`다. 아래에서 `S09/`는 이 결과 루트를 뜻한다.

상태를 다음과 같이 구분한다.

| 상태 | 이 연구에서의 의미 |
|---|---|
| validated | 명시한 기술 검사 또는 파일 일치 검사를 통과. 실제 검출기 효율의 검증을 뜻하지 않음 |
| conditional | 기록한 생성·물질·형상·핵반응·응답 가정 아래 계산한 결과 |
| unvalidated | 필요한 모델/측정이 없거나 검사를 실패하여 효율에 채택할 수 없는 상태 |

모든 production 결과는 **`accepted_*` 6개 실행만** 사용한다. 전체 조사 과정에서는 29개 run, 47,100 source event를 실행했지만, 31,700개는 결함 조사용으로 제외했다. 채택 pilot 200개와 동일 seed replay 200개도 production 분모에 넣지 않았다. 앞선 `final_*`라는 폴더명은 채택 판정이 아니다. 최신 [run_dispositions.json](/home/sgwon/MD/results/ibd/gui/S09/run_dispositions.json)이 전체 실행의 판정 근거다.

## 2. 입력, 근거, 가정과 미확정 사항

| 항목 | 확인 수준·근거 | 실행에 사용한 값과 남은 차이 |
|---|---|---|
| Gd 농도 표기 | 사용자 확정: **0.1% Gd-LS** | 원소 Gd/화합물, wt%/vol%/질량-부피% 기준은 미확정. baseline의 **원소 Gd 0.1 wt%는 연구 가정** |
| 기존 Gd 조성 | 로컬 `GdLS_RENE`의 Gd matprop 0.00499250 | 그대로 DAY4에 적용하지 않음. 원래 합계의 작은 비정규화도 있어, 0.49925 wt% 진단 run은 정규화한 비교 시나리오임 |
| LS 크기·밀도 | reference main 1000×170×170 mm, 두 포트 r=71.5 mm/길이 2 mm, 밀도 0.860 kg/L | full liquid **28.964242428 L**, **24.909248488 kg**는 reference 계산값. 실측 fill/질량이 아님. -2 L도 연구 가정 |
| 차폐 | 사용자 확정 HDPE 100 mm + Pb 50 mm | reference의 전면 폐쇄 중첩 구조 사용. 실제 면, 층 순서, 틈, 관통부·지지대/주변 물질과의 일치는 미확정 |
| veto | 사용자 확정: 차폐 뒤 나란히 배치, ch2 OR ch3 | 치수·재질·방향·거리 미확정. 활성 MC에 veto를 만들지 않았고, 물질에 의한 neutron 영향도 미평가 |
| main | 사용자 확정 ch0/1 | reference 양끝 PMT 형상은 남아 있으나 광학 및 채널 응답은 계산하지 않음 |
| gain·HV | 로컬 source report에 이전 사용자 정보로 nominal main gain 10⁷, DAY3→DAY4 같은 HV 기록 | run별 실측 SPE gain·오차, transfer 검증 없음. nominal NPE를 MeV 교정으로 사용하지 않음 |
| 광학·coupling | reference RTV27905 effective gel, PTFE/H6527 설정 등 존재 | 실제 표면·흡수/산란·광수율·QE·coupling의 DAY4 등가성 미확정. 광학 OFF |
| trigger | DAY4 metadata: main AND mask 3, 15 mV/123 ADC; veto는 record-only | threshold 설정은 확인. comparator turn-on, AND coincidence 폭/효율, busy·dead time·pileup acceptance는 미확정 |
| 기록·시간 | 1030 samples, 2 ns/sample, 4채널 저장; TTT tick 8 ns, 유효 분해능 16 ns | record 길이 2.06 µs는 prompt–delayed 200 µs coverage가 아님. 두 독립 trigger의 기록 확률 미모델링 |
| DSP | schema3 signed peak `[-20,+40) ns`, 30 samples; ShortCharge는 alias | MC에는 waveform/peak 선택/ADC 포화/게이트 잘림/채널 noise가 없음 |
| 원자로·생성 | RAT `IBD[default]`, 1.85–8.15 MeV, `apply_xs=1` | generic spectrum×IBD cross section, isotropic 방향, liquid 부피에 균일 생성. 실제 원자로 연료·출력·거리·진동 모델이 아님 |
| capture XS | 설치 경로에서 아래 결함 발견 | wrapper 안의 capture XS에 한해 **정지 표적 가정**. neutron scattering/final-state thermal 설정은 유지. 온도/Doppler systematic 미평가 |

전체 입력 분류는 [input_register.json](/home/sgwon/MD/results/ibd/gui/S09/input_register.json)에 있다. 농도 기준, fill/질량, veto/차폐 실측 형상, 교정·trigger 정보를 묶어 질의했으며, 답변을 확정값으로 추가하지 않은 상태다.

## 3. 독립 구성과 실제 로드된 설정

각 run에서 `simulation/ratdb/MD`와 설치 RATDB를 별도 복사하고, `run.mac`의 overlay로 Gd 비율·fill·차폐 시나리오를 설정했다. 기본 파일이나 설치 라이브러리는 수정하지 않았다. 기존 이름의 run 폴더는 덮어쓸 수 없다. 모델 자료는 설치본을 읽기 전용 참조하고 hash를 기록했다.

baseline 실제 runtime의 3개 liquid volume 모두 Gd 질량분율 **0.001**이다. 원소별 질량분율은 Gd 0.001, C 0.8501075661, H 0.1486893187, N 0.0000948171, O 0.0001082982다. PPO 0.00149775, bisMSB 2.9955×10⁻⁷를 유지하고 LAB를 나머지로 정규화했다. density는 0.860 kg/L로 유지한 가정이다. 이는 Gd 화합물 조제나 실제 batch 화학 조성을 검증한 값이 아니다.

실행 환경은 RAT 2.1.3, Geant4 11.4.0, ROOT 6.39.01이다. `runtime.json`은 실제 G4 physical volume의 mother, material, 위치, 체적, 밀도, 원소/동위원소와 neutron process/model 범위를 기록한다. `loaded_db.json`은 overlay 적용 후 DB 전체다. 설정 파일 존재 여부만으로 로드 성공을 판정하지 않았다.

neutron physics는 설치 RAT `PhysicsList : Shielding`을 바탕으로 한다. runtime에서 elastic HP 4 eV–20 MeV, thermal scattering 0–4 eV, neutron inelastic HP 0–20 MeV, `nRadCaptureHP` 0–20 MeV와 고에너지 capture 모델을 확인했다. **thermal material-specific 등록은 0개**였다. 따라서 LAB/HDPE의 적절한 bound S(a,b) 매핑을 검증했다고 할 수 없다. 로그의 누락 isotope에 대한 대체 자료 사용도 nuclear-data systematic에 남긴다. production cut와 나머지 EM 설정은 각 `stdout.log`에 보존했다.

생성은 `combo ibd:regexfill:uniform`, neutron/positron 모두 true, 동일 vertex/time의 두 primary다. 기존 `ibd_prompt.mac`의 neutron false는 사용하지 않는다. MC scheduling 간격 10 s는 사건 분리용이며 실제 flux/exposure가 아니다. 모든 event weight는 1이다. 전역 source ID는 **(실행 config SHA256, event_id)**다.

`/tracking/setMaxGlobalTime 0`, full trajectory 저장, DAQ processor 없이 `outroot`를 사용했다. 기본 source event window는 10⁹ ns다. prompt와 capture 및 후손은 같은 ROOT source event에 남으며, 차후 ADC record ID와 혼동하지 않는다. RAT의 [ROOT output 설명](https://ratpac.readthedocs.io/en/stable/users_guide/outputs.html)과 로컬 `OutROOTProc`, `Trajectory`, `Gsim` 구현을 함께 조사했다.

## 4. pilot에서 발견한 문제와 채택한 조건부 physics

작은 실행부터 생성·capture·핵종·parentage·에너지·시간을 검사했다. 단순 ROOT 생성 성공을 physics 통과로 보지 않았다. 단계별 로그/분석은 삭제하지 않았다.

| 조사 경로 | 실제 발견·판정 |
|---|---|
| installed capture (`pilot_v3_w01_full_200`) | 입사 neutron <0.1 eV의 Gd capture 114개 중 A155/157이 37개. 같은 energy의 G4NDL 존재비×capture XS 기대 합은 113.9884. 동위원소 선택 gross sanity 실패. 정확한 upstream 원인은 확정하지 않음 |
| 기존 RAT stacking | DICEBOX가 대체할 원래 γ/e의 상태를 숫자 5와 비교. 설치 Geant4에서는 `fPostponeToNextEvent=6`이어서 원래 방출과 DICEBOX 방출이 중복 운반되는 사례를 확인 |
| classic HP | isotope sanity는 개선되지만 Gd capture 방출 EM 에너지 상한 검사 실패. 응답 결과에서 제외 |
| classic HP + only photon evaporation | 에너지 상한은 통과해도 H capture에서 비물리적인 다중 primary γ가 발생. 이 설정의 후속 통계도 최종 결과에서 제외 |
| 명시적 isotope XS 재계산 + 설치 Doppler 경로 | `pilot_recomputed_audit_200/isotope_draws.jsonl` event 1에서 H1 확률 0, H2 확률 1 재현. 그 환경의 호출 경로에서 관측한 실패이며 Geant4 전체에 대한 일반화는 하지 않음 |
| **최종 `recomputed_hp_static` + `named_enum`** | capture XS 내부만 정지 표적으로 계산하고 존재비×XS에서 isotope를 명시적으로 추출. 원래 `nRadCaptureHP` final state와 Gd157 DICEBOX 유지. enum 기반으로 대체 전 γ/e 제거. 아래 기술 검사를 통과하여 조건부 연구에 채택 |

추가 γ 검사를 확장하면서 이미 얻은 중간 15,000개 및 이전 `final_*` 15,000개 결과도 철회했다. `superseded_*` 자료와 해당 `analysis.json`은 unvalidated다. 후보 수나 data 분포를 맞추기 위한 조정은 수행하지 않았다.

최종 wrapper는 capture isotope XS 계산 중에만 `NeglectDoppler=true`를 두고 원래 값을 복구한다. runtime은 `capture_xs_stationary_target=true`, `named_enum_stacking=true`, **global_HP_neglect_Doppler=false**, `HP_use_only_photon_evaporation=false`다. 이는 정밀 열운동 계산을 검증한 대체물이 아니다. 소스 검토에는 [Geant4 v11.4.0 G4NeutronHPCaptureXS](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/models/particle_hp/src/G4NeutronHPCaptureXS.cc), [G4NeutronRadCaptureHP](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/models/particle_hp/src/G4NeutronRadCaptureHP.cc), [Photon evaporation 문서](https://geant4.web.cern.ch/documentation/dev/prm_html/PhysicsReferenceManual/hadronic/Evaporation/SimulationPhotonEvaporation.html)를 사용했다. 내려받은 source는 `S09/reference_sources/`, 실제 설치 의존성 fingerprint는 `environment_fingerprints.json`에 있다. 웹 source와 설치 binary의 동일성을 추정으로 확정하지 않았다.

## 5. 채택 pilot·후속 실행 검증과 자원

채택 pilot은 `pilot_static_200`, seed 20260917, 200 events다. 8.422 s, 최대 RSS 1,482,432 KiB(약 1.41 GiB), ROOT+JSONL 약 27.1 MB였다. startup을 포함한 보수적 선형 예측으로 baseline 5,000개는 약 211 s/677 MB였다. 이를 바탕으로 최대 binomial SE 0.71%p의 baseline 5,000개, 시나리오당 최대 1.12%p의 2,000개를 정했다. 광학 simulation은 시작하지 않았다.

실제 baseline은 25.133 s, 최대 RSS 1,571,016 KiB(약 1.50 GiB), ROOT 180,851,795 bytes, ROOT+6 JSONL 639,665,548 bytes였다. 약 7–8 s의 시작 비용 때문에 pilot의 단순 시간 비례 예측보다 빨랐다. 출력 snapshot 등 추가 파일은 별도다. scenario들은 10.45–15.21 s였다. [statistics_plan.json](/home/sgwon/MD/results/ibd/gui/S09/statistics_plan.json)에 최초/수정 pilot 측정과 채택 통계량을 남겼다. 현 불확도는 단순 통계 증가보다 입력·핵모델·응답 검증을 먼저 개선해야 한다.

| 검사 | 결과와 적용 범위 |
|---|---|
| 생성·weight | 모든 production event의 primary가 e⁺(-11)와 neutron(2112), 같은 위치/시간 0, 양의 에너지, weight=1 |
| geometry·material | baseline/full pilot와 -2 L scenario의 10,000-point overlap 검사 통과. runtime 체적·Gd 비율이 overlay와 일치. 실제 현장 형상 검증은 아님 |
| parentage·output | source/event/track/parent join, 생성 ancestry별 target edep 합계, capture step의 핵종/물질/time/volume join 통과 |
| ROOT 독립 읽기 | pilot: 200 events/43,223 tracks/110,730 steps/196 captures. baseline: 5,000/1,097,008/2,812,352/4,887. ROOT 전 step edep와 JSON 차이 최대 1.07×10⁻¹⁴ MeV(허용 10⁻⁸), capture time 허용 10⁻⁷ ns |
| isotope 재계산 | 6 production와 두 pilot에 독립 raw G4NDL interpolation 적용. baseline H/Gd 4,662 draw의 확률 차이 최대 3.33×10⁻¹⁶. A155/157 기대 3075.6253, 관측 3076. static XS 범위의 검사 |
| γ 방출·침적 | capture direct EM 및 첫 1 µs 안팎 침적이 Q+neutron KE+1 keV 상한 이내. H1 capture는 단일 γ. 동일 Q 검사는 cascade 형태·전역 열에너지 보존의 완전한 검증이 아님 |
| 시간창 | 동일 seed 200개를 event window 10⁹→10⁶ ns로 변경해 6 JSONL byte exact. optical track 0, max-global-time kill 없음, neutron Defer process 없음 |
| 긴 tail | baseline 최대 capture 시간 1357.440 µs를 저장. 가장 늦은 전체 track은 약 1.06×10¹⁶ ns의 activation 후손으로 같은 source ancestry에 남음. 이를 prompt 또는 첫 1 µs delayed 신호에 포함하지 않음 |
| 경고 | 알려진 SCINTMOD/SCINTWAVEFORM 단일점 광학 property `mat219` 경고를 기록. optical OFF truth 연구에서 진행했으며 광학 설정 검증 통과로 해석하지 않음. fatal/step-kill 오류 없음 |

200개 time-window replay는 독립 통계가 아니다. window보다 늦은 activation 후손이 남는 실제 출력과, baseline의 1 ms 이후 capture까지 확인했지만, 아직 조사하지 않은 극희귀 경로의 무손실을 보편적으로 증명한 것은 아니다.

## 6. 효율의 정의와 baseline 결과

분모는 실제 생성한 IBD source event N=5,000이다. 원자로 flux/양성자 수/운전시간으로 정규화하지 않았다. 비율은 ε=ΣwI/Σw, 이번에는 w=1이다. 표의 ±는 독립 source-event binomial SE `sqrt(ε(1−ε)/Nden)`이며 **%p**다. JSON에는 z=1 Wilson 구간도 저장했다. 같은 사건을 쓰는 단계들의 오차는 서로 독립이 아니므로 개별 SE를 곱셈 전파하지 않고 결합 선택의 사건 수에서 직접 계산했다.

| 조건부 양 | 분자/분모 | 결과 |
|---|---:|---:|
| world 내 primary neutron capture / 생성 | 4887/5000 | 97.74 ± 0.21% |
| **target 내 primary neutron capture / 생성** | **3737/5000** | **74.74 ± 0.61%** |
| target Gd capture / 생성 | 3076/5000 | 61.52 ± 0.69% |
| Gd capture / target capture | 3076/3737 | 82.31 ± 0.62% |
| truth `[5,200) µs` / target capture | 3345/3737 | 89.51 ± 0.50% |
| target capture AND truth 시간창 / 생성 | 3345/5000 | 66.90 ± 0.67% |
| primary neutron이 target 밖으로 한 번 이상 나감 / 생성 | 2072/5000 | 41.44 ± 0.70% |
| primary neutron world escape / 생성 | 52/5000 | 1.04 ± 0.14% |

target에서 나갔다가 돌아와 capture할 수 있으므로 target exit는 capture inefficiency의 여집합이 아니다. primary 종료는 nCapture 4,887, neutronInelastic 61, world Transportation 52다. capture 재질은 GdLS 3,737, HDPE 933, stainless 201, steel 7, Pb 6, acrylic 1, glass 2다. 이 실행에서 secondary neutron capture는 0이었다. target capture 중 H1 657, Gd155 550, Gd157 2526, 나머지 4개도 핵종별로 원시 출력에 남아 있다.

target capture 시간의 평균은 **38.058 ± 0.861 µs(SEM)**, 중앙값 22.896 µs, 5–95% 분위 3.517–120.456 µs다. 이는 이동·유출·재진입과 재질을 포함한 조건부 분포의 평균이며 단일 exponential capture constant τ의 fit 결과가 아니다.

prompt deposition은 positron 및 그 후손의 target step 에너지 합이다. 평균 2.5374 ± 0.0184 MeV다. delayed deposition은 **capture로 생성된 자식과 그 후손이 `[tcapture, tcapture+1000 ns)`에 target에 침적한 unquenched MeV**다. moderation recoil은 제외한다. target capture에 조건부인 delayed 평균은 **1.4684 ± 0.0247 MeV**, 중앙값 1.0586 MeV다. 방출 γ 합계와 다르다.

target H1의 direct γ는 평균 2.223056 MeV/단일 γ, Gd155 γ 합은 약 8.53629 MeV다. Gd157 DICEBOX의 γ 합 평균은 7.85311 MeV이며 conversion electron까지 합한 EM 방출을 별도 검사했다. γ 수·energy·후손·capture nucleus는 `captures.jsonl`, `capture_steps.jsonl`, `comparison/truth_diagnostics.json`에서 추적할 수 있다. baseline에서는 중복 방출을 막기 위해 대체 전 γ/e 11,387개가 제거된 사실도 `stacking_audit.json`에 남았다.

capture 후손 γ가 target 경계를 한 번이라도 넘은 event는 3736/3737(99.973%), world를 벗어난 event는 397/3737(10.62 ± 0.50%)다. γ의 energy threshold 없이 센 경계 통과이며 **전체 delayed 에너지 손실 또는 event 검출 실패 확률이 아니다**. 첫 1 µs에 target 밖 침적이 1 keV를 넘는 event는 3727/3737이다.

## 7. 검출 응답 단계와 명시적 energy-threshold 시나리오

| 단계 | 분모와 현재 상태 |
|---|---|
| 생성 IBD | requested source events; 생성/연결 검사는 validated, 실제 원자로 분포는 가정 |
| target capture | 생성 IBD; conditional |
| target 에너지 침적 | 생성 또는 target capture를 명시; conditional, unquenched truth |
| 광학·PMT | 해당 에너지를 침적한 사건; **unvalidated, 값 없음** |
| trigger/recording | PMT/electronics에 물리 신호가 생긴 사건; **unvalidated, 값 없음** |
| 재구성 | 기록된 waveform; **unvalidated, 값 없음** |
| S03 선택 | 명시한 이전 단계를 거친 records/pairs; **unvalidated, 값 없음** |
| muon veto | 지정된 외부 muon/동반 배경 모집단; **unvalidated, 값 없음** |

아래는 해석 가능한 **이상적 deposited-energy threshold 시나리오**다. 분모와 조건이 실제 S03와 다르다. electronics resolution·quenching·photon arrival time을 부여하지 않았다.

| delayed truth threshold (MeV) | threshold 통과 / target capture 3737 | prompt ≥0.5 MeV AND target capture AND `[5,200) µs` AND delayed threshold / 생성 5000 |
|---:|---:|---:|
| 0.1 | 2825/3737 = 75.60% | 2486/5000 = 49.72% |
| 0.5 | 2383/3737 = 63.77% | 2105/5000 = 42.10% |
| 1.0 | 1937/3737 = 51.83% | 1703/5000 = 34.06% |
| 2.0 | 1106/3737 = 29.60% | 972/5000 = 19.44% |
| 4.0 | 292/3737 = 7.81% | 258/5000 = 5.16% |
| 6.0 | 45/3737 = 1.20% | 43/5000 = 0.86% |

각 비율의 SE/Wilson 구간은 `analysis.json`과 bundle에 있다. 예를 들어 마지막 열의 1 MeV 시나리오는 34.06 ± 0.67%p다. 이 threshold 중 어느 것도 DAY4 ADC cut의 변환값이 아니다.

baseline의 capture 후 100/1000/10000 ns target 침적 평균은 모두 1.4684339604 MeV였고, 이 target-capture 표본에서 1 µs 이후 추가 target 침적은 0이었다. 이것은 **침적 시각**에 대한 관측이다. scintillation decay, 광자 경로, PMT pulse, peak finding이 빠져 있으므로 DAY4의 peak `[-20,+40) ns` 적분을 검증하지 않는다.

S07/S08의 S03는 prompt Qsum `[2000,60000)`, delayed `[10000,100000)` ADC·sample, dt `[5000,200000)` ns, veto ch2 OR ch3 threshold 30 ADC, pre 20 µs/post 200 µs, isolated multiplicity ±200 µs, saturation/gate clipping 제외 등을 적용한다. 이 가운데 **숫자가 같은 truth 시간창만** 따로 살폈으며, trigger TTT·stream multiplicity·observed veto까지 포함한 S03 재현으로 표시하지 않는다. IBD MC로 누락된 실제 muon history를 복원하지 않았다.

## 8. sensitivity와 미평가 불확도

동일한 최종 physics에서 6개 scenario를 실행했다. 농도는 모두 원소 Gd wt% 가정이다. ±는 target capture 비율의 통계 SE다.

| 시나리오 | N / seed | target capture/생성 | target capture+시간창/생성 | target capture 평균 µs | 실행 s |
|---|---|---:|---:|---:|---:|
| 0.1 wt%, full, closed reference | 5000 / 20261001 | 74.74 ± 0.61% | 66.90% | 38.06 | 25.13 |
| 0.05 wt%, full | 2000 / 20261002 | 70.40 ± 1.02% | 62.15% | 56.69 | 15.21 |
| 0.2 wt%, full | 2000 / 20261003 | 77.90 ± 0.93% | 65.75% | 26.67 | 14.54 |
| 0.1 wt%, -2 L | 2000 / 20261004 | 72.85 ± 0.99% | 65.35% | 38.10 | 14.61 |
| 0.1 wt%, shield materials→air | 2000 / 20261005 | 61.25 ± 1.09% | 53.50% | 27.39 | 10.45 |
| 0.49925 wt%, full 진단 | 2000 / 20261006 | 81.20 ± 0.87% | 59.40% | 15.73 | 14.28 |

농도 0.05–0.2 wt% 범위에서 target capture의 baseline 대비 이동은 −4.34~+3.16%p다. -2 L는 −1.89%p, air endpoint는 −13.49%p다. 독립 MC 표본 차이에 대한 SE도 bundle의 `scenario_endpoint_shifts`에 기록했다. air에서는 neutron world escape가 37.5%로 증가했다. 이는 주변 moderator/reflector와 재진입의 민감도를 보이는 극단 비교이며 실제 DAY4 차폐 틈의 불확도 상한이 아니다.

고농도에서 capture 비율은 높아져도 5 µs 아래의 빠른 capture가 늘어 시간창 결합 비율은 낮아질 수 있다. 그러므로 단일 capture 확률을 검출 효율로 대체할 수 없다. 0.49925 wt% 결과는 기존 참고 MC와의 농도 차이 진단에만 사용한다.

선택한 농도·fill·air 범위에 측정된 확률분포나 제조 공차를 부여하지 않았다. **합성 systematic uncertainty는 null**이다. 미평가 항목은 실제 Gd 기준/화학/밀도, bound thermal scattering, 정지 표적 capture XS 근사/온도, nuclear data 및 cascade/DICEBOX, reference 치수/표면/차폐 틈/없는 veto 물질, 원자로 spectrum/방향, 광학·PMT·electronics·ADC 포화, trigger AND/busy/기록, 재구성·multiplicity·veto, 배경의 순도와 선택 acceptance다. 이를 0으로 취급하거나 위 endpoint 범위에 포함된 것으로 표시하지 않는다.

## 9. S07/S08 및 calibration/control과의 비교

S07 `all58_cli_verified`와 S08 `day4_export`를 읽기 전용으로 열었다. 원시 후보 Parquet로 재계산한 dt/charge histogram이 S08 export와 정확히 일치했다. S03 후보는 **207,215**, S04 matched forward는 **207,213**(block 경계 2개 제외), off 630,832, reverse 202,105다. S07의 α=0.2521082264, correlated excess=**48,175.0633 ± 498.6929**를 그대로 가져왔다. 오차는 S07 통계/블록-bootstrap 정의이고 배경모형 systematic은 미평가다. 이 excess는 순수 IBD truth가 아니다.

시간 비교는 공통 `[5,200) µs`에서만 그렸다. data 후보의 평균 trigger 차이는 93.270 µs, MC target capture의 같은 창 조건부 평균은 36.331 µs다. ADC/trigger/veto/multiplicity로 선택된 배경 혼합 data와 MC capture truth는 서로 다른 모집단이다. 그래프의 별도 정규화는 형태 확인용이며 detector-response fit, 단일 capture τ 추정, rate 또는 순도 일치의 근거로 쓰지 않았다. data 평균의 단순 iid SE는 기술통계이며 시간 공분산을 평가한 오차가 아니다.

prompt/delayed charge는 ADC·sample, MC energy는 unquenched MeV로 별도 패널에 제시했다. 축 변환이나 관측 후보 수에 대한 MC 정규화를 하지 않았다. [시간 그림](/home/sgwon/MD/results/ibd/gui/S09/comparison/timing_comparison.png), [응답 그림](/home/sgwon/MD/results/ibd/gui/S09/comparison/response_distributions.png), [시나리오 그림](/home/sgwon/MD/results/ibd/gui/S09/comparison/scenario_sensitivity.png)과 같은 이름의 PDF가 있다. 수치는 `comparison/data_comparison.json`, `scenario_summary.csv`, `truth_diagnostics.json`에 있다.

기존 `/home/sgwon/MD/data/field_test/analysis_20260909/source_comparison/source_report.md`와 common-charge summary를 조사했다. 공통 H>200 조건의 Cs lab N30 중앙값 34.16±0.13 nominal NPE와 DAY3 Cs006 22.98±0.10, 비율 0.6728은 threshold 의존성이 크다. N120/N30도 lab 1.06827, field 1.01895로 달랐다. 이 feature를 662 keV photopeak로 확인하거나 DAY4 MeV calibration으로 전이하지 않았다. 기존 source 분석과 DAY4 DSP의 baseline/peak/적분 정의 차이도 남는다. 기존 trigger emulator의 CH0 OR CH1/generic H6527 응답은 DAY4 main AND 효율 근거로 사용할 수 없다.

## 10. 재현 명령과 fingerprint

아래는 채택 실행의 명령이다. 기존 run은 보존되므로 재실행할 때 `--name`에 새 이름을 지정하고 비교 도구의 입력 목록도 명시적으로 바꿔야 한다. 각 run의 `config.json.command`에는 실제 binary 호출 argv가 남아 있다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
studies/day4_mc/with_env.sh cmake -S /home/sgwon/MD/analysis_code/IBD/studies/day4_mc -B /home/sgwon/MD/results/ibd/gui/S09/build -DCMAKE_PREFIX_PATH=/home/sgwon/MD/.deps/ratpac/install/cmake
studies/day4_mc/with_env.sh cmake --build /home/sgwon/MD/results/ibd/gui/S09/build -j 2

studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name pilot_static_200 --events 200 --seed 20260917 --overlap-check
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name pilot_static_replay_200 --events 200 --seed 20260917 --overlap-check --event-window-ns 1000000
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_baseline_w01_full_5000 --events 5000 --seed 20261001
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_sensitivity_w005_full_2000 --events 2000 --seed 20261002 --gd-wt-percent 0.05
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_sensitivity_w02_full_2000 --events 2000 --seed 20261003 --gd-wt-percent 0.2
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_sensitivity_w01_underfill2L_2000 --events 2000 --seed 20261004 --underfill-liters 2 --overlap-check
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_sensitivity_w01_airshield_2000 --events 2000 --seed 20261005 --shield air_control
studies/day4_mc/with_env.sh python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/run.py --name accepted_diagnostic_w049925_full_2000 --events 2000 --seed 20261006 --gd-wt-percent 0.49925

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/analyze.py /home/sgwon/MD/results/ibd/gui/S09/runs/accepted_baseline_w01_full_5000
studies/day4_mc/with_env.sh env PYTHONPATH=/usr/local/lib python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/verify_root.py /home/sgwon/MD/results/ibd/gui/S09/runs/pilot_static_200
studies/day4_mc/with_env.sh env PYTHONPATH=/usr/local/lib python3 /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/verify_root.py /home/sgwon/MD/results/ibd/gui/S09/runs/accepted_baseline_w01_full_5000
studies/day4_mc/with_env.sh /home/sgwon/MD/analysis_code/IBD/.venv/bin/python /home/sgwon/MD/analysis_code/IBD/studies/day4_mc/audit_inputs.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/finalize.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python studies/day4_mc/verify_artifacts.py
```

`finalize.py`는 전 run 분석 판정, 채택 run의 독립 isotope 검사, 비교 산출물과 기존 파일 보존 검사를 갱신한다. raw MC나 기존 GUI 결과를 수정하지 않는다. `verify_artifacts.py`는 최종 bundle의 설정/출력 fingerprint와 문서 링크를 확인하고 catalog를 생성한다. `verify_root.py`는 Python에서 `libRATEvent.so`를 읽는다. Python에 전체 `libRATPAC.so`를 추가 로드할 때 발견한 static TLS 제한은 이 읽기 경로에서 피했다.

주요 SHA256은 다음과 같다. 파일 bytes hash와 GUI의 canonical config hash는 구분한다.

| 대상 | SHA256 |
|---|---|
| 채택 실행 binary `S09/build/day4_rat` | `d8932b3da7c558ecb7cdd667b2bca2de292eb8bfe2d01b96386f9dced45b228b` |
| 실행 C++ `studies/day4_mc/day4_rat.cc` | `3a86e0816a220e4104b7bf82ba85ab8c6ff8bfd400cf3b68dc8e0051c6a9726f` |
| baseline `config.json` | `73d7071f998682c6a258e3f293ad5a902be5e3527cd57974efc88c0865d5af6a` |
| baseline `run.mac` | `e597fa7759bc9b658d6d7f257182df2397183e3de2cb8f81861222c732f2a04d` |
| baseline `MD/MD.geo` | `5143ddf855af150120fbbc12d6ea0b14108b1ba16eb90dc6e49c4d4a4768f3dc` |
| baseline `MD/MATERIALS.ratdb` (overlay 이전 사본) | `027509003801d9377746c70353d0151323550dac08a0c58891b2ee6f18914faa` |
| baseline `runtime.json` | `6f5575a4d2ed550f0dd17d3559668543c88af6395c9f6f00ff68021d3fb656cf` |
| baseline `loaded_db.json` (overlay 후) | `0a5183e1f41ec28ebae2812916f5e1b76dc255b3e7677be366afd505824ac378` |
| baseline `truth.root` | `1f9e7e8aae8e8363aabceec601471da20a1aa2e9c1f19baa438733425f6ceddf` |
| S07 후보 Parquet | `bc76a6fbf42238f4a48a7dde141bb36b4f74e089d9c9cd07f2ec460a255f8adb` |
| DAY4 canonical manifest hash | `3213ff94f3552c5bb05b02cc04a46ca2e7ae2ced1ca978f1dfd23ddf955f8644` |
| S07/S08 canonical selection config hash | `c5e3e322c1011ee7490552dbae41251b40cfd91b94def982c3a4380db9f44d33` |
| S07 backend hash | `7d9bfd9528cf7c280daec1e7ee0b5f35821244b90cf898294886abf157765a63` |

각 실행의 config는 generator, seed, N, weight, command, geometry/material/physics 설정 파일과 실행 코드/binary hash를 갖는다. 실행 후 분석 코드의 fingerprint는 bundle에 별도로 기록하여 실행 당시 코드 hash와 혼동하지 않는다. `environment_fingerprints.json`은 연결 라이브러리·설치 핵자료·RAT 모델 자료/소스/로컬 calibration 근거를, `artifact_catalog.json`은 최종 연구 코드·보고서·주요 산출물 hash를 보관한다.

## 11. GUI 보존과 사용 가능 범위

`preservation_before.json`에 잡은 simulation/S07/S08와 기존 IBD source/tests/configs/handoff/validation 파일 **12,043개가 작업 후 모두 byte exact**였다. [preservation_after.json](/home/sgwon/MD/results/ibd/gui/S09/preservation_after.json)은 변경 0/누락 0이다. S08 `verify-export`는 968개 파일, 후보 207,215행의 모든 flat field typed equality를 통과했고 저장 결과 reopen도 성공했다. 증거는 `gui_export_verify.json`, `gui_result_open.json`이다. S09에서는 전체 GUI test suite나 DAY4 scalar 분석을 재실행하지 않았다. S08의 기존 467개 test 통과 기록과 이번 보존/reopen 검사를 구분한다.

기존 계약은 교정 유효 범위와 capability를 요구하며, 이번 연구 bundle은 GUI calibration/efficiency contract를 구현한 파일이 아니다. `response_efficiency.json`은 **status=conditional, enable_gui_correction=false**다. GUI code, schema, dependency, 선택 기본값을 바꾸지 않았으며 S09 파일 없이도 기존 scalar 후보 분석이 작동하는 구조가 유지된다.

현재 사용할 수 있는 것은 별도 연구 보고서, truth capture/energy 표·그림, 가정별 민감도와 provenance다. **GUI 기본 효율 보정, calibrated MeV, ADC 선택 통과율, veto 효율, DAQ live time, 순수 IBD 수·절대 flux로 사용할 수 없다.** 기존 GUI에서 계속 사용할 수 있는 DAY4 후보·배경/상관 control·export 결과의 완료 상태는 S09 미검증 항목과 별개다.

## 12. 후속 입력과 남은 작업

1. LS 제조/성적서의 0.1% 정의(원소 Gd인가, 화합물인가; 질량/부피 기준), batch 조성·밀도·온도, 투입 질량/실측 fill 높이·헤드스페이스를 확인한다.
2. main/두 veto의 치수·재질·좌표·방향·간격과 차폐 각 면/층 순서/틈/관통부·현장 주변 물질을 도면·실측으로 확정한다. 확정 후 reference overlay를 교체하고 neutron/veto 물질 영향을 다시 평가한다.
3. 같은 HV/케이블/record/DSP 조건의 채널별 SPE gain, 여러 위치의 알려진 γ source, saturation·선형성·noise·time response를 측정한다. source peak/Compton edge와 적분 정의를 검증한 ADC↔energy response가 필요하다.
4. main AND의 실제 coincidence/threshold turn-on, busy/dead time, 두 신호 간격에 따른 trigger 및 두 record 저장 효율을 pulser/double-pulse/원시 waveform으로 검증한다.
5. 알려진 neutron source의 Gd/H capture 핵종·γ cascade·시간·escape 대조, 올바른 LAB/HDPE thermal scattering 및 capture Doppler 처리 검증을 수행한다. 설치 경로 결함 원인을 upstream source/binary/최소 재현으로 더 좁히고, 현재 정지 표적 가정을 교체/정량 평가한다.
6. 외부 muon 생성과 veto 검출/비기록 구간의 독립 계측을 확보한 뒤 veto 효율을 별도 평가한다. 실제 원자로 조건과 배경 control이 갖춰지면 생성 분포와 데이터 비교의 acceptance를 통일한다.
7. 그 다음에 소규모 광학/PMT/digitization pilot을 검증하고, 동일 DSP 및 S03 선택을 end-to-end 적용한다. 검증된 response 파일의 GUI 계약·유효 범위를 정한 후 선택적으로 연결한다.

**현재 완료한 것은 독립·재현 가능한 조건부 MC 연구와 검증 자료다. 실제 DAY4 IBD 검출 효율과 후보의 순수 IBD 해석은 남은 측정·모델 검증에 의존하며 S09는 부분 완료다. GUI v1은 기존 완료 상태를 유지한다.**
