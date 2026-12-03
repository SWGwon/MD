# S00 공통 계약 — schema 1.0.0

기준: 2026-09-11 개발 계획 §2–6, `CODEX_SESSION_TASKS_KO.md` 공통 지시/S00, `docs/inspection/`의 전체 조사 자료. 구현은 `src/ibd_analysis/contracts/`가 authoritative source다. 새 계약 결정과 호환성 변경은 먼저 [decisions.md](decisions.md)에 기록한다. 이 계약은 DAY4 scalar v1에 한정하며 다른 DSP schema를 지원한다고 표시하지 않는다.

## 1. 설치와 검증 진입점

작업 루트에서 실행한다. Python은 3.12.x다. 검증된 Linux x86_64 패키지 버전은 `requirements.lock`에 고정했다. 기존 field 분석 venv는 사용하거나 변경하지 않는다.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests/fixtures
.venv/bin/python tests/fixtures/environment_smoke.py

.venv/bin/ibd-analysis validate-config tests/fixtures/s00/config.json \
  --manifest tests/fixtures/s00/manifest.json
.venv/bin/ibd-analysis validate-manifest tests/fixtures/s00/manifest.json --analysis-ready
.venv/bin/ibd-analysis schema CandidatePair
```

CLI는 JSON 문서의 schema/내부 참조와 capability를 검증하고 정상화한 내용 및 hash를 stdout에 출력한다. 실패는 exit 2, stderr JSON `error`이며 stdout은 비운다. argparse 사용 오류도 exit 2다. 원본 파일을 다시 hash하거나 ROOT를 읽는 CLI는 S06에서 연결한다. `--analysis-ready`는 저장된 fingerprint 선언, segment의 entry 전체 피복 및 config mismatch 여부에 대한 **구조 검사**이며 원본 bytes 재검증을 뜻하지 않는다.

`environment_smoke.py`는 실제 PySide6/PyQtGraph 400×240 offscreen 화면을 렌더한다. S05의 GUI나 실제 데스크톱 검증을 대체하지 않는다. PyQtGraph Qt binding은 `PYQTGRAPH_QT_LIB=PySide6`다. backend/CLI import는 Qt를 초기화하지 않는다.

## 2. JSON·타입·변경 규칙

모든 모델은 `ContractModel`을 상속하며 `schema_version="1.0.0"`을 저장한다. `DatasetManifest`와 `Manifest`는 같은 타입이다.

```python
from ibd_analysis.contracts import AnalysisConfig, DatasetManifest, validate_config_for_manifest

config = AnalysisConfig.read_json("tests/fixtures/s00/config.json")
manifest = DatasetManifest.read_json("tests/fixtures/s00/manifest.json")
validate_config_for_manifest(config, manifest)
edited = config.validated_replace(dt_max_ns=500_000)
saved_text = edited.to_json()
assert AnalysisConfig.from_json(saved_text).fingerprint() == edited.fingerprint()
```

- 표준 경계는 `read_json/from_json`, `to_json`, `fingerprint`, `validated_replace`다. 알 수 없는 필드·다른 schema version을 거절한다. `from_json`은 중복 JSON key, NaN, Infinity도 거절한다. `model_construct`, 검증을 건너뛰는 `model_copy(update=...)`를 사용자 입력에 쓰지 않는다.
- 정수 ID/시간은 float/string/bool을 자동 변환하지 않는다. `entry_index/local_ns/dt_ns`는 nonnegative int64, TTT와 EventID는 uint64, board counter는 24-bit다. JSON 수치가 크더라도 Python int로 보존한다. JavaScript로 전달하는 후속 export에서는 uint64를 Number로 바꾸지 않는다.
- finite float와 unit literal을 사용한다. 원본 DSP의 음수 전하는 보존한다. 원본 NaN/Inf는 source/cache 배열에 보존하고 JSON 사건 카드에서는 해당 값만 null로 바꾸며 invalid reason/QC를 남긴다. 미관측 채널의 producer 0/-1 placeholder는 유효 측정값으로 전달하지 않는다.
- 모델 필드 재할당은 금지다. 내장 metadata dict까지 영구 불변인 구조는 아니므로 중첩 dict를 직접 변경하지 말고 `validated_replace`로 새 snapshot을 만든다. 저장/전달 전 다시 검증한다. 배열 batch는 복사한 read-only array와 read-only mapping을 제공하며 입력 배열 변경이 전파되지 않는다.
- canonical JSON은 UTF-8, `ensure_ascii=False`, 정렬된 key, 공백 없는 `,`/`:` separator, 기본값/null 포함이다. hash는 이 bytes의 SHA256 소문자 hex다. 객체 key 순서와 생략된 기본값은 정상화 후 같고, 배열 순서는 유의하다. 숫자 표기는 검증된 Python float/int 직렬화를 사용하며 RFC 8785 구현이라고 주장하지 않는다.
- `config.fingerprint()`에는 profile 이름·notes까지 전체 설정이 들어간다. 출력 폴더·chunk size·GUI 선택 상태는 분석 config에 없다. 결과의 config snapshot/hash와 편집 중 snapshot/hash를 구별한다.

## 3. ID와 fingerprint

`H(x)`는 위 canonical JSON의 SHA256이다. 직접 문자열을 조립하기보다 `ids.py`의 함수를 사용한다.

| 이름 | 정의 / 범위 |
|---|---|
| `file_id` | `file:sha256:<full content SHA256>` |
| `source_event_id(sha, tree, cycle, entry)` | `event:v1:` + H(`["source-event",1,sha,tree,cycle,entry]`) |
| `segment_id(sha, tree, cycle, start, stop)` | `segment:v1:` + H(`["segment",1,sha,tree,cycle,start,stop]`) |
| `candidate_pair_id(prompt_id, delayed_id)` | `pair:v1:` + H(`["ordered-pair",1,prompt_id,delayed_id]`) |
| `dataset_content_id(files)` | `dataset:v1:` + H(`[[file_id,tree_name,tree_cycle], ...]`), 숫자 part 순서 |
| `WaveformLookup.lookup_id` | `lookup:v1:` + H(`["waveform-lookup",1,source_id,kind,artifact_sha256_or_null,record_index_or_null]`) |

tree name에 cycle을 합치지 않는다. `phys_tree`와 integer `2`로 전달한다. path 이동, RunNumber/EventID 중복, threshold 변경은 source ID를 바꾸지 않는다. cycle/내용/entry 변경은 ID를 바꾼다. source pair ID는 config와 독립적이며 같은 쌍의 분석 결과를 구분하는 키는 `(config_hash, pair_id)`다. control의 shifted time은 source ID를 바꾸지 않으며 control 종류/shift ID를 별도 table namespace에 둔다(S04).

`FileFingerprint.verification="metadata_only"`이면 sha256 및 file_id는 null이다. size/mtime를 전체 SHA 검증처럼 표시하지 않는다. `full_sha256` 파일만 segment/source ID를 갖는다. embedded config의 SHA는 `SourceFile.embedded_config_sha256`, 정확한 UTF-8 원문은 `config_snapshot`, 대조 상태는 `config_hash_verification`으로 독립 보존한다. 원문을 strip/개행 정규화하지 않는다. 원본 전체 SHA 계산과 현재 파일 재확인은 S01 책임이다.

manifest의 `dataset_id`는 사용자 label도 허용한다. content ID가 필요하면 `dataset_content_id`를 사용한다. `manifest.fingerprint()`는 경로/metadata/RAW mapping까지 포함한 snapshot hash이므로 source path 재배치 시 바뀔 수 있다.

## 4. 주요 모델의 필드와 의미

| 모델 | 주요 필드 / 계약 |
|---|---|
| `DatasetManifest` (`Manifest`) | kind observed/synthetic, 숫자 part 순 SourceFile, Segment, capabilities, user_setup, simulation_reference, warnings |
| `SourceFile` | input_fingerprint, file_id, part/run, 최신 tree cycle, 모든 cycle 목록, entry_count, 원래 branch type, schema3 DSP, producer revision/binary hash, exact config/검증, embedded metadata, resolved RAW path, waveform/legacy index artifact |
| `Segment` | file/tree, `[entry_start,entry_stop)`, inclusive first/last uint64 TTT, elapsed_ns, boundary reason, coarse wall anchor, wall gap, GTI/bad/stream-unknown intervals, measured DAQ capability/null |
| `SourceRecord` | SourceEventRef, segment_id, original EventID/counter/run/TTT, local_ns, channel mask, record length, ch0–3 scalar 카드 |
| `EventFeatures` | SourceRecord + feature config hash, Qsum/asymmetry/main peak difference, main QC/상태, calibration ID, ch2/3 각각 ChannelSignal, optional waveform lookup ID |
| `VetoTag` | source/segment/local_ns, 두 ChannelSignal, OR state, mode/version/config hash, record TTT reference, observed scope, stream context, optional legacy artifact |
| `CandidatePair` | ordered source refs, segment, integer local times/dt, raw Qsum와 unit-tagged energy, record tags, 이전 observed muon 거리, context, multiplicity/shared, evaluated/failed masks, selection state, config hash |
| `ExposureSummary` | elapsed/good/observed-veto/analysis exposure **s**, 정의, DAQ live time null/capability, edge policy, 별도 pair_acceptance 상태/값/오차/근거 |
| `AnalysisResult` | 종류·label·stage status, manifest hash, config snapshot/hash, code revision, algorithm versions, calibration artifacts, cutflow, inline 후보 또는 table artifact, exposure, backgrounds, capabilities, completed stages/warnings |

`ArtifactRef`는 path+SHA256+format+optional row count다. 상대 경로는 그 참조를 담은 JSON 위치 기준이다. S06 결과 디렉터리는 `manifest.json`, `config.json`, `result.json`을 함께 저장하고 결과는 manifest hash를 대조한다. 외부 후보 table은 별도 Parquet artifact로 저장한다. 수십만 행을 inline JSON에 강제하지 않는다. `candidate_count`는 해당 table의 row 수이며 accepted 수와 같다는 가정은 하지 않는다. row의 `selection_state`와 cutflow를 사용한다. result snapshot validation은 파일/Parquet bytes를 읽지 않는다. artifact hash/row schema 검사는 저장소 구현 책임이다.

`CutflowRow`의 `entered=passed+rejected+unknown`이며 record/pair population을 구별한다. 행별 모든 fail reason mask는 서로 겹칠 수 있으므로 fail bit 집계의 단순 합을 cutflow로 쓰지 않는다. BackgroundSummary는 α 정의, signed excess, variance, 공유 사건 공분산/방법, acceptance 근거를 갖는다. α/variance가 없거나 acceptance 미검증이면 validated가 될 수 없다. 노출의 pair_acceptance와 backgrounds의 α는 서로 다른 양이다.

## 5. 시간·단위·결측 상태

- `local_ns = (int(ttt) - int(segment.first_ttt))*8`. 두 unsigned 배열의 subtraction 전에 순서를 검증한다. 16 ns는 observable resolution이다. Unix float 차분을 pair 시간으로 사용하지 않는다.
- DAY4 part 경계는 모두 독립 segment다. segment는 한 파일의 entry 범위를 소유한다. reset/gap으로 추가 분할할 수 있으나 중복/누락 entry를 조용히 버리지 않는다. `require_analysis_ready`는 모든 원본 entry를 segment들이 정확히 덮는지 검사한다.
- elapsed는 `(last_ttt-first_ttt)*8`, first/last는 포함된 record다. 시간 interval은 `[start_ns,stop_ns)`, GTI는 `[0,elapsed_ns)` 안에 두고 segment 마지막 record 자체를 없애지 않는다. 마지막 record 주변 필요한 context는 truncated가 될 수 있다. S03이 이를 계산하고 기본 제외한다. 빈 GTI는 good time 없음이며 자동 전체 GTI로 치환하지 않는다.
- chunk `[entry_start,entry_stop)`는 segment 경계가 아니다. 같은 segment에서 history/carry/halo를 유지할 책임은 S03이다. 입력 chunk에는 halo를 복제하지 않고 S03이 lookback/lookahead 상태를 관리한다.
- wall-clock anchor는 integer Unix **s**와 명시적 precision_ns, local_ns 대응점, KST timezone, 출처를 저장한다. 기본 precision은 1 s이며 μs sync 근거가 아니다.
- waveform sample 2 ns, record length는 sample 수다. schema3 charge는 signed `ADC_sample`, peak gate `[-20,+40) ns`, short charge alias, PulseStart는 waveform-local polarity-corrected peak다. peak/RAW pulse 시간을 검증된 trigger offset 없이 TTT에 더하지 않는다.
- 에너지 단위는 `ADC_sample`, `nominal_NPE`, `calibrated_NPE`, `calibrated_MeV` 네 가지다. `MeasuredEnergy`는 status와 reason, 변환 시 calibration/assumption ID를 포함한다. unavailable/uncalibrated는 null. invalid의 유한 원값(음수 등)은 보존할 수 있다.
- scalar `status=unobserved`는 모든 값 null, invalid는 영향받지 않은 유한 값도 보존한다. rail proxy는 waveform plateau 확인이 아니며 channel validity를 없애지 않는다. main 품질 부적합 사건의 veto signal이 유효할 수 있다.

## 6. OR·RAW·legacy·capability

`ChannelSignal.state`는 `signal/no_signal/unobserved/invalid`. `VetoTag.state`는 JSON 문자열 `"true"/"false"/"unknown"`이며 bool 캐스팅하지 않는다. 예를 들어 Python `bool("false")`를 쓰면 안 된다.

| ch2 | ch3 | OR |
|---|---|---|
| signal | 어떤 상태든 | true |
| 어떤 상태든 | signal | true |
| no_signal | no_signal | false |
| 나머지 (미관측/손상 포함) | | unknown |

`observed_or`와 VetoTag 검증기가 이 진리표를 고정한다. threshold 판정·tag history·veto union을 S00에서 계산하지 않는다. S02는 모든 source record의 signal feature를 먼저 만들고 S03은 그 전체 stream에서 tag/history를 만든다. main energy/quality를 먼저 통과한 목록에서 tag를 만들지 않는다.

| mode | 관측/제약 |
|---|---|
| `recorded_peak_or` (기본) | ROOT scalar global peak의 각 채널 height ≥ threshold. main 동시성 시간창 없음. pulse 수/timing의 waveform 검증 수준은 제한됨 |
| `recorded_pulse_or` | 검증된 RAW pulse 탐색의 채널 OR. scalar-only나 partial waveform dataset 전체에 실행하지 못함. record TTT 기준 tag, waveform-local pulse peaks 보존 |
| `legacy_inband_veto` | `purpose=legacy_reproduction` 명시. 기존 coincident-veto algorithm, 두 threshold가 같은 30 또는 123 ADC, main global peak 평균 inclusive ±100 ns. provenance-matched cache만 사용 |

legacy config 이름은 기존 전체 결과 수치 재현 완료를 뜻하지 않는다. 기존 global-peak compatibility와도 다르다. 과거 main QA, `since_tag>200000`, 마지막 11 ms, Δt `[10,200) μs`, off-time 등 정확한 profile 선택 구현/검증은 S03/S07 소유다. 초기 default half-open veto window는 `[t_mu-pre,t_mu+post)`이고 record 자체 tag는 별도로 제외한다. legacy 선택 경계와 동일시하지 않는다. fixed bool cache를 새 threshold/시간창으로 바꾸거나 recorded_peak_or에 주입하지 않는다.

`VetoTag.context=complete/unknown/truncated`는 기록 stream의 상태다. `history_scope=observed_muon_tags`와 capability의 complete_muon_history unavailable은 **독립 trigger가 없는 물리적 관측 한계**다. 정상 trigger 사이 시간을 전부 unknown interval로 만들지 않는다. tag true는 다른 채널이 미관측이어도 유지한다. 필요한 stream context가 부족한 candidate는 unknown/truncated를 제외 사유로 기록한다.

기본 capability: scalar available, waveforms unavailable, PSD unavailable, MeV uncalibrated, DAQ live time unknown, complete muon history unavailable, legacy tags unavailable. 모든 capability에는 reason/evidence가 있다. 부분 waveform cache는 dataset waveforms partial이며 개별 WaveformLookup available/missing으로 다시 구분한다. RAW path 문자열의 존재만으로 available을 설정하지 않는다. `validate_config_for_manifest`는 selected unit, 전체 RAW/legacy coverage 선언, 교정 chain의 각 segment 적용을 검사한다. 실제 원본/캐시/교정 근거 검증은 S01/S02 책임이다.

## 7. 설정과 QC/cut bitmask

실제 signal threshold·prompt/delayed 범위·multiplicity 범위는 필수 입력이다. fixture의 30 ADC 등은 실데이터 추천값이 아니다. 기본 Δt `[5000,200000) ns`는 exploratory 예시다. 기본 pre/post는 0 ns로 추가 holdoff를 가정하지 않으며 동일 record veto는 항상 적용한다. 선택 단위는 prompt/delayed/multiplicity에서 일치해야 한다.

기본 pair_generation은 all_ordered_pairs, final_selection은 isolated다. 기본 multiplicity 정의는 config quality를 적용한 유효 main features + 명시된 main_like_window의 에너지 조건이며 **veto 전 population**이다. 옵션 all_source_records는 같은 valid time segment의 모든 record다. window는 `[t_prompt-before_prompt_ns, t_delayed+after_delayed_ns)`이며 pair의 두 source는 extra count에서 뺀다. isolated는 extra=0, shared_event_policy=reject를 요구한다. 공유 관계를 동시에 평가하며 가까운 한 쌍을 greedy하게 고르지 않는다. pair/multiplicity/veto 경계 수용률과 context 판정 구현은 S03이다.

CalibrationRef는 artifact hash, input/output unit, nominal/validated 구분, ch0/1, explicit 적용 segment, 동일 DSP 정의와 근거를 저장한다. 직접 ADC→MeV를 허용하며 ADC→calibrated NPE→MeV도 허용한다. 명목 NPE로 검증된 MeV를 우회 생성하지 않는다. S02 calibration artifact에는 HV/gain, fit 범위/불확도/유효 에너지, sample period/termination/input range/ADC divider convention, 시간/part 적용 및 검증 근거를 구현한다. config에 ID만 적었다고 교정 파일을 검증한 것은 아니다.

| QC bit | 이름 |
|---|---|
| 0–4 | MISSING_CHANNEL, NONFINITE, NONPOSITIVE_CHARGE, ADC_RAIL_PROXY, PEAK_AT_EDGE |
| 5–9 | GATE_CLIPPED, MAIN_TIMING, BASELINE_OUTLIER, PILEUP_SUSPECT, TIME_INVALID |

| Cut bit | 이름 |
|---|---|
| 0–3 | INPUT_TIME, MAIN_QUALITY, CALIBRATION, PROMPT_RANGE |
| 4–7 | DELAYED_RANGE, DT_WINDOW, SAME_RECORD_TAG, OBSERVED_VETO_WINDOW |
| 8–11 | VETO_UNKNOWN, CONTEXT_TRUNCATED, MULTIPLICITY, SHARED_EVENT |

bit의 값은 `1 << bit`. `failed_mask`는 evaluated_mask의 부분집합이다. 아직 계산하지 않은 cut은 evaluated bit=0으로 둔다. 비활성/적용 불필요 cut도 selector가 명시적으로 확인 후 evaluated=1, failed=0으로 기록한다. accepted는 12개 cut 평가 완료, fail=0, 양쪽 false tag, complete context, valid energy, 알려진 multiplicity/shared 상태를 요구한다. result 검증은 accepted pair의 설정 Δt·에너지·isolated 조건도 검사한다. waveform 없이 pileup/PSD를 측정했다고 flag 해제/값 생성하지 않는다.

## 8. S01/S02/S05 함수·배열·소유 경계

Protocol은 structural typing용이다. 구현을 상속할 의무가 없고 S00에는 reader/feature/GUI 구현이 없다.

| 담당 / 구현 위치 | 고정 진입점 (contracts.api) |
|---|---|
| S01 `io/root*`, `io/manifest*`, `io/cache*`, `timebase/` | `RecordReader.iter_batches(manifest, *, segment_ids=None, chunk_entries=100_000) -> Iterator[ColumnBatch]`; `read_record(manifest, source_id) -> SourceRecord` |
| S01 manifest 생성 | `build_manifest(paths: Sequence[Path], *, dataset_label: str | None = None) -> DatasetManifest`를 `io/manifest.py`에서 제공; 입력 순서를 숫자 part로 정렬, 원본 hash/metadata/시간 검사. S00은 이 함수를 구현하지 않음 |
| S02 `features/`, `io/raw*`, `io/legacy*` | `FeatureBuilder.build_batch(batch, config) -> ColumnBatch`; `build_record(record, config) -> EventFeatures`; `WaveformProvider.locate(source_id) -> WaveformLookup`; `read(lookup) -> uint16 ndarray[ch0..3,sample]` |
| S05 `gui/` | `CandidateRows.row_count() -> int`, `get_rows(offset,limit) -> Sequence[CandidatePair]`, `find_row(pair_id) -> int | None`를 view-model 주입 경계로 사용 |

`read_record`는 정확한 source ID 하나를 반환하고 없으면 LookupError다. waveform 없는 lookup은 정상 missing 상태이고 `read` 호출 시 LookupError다. waveform 배열의 미기록 채널은 source channel mask로 가리며 0을 유효 무신호처럼 표시하지 않는다. cache/RAW 대응 검증은 header, stride, record length, mask, TTT 및 source fingerprint에 근거한다. 과거 float file_index는 이전 input manifest로 풀고 source ref로 변환한다.

`ColumnBatch(segment, entry_start, entry_stop, columns)`는 **한 segment의 연속 source entries**를 갖는다. SCALAR_DTYPES의 27개 컬럼이 필수다:

- `entry_index/local_ns`: int64.
- `EventID/SyncTime_TTT`: uint64 (원래 uint32 EventID의 확장은 손실 없이 수행).
- `ChannelMask`: uint16. `RecordLength/BoardEventCounter`: uint32.
- ch0–3의 원래 branch명 `Charge_CH*`, `ShortCharge_CH*`, `PulseHeight_CH*`, `Baseline_CH*`, `PulseStart_T0_CH*`: float64.

S02 batch는 모든 scalar columns/row order를 보존하고 FEATURE_DTYPES 컬럼을 추가한다: Qsum/asymmetry/main_peak_difference float64, main_quality_mask uint32, signal_ch2/3 uint8, energy_value float64, energy_status uint8, energy_calibration_index int32. signal code는 no_signal=0, signal=1, unobserved=2, invalid=3이다. energy status는 valid=0, invalid=1, unavailable=2, uncalibrated=3이다. 에너지 단위는 호출에 묶인 config.prompt.unit이며 calibration_index는 config.calibrations의 0-based index(교정 없음은 -1)다. chain 교정은 최종 출력 reference의 index를 쓴다. batch와 계산 설정/provenance는 함께 전달·저장하고, S02는 index 범위·단위·상태를 검증한다. energy invalid/unavailable의 비유한 자리값은 selection에서 사용하지 않는다.

EventFeatures의 `energy: MeasuredEnergy`는 같은 값을 JSON/GUI에 전달하며 event.calibration_id와 energy.calibration_id가 일치해야 한다. raw NaN/Inf는 배열에 보존하고 feature invalid를 mask에 표시한다. row 카드로 바꿀 때 `.item()` 등으로 Python 수치를 만들고 null/원인을 적용한다. 대규모 처리는 row 객체 전체 생성 없이 배열 연산한다.

S01 scalar cache는 file hash/tree/cycle/branch selection/DSP/reader version에, S02 feature/tag cache는 여기에 quality·veto 설정과 feature version에 의존한다. calibration layer는 calibration artifact SHA/적용 범위, selection은 config hash/selector version, background는 control 정의/normalization version을 추가한다. 공통 `content_hash({...})`로 dependency 문서를 hash한다. cache 파일 형식·index·atomic write는 S01/S06 소유이며 S00은 빈 framework를 만들지 않는다. threshold/legacy timing 변경은 feature/tag와 이후 layer를 모두 무효화한다.

S05는 fixture를 `synthetic development fixture`로 표시하고 missing waveform, PSD/MeV 상태를 보여준다. 실제 GUI controller와 process/job 연결은 S06이 맡는다. Pyproject, lock, contracts는 후속 세션이 동시에 수정하지 않는다. 새로운 column/bit/enum/Protocol 변경이 필요하면 decisions에 소비자 영향과 migration을 기록한다. S06은 CLI와 인계된 GUI controller 소유권을 받는다. reporting/README는 S08, 실제 neutron/efficiency 연구는 S09다.

## 9. fixture의 사용 범위

[tests/fixtures/README.md](../tests/fixtures/README.md)에 재생성/읽기 예제가 있다. 2개의 virtual source JSON, 16 records, 3개 손으로 지정한 candidate 예시가 있다. source JSON의 내용 SHA는 실제 bytes에서 구했지만 ROOT 또는 DAY4 사건이라고 표시하지 않는다. `result.status=preview`, result_kind=synthetic_fixture다. 두 rejected 공유 pair와 한 accepted 예시만 담고 있으며 전체 pair search/cutflow의 oracle은 아니다. S03은 별도 exhaustive brute-force oracle을 만들어야 한다.

S00에서 실제 DAY4 full hash/reader, 분석 속도/RSS, 물리적 후보 수, cutflow·배경 수용률, GUI의 200k row 성능은 검증하지 않는다. 후속 세션 완료 기준과 섞지 않는다.
