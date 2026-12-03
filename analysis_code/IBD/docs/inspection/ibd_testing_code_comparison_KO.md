# ibd_testing_code와 현재 IBD 프로젝트 비교

검토일: 2026-09-22. 사용자 제공 `/home/sgwon/Downloads/ibd_testing_code.zip`과 현재 `analysis_code/IBD`를 비교했다.

**참고 프로젝트는 원시 파형·선원 교정·nGd/nH·배경 모양을 연구하는 ROOT 매크로가 풍부하고, 현재 프로젝트는 사건·시간·단위·분석 재현성을 검증하며 GUI로 결과를 확인하는 구조가 강하다.** 참고 프로젝트의 진단 그림 네 종류를 현재 결과에 맞게 구현했다. 검출기와 입력 형식이 다르므로 교정 상수나 선택 알고리즘을 공통 기본값으로 바꾸지는 않았다.

## 검토 범위와 재현 근거

- ZIP의 macOS 메타데이터를 제외한 소스 48개(최상위 `.C` 39개, `essential/` 9개)를 목록화했다. [파일별 SHA256·누락 include 목록](ibd_testing_code_inventory.json).
- ZIP SHA256: `5cc8db56df95baf33c698f43d1afc447c2fb7388d74869eb687d61f3a41da8f4`.
- 우선 비교한 참고 실행 경로는 `AnalysisStep1.C → AnalysisStep2.C → RunBothChannels.C → DrawIBD.C/DrawBothChannels.C`다. 파일명만 보고 `AnalysisStep1–4`를 일관된 최신 파이프라인이라고 가정하지 않았다. Step3/4에는 구버전 경로·자료형이 남아 있다.
- 현재 구현의 근거는 `src/ibd_analysis/{io,features,selection,background,jobs,reporting,campaign}`, DAY4 config, 계약 문서, `studies/day4_mc/README.md`다. 과거 계획 문서의 미구현 표현과 현재 기능을 구분했다.
- 참고 ZIP에는 해당 PRD/Step1/Step2 ROOT 원자료가 없다. 두 프로젝트에 같은 실측 입력을 넣은 후보 수·효율·속도 비교는 수행하지 않았다. 참고 코드 정적 조사, ROOT branch 합성 재현, 현재 프로젝트 테스트 및 저장된 DAY4 58개 part 재집계를 수행했다.

## 공통점

1. 두 main 채널의 신호를 합산하고 prompt–delayed 시간차 및 각 신호의 크기로 후보를 정의한다.
2. 뮤온 관련 veto, 주변 추가 사건을 배제하는 multiplicity, 우연 일치 배경을 확인하는 시간 대조 표본이 있다.
3. 단일 사건 처리와 pair 분석을 나누고, 저장된 중간 결과를 재사용한다. `Step2Reader.h`의 `dt_mu`처럼 veto 시간창을 후단에서 적용하는 접근은 현재 feature/selection 분리와 방향이 같다.
4. 시간차, 에너지/전하, prompt–delayed 2차원, cutflow, 시간 안정성, 포화/파형 진단을 중요하게 다룬다.
5. 두 프로젝트 모두 파형의 baseline과 total/tail 적분을 다루는 코드가 있다. 현재 프로젝트도 `campaign/psd.py`의 **선원 파형 PSD**를 제공한다. DAY4 scalar만으로 PSD가 가능하다는 뜻은 아니다.

## 주요 차이점

| 비교 항목 | 참고 ZIP | 현재 IBD 프로젝트 | 적용 판단 |
|---|---|---|---|
| 구조·사용 방식 | ROOT/C++ 인터프리터 매크로, 전역 설정, 고정 경로, ROOT/PDF 산출물 | Python 패키지, Pydantic 계약, 공통 GUI/CLI backend, JSON·Parquet·SQLite·CSV·보고서 | 연구 아이디어는 채택하고 실행 구조는 현재 방식 유지 |
| 주 입력 | PRD `Event`, `F_Waveform_*`, `F_Triggered`, `S_Triggered`, `EventType`, `TCBTRGTime` | DAY4 `phys_tree`, schema3 scalar, uint64 TTT; 연결된 RAW/cache 및 일부 선원 ROOT 파형 | ROOT 확장자만 같고 schema가 달라 직접 교체 불가 |
| 파형/DSP | 양의 펄스, 12-bit/4096, 2 ns, threshold 앞 10~뒤 240 samples 적분, 100-sample baseline | DAY4 14-bit falling, 2 ns, peak 기준 `[-20,+40)` ns signed charge; 별도 source PSD gates | 약 500 ns 적분과 60 ns 적분의 교정값을 섞으면 안 됨 |
| 에너지 | 고정 gain으로 charge→NPE, 비선형 NPE↔MeV 함수와 LUT, 선원·MC 보정 수치 | ADC_sample/명목 NPE/교정 NPE/교정 MeV 구별, 유효 segment·DSP·gain 근거를 가진 calibration artifact | 참고의 MeV 상수를 DAY4에 적용하지 않음 |
| 포획 채널 | `SetChannel(CH_NGD/CH_NH)`가 delayed·시간·isolation 창 변경 | 일반 energy/time config; 검증된 기본 DAY4는 ADC 탐색 profile | nGd/nH 별도 profile은 실측 교정 후 추가할 구조적 참고점 |
| Pair 생성 | `RunBothChannels`: delayed마다 시간창 안의 가장 가까운 유효 prompt 하나; 선택적 train 모드 | 시간창의 모든 ordered pair를 만들고 실패 사유 기록, 통과 graph의 shared event를 동시 판정 | 서로 다른 표본 정의. 단순 후보 수 일치가 검증 기준이 아님 |
| Multiplicity | threshold로 줄인 singles의 직전/직후 사건과 prompt 기준 `DT_MAX` 창의 추가 사건 검사 | 설정된 population의 `[prompt-before, delayed+after)` 전체를 세고 실제 포함된 두 source만 제외 | 집계 대상·경계·창이 다르므로 숫자만 복사하지 않음 |
| Veto | 현재 Step1의 의도는 hardware `EventType==2/3`; 15-panel mask도 저장. Step2 이후 `dt_mu` cut | 기록된 ch2 OR ch3의 true/false/unknown, main cut 전 전체 source history, pre/post interval 합집합 | 다른 veto 장치·기록 방식. 아래 branch 결함도 확인 |
| 시간·경계 | double ns/μs, 감소한 TCB 시각에 carry를 더해 이어 붙임 | 정수 TTT 차분×8 ns, part별 독립 segment, GTI/context/truncation 명시 | 경계 정보 없는 구간을 임의로 연결하지 않음 |
| 우연배경 | 주 그림은 한 off-window와 창 너비 비율; 별도 여러 offset 비교 매크로 | 여러 shifted delayed 표본, reverse·muon 대조, block별 rate×pair opportunity 정규화 | 기존 α와 대조 정의를 사용해 참고 그림만 추가 |
| 불확도·노출 | 여러 ROOT histogram의 Sumw2, 일부 scan은 `sqrt(on+off)`; `T_LiveTime`의 기본값은 first–last 경과시간 | 공동 block bootstrap으로 사건 재사용 상관 반영, elapsed/analysis exposure/DAQ live time 분리 | 참고의 명칭이나 독립 Poisson 오차를 그대로 사용하지 않음 |
| 자료 식별·재개 | 주로 run/subrun/entry, 기존 파일/branch 존재 검사; 일부 PRD 시간 join | 원본 SHA·tree cycle·entry 기반 source ID, 설정/코드/캐시 checksum, 단계별 atomic 저장 | 현재 검증을 유지하고 에너지 lookup에도 적용 |
| 연구 범위 | 선원 비선형 교정, 포획시간 fit, Li/He template·과거 후보 생산·진동 그림 등 혼재 | field campaign 조건 등록·거리별 관측 후보율·선원 PSD, 별도 S09 DAY4 MC truth 연구 | 어느 한쪽이 모든 연구 기능을 대체한다고 볼 수 없음 |

S09는 [별도 연구 문서](../research/S09_report_KO.md) 기준 **부분 완료**다. 조건부 deposited-energy/truth 분석이 있고, DAY4 ADC 선택·veto·절대 IBD 효율로 검증된 상태는 아니다. README 끝의 오래된 “S09 시작하지 않음” 문구도 이 근거에 맞게 정정했다.

### 실제 기본 선택값 비교

참고값은 `essential/AnalysisCondition.h:112`의 **SetChannel 호출 후** 값이다. 선언 시 초기값(nGd delayed 6–12 MeV, Δt 최소 2 μs)과 다르다. 현재값은 `configs/day4_recorded_peak_or_exploratory.json`이다.

| 항목 | 참고 nGd | 참고 nH | 현재 DAY4 |
|---|---|---|---|
| Prompt | 1.2–12 MeV | 1.2–12 MeV | `[2000,60000)` ADC_sample |
| Delayed | 6–10 MeV | 1.87–2.59 MeV | `[10000,100000)` ADC_sample |
| Δt | 1–100 μs | 2–400 μs | `[5,200)` μs |
| Prompt 앞 isolation | 200 μs | 600 μs | 200 μs |
| Delayed 뒤 isolation | 400 μs | 1000 μs | 200 μs |
| 배경 시각 | 원래 pair Δt 약 1 ms부터 | 원래 pair Δt 약 1 ms부터 | delayed를 1/2/5/10 ms 이동 |
| Muon veto | 기본 이전 뮤온 이후 150 μs | 동일 | 관측 OR 태그 앞 20 μs/뒤 200 μs 및 같은 record 제외 |

참고 구현은 여러 비교에서 상한을 포함한다(`> max`일 때 탈락). 현재 계약은 `[low,high)`다. 또 “각 delayed에 prompt 하나”는 모든 pair에서 source를 한 번만 사용한다는 보장이 아니다. 현재 shared-event reject와 동일하지 않다.

실제 실험 근거는 [Daya Bay·Nucifer의 pair 선택과 현재 구현 대응](../research/PAIR_SELECTION_METHOD_KO.md)에 정리했다. 최종 isolation 조건이 같으면 nearest와 모든 pair 탐색이 같은 후보를 남길 수 있으므로, 탐색 방식만으로 물리 성능의 우열을 판단하지 않는다.

## 이번에 실제로 반영한 부분

| 참고 아이디어 | 현재 구현 | 사용할 위치 |
|---|---|---|
| `DrawIBD.C:163–187`의 prompt/on/off/subtracted spectrum | block-matched forward와 저장된 전체 α×off-time의 Prompt 비교·차이 | 분석 그래프 **12번** |
| 같은 코드의 delayed spectrum | 같은 모집단으로 Delayed 비교·차이 | **13번** |
| `AcciControlCompare.C:155` 및 `AccidentalMultiplicityJustification.C`의 offset별 단위면적 prompt 모양 | 각 shift를 개별 합 1로 정규화, 원시 표본 수·빈 shift 기록 | **14번** |
| `DrawIBD.C:674`의 multiplicity 제거 표본 확인 | 저장된 forward failure mask에서 다른 조건을 통과한 쌍의 다중·공유 조건 전/후/제외 Δt | **15번** |

구현 파일: [control_diagnostics.py](../../src/ibd_analysis/reporting/control_diagnostics.py), [diagnostics.py](../../src/ibd_analysis/reporting/diagnostics.py), [diagnostic_figures.py](../../src/ibd_analysis/reporting/diagnostic_figures.py). GUI는 같은 plot 문서를 표시·내보내므로 기존 그래프 선택기에 자동 연결된다. [사용법](../ANALYSIS_PLOTS_KO.md).

에너지 대조에는 원래 control 표가 저장한 `(segment, source entry, original source time)`와 feature 캐시의 `energy_value`를 연결한다. 캐시 SHA256, 실행 key, 설정, segment, entry 범위와 순서, source 시각, 유효 에너지·선택창을 검사한다. ADC를 MeV로 임의 환산하거나 `qsum`을 교정 에너지처럼 사용하지 않는다. 일부 segment의 캐시가 없거나 바뀌면 12–14번 전체가 unavailable이고 기존 시간차 및 15번은 그대로 열린다. 기존 result bundle은 이 외부 캐시를 포함하지 않는다.

15번의 “조건 전”은 다른 모든 조건을 통과한 저장 pair에 한정한다. 다중사건과 shared-event 두 조건을 함께 풀어 집계하며, 참고 코드의 multiplicity-only 표본이나 새 cut으로 재실행한 결과와 동일하다고 표시하지 않는다.

## 바로 이식하지 않은 부분과 이유

| 항목 | 판단 |
|---|---|
| nGd/nH MeV profile 및 포획시간 fit | 두 채널을 비교하는 구상은 유용하다. DAY4의 교정·응답·수용률과 bin 공분산을 먼저 확보해야 한다. 참고값으로 후보를 재선정하거나 fit 결과를 만들지 않았다. |
| CFD 기준 PSD tail 두 개(40/80 ns) | 향후 파형 기준점·tail gate 비교에 유용하다. 현재 source PSD의 peak 기준 total/tail 정의와 구분하고 각 구성의 감마/중성자 교정으로 검증해야 한다. |
| 비선형 역함수 LUT | 반복 bisection을 줄이는 아이디어는 유용하다. 현재 calibration artifact 경로는 유효 범위를 제한한 선형 교정이며 표 보간/LUT는 구현되어 있지 않다. 참고의 상수·30 MeV ceiling·비양수→0 규칙은 가져오지 않았다. 주석의 590배 속도 수치는 이번에 재측정하지 않았다. |
| ISO/veto/offset 파라미터 scan | 현재도 `tests/s04/run_scans.py`와 `verify_results.py`에 scan·안정성 검증이 있다. 이번에는 저장된 여러 shift의 **에너지 모양 비교**를 추가했다. GUI의 대규모 cut 자동 최적화까지 추가한 것은 아니다. |
| PRD–Step1 시간 join | entry 하나만 믿지 말고 원본 대응을 확인하자는 교훈은 채택했다. `PrdJoin.h`의 각 stream 첫 사건 기준 rebase는 첫 사건이 서로 다르면 잘못된 offset을 만들 수 있어 그대로 사용하지 않는다. 현재 content/source ID와 원 시각 검증을 유지한다. |
| RateMonitor의 달력·운전 비교 | 장기간 모니터링에 유용하다. 참고 mtime anchor·subrun gap을 DAY4의 검증된 wall clock/DAQ dead time으로 치환하지 않는다. 운전 로그와 실제 DAQ 정보가 필요하다. |
| Li/He template·과거 대형검출기 후보 매크로 | 측정기·branch·외부 hist 입력이 다르고 독립 연구 파일들이다. 현재 DAY4의 검증된 background template로 등록하지 않았다. |

## 참고 코드에서 확인한 주의점

아래는 참고 분석 결과 전체가 틀렸다는 결론이 아니다. ZIP의 특정 소스 경로에서 확인한 재현성·구현 문제이며, 원본 데이터의 실제 생산 버전과 영향 규모는 확인하지 못했다.

1. **Step1의 EventType branch가 비활성화되어 있다.** `AnalysisStep1.C:208–215`에서 모든 branch를 끄고 일부만 켜지만 `EventType`을 다시 켜지 않는다. `helper_functions.cc`의 `SetBranchAddress`는 이 활성화를 대신하지 않는다. 매 entry의 `initializing()`은 `eventType=0`으로 초기화하고(`variables_for_production.hh:73`), `AnalysisStep1.C:265`는 `eventType==2 || eventType==3`으로 veto를 판정한다. ROOT 6.39.01 합성 재현에서 입력 EventType=2가 비활성 시 0, 활성 시 2로 읽혔다. 따라서 이 경로로 다시 생산하기 전 `EventType` 활성화와 veto count/dt_mu 회귀 검증이 필요하다. [재현 코드](../validation/reference_code_20260922/check_eventtype.C) · [실행 로그](../validation/reference_code_20260922/check_eventtype.log).
2. **구버전 Step3/4가 현재 Step2와 맞지 않는다.** 두 파일이 ZIP에 없는 `./src/AnalysisCondition.h`를 include한다. 구형 `ch0/ch1` struct와 `_veto150` 파일명을 기대하지만 최신 Step2는 slim branch와 veto 미적용 파일을 만든다. `AnalysisStep4.C`의 `CompactTimeline` 정의도 ZIP에서 찾을 수 없다. 따라서 우선 참고할 pair 경로는 `Step2Reader.h + RunBothChannels.C`다.
3. **여러 run을 합치는 AcciControlBuild는 run 경계를 pair에 보존하지 않는다.** `AcciControlCompare.C:65–73`은 run별 singles를 합쳐 `_t_us`만으로 정렬한다. Step1의 시각은 run마다 첫 trigger를 0으로 맞추고, candidate에는 run ID가 없다. 이 조합은 서로 다른 run에서 시간이 겹치는 사건을 짝지을 수 있다. 안전한 집계는 run별 pair/hist를 만든 뒤 합산하는 방식이다. 정적 코드 경로 확인이며 실제 다중 run 결과의 영향은 미측정이다.
4. **진단 scan의 정규화가 주 그림과 다르다.** `AccidentalMultiplicityJustification.C:177,205`는 `clean-acci`와 `sqrt(clean+acci)`를 사용하지만, `DrawIBD.C:183`은 `(DT_MAX-DT_MIN)/DT_MAX`로 off-time을 조정한다. 같은 숫자를 같은 “signal”로 해석할 수 없다. 이번 구현은 현재 저장된 α를 일관되게 사용한다.
5. **LiveTime이라는 이름만으로 DAQ live time이 되지 않는다.** `AnalysisStep1.C:380`의 기본 duration은 `(last-first)*1e-9`다. 현재 코드처럼 elapsed, veto 제외 analysis exposure, 측정된 DAQ live time을 분리해서 해석해야 한다.
6. **파일 존재만으로 cache가 최신인지는 알 수 없다.** `AcciControlCompare.C` 캐시 이름은 run/channel 기반이며 `veto_cut_us`나 모든 cut이 key에 포함되지 않는다. Step1/2의 재개 검사도 설정/원본 SHA 전체 검증과 같지 않다. 현재 config/code/content 기반 key를 유지했다.
7. **음수·결측 전하 처리의 의미가 다르다.** Step2/Step2Reader는 채널별 음수 전하를 0으로 올려 합산한다. 현재 DAY4는 signed DSP 원값과 invalid/unobserved 상태를 보존하고 선택에서 처리한다. 참고의 보정 설명을 근거로 DAY4 음수값을 덮어쓰지 않았다.

## 검증 결과와 산출물

실제 DAY4 58개 part의 검증된 기존 결과를 읽어 재집계했다. 후보 분석 자체를 다시 수행하지 않았다.

| 확인 항목 | 결과 |
|---|---:|
| 전체 저장 후보 | 207,215 |
| block 경계를 맞춘 forward | 207,213 |
| 네 shift off-time 합 | 630,832 |
| 저장된 전체 α | 0.2521082264461511 |
| Prompt/Delayed/Δt의 signed 차이 적분 | 약 48,175.0632945 |
| 다중·공유 조건 전 / 통과 / 제외 | 254,762 / 207,213 / 47,549 |
| 에너지 provenance 확인 segment | 58/58 |
| 기존 그래프 회귀 비교 | 11종 및 unavailable 안내 2종, 20/40/80 bins에서 일치 |
| 변경하지 않은 reporting 외 Python 소스 | 65개 SHA256 일치 |
| 전체 pytest | 521 passed |
| 설치된 Qt GUI | 새 그래프 4종 표시·저장 가능 상태 및 20/40/80 bins 확인 |

차이 적분은 **순수 IBD 수가 아니다**. 전체 α를 각 bin에 동일 적용한 탐색 그림이며, bin별 수용률·상관·계통오차·검출 유의도를 새로 검증한 결과가 아니다.

자동 검증은 원 source entry/시각 연결, half-open 에너지 경계, 실제 off-time 표본, 합 보존, 음수 보존, 빈 shift, 캐시 누락/변조/다른 key, isolated 조건에서의 제외 표본, GUI·PNG/PDF/CSV/JSON을 포함한다. [테스트 코드](../../tests/reporting/test_control_diagnostics.py), [전체 테스트 로그](../validation/reference_code_20260922/pytest.log), [DAY4 수치 검증](../validation/reference_code_20260922/checks.json), [설치 환경 GUI 검사](../validation/reference_code_20260922/installed_gui.json).

실행 환경 `.venv-s08`에도 변경 패키지를 다시 설치했다. `./run_gui.sh`로 결과를 열고 **분석 그래프 → 12–15번**을 선택하면 된다. 새 그림 예시는 다음과 같다. 각 폴더에 PDF·CSV·JSON도 있다.

- [12 Prompt 배경 비교·차이](../validation/reference_code_20260922/accidental_prompt/accidental_prompt.png)
- [13 Delayed 배경 비교·차이](../validation/reference_code_20260922/accidental_delayed/accidental_delayed.png)
- [14 이동값별 Prompt 모양](../validation/reference_code_20260922/shift_prompt_shape/shift_prompt_shape.png)
- [15 다중·공유 조건 전후](../validation/reference_code_20260922/multiplicity_dt/multiplicity_dt.png)

설치된 GUI 검사는 Qt offscreen 자동 조작으로 수행했다. 실제 화면에서 모든 플랫폼의 수동 사용성을 검증한 것은 아니다.
