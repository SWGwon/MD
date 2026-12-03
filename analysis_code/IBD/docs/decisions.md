# 공통 계약 결정 기록

## 컷 전 시간쌍 ADC 분포 / 2026-09-23 / diagnostic plots 4

- 사용자 요청으로 16번 `pd_time_only`를 추가했다. 봉인된 selection 진단 표의 모든 ordered pair에 검증된 feature 캐시의 `qsum_adc_sample`을 연결한다. 기존 Δt 창만 유지하며 에너지·품질·veto·context·multiplicity·공유 사건 실패 비트는 적용하지 않는다. record 에너지가 invalid여도 유한 원 전하는 표시한다.
- ADC 표시 범위는 두 축 0–100,000, 축 비율 동일, 기본 로그 색상축이다. 전체 시간쌍을 표시/누락/범위 밖으로 분해하고 최종 통과 후보 수와 구분한다. 신호 효율·IBD 순도로 표시하지 않는다. segment 경계를 넘는 pair나 누락 전하의 대체값을 만들지 않는다.
- 캐시 SHA256·설정·segment·entry 및 정수 TTT/시간 대응, pair 시간창·생성 행 수·전체 input cutflow 수를 확인한다. 일부 segment가 부족하면 새 그래프 전체가 unavailable이다. 04번 후보 분포 및 기존 선택 결과는 그대로 유지하며 backend 선택·설정·캐시 키를 변경하지 않는다.

## Pair 선택의 실험 근거 / 2026-09-23 / 문서 정리

- 사용자가 실제 실험에서 사용한 방법을 선호한다고 명시하여 Daya Bay 2017 flux/spectrum 분석 §3·§4.4와 Nucifer 분석 §V B·Table II를 확인했다. [문헌·구현 대응](research/PAIR_SELECTION_METHOD_KO.md).
- 기본 선택은 현재의 모든 ordered pair 진단 + isolated 최종 표본을 유지한다. 근거는 주변 추가 사건을 제외하는 실험의 isolation 조건이며, 논문이 현재 탐색 알고리즘이나 graph 처리를 검증했다는 주장은 하지 않는다. nearest도 같은 모집단과 isolation을 유지하면 같은 최종 표본을 만들 수 있다.
- DAY4 ADC 창, `main_like`의 상한·품질 필터, 시간 하한, veto/DAQ 및 on/off 수용률은 별도 검증 대상이다. 문헌의 MeV 값이나 효율을 현재 config에 이식하지 않았다. 실행 코드·설정·기존 결과 변경은 없다.

## 참고 코드 비교 / 2026-09-22 / diagnostic plots 2

- 사용자 제공 `ibd_testing_code.zip`의 `DrawIBD.C`, `AcciControlCompare.C`, `AccidentalMultiplicityJustification.C`를 참고해 저장된 block-matched forward/off-time의 prompt·delayed 스펙트럼/차이, 이동값별 prompt 모양, 다중·공유 조건 전후 시간차를 추가했다. 참고 코드의 nearest-prompt pairing, MeV 교정 상수, veto 정의, 단순 창 너비 정규화, 포획시간 fit은 가져오지 않는다. [비교 근거](inspection/ibd_testing_code_comparison_KO.md).
- 기존 contracts/selection/background/jobs 및 캐시 키는 유지한다. 그래프 데이터 버전만 `ibd-diagnostic-plots-2`로 바꾼다. 새 에너지 히스토그램은 봉인된 segment binding의 기존 feature 캐시를 읽고 SHA256·provenance·원 entry/시간·유효성·half-open 에너지창을 확인한다. 검증에 실패하거나 한 segment라도 자료가 부족하면 전체 에너지 대조가 unavailable이며 부분 결과로 대체하지 않는다. 시간·cut 전후 그림은 외부 캐시 없이 열 수 있다.
- 스펙트럼 차이에는 저장된 전체 α를 사용하고 음수를 보존한다. 각 shift의 모양은 개별 합 1 정규화다. 독립 Poisson bin 오차·유의도·물리 효율·추가 fit을 만들지 않는다. 다중사건과 공유사건 실패 bit만 함께 풀어 다른 조건을 통과한 모집단을 집계하며 새 선택을 실행한 것으로 표시하지 않는다.

## S00 / 2026-09-11 / contract 1.0.0

구현 전에 고정하는 계약이다. 근거는 개발 계획 §2–6과 `docs/inspection/`의 세 감사 문서 및 두 JSON이다. S01/S02/S05는 아래 경계에 의존한다. 이후 공통 변경은 이 문서에 근거·호환성 영향을 먼저 기록하고 계약 소유자와 조율한다.

- Python 3.12 독립 `.venv`, Pydantic v2 검증 모델, JSON canonical serialization을 사용한다. 설정은 알 수 없는 키, 잘못된 단위, float/bool ID, 비유한 JSON 수치를 거절한다. source scalar의 NaN/Inf는 원본/columnar cache에 보존하고 JSON 사건 카드에는 null + 원인 상태를 쓴다.
- schema version은 `1.0.0`. 입력 content SHA256, tree name/cycle, entry에서 source ID를 만든다. source pair ID는 ordered source ID 두 개에만 의존하며 config hash는 별도 필드다. path 이동·cut 변경으로 사건 ID를 바꾸지 않는다. RAW/cache lookup ID는 source ID와 별도 namespace이며 검증된 mapping을 요구한다.
- metadata-only fingerprint는 preview 전용이다. 전체 SHA256이 없는 파일에는 canonical file/source ID를 부여하지 않는다. embedded config hash 검증은 원본 파일 전체 hash 검증과 분리한다.
- DAY4 시간 계약은 uint64 TTT와 정수 차분 ×8 ns, observable resolution 16 ns, waveform sample 2 ns다. 각 part는 독립 segment, interval은 [start,end), 마지막 record는 별도 inclusive last TTT로 저장한다. chunk는 segment가 아니다.
- 채널 역할 ch0/1 main, ch2/3 veto OR를 고정한다. signal/no_signal/unobserved/invalid와 OR true/false/unknown을 명시한다. tag 생성은 모든 source record에 대해 main 품질·에너지 선택 전에 수행한다. OR truth table과 모델 일관성 검증만 S00에 구현하며 history/selector는 S03 소유다.
- `recorded_peak_or`가 기본 모드다. `recorded_pulse_or`는 RAW pulse 탐색, `legacy_inband_veto`는 명시적 과거 profile이다. legacy bool cache는 30 또는 123 ADC 및 inclusive ±100 ns만 표현한다. 해당 모드 이름은 과거 전체 selection 재현 완료를 뜻하지 않는다.
- DAQ live time unknown, schema3 scalar PSD unavailable, MeV uncalibrated, full muon history unavailable을 capability로 전달한다. RAW 가용성은 dataset과 개별 사건을 구분한다. observed muon history의 물리적 불완전성과 stream 손상/context truncation을 분리한다.
- 실제 noise/calibration 검증이 없는 threshold와 에너지·multiplicity population cut은 필수 입력이다. fixture에만 합성 예시 값을 둔다. Δt 5–200 μs는 exploratory 기본이며 검출 효율을 뜻하지 않는다. 직접 ADC→MeV도 calibration reference로 허용한다.
- row 모델은 JSON/GUI/작은 fixture용이다. 대규모 S01 입출력은 NumPy typed column batch로 제공해 수천만 Pydantic 객체를 강제하지 않는다. backend 함수/GUI Protocol은 계약일 뿐 S00에서 reader·feature 계산·selection·GUI를 구현하지 않는다.
- S00은 초기 CLI와 환경/계약/fixture를 소유한다. S01은 io/root*, io/manifest*, io/cache*, timebase; S02는 features, io/raw*, io/legacy*; S05는 gui를 소유한다. CLI와 GUI controller 통합은 S06에 인계한다. README/설치 최종 설명은 S08 소유이므로 현재 README는 수정하지 않는다.

설치 버전, 세부 schema·API와 실행 결과는 `contracts.md`, `handoff/S00.md`, `requirements.lock`에 기록한다. S00은 실제 DAY4 후보 생성이나 후속 세션 검증을 완료했다고 표시하지 않는다.

### S00 인계 전 점검: 단일 사건 에너지 전달

S02→S03 경계를 확인한 결과 Qsum과 calibration ID만으로는 교정된 사건 에너지/유효성을 전달할 수 없다. 공개 1.0.0 고정 전에 EventFeatures에 MeasuredEnergy를 필수로 넣고, feature batch에 energy_value/status/calibration_index를 추가한다. batch의 단위와 calibration index는 호출에 묶인 AnalysisConfig의 prompt.unit/calibrations 순서를 따른다. 후속 세션 구현 전 변경이며 기존 사용자 데이터나 이전 공개 계약 migration은 없다. calibration artifact 내용과 계산 자체는 S02에 남긴다.

## S03 / 2026-09-12 / selection 1 (공통 schema 1.0.0 유지)

구현 전 선택 의미를 구체화한다. 기존 contracts/S01/S02/S05는 수정하지 않는다.

- ordered pair는 `(local_ns, source entry)` 순서의 서로 다른 두 record다. 동시 TTT에서 dt_min=0이면 entry가 작은 쪽이 prompt다. 시간창 안의 모든 raw pair를 진단 표에 남겨 main/energy/veto 등 중복 실패 bit를 보존한다. accepted subset만 물리 선택 후보이며 pair cutflow는 이 시간창 모집단에서 시작한다.
- multiplicity는 계약의 half-open 창에서 실제 창 안에 있는 두 source만 뺀다. after=0이면 delayed는 애초에 창 밖이다. 공유 관계는 SHARED_EVENT 직전 모든 cut을 통과한 pair graph에서 양 끝 degree로 동시에 평가한다. veto/품질 탈락 pair가 clean pair를 공유 사건으로 탈락시키지 않는다.
- pair context는 두 endpoint와 그 사이, endpoint veto history, multiplicity 창의 최소 연속 관측 범위다. shared reject에서는 `[prompt-dt_max, delayed+dt_max)`의 경쟁 pair 검색 범위도 요구한다. GTI/segment 밖은 truncated, 명시적 stream_unknown 중첩이나 endpoint에 영향을 줄 unknown tag는 unknown이다. 두 상태가 겹치면 context는 truncated, 실패 mask에는 두 원인을 모두 남긴다. 정상 trigger 간격과 complete_muon_history unavailable은 stream unknown으로 바꾸지 않는다.
- halo는 양쪽 `2*dt_max + max(pre,post,before,after)` ns다. future watermark가 오른쪽 halo를 엄격히 지난 core prompt만 확정한다(같은 timestamp의 후속 chunk도 기다림). 왼쪽 halo와 마지막 observed tag 시각을 carry한다. segment별 stage를 끝까지 소진해야 완료이며 source entry 누락/중복은 오류다.
- PSC-01은 S02를 편집하거나 품질식을 복사하지 않고 공개 API 조합으로 처리한다. ADC에서는 energy_status로 main quality를 얻는다. 교정 단위에서는 S02의 ADC 설정 build_batch를 추가 호출하여 main quality를 얻고 CalibrationStore.convert의 독립 status로 교정 실패를 구분한다. 추가 계산 비용은 해당 경로만 부담한다.
- PSC-02: selection 소유 입력 envelope/checkpoint는 S02 dependency_snapshot, acquisition/settings/gain context/legacy artifact, manifest segment, config, selector version을 묶는다. 같은 config라도 sidecar가 다르면 실행 ID가 다르고 checkpoint를 재사용할 수 없다. 공통 AnalysisResult의 완료/노출/GUI orchestration은 S04/S06 소유로 남긴다.
- recorded_peak_or exploratory와 legacy_inband_veto profile은 분리한다. legacy mode 이름만으로 20260909 전체 선택의 재현을 주장하지 않는다. 명시적 compatibility policy만 이전 strict post-veto 경계/11 ms prompt edge/QA/비필터 isolated annotation을 적용한다. 새 기본 조건은 과거 count에 맞춰 조정하지 않는다.

S03 경계 상세: veto 영향의 tag 시각은 `t-post < t_mu <= t+pre`다. 따라서 integer-ns context의 오른쪽 끝은 최소 `delayed+pre+1`이며, 정확히 `delayed+pre`가 GTI stop에 놓이면 truncated다. interval 자체의 `[mu-pre,mu+post)` 정의는 바꾸지 않는다. 왼쪽 coverage는 보수적으로 `prompt-post`부터 요구한다.

## S04 / 2026-09-12 / background 1 (공통 schema 1.0.0 유지)

- S03 `PairEvaluator`에 배열 pair 및 delayed 좌표 이동을 받는 호환 메서드를 추가한다. 기존 `evaluate(p)`와 forward/legacy 동작은 유지한다. 이유: background에 에너지/QC/veto/context/multiplicity 판정을 복제하지 않고 이동된 pair에도 동일 판정을 사용해야 한다. 변경은 `selection/pairs.py`의 평가 본문 추출 및 벡터화로 제한하고 S03 oracle/저장된 결과로 회귀 검증한다.
- shift는 delayed source를 `t_d-shift_ns`로 옮긴 counterfactual pair다. 원래 source의 에너지/QC/tag 및 veto/unknown을 유지하고, prompt 주변 원래 전체 stream에서 이동 endpoint의 veto/context/multiplicity를 재평가한다. multiplicity에서 원래 delayed source를 한 번 제거한다. 주변 delayed stream 전체를 이동한 것으로 해석하지 않는다. 이동 전후가 같은 GTI 및 명시적 시간 블록에 들어야 하며 wrapping하지 않는다.
- reverse는 시간순 pair에 prompt/delayed 에너지 역할을 교환한 S03 선택이다. veto는 실제 시간에 남고 multiplicity는 이른 record 앞/늦은 record 뒤의 동일 창이다. muon-tagged/post-muon은 같은 evaluator의 veto 실패 bit를 명시적으로 해제한 진단 대조이며, 순수 accidental 대조나 완전한 muon history가 아니다.
- 시간 분모와 2차원 pair opportunity(s²)를 분리한다. alpha는 블록별 singles rate 곱으로 가중한 forward/control opportunity 비율이다. 합집합 veto, 양 endpoint, 원래/이동 delayed, GTI/블록/context 경계를 적분한다. 기록 효율 및 multiplicity 수용률 보정은 이 기하 적분에 포함됐다고 주장하지 않는다.
- 공통 `BackgroundSummary`에 없는 alpha 불확도/공분산 행렬/블록/shift별 정보는 S04 소유 버전 있는 sidecar에 보존하고 기존 summary/exposure 모델을 반환한다. 공통 CandidatePair는 음의 dt 또는 tagged accepted control을 표현할 수 없으므로 별도 control table namespace에 원래 source entry와 실제/이동 좌표, 역할, failure mask를 저장한다. source ID 정의와 공통 schema는 바꾸지 않는다.
- 같은 사건을 재사용하는 모든 shift와 forward를 같은 시간 블록으로 함께 resampling하고 alpha를 매번 재계산한다. 독립 Poisson 식은 독립 count라는 명시적 근거가 있는 별도 API에 한정한다. isolated on/off multiplicity 또는 recording/time-stability 가정이 미검증인 실데이터 excess는 미검증 signed 진단값으로 남긴다.

## S06 / 2026-09-12 / jobs 1 (공통 schema 1.0.0 유지)

- GUI/CLI는 동일한 jobs RunSpec과 worker pipeline을 호출한다. AnalysisConfig와 S02 FeatureSettings, gain context, S04 BackgroundConfig(seed/replicates 포함), 선택 part, 전체/preview 구분 및 코드 SHA를 별도 실행 envelope에 보존한다. fixture config로 실데이터 값을 보충하지 않는다.
- Preview v1은 사용자가 명시한 part 전체다. 모든 source record와 segment 내부 context를 읽고 S03 경계 제외를 유지한다. single-event thinning과 cross-part halo는 없다. 시간구간 UI를 지원한다고 주장하지 않는다.
- scalar 캐시는 S01 계약 그대로, compact feature/calibration 캐시는 S02 dependency, 선택 캐시는 config/GTI/selector 코드, background segment 캐시는 선택과 S04 설정에 묶는다. seed/replicates만 변경하면 segment 계산은 재사용하고 joint bootstrap 집계를 다시 한다. S02 feature dependency가 veto 설정 전체를 포함하는 보수적 무효화는 유지한다.
- S03 PairEvaluator.blocks/PairBlock을 사용해 전수 진단 mask와 accepted CandidatePair를 저장한다. GUI 후보표는 accepted만 포함하며 진단 모집단·모든 failure bit는 별도 selection artifact다. cutflow는 S04 공개 cutflow 집계에 S03의 unknown 분류를 보존해 공통 CutflowRow로 전달한다. 선택식·공유 graph·물리 threshold를 바꾸지 않는다.
- 내구성 경계는 완성된 단계/segment다. 각 단계는 임시 디렉터리+checksum+atomic rename으로 확정하며 checkpoint는 확정된 segment만 가리킨다. 취소/실패한 진행 중 단계는 재실행한다. S03 carry checkpoint와 미완성 Parquet를 섞지 않는다. 결과 디렉터리 전체는 마지막 atomic rename 후에만 완료로 공개한다.
- Parquet 후보표는 공통 계약을 유지한다. GUI의 빠른 페이지/ID 조회용 SQLite index는 추가 산출물이며 Parquet와 함께 checksum 검증한다. ROOT/feature/pair/background 계산과 결과 검사·정렬·사건 조회는 Qt main thread에서 수행하지 않는다.
- PSC-01은 S03 공개 adapter의 해결을 재사용한다. PSC-02 실행 sidecar 영속화를 S06에서 완성한다. PSC-03 hardware-only metadata는 S02의 명시적 거절을 유지하며 현재 DAY4에는 영향이 없다. 실제 교정/RAW/DAQ live time/완전한 muon history/isolated acceptance는 확보된 것으로 만들지 않는다.
- 선택 단계가 S04 `core.py`의 pair enumeration/shared graph/cutflow helper도 호출하므로 해당 파일 변경은 selection cache와 이후 단계를 무효화한다. jobs cache v1에 검증된 S04 helper SHA `484e8ce81c1423edff74bb2a3ecbeace50c8e06bfc0a64a95fb7b27e0cdcddf1`를 기본값으로 고정했다. 이 기본값과 다른 코드 SHA를 key에 추가하며, 기본값 자체를 바꾸려면 cache version을 올려야 한다. 이미 계산한 v1 cache의 동일한 의미를 유지하면서 미래 helper 변경의 누락을 막는다. 이 보강 전후 전체 DAY4의 후보 Parquet·cutflow·통계가 exact이며 backend 파일은 바꾸지 않았다.

## S07 / 2026-09-12 / 파형 원본 대응·저장 무결성 보강

- S07 독립 fixture에서 NPZ `entry=[1,2]`의 두 파형이 서로 다르지만 schema3 scalar가 같을 때, source entry 1에 cache row 1(entry 2)을 연결해도 `available`로 반환되는 결함을 재현했다. cache가 제공하는 원 entry는 scalar 일치와 별도로 대조해야 한다. `io/raw.py`에 명시된 entry 배열의 정수 타입·행/side 형태·source entry 일치 검사를 추가한다. entry 배열 없는 과거 cache는 기존의 명시적 historical binding + scalar 검증 범위만 유지하며 새 원본 정보는 생성하지 않는다.
- 저장 결과의 `waveform_links.json`을 변경하거나 삭제한 후 `pair_details`를 호출하면 오류 없이 missing으로 바뀌었다. `jobs/access.py`의 기본 저장 binding 조회는 result index에 기록된 SHA와 파일 존재를 매번 검사한다. 사용자가 명시적으로 전달한 외부 `links`는 기존 별도 검증 경로를 유지한다.
- 사용자 S07 지시가 결함의 최소 수정·재검증을 명시적으로 승인했고 S02/S06 인계는 종료 상태이므로 위 두 파일의 해당 수정 범위를 S07이 인수한다. 공통 schema·물리 선택·cut·오차 tolerance는 변경하지 않는다. 실제 실행의 code snapshot 및 기존 cache key는 종전 코드와 구분하며, 과거 결과 재열기와 새 실행을 각각 검증한다. 최소 재현과 수정 전 실패 증거는 `tests/acceptance/test_waveform_integrity.py`, `docs/validation/S07_defects_before.*`에 보존한다.
- reverse control은 저장된 prompt/delayed source 역할에 맞게 에너지 실패 bit를 표시한다. S07의 4-record fixture에서 prompt만 탈락할 때 DELAYED_RANGE, delayed만 탈락할 때 PROMPT_RANGE가 저장되는 결함을 재현했다. `background/core.py`의 reverse evaluator 반환 직후 두 bit의 역할만 교환한다. 실제 시간순 veto/context/multiplicity, accepted 여부 및 물리 cut은 그대로다. 사용자 승인 범위의 최소 결함 수정으로 S04 소유 파일의 해당 부분을 인수한다. 공통 schema와 background table 형태는 유지하며 core.py SHA가 이미 selection/background cache key에 포함되므로 이전 cache는 자동 무효화되고 과거 RunSpec 재개는 stale로 거절된다. 최소 재현은 `tests/acceptance/test_control_semantics.py`, 수정 전 실패 증거는 `docs/validation/S07_reverse_before.*`다.

## S08 / 2026-09-12 / 로컬 설치·보존형 export

- S07 gate와 증거 checksum, backend 47개 파일을 확인한 후 S08을 시작한다. reporting은 완료 결과의 봉인된 파일을 byte copy하고 CSV/그림/보고서/checksum catalog를 추가한다. 기존 result schema/index, 물리 선택, 통계 계산 및 cache key는 바꾸지 않는다. export 디렉터리 자체를 기존 GUI/CLI에서 재열 수 있으며 외부 ROOT/cache/RAW는 복사하지 않는다.
- 사용자 S08 요구의 설치 entrypoint 및 GUI export 흐름을 완성하기 위해 종료된 S00/S06 소유의 pyproject.toml, cli.py, gui/__main__.py, gui/runtime.py, gui/window.py에서 해당 연결 부분만 인수한다. ibd-gui entrypoint, 명시적 입력 없는 fixture 자동 실행 제거, 휴대 가능한 기본 출력 경로, export worker/button 및 CLI export 검증 명령이 범위다. contracts/io/features/timebase/selection/background/jobs는 수정하지 않는다.
- CSV는 struct를 점 경로로 평탄화하고 정수를 10진 문자열, null을 \\N, boolean을 true/false, float를 round-trip 가능한 repr로 저장한다. 문자열의 선행 backslash는 하나 더 붙인다. Arrow schema sidecar와 전체 행 역변환 검증을 제공한다. Parquet가 원래 nested type을 보존한다. Excel 자동 숫자 변환으로 발생할 수 있는 정밀도 손실은 형식 문서에서 안내한다.
- 그림은 저장된 accepted 후보와 control table/cutflow/block에서 계산한다. pre/post veto는 동일 조건부 pair population의 cutflow로 표시하며, 존재하지 않는 탈락 사건 전하·파형 분포는 생성하지 않는다. 모든 normalization은 raw count 또는 저장된 alpha 정의로 명시하고 검증되지 않은 acceptance/효율/순수 IBD 수를 생성하지 않는다.
