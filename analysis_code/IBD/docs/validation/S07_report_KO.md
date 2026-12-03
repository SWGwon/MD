# S07 독립 검증 보고서

작성일: 2026-09-12, 작업 루트 `/home/sgwon/MD/analysis_code/IBD`.

**S07 완료, exploratory GUI/CLI의 S08 시작 gate 통과.** 확인한 결함 3건을 최소 수정하고 전체 회귀 463개 및 최종 코드의 DAY4 전수 검증을 완료했다. 중요한 미해결 구현 실패는 발견되지 않았다. 이 판정은 실제 IBD 효율·MeV 교정·검출 유의도 검증을 뜻하지 않는다. S08은 시작하지 않았다.

## 기준과 독립성

사용자 S07 지시, `IBD_GUI_DEVELOPMENT_PLAN_KO.md`, `CODEX_SESSION_TASKS_KO.md` 공통/S07, `docs/contracts.md`, `docs/decisions.md`, `docs/inspection/`, S00–S06 및 `parallel_stage_check.md`를 기준으로 삼았다. 인계 문서의 pass/count 자체는 oracle로 사용하지 않았다.

검증은 다음 세 층으로 구분한다.

1. `tests/acceptance/oracle.py`: production import 없이 작은 event 사실표를 조합으로 전수 열거하고, 문자 그대로의 시간·에너지·OR·관측범위 조건과 독립 graph로 판정한다. 손계산 fixture, uint64 상단 시각, 동률, GTI/unknown, chunk/checkpoint를 포함한다.
2. `day4_oracle.py`: ROOT에서 직접 읽은 scalar와 실제 metadata로 QA/tag를 계산한다. production의 prompt 중심 vector enumeration 대신 delayed 중심 deque 및 bisect를 사용한다. 58 part의 모든 진단 pair와 accepted source ID를 따로 저장한다. `day4_background_oracle.py`는 모든 control의 source·mask·membership·multiplicity·경계를 독립적으로 대조한다.
3. 기하/통계는 유리수 polygon clipping, prompt-time CDF의 정수 trapezoid 적분, 27개 bootstrap 상태 전수 열거, 별도 frequency 가중 bootstrap 및 scalar centered moment로 확인한다. GUI/CLI 동등성 검사는 재현성 검증이며 독립 물리 oracle와 혼동하지 않는다.

기존 테스트도 전부 다시 실행했다. 테스트 fixture 작성용 ROOT writer와 런타임 RunSpec 구성은 재사용했지만 production 선택 함수를 복제한 oracle는 만들지 않았다.

## 코드·데이터·설정 식별

| 항목 | 식별 정보 |
|---|---|
| manifest fingerprint | `3213ff94f3552c5bb05b02cc04a46ca2e7ae2ced1ca978f1dfd23ddf955f8644` |
| 새 profile config fingerprint | `c5e3e322c1011ee7490552dbae41251b40cfd91b94def982c3a4380db9f44d33` |
| 최종 backend code revision | `7d9bfd9528cf7c280daec1e7ee0b5f35821244b90cf898294886abf157765a63` |
| 최종 58-part RunSpec identity | `6df59f81e10a4d25c931c1a04a3f4f5fee6264d668e5d5975b9274d176ef64d6` |
| 최종 part01 RunSpec identity | `f79e6efe52cb636bc29a8a10628ead866b7ab7ac7ab71d378f33d8545c567c1f` |
| legacy config fingerprint | `d9f90704436f2fee0bd28d6747aef2d5afc1bf2610df0d7ee0401596820074b0` |
| 실행 환경 | Python 3.12.3, Linux x86_64; 프로젝트 `.venv`; Qt XCB `DISPLAY=:1` 및 별도 offscreen |

최종 job/config/background JSON은 `/home/sgwon/MD/results/ibd_gui/S07/inputs_verified/`에 있다. `job.json`은 backend 47개 파일의 SHA, source metadata/전체 SHA, config, part, GTI, seed, chunk 크기, cache 경로를 포함한다. GUI와 CLI의 최상위 실행 identity는 같다. background sidecar 자체의 identity/SHA는 기록된 cache 절대경로에 따라 다르므로 각 checksum을 검증한 뒤 **과학 값은 tolerance 0**으로 비교한다. 최종 후보 Parquet SHA는 `bc76a6fbf42238f4a48a7dde141bb36b4f74e089d9c9cd07f2ec460a255f8adb`다.

DAY4 58개 원본의 경로·SHA·entry·TTT·producer commit/executable SHA·embedded metadata 검사는 [S07_day4_inventory.json](S07_day4_inventory.json)에 있다. 전체 원본 SHA와 embedded config/metadata SHA를 구분해 검사했다. baseline 및 종료 snapshot은 [S07_initial_snapshot.json](S07_initial_snapshot.json), [S07_preservation.json](S07_preservation.json)이다. 기존 데이터·이전 분석·simulation 및 수정 대상 밖 파일 482개의 SHA/size/mtime가 동일하다. 상위 저장소의 기존 변경은 건드리지 않았다. 저장소 HEAD만으로 untracked 프로젝트를 식별하지 않으며 파일 SHA 목록을 사용한다.

고정된 새 설정은 prompt `[2000,60000)`, delayed `[10000,100000)` ADC·sample, dt `[5000,200000)` ns, recorded peak OR threshold ch2/3 각각 30 ADC, pre 20,000/post 200,000 ns, main-like `[2000,100000)` ADC·sample, multiplicity 전후 200,000 ns, extra=0, shared reject다. 교정은 비어 있다. shift는 1/2/5/10 ms, 시간 block 60 s, bootstrap 2,000회, seed 404다. 후보 수를 맞추는 cut 변경은 없었다.

## 항목별 예상·관측·허용오차

표의 `pass`는 지정된 범위의 실제 실행 결과다. 데이터가 없는 항목에서 unavailable/unknown 처리가 정확한 것은 pass지만 해당 물리량을 검증했다는 뜻은 아니다.

| 검증 | 독립 예상값/행동 | 관측값 | 허용오차 | 판정/근거 |
|---|---|---|---|---|
| ch2 OR ch3 | signal 하나면 true; 둘 다 no_signal일 때만 false; 나머지 unknown | 4×4 진리표 모두 일치 | 0 | pass, `test_selection.py` |
| main cut 이전 veto | main 실패·큰/rail 신호도 유효 tag 보존 | fixture 일치; 실제 main 실패 tag 5,178,157개 | 0 | pass, direct ROOT oracle |
| ch2-only/ch3-only | 각각 OR tag | 실제 3,679,884 / 3,601,044개 | 0 | pass |
| 새 observed tag | 독립 global peak threshold OR | 7,952,430, unknown 0 | 0 | pass; trigger coverage 완전함을 의미하지 않음 |
| TTT 단위 | 정수 차분 ×8 ns; 관측 gcd 2 count=16 ns | metadata/scalar 모두 일치 | 0 | pass |
| DAY4 inventory | 58파일, 31,336,798 entry, 57 part reset | 동일 | 0 | pass |
| elapsed | 정수 합 208,743,099,596,752 ns | 208,743.099596752 s | 정수 0; ROOT RealTime 보조 비교 1e-8 s | pass |
| source/pair ID | SHA/tree/cycle/entry의 계약 JSON hash; part가 다른 동일 EventID 구분 | 작은 fixture 및 accepted source 전수 일치 | 0 | pass |
| 시간 경계 | dt_min 포함, dt_max 제외; self-pair 없음; GTI/part 넘어 관측 범위 추정 금지 | 손계산·32 random case·실제 part별 일치 | 0 | pass |
| chunk/checkpoint | chunk 1/2/3/7/full 및 checkpoint가 같은 pair/mask/cutflow | 일치 | 0 | pass, synthetic |
| pre/post veto | pre lookahead 필요; post 종료점 제외; 마지막 record도 필요한 tag 근거 | 손계산 endpoint 일치 | 0 | pass |
| unknown/truncated | 불완전 관측창은 배제, multiplicity/shared nullable | oracle의 context/mask/null과 일치 | 0 | pass |
| multiplicity/graph | 명시된 population과 `[p-before,d+after)`에서 원 pair 제외; 먼저 탈락한 pair가 shared graph를 오염시키지 않음 | 작은 exhaustive/graph fixture 일치 | 0 | pass |
| schema3 signed gate | `[-20,+40)` ns; Q=[70,80,0,1000] | 동일; short alias 유지 | 0 | pass |
| PulseStart_T0 | polarity-corrected peak [1000,1002,0,1200] ns | 동일; onset/절대시각으로 사용하지 않음 | 0 | pass |
| 음수/비유한/alias 손상 | 원값 보존·invalid/nullable, 유효 veto는 유지 | fixture 일치 | 0 | pass |
| PSD | alias로 PSD 생성 거절 | unavailable, 설정 거절 | 해당 없음 | pass |
| 교정 | 직접 ADC→MeV `1+0.25Q0+0.5Q1`, scope/gain/gate/unit/range 일치 필요 | [7,5.5,7,10,7,7] MeV; 범위 밖/QA/시각 불일치 별도 invalid | 0 | pass, synthetic 교정만 |
| ADC/NPE/MeV | nominal NPE와 validated MeV 구분; MeV 없는 DAY4에 MeV cut 적용 금지 | 계약/교정 테스트 및 실제 ADC 표시 일치 | 해당 없음 | pass |
| veto interval union | `[184,224)∪[200,240)` 길이 56 ns | 56 ns, clean 944 ns | 0 | pass |
| 실제 veto 제외/analysis exposure | 독립 endpoint sweep | 1,736.081919312 / 207,007.017677440 s | ns 정수 환산 0 | pass |
| 실제 diagnostic pair | 독립 deque enumeration | 1,427,318행 | 0 | pass |
| 실제 accepted pair | 독립 source pair ID와 모든 source TTT/Q | 207,215쌍 | 0 | pass |
| GUI/CLI/chunk 전수 | chunk 100,000/65,537의 ID·feature·mask·cutflow·노출·배경 일치 | 후보 Parquet bytes 포함 전수 동일 | 0 | pass |
| 단독/전체 subset | 같은 config/part01/GTI에서 pair·cutflow·block·노출 일치 | 3,694쌍, 모든 값 동일; 단독 취소/재개도 동일 | 0 | pass |
| forward/control 경계 | 같은 GTI/block, source/이동 delayed veto 및 전체 관측창; wrapping 없음 | 9,379,900 control 행의 base/effective mask·cutflow·membership·context·source 일치 | 0 | pass |
| pair opportunity | 독립 rational polygon 및 정수 prompt-time CDF 적분 | 3,480 block×5 기하 전수 최대 차이 0 s² | rtol 2e-15, atol 1e-30 s² | pass |
| alpha | `Σ w_b Q_F / Σ w_b ΣQ_shift`, `w=(N_P N_D−N_overlap)/clean²` | 독립 0.25210822644615044 대 저장 0.2521082264461511 | alpha abs 1e-14 | pass |
| covariance hand value | `(1,−0.5,−10) C (…)ᵀ=15` | 15 | 0 | pass |
| 독립 Poisson API | F=3,C=20,α=.5,Varα=.01 → excess −7, variance 12 | −7,12 | 0 | pass |
| joint bootstrap 분포 | 3 block의 27개 resample 전수; 동일 shift는 완전 상관 | 100,000회 sample moments가 기준과 일치 | 사전 지정 MC rtol 2.5% | pass |
| 실제 bootstrap | 3,480 block/58 strata, 2,000회 seed404; frequency 가중 독립 계산 | variance 248694.63012133224 대 저장 248694.6301213321 | count/excess moment rtol 2e-12; alpha moment rtol 1e-8 | pass |
| alpha 통계 불확도 | 독립 재표본화 | 8.064180451313594e-7 대 저장 8.06418045131313e-7 | 위와 같음 | pass; total/model uncertainty는 null |
| independent singles/injection | 128 trial analytic F=5990.092989; mean excess=0; 별도 injection F=8/off=0 | F=5999, mean −0.242365(SEM .747664); injection 8/0 | 사전 지정 4σ; injection 0 | pass |
| DAQ live/acceptance | live unknown, acceptance value null/unvalidated | 동일 | 해당 없음 | pass |
| runtime cancel/fail/resume | 미완료 결과 공개 금지; 확정 단계만 재사용; worker 정리 | 최종화 포함 단계별 취소·kill·복구 테스트 통과 | ID/과학값 0 | pass |
| stale/config/corruption | 변경 시 cache 무효화; stale resume 거절; 손상 checksum 거절 | 모두 통과; 실제 code 변경 key 대조 포함 | 0 | pass |
| false-positive 입력 | duplicate key/NaN/main channel 오류/잘못된 JSON 거절 | CLI exit 2, stdout 결과 없음 | 0 | pass |
| 저장 결과 재열기 | manifest/config/checksum 검사 후 cold reopen | CLI/Qt 모두 성공 | 0 | pass |
| 후보→파형 source | part01 entry126430/126431, 2×4×1030 원본 대응 | 실제 XCB 선택과 CLI 8,240 sample 전부 일치 | 0 | pass |
| 실제 파형→scalar | 별도 411 sample baseline/peak/signed gate 합으로 40 scalar 재계산 | 40개 모두 차이 0 | 고정 atol 1e-7, rtol 1e-12 | pass; RAW header 재검증 제외 |

최종 전수 대조 증거: [후보·chunk·단독/전체·재개](S07_day4_comparison_verified.json), [control 및 전수 pair 기하](S07_background_oracle.json), [독립 bootstrap](S07_bootstrap_oracle.json). 독립 excess는 48175.06329452203, 저장값은 48175.06329452159(허용 abs 1e-8)로 일치했다.

정수/ID/mask 비교에는 tolerance가 없다. 같은 backend 실행 사이의 float 비교에도 tolerance를 적용하지 않았다. 서로 다른 부동소수 합산 순서를 비교하는 기하·통계 oracle에만 명시한 roundoff/MC 허용범위를 사용했다. 실패를 감추기 위해 허용범위나 물리 cut을 넓히지 않았다.

## 발견한 결함과 최소 수정

| ID | 최소 재현 및 수정 전 관측 | 원인·수정 | 수정 후 |
|---|---|---|---|
| D1 | cache `entry=[1,2]`; 두 파형은 gate 밖 sample만 달라 schema3 scalar 동일. source entry1에 row1(entry2)을 연결해도 available | `io/raw.py`에서 NPZ가 제공하는 entry 배열의 정수 타입·행/side 형태·요청 entry 일치를 검사 | mismatch. 실제 기존 2차원 candidate waveform cache와 synthetic raw 회귀 통과 |
| D2 | 완료 결과의 `waveform_links.json` 변경/삭제 뒤 direct cold `pair_details`가 오류 없이 missing으로 바뀜 | `jobs/access.py`의 기본 저장 binding 조회에서 result index의 SHA/존재를 검사 | checksum/존재 오류. explicit 외부 binding은 별도 검증 경로 유지 |
| D3 | 4-record reverse: late Q=22이면 prompt만 실패해야 하나 DELAYED_RANGE=16; early Q=12이면 delayed만 실패해야 하나 PROMPT_RANGE=8 | `background/core.py`에서 reverse의 두 energy failure bit를 저장된 source 역할로 교환 | 각각 8/16. 실제 part01의 잘못된 12,678/24,762 reverse mask도 독립 oracle와 일치 |

수정 전 실패는 [S07_defects_before.xml](S07_defects_before.xml), [S07_reverse_before.xml](S07_reverse_before.xml) 및 대응 `.log`, 실제 ROOT reverse 실패는 `S07_background_before.log`에 보존했다. D3 수정 후 실제 reverse 725,317행의 두 energy bit만 교환됐고 다른 열과 전체 후보 ID/노출/배경 값은 그대로임을 전수 확인했다. 수정 후 관련 검증 34개, reverse/S04/S06 검증 61개가 통과했다. 전체 회귀 최종 결과는 **463 passed / 54.53 s**, [S07_final_regression.xml](S07_final_regression.xml)에 기록했다. Ruff check/format, compileall, pip check도 [통과](S07_static_checks.json)했다.

수정 범위 인수와 영향은 `docs/decisions.md`에 기록했다. 공통 schema·dependency lock·선택 threshold는 바꾸지 않았다. D3는 진단 failure label과 해당 cutflow만 수정하며 accepted ID/노출/배경 count를 바꾸지 않는다. core.py SHA가 선택/background cache key에 들어가므로 과거 cache가 현재 결과로 섞이지 않는다. 실제 이전 RunSpec의 runtime 검증 거절과 새 key 변화는 [S07_code_invalidation.json](S07_code_invalidation.json)에 있다. 과거 완료 결과는 provenance를 유지한 채 재열기 가능하다.

초기 fixture의 GTI/unknown 중첩, 너무 짧은 bootstrap block 설정, parity 검사에서 cache provenance SHA까지 동일하다고 가정한 부분은 검증기 구성 오류였다. 실제 관측 계약에 맞게 fixture/비교 대상을 고쳤으며 backend cut·물리 tolerance 수정과 구분한다. 초기 실패 로그도 보존했다. formatting 전 중간 whole 실행 두 건은 3/58에서 명시적으로 중단했고 `.work`의 failed 상태로 남겼다. 이를 완료 검증으로 계산하지 않았다. `S07_attempts.json`에 실행 세대를 구분했다. `*_final`은 D3 이전 결과이고 최종 인계 대상은 **`*_verified`**다.

## 과거 profile과 새 profile

| 차원 | 과거 in-band 호환 | 새 recorded_peak_or / isolated |
|---|---|---|
| tag 근거 | main global peak 평균 ±100 ns 안의 실제 파형 peak, 검증된 tag cache | 각 ch2/3의 기록된 global peak ≥30 ADC OR |
| 입력 정보 | scalar만으로 복원 불가; 원본 hash/TTT/행/알고리즘 맞는 과거 cache 필수 | schema3 scalar로 가능 |
| main QA | height123, peak 차이20 ns, peak842..2020, baseline/rail, strict asymmetry 등 정확한 과거 조건 | 명시된 새 quality config; 과거 선택값을 암묵적으로 추가하지 않음 |
| 시간 | dt `[10,200)` μs, strict post200 μs, prompt ±11 ms 경계 | dt `[5,200)` μs, pre20/post200 μs, GTI/context 경계 |
| multiplicity | all-source isolated는 annotation; all-pairs 선택 | main-like extra0/shared reject |
| tag 수 | **7,465,631** | **7,952,430** |
| forward 후보 | **235,987**, source pair ID 전수 동일 | **207,215**, 독립 ROOT oracle 동일 |
| reverse | **231,903**, S07가 정확한 과거 조건으로 독립 계산 | **202,105**, 진단 control |
| off-time | 과거 10 shift 합1,603,162 /10 = **160,316.2** | 4 shift 합630,832; α=0.2521082264461511 |
| 단순 뺄셈/해석 | 과거 profile 재현값 | matched F207,213 − αC = **48,175.06329452159**, 미검증 correlated excess |

Legacy F는 제품의 `prepare_legacy_forward` 경로와 provenance가 맞는 과거 후보 NPZ를 source pair ID까지 전수 비교했다. 과거 isolated annotation 182,241개도 일치한다. R/off는 현재 제품의 legacy 지원 범위 밖이므로 S07 전용 독립 계산으로 historical count만 대조했다. 과거 R/off row table이 없어 **그 source pair ID의 과거 산출물 대조는 미실행**이다. 새로 계산한 row를 과거 정답 row라고 간주하지 않았다. full RAW가 없어 historical in-band tag 자체를 RAW에서 재생성하지도 않았다. 더 이전 global-peak 238,375 profile은 이번 in-band/새 profile과 혼합하지 않았으며 별도 전수 재현은 미실행이다. 근거와 개별 part 결과는 [S07_day4_legacy.json](S07_day4_legacy.json)에 있다.

## 노출·통계 해석의 범위

Analysis exposure는 GTI에서 observed veto와 unknown 영향 구간의 합집합을 제외한 시간이다. DAQ busy, trigger 효율, same-record tag, pair context edge, multiplicity 효율을 모두 보정한 live time이 아니다. 실제 독립 veto trigger가 없으므로 7,952,430개의 tag를 완전한 muon history로 해석할 수 없다.

Pair opportunity는 초² 단위의 양 endpoint 관측 가능 기하다. forward는 block 경계에서 2쌍(part01/53 각 1쌍)을 제외해 207,213이다. 원본 후보표 207,215와 배경의 on count를 같은 모집단이라고 표시하지 않는다. shift마다 source delayed와 이동 delayed를 모두 관측 가능한 조건으로 제한하며, muon-tagged/post-muon은 명시적 veto 완화와 membership을 갖는 진단 control이다.

Multiplicity/shared 선택 전후의 기술적 잔존 비율은 forward 207213/254762=0.813359, 각 shift 0.912868–0.913955로 다르다([집계](S07_acceptance_fractions.json)). 이는 관측된 선택 비율이며 실제 accidental/IBD 효율 보정값으로 사용하지 않았다.

모든 shift와 forward를 함께 block resampling하고 alpha를 재계산해 사건 재사용, shift 간 공분산 및 block별 rate 변동을 통계적으로 반영한다. 60초 내 stationarity, block보다 긴 상관의 부재, 실제 on/off recording·veto·multiplicity acceptance 비는 여전히 가정이다. Poisson ensemble에서 관측 variance 71.5521 대비 평균 추정 bootstrap variance 59.4843도 기록했다. 이 제한된 synthetic 실험을 보편적인 신뢰구간 coverage 검증이나 실제 IBD 효율로 주장하지 않는다. alpha total/model systematic uncertainty는 null, background/acceptance status는 unvalidated로 유지한다. excess/√variance를 검출 유의도나 순수 IBD 수로 제시하지 않았다.

## 실제 GUI·작업 제어 및 미실행 범위

최종 part01은 실제 Qt XCB 창에서 QTest mouse/key event로 시작→background 단계 취소→재개→결과 재열기→후보 선택을 실행했다. GUI 취소 응답 0.530 ms, 안전한 단계 종료까지 약 2.29 s, 재열기 포함 16.94 s, 전체 smoke 19.25 s, GUI peak RSS 310.46 MiB, 분석 중 최대 heartbeat 간격 334 ms였다. 이 수치는 자동 입력 계측이며 사람의 사용성 검증은 아니다. 별도 XCB 테스트에서 실제 새 profile 후보 entry126430/126431을 ID filter로 선택하고 8개 채널 파형 sample과 실제 plot curve x/y를 전부 대조했다. x 좌표는 2 ns/sample이며 자동 SI 표기의 kns는 1000 ns다([plot 화면](S07_desktop_waveform_plots.png)). [S07_desktop_waveform.json](S07_desktop_waveform.json), [화면](S07_desktop_candidate_waveform.png), [CLI 대조](S07_cli_waveform_comparison.json).

58 part의 GUI worker 전체 실행은 offscreen이다. 최종 전체 결과의 실제 XCB cold reopen·후보 탐색도 통과했다(재열기 4.18 s, GUI peak RSS 335.72 MiB). 두 범위를 구분하며 offscreen 통과를 실제 desktop 입력 검증으로 바꾸어 적지 않는다. 최종 전체 CLI worker는 657.55 s/605.60 MiB, GUI worker는 690.39 s/592.33 MiB였다. GUI 자체는 재열기 포함 695.91 s/312.01 MiB, 분석 중 최대 heartbeat 345.57 ms였다. part01 CLI 단독은 검증된 stage cache를 사용했으며, XCB 단독 작업은 별도 cold cache에서 시작한 뒤 취소/재개했다. 이 둘과 전체의 part01 subset이 동일하다. 최종 증거 검사에서 완료/중단된 실행의 worker PID 13개가 모두 사라졌음을 확인했다. stage별 취소, finalizing 취소, worker 강제 종료/정리, 재개, 손상 cache, 변경 source, 잘못된 입력은 synthetic/실제 subprocess 테스트로 실행했다. 실제 DAY4 원본을 손상시키는 검증은 하지 않았다.

미실행/미확보: 사람의 수동 입력·장시간 사용성, 다중 monitor/HiDPI/다른 OS, 실제 DAQ와 full RAW 재접속·header 전수 대응, 58 part 전체 실행 도중 사람에 의한 취소 후 재개, 실제 calibration/효율/검출 유의도 검증. full RAW 0/58, 미교정 MeV, PSD alias, muon coverage/live time 부재는 데이터 한계다. 없는 물리 정보를 생성해 채우지 않았다.

## 실제 실행 명령과 산출물

아래 명령은 작업 루트에서 실행했다. 주요 로그/XML/JSON은 `docs/validation/`에 있다. `$s07`은 이 절에서만 사용한 경로 약칭이며 실제 실행은 동일한 절대경로로 수행했다. inventory의 inputs 생성과 oracle/legacy의 출력 디렉터리 생성은 최초 실행용이다. 이미 존재하면 새 생성 경로를 지정하도록 해당 스크립트의 OUTPUT을 별도 S07 재검증 위치로 바꿔 사용한다. 검증 대상 원본 경로는 바꾸지 않는다. 기존 제품 결과를 덮어쓰지 않으므로 재실행할 때 `--output`/`--evidence`에 새 디렉터리를 지정한다.

```bash
s07=/home/sgwon/MD/results/ibd_gui/S07
.venv/bin/python -m pytest -q --junitxml=docs/validation/S07_baseline_pytest.xml
.venv/bin/python -m pytest -q tests/acceptance/test_waveform_integrity.py
.venv/bin/python -m pytest -q tests/acceptance/test_control_semantics.py
.venv/bin/python -m pytest -q tests/acceptance/test_control_semantics.py tests/s04 tests/s06 --junitxml=docs/validation/S07_reverse_after.xml
.venv/bin/python -m pytest -q --junitxml=docs/validation/S07_final_regression.xml
.venv/bin/python -m tests.acceptance.day4_inventory
.venv/bin/python -m tests.acceptance.day4_oracle
.venv/bin/python -m tests.acceptance.day4_legacy
.venv/bin/python -m tests.acceptance.day4_waveform
.venv/bin/python -m ibd_analysis.cli run --job "$s07/inputs_verified/job_all58.json" --output "$s07/all58_cli_verified"
.venv/bin/python tests/s06/gui_smoke.py --platform offscreen --job "$s07/inputs_verified/job_all58_chunk65537.json" --output "$s07/all58_gui_verified" --evidence "$s07/offscreen_all58_verified"
LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv/bin/python tests/s06/gui_smoke.py --platform desktop --job "$s07/inputs_verified/job_part01_chunk65537.json" --output "$s07/part01_gui_verified_resumed" --evidence "$s07/desktop_part01_verified" --cancel-stage background
.venv/bin/python -m ibd_analysis.cli run --job "$s07/inputs_verified/job_part01.json" --output "$s07/part01_cli_verified"
.venv/bin/python -m tests.acceptance.verify_day4 --suffix verified
.venv/bin/python -m tests.acceptance.day4_background_oracle "$s07/all58_cli_verified"
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m tests.acceptance.bootstrap_oracle "$s07/all58_cli_verified"
LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv/bin/python -m tests.acceptance.gui_waveform
.venv/bin/python -m ibd_analysis.cli detail "$s07/part01_gui_verified_resumed" --pair-id pair:v1:4a0f9d455f7bc5921d3fb3768bbff93624d5b088d08ebd0091dda8c3c9fd95e8 --waveforms "$s07/inputs_final/candidate_waveforms.json" --include-samples
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/python -m compileall -q src tests/acceptance
.venv/bin/python -m pip check
.venv/bin/python -m tests.acceptance.finish_evidence
LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv/bin/python tests/s06/gui_smoke.py --platform desktop --job "$s07/inputs_verified/job_all58.json" --output "$s07/unused_reopen_output" --evidence "$s07/desktop_all58_verified" --reopen "$s07/all58_cli_verified"
```

## 최종 판정

**S07 complete / S08 시작 가능.** 세 결함 수정 후 중요한 구현 검증 실패는 남지 않았다. 확인한 GUI와 저장 결과에서 unsupported physics claim은 0건이다. S08에서는 이 최종 code/config/result fingerprint를 기준으로 설치·사용 설명·export/reopen을 진행하고, ADC/unknown live time/unvalidated excess·acceptance 표기를 보존해야 한다. 수동 GUI 사용성, 새 환경 설치, export 검증은 S08 후속 작업이며 이번에 시작하지 않았다. RAW·교정·DAQ/trigger·물리 효율 자료 확보는 별도 측정/연구 과제다.
