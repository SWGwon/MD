# IBD GUI — Codex 세션별 작업 지시

기준 문서: [IBD_GUI_DEVELOPMENT_PLAN_KO.md](IBD_GUI_DEVELOPMENT_PLAN_KO.md). 이 파일은 **다음 구현 세션용**이며 아래 명령으로 세션을 지금 실행한 상태는 아니다.

## 공통 지시 — 모든 세션 시작 시 적용

```text
작업 루트는 /home/sgwon/MD/analysis_code/IBD다.
IBD_GUI_DEVELOPMENT_PLAN_KO.md와 이 파일의 자신의 세션 절을 읽고,
docs/inspection/ 및 선행 세션 docs/handoff/Sxx.md에서 근거와 계약을 확인하라.
할당한 세션의 구현과 필요한 검증까지 완료하라. 계획만 다시 작성하고 끝내지 마라.

데이터 /home/sgwon/MD/data/field_test/DAY4, 기존 field 분석 및 simulation은 읽기 전용이다.
main ch0/1, veto ch2 OR ch3를 지켜라. ch2/3 AND나 과거 ±100ns 조건을 기본값으로 추가하지 마라.
미관측 채널과 무신호를 구분하고, veto history를 main energy/quality cut 전에 생성하라.
58 part는 각각 독립 시간 segment다. TTT 8ns/count, 16ns는 observable resolution이다.
schema3는 peak [-20,+40)ns signed charge, ShortCharge alias, PulseStart는 peak time이다.
PSD·MeV calibration·완전한 muon history·DAQ live time을 없는 정보로 만들어내지 마라.
검증된 ADC→MeV 직접 교정은 허용하고 NPE를 필수 중간 단계로 강요하지 마라.
새 exploratory 후보와 과거 profile 재현 결과를 구분하라.

소유 경로만 수정하고, 공통 계약 변경은 decisions.md에 근거와 영향부터 기록하라.
다른 세션의 worktree/파일 및 상위 repository의 기존 변경을 덮어쓰지 마라.
data를 fixture로 전체 복사하거나 전 waveform을 GUI cache로 복제하지 마라.
검증 결과는 실제 실행한 것과 미실행 항목을 구분하라.
완료 후 docs/handoff/Sxx.md에 산출물·검증·미확정 항목·다음 세션 영향을 기록하라.
```

## 실행 방법과 순서

모든 세션(S00–S09)의 추론 수준은 **xhigh**로 통일하고 세션 시작 전에 CLI 설정을 확인한다. 다음 예는 설치된 CLI의 `-C`, `-c` 옵션을 확인해 작성했다. [OpenAI 공식 설정](https://learn.chatgpt.com/docs/config-file/config-reference)

```bash
codex -C /home/sgwon/MD/analysis_code/IBD -c 'model_reasoning_effort="xhigh"' 'IBD_GUI_DEVELOPMENT_PLAN_KO.md와 CODEX_SESSION_TASKS_KO.md를 읽고 공통 지시 및 S00을 수행해줘.'
```

S00 완료 후 각각 별도 세션에서 S01(xhigh), S02(xhigh), S05(xhigh)를 실행한다. 같은 명령에서 추론 값은 xhigh로 유지하고 S00 식별자만 해당 세션으로 바꾸면 된다. 이후 S03(xhigh) → S04(xhigh) → S06(xhigh) → S07(xhigh) → S08(xhigh) 순서다.

병렬 실행은 S00이 고정한 계약과 서로 다른 소유 파일을 전제로 한다. S06은 S05가 종료·인계된 후 GUI controller 소유권을 넘겨받는다. 검토 요청 없이 공통 schema를 임의로 확장하여 다른 세션에 깨진 상태를 넘기지 않는다. S09는 v1 후속 연구이며 이번 GUI 완성 gate에 포함하지 않는다.

## S00 — 계약·프로젝트 뼈대·작업 기준

**추론:** xhigh. **입력:** 계획과 조사 파일. **소유:** `pyproject.toml`, dependency lock, `.gitignore`의 IBD 전용 내용, `src/ibd_analysis/contracts/`, 초기 `cli.py`, `docs/contracts.md`, `docs/decisions.md`, `tests/fixtures/`.

```text
S00을 수행하라. 데이터 처리를 구현하기 전에 typed contract와 capability 체계를 확정하라.
Manifest, Segment, EventFeatures, VetoTag, CandidatePair, ExposureSummary, AnalysisResult의
타입·단위·nullable/unknown 상태·schema version·ID 정의와 config serialization을 작성하라.
Source event ID는 file hash/tree/entry로 결정하고 raw/cache lookup ID와 구분하라.
유효 signal의 OR와 observed-muon history, ROOT-only/RAW/legacy 모드의 차이를 계약화하라.
recorded_peak_or 기본과 legacy_inband_veto profile의 이름을 분리하라.
DAQ live time unknown, PSD unavailable, uncalibrated MeV를 capability로 표현하라.
future-ready라며 사용하지 않는 추상 계층을 과하게 만들지 마라.

독립 Python venv와 최소 패키지 구조를 만들고 PySide6/Uproot 등 실제 설치·import를 확인해 lock하라.
기존 field 분석 venv는 참고만 하고 변경하지 마라.
두 segment, ch2-only/ch3-only, unknown, saturation, ambiguous pair가 있는 작은 synthetic fixture를 만들라.
CLI에서 config/manifest를 검증하고 출력하는 최소 경로를 연결하라.
후속 S01/S02/S05가 병렬 시작할 수 있게 함수 입출력과 파일 소유권을 고정하라.
```

**완료 증거:** 계약 JSON round-trip, 단위/invalid config 검사, fixture ID 결정성, package imports, 실행환경 명령. GUI 완성이나 실제 IBD 결과를 요구하지 않는다.

## S01 — ROOT ingestion·시간·cache

**추론:** xhigh. **선행:** S00. **소유:** `io/root*`, `io/manifest*`, `io/cache*`, `timebase/`, 해당 tests.

```text
S01을 수행하라. Uproot reader로 최신 phys_tree cycle만 읽고 58 part manifest를 만들라.
원본 file SHA256, embedded config/producer/DSP/timing metadata, branch type, entry 수,
raw path mapping을 보존하고 config SHA 검증 상태와 전체 파일 hash를 혼동하지 마라.
중복 파일·잘못된 schema·읽기 실패는 명확히 집계하라. 채널 mask는 hit로 사용하지 마라.
시작은 필요한 scalar branches만 chunk로 읽고, immutable typed cache로 저장하라.

정수 TTT로 local time을 만들고 part reset, gap, equal time, unsigned subtraction을 처리하라.
DAY4 경계는 절대 pairing하지 않는 segment로 기록하라. 실제 dead-time 값을 추정해 채우지 마라.
good-time interval과 coarse KST plot anchor는 별도 계약으로 구현하라.
순차 chunk와 cache 재열기, 선택 part 읽기를 동일 함수로 제공하라.
전체 DAY4 inventory와 timing을 현 inspection JSON과 대조하고 차이가 나면 근거를 조사하라.
S02와 S03에 사용하는 input iterator/API를 인계하라.
```

**완료 증거:** 58파일/31,336,798 entry, 57 reset, 208,743.099596752 s elapsed를 부동소수 출력 허용오차 안에서 재현. chunk size를 바꿔도 source ID/시간이 같음. file hash 변경·중복·reset fixture, 실제 1 part/전체 timing benchmark와 RSS 기록.

## S02 — 채널 features·교정·파형 접근

**추론:** xhigh. **선행:** S00; 실제 reader 통합은 S01 계약 사용. **소유:** `features/`, `io/raw*`, `io/legacy*`, 해당 tests.

```text
S02를 수행하라. ch0/1 Qsum·비대칭·peak timing·baseline·height·QC와
ch2/3 각각의 valid signal 상태를 생성하라. 최종 veto interval/pair 로직은 S03 소유다.
schema3 signed charge, ShortCharge alias와 peak-time 의미를 metadata로 해석하라.
rail proxy, peak/gate edge, nonfinite, 비양수 Q를 flag로 남겨 값 자체를 덮어쓰지 마라.
큰/포화된 veto signal도 tag 근거를 잃지 않게 channel validity와 energy quality를 분리하라.
채널별 threshold/단위/적용 구간을 config화하고 CH2 late-run 불안정성을 DQ에서 드러내라.
동일 적분 정의·gain/시간 유효 범위의 calibration만 받아들이고 명목 NPE/MeV를 분리하라.

raw locator/index API를 만들되 현재 원 .dat가 없는 것을 정상 capability 상태로 처리하라.
기존 validated waveform cache가 원본 file+entry와 맞으면 제한된 사건만 가져오라.
raw 연결 시 header/stride/record length/channel mask/TTT로 event 대응을 검증하라.
legacy tag/candidate cache는 이전 manifest의 file_index를 복원하고 알고리즘·시간창을 보존하라.
±100ns tag를 recorded_peak_or로 바꿔 이름 붙이지 마라. 과거 후보 float ID는 정수성·범위를 검증하라.
과거 bool tag는 저장된 30/123ADC와 ±100ns에서만 쓰고 새 threshold/창에 재사용하지 마라.
feature/tag 설정 hash가 바뀌면 그 cache와 이후 분석을 무효화하라.
full RAW가 없다는 이유로 S02 전체를 중단하지 말고 scalar와 missing-waveform 경로를 완성하라.
```

**완료 증거:** 대표 part01/29/58 charge/height/QC 통계 비교, schema3 PSD 미지원, calibration mismatch 거절, negative/noisy/rail fixtures, provenance가 맞는 waveform 선택 및 RAW 없음 경로. legacy tag import는 metadata match와 row count, 일부 cache의 원 event 매핑까지 검증.

## S03 — observed veto·pair selection·multiplicity

**추론:** xhigh. **선행:** S01/S02. **소유:** `selection/`, 해당 tests, selection profile 정의(공통 schema 변경은 조율).

```text
S03을 수행하라. 모든 source record에서 muon_tag=signal2 OR signal3를 먼저 생성하라.
unknown truth table, record 자체 veto, 관측된 muon 전/후 interval union,
good-time intersection, segment 경계의 history coverage를 구현하라.
ch2 AND ch3, main-energy-cut 이후에만 veto history 생성, 없는 history를 clean으로 처리하는 구현은 금지다.
정상 trigger 사이의 비기록 시간은 dataset-wide coverage 한계이며 모든 구간을 unknown으로 만들지 마라.
기본은 기록 구간 전체의 valid channel OR이며 과거 in-band 조건은 명시적 legacy profile에만 둔다.
muon 기준은 기본 record TTT, 구간은 [t_mu-pre,t_mu+post)이며 pre-veto는 미래 tag lookahead가 필요하다.

같은 segment의 가능한 ordered prompt/delayed pairs를 sweep 또는 bounded search로 만들라.
interval 포함 규칙 dt_min<=dt<dt_max, stable pair ID, cut failure bitmask를 저장하라.
chunk 경계에서는 lookback/lookahead halo와 carry state로 누락/중복을 막고 part 경계는 끊어라.
halo 크기에 pairing뿐 아니라 veto와 multiplicity에서 요구하는 최대 범위를 포함하라.
필요한 관측 context가 GTI/segment 경계에서 잘리면 truncated/unknown으로 기본 제외하라.
multiplicity는 raw/main-like population 정의와 window, shared-event 정책을 명시하고 isolated profile을 제공하라.
상태를 hidden global variable에 두지 말고 중단/재개 가능한 stage로 만들라.
window scan은 exploratory이며 최종 cut을 후보 excess 최대화로 자동 선정하지 마라.
```

**완료 증거:** 별도 brute-force oracle와 모든 pair ID 일치; ch2-only/ch3-only/unknown/saturation·interval union; 동일 사건 재사용/선택 경계/segment reset/chunk size 변경 parity. 실제 1 part와 이어진 복수 part 결과, 메모리·K 증가 동작 기록. 최종 profile의 후보 수는 실제 실행 후에만 보고.

## S04 — accidental·상관 대조·노출·오차

**추론:** xhigh. **선행:** S03. **소유:** `background/`, 해당 tests, 관련 통계 명세.

```text
S04를 수행하라. S03 selector를 재사용해 off-time/time-shift, 역방향,
관측 muon-tagged/post-muon control을 생성하라. shift는 segment/good/stable intervals를 넘지 않게 하라.
forward와 control의 cut·multiplicity·veto 조건이 어떻게 대응되는지 문서화하라.
elapsed, good time, observed-veto exclusion, analysis exposure, unknown DAQ live time을 구분하라.
single-event 시간 분모와 pair acceptance를 분리하고 segment edges·Δt·추가 사건 수용률을 반영하라.
alpha, excess, 통계오차, shift 공유 event의 covariance 또는 block-resampling 근거를 저장하라.
과거 offsum/10과 단순 sqrt 오차를 새로운 isolated selection에 그대로 이식하지 마라.
isolated on/off 수용률 미검증이면 보정 excess를 검증 완료값으로 표시하지 마라.
시간변동과 CH2 threshold 영향을 scan하고 negative excess도 감추거나 0으로 자르지 마라.
unknown reactor 상태에서 ON/OFF subtraction을 만들지 마라.
correlated excess를 IBD count나 detection significance라고 출력하지 마라.
```

**완료 증거:** known independent Poisson singles와 injected pairs의 별도 기대값 대조; shift overlap/edge/multiplicity/overlapping veto/nonstationarity fixtures; α와 분산 정의; 실제 DAY4 관측 분포 및 control의 cutflow. 초깃값을 외부 논문에서 그대로 가져와 효율이라고 하지 않음.

## S05 — GUI 화면과 상호작용

**추론:** xhigh. **선행:** S00 fixtures. **소유:** `gui/`와 화면 테스트; 계산 backend 수정 금지.

```text
S05를 수행하라. PySide6 Qt Widgets와 계약 fixture로 데이터·DQ·교정/cut·coincidence/배경·
후보표·사건상세·job 상태 화면을 구현하라. 후보표는 QAbstractTableModel 등 가상화 방식을 사용하라.
cut profile load/save, 단위 표시, stable ID selection, 4채널 prompt/delayed panel,
RAW 없음·PSD 없음·교정 없음·unknown veto 상태를 명확히 표현하라.
main/veto 채널 역할을 고정된 기본값으로 시작하고 ch2 OR ch3가 화면·설정에 보존되게 하라.
미교정 MeV cut과 unavailable PSD control을 실행 가능한 것처럼 만들지 마라.
차트와 event rows는 view-model에서 받아 계산할 backend API와 결합도를 낮추라.
preview가 어떤 part/time range인지 보이고 결과 config와 편집 중 config를 구분하라.
fixture data는 개발용임을 표시하고 실제 데이터 결과처럼 쓰지 마라.
실제 backend 연결과 process orchestration은 S06이 담당할 수 있도록 controller 경계를 남겨라.
```

**완료 증거:** 200k 이상 synthetic candidate row의 스크롤/선택, profile round-trip, missing-waveform 상세, 단위·config 상태 변화, desktop 또는 offscreen 실행 결과. offscreen만 검증했다면 실제 사용자 환경 smoke가 남았음을 인계.

## S06 — CLI·GUI 통합과 작업 제어

**추론:** xhigh. **선행:** S01–S05 구현 및 검증. **소유:** `jobs/`, `cli.py`, 인계받은 GUI controller, integration tests.

```text
S06을 수행하라. 같은 pipeline/config API를 CLI와 GUI에 연결하라.
분석을 worker process에서 실행하고 GUI main thread는 event loop/표시만 담당하게 하라.
progress, failure, cancellation, checkpoint/resume, cache validity, atomic finalization을 구현하라.
작업 취소나 dependency 변화 후 stale 결과를 current result로 사용하지 마라.
preview는 합리적인 time/part 범위와 halo로 처리하고 단일 사건 무작위 thinning으로 pair하지 마라.
결과 reopen은 original GUI session 없이 manifest로 복원되게 하라.
사용자가 한 후보를 선택하면 정확한 file+entry의 scalar 또는 대응 waveform이 나타나게 하라.
root-only full run과 일부 waveform cache를 함께 쓰는 경로를 확인하라.
S07이 실행할 실제 end-to-end 명령과 예상 산출물 구조를 문서화하라.
```

**완료 증거:** 실제 1 part부터 58 part 실행, GUI=CLI pair ID/cutflow parity, cancel/resume parity, missing raw·read failure·cache change 처리, RSS·UI 응답 benchmark. 전체 실행을 취소했으면 완료로 인계하지 않음.

## S07 — 독립 검증과 수정 인계

**추론:** xhigh. **선행:** S06. **소유:** `tests/acceptance/`, `docs/validation/`; backend 결함 수정은 해당 경로 소유권을 조율한 후 수행.

```text
새로운 검증 세션으로 S07을 수행하라. 구현 설명을 정답으로 삼지 말고 계획과 raw schema에서 기준을 세워라.
OR/unknown, TTT 단위, ID/reset, veto history order, chunk boundary, pair reuse/multiplicity,
exposure/alpha/covariance, calibration, unavailable PSD와 waveform을 독립 검증하라.
작은 hand-computed/brute-force oracle와 whole DAY4 acceptance를 실행하라.
과거 in-band profile을 정확한 QA/cut/경계/off-time 규칙으로 재현하면 tag7465631,
F235987/R231903/A160316.2와 source pair ID를 대조하라. 더 이전 global-peak profile의
238375쌍과도 혼합하지 마라. 차이가 있는 이유는 prior_day4_audit.md의 정의로 추적하라.
이전 count와 같도록 새 physical defaults를 변경하지 마라. scalar로 재현 불가능한 in-band 정보는
provenance가 맞는 cache를 요구하고 미지원이면 정확한 범위를 보고하라.
반드시 chunk 크기를 달리하고 CLI와 GUI 경로의 candidate IDs/cutflow를 비교하라.
false-positive input, unknown metadata, absent RAW, corrupted cache, stage restart의 실패 방식을 점검하라.
버그는 최소 재현 fixture와 함께 수정·재검증하고, 중요한 미해결 사항이 있으면 release gate를 통과했다고 하지 마라.
```

**완료 증거:** 실제 명령·데이터 fingerprint·선택 config·예상/실제 비교·pass/fail가 있는 validation report. 과거와 새 기준 차이 표. unsupported physics claim 0, 필요한 runtime checks 통과. synthetic 수용률을 실제 IBD 효율이라고 하지 않음.

## S08 — 설치·결과 export·사용 설명

**추론:** xhigh. **선행:** S07 gate. **소유:** `reporting/`, README, 설치·사용 문서; physics/cuts 변경 금지.

```text
S08을 수행하라. 독립 env 설치와 GUI/CLI 시작, DAY4 불러오기, QC, 단위/교정,
OR veto profile, candidate browser, RAW 연결, background 비교, export/reopen까지 문서화하라.
CSV/Parquet 후보와 설정/manifest/cutflow/exposure/uncertainty, PNG/PDF 및 HTML 또는 Markdown 보고서를 제공하라.
time·charge 단위와 후보/상관 excess 구분, unknown live time/RAW/PSD/MC 조건이 export에도 유지되게 하라.
실제로 없는 그림·파형·검증 결과를 보고서 template에서 채워 넣지 마라.
새 env smoke와 기존 analysis result 재열기로 사용자 사용 순서를 검증하라.
README에 현재 지원 기능, 미지원 입력, 재현 명령, 실제 검증 범위를 간결히 쓰라.
```

**완료 증거:** clean-env smoke, 보고서와 파일 링크 확인, candidate ID/단위 보존 export, 저장 결과 reopen. 실제 사용 가능한 로컬 GUI의 실행 명령과 결과 경로로 마무리.

## S09 — 후속 MC·검출 효율 연구 (선택)

**추론:** xhigh. **선행:** 실제 Gd 기준·fill·veto geometry·calibration/trigger 정보. **소유:** 별도 DAY4 study configuration과 보고서; 기존 simulation 기본 파일을 조용히 덮어쓰지 않음.

```text
S09가 별도로 지시되었을 때 수행하라. 사용자 0.1%와 실제 fill/veto/차폐를 반영한 별도 MC를 정의하라.
현재 GdLS_RENE 0.49925wt%, veto 없음, neutron false의 prompt-only 조건을 교정 없이 사용하지 마라.
neutron transport/capture·시간 단위·γ cascade·escape·optical/trigger response를 확인하고
measured calibration/control에 비교해 delayed spectrum·capture time·selection efficiency를 평가하라.
필요한 input이 없으면 sensitivity scenarios와 미확정 항목을 분리하고 단일 efficiency를 확정하지 마라.
GUI는 검증된 response/efficiency 파일을 provenance와 함께 읽게 하되 S09 없이도 scalar 후보 분석은 가능해야 한다.
```

**완료 증거:** 설정 snapshot/hash, prompt+neutron generation 확인, 실제 geometry와 차이 목록, 통계·systematic uncertainty와 유효 범위. GUI v1 완료의 필수 조건은 아니다.

## 세션 인계 파일 양식

```markdown
# Sxx 인계

- 상태: complete / incomplete (남은 작업 명시)
- 기준 plan/contract version:
- 입력 데이터와 config/manifest hash:
- 구현한 동작과 수정 파일:
- 실제 실행한 검증 명령과 결과:
- 실행하지 못한 검증과 이유:
- 새로 확인한 사실 / 여전히 가정인 값:
- API·schema·dependency 변경:
- 다음 세션이 사용할 명령/산출물:
- 미해결 사항과 담당 세션:
```
