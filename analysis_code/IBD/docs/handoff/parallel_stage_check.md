# S01 / S02 / S05 병렬 단계 호환성 점검

- 점검일: 2026-09-11 KST.
- 기준: 개발 계획, 세션 공통 지시/S03, contract **1.0.0**, S00 및 S01/S02/S05 인계·요청 문서와 현재 구현.
- 판정: **S03 시작 가능 — 현재 DAY4의 ROOT-only · `recorded_peak_or` · `ADC_sample` 경로 기준.**
- 기존 완료 범위 테스트: **221 passed, 실패·오류·skip 0**, 8.04 s.
- S01 실제 ROOT/cache → S02 feature → S05 사건 상세 전달 확인: **통과**.
- 남은 항목: 교정 단위에서 main 품질/교정 실패의 batch 구분, sidecar를 포함한 실행 식별/저장, metadata 표현 호환성. 아래 담당과 적용 전 조건을 따른다. 모든 확장 경로까지 무조건 호환된다는 판정은 아니다.
- 이번 점검에서는 담당 세션의 구현·공통 계약·의존성을 수정하지 않았다. 새 점검 문서와 재현용 probe/검증 증거만 작성했다.

## 1. 요청한 여섯 항목의 결과

| 확인 항목 | 결과 | 근거 / 남은 조건 |
|---|---|---|
| 공통 계약과 실제 함수 입출력 | 기본 경로 일치 | S01 RecordReader, S02 FeatureBuilder/WaveformProvider, S05 CandidateRows가 공통 호출 형태와 반환 모델을 준수. batch의 품질/교정 상태 의미에는 PSC-01 참고 |
| S01 batch → S02 | 실제 데이터 연결 통과 | part01/29/58, 각 8,192행의 27개 원본 컬럼과 9개 feature 컬럼 대조. ROOT/cache chunk 크기를 달리해 직접 연결 |
| S05 view-model/fixture | 일치 | S00 3 pair/16 event fixture 로딩 및 validation, 26개 GUI 테스트, 실제 S02 EventFeatures + missing lookup의 EventDetail 수용 |
| source ID·시간·nullable/unknown | 확인한 경로 일치 | full SHA/tree/cycle/entry, uint64 TTT, int64 local ns, 8 ns/count. 미관측/invalid signal과 unknown OR 보존. 마지막 source record도 유지 |
| 공통 파일·의존성 충돌 | 발견하지 못함 | S00 코드/환경 hash와 세 세션 최종 hash 일치, 계약/fixture 유지, lock **38개 pin 일치**, pip check 성공 |
| 완료 범위의 통합 테스트 | 통과 | S00 76 + S01 43 + S02 76 + S05 26 = **221개**를 한 pytest process에서 실행 |

S01/S02 각자의 실데이터 전체 검증 기록도 읽었지만, 이번 점검에서 31,336,798개 사건 전체나 과거 후보/tag 전체 계산을 반복하지 않았다. 이번 새 실데이터 증거의 범위는 아래에 구분한다.

## 2. 실제 수행한 검증과 증거

```bash
cd /home/sgwon/MD/analysis_code/IBD
.venv/bin/python -m pytest -q \
  --junitxml=docs/handoff/parallel_stage_check_pytest.xml
.venv/bin/python -m pip check
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/python docs/handoff/parallel_stage_check_probe.py
```

- [통합 pytest JUnit](parallel_stage_check_pytest.xml): 221 tests, errors=0, failures=0, skipped=0, 8.034 s.
- Ruff check 통과, format check **54개 기존 Python 파일 변경 불필요**, pip check `No broken requirements found`.
- [추가 인터페이스 probe](parallel_stage_check_probe.py), [probe 결과](parallel_stage_check_probe.json): 실제 reader/feature 연결과 아래 세 의미상의 제약을 재현한다. 재현용 합성 ROOT·교정 파일은 임시 폴더에만 생성하고 제거한다. 기존 source/cache/fixture에는 쓰지 않는다.
- [환경·코드·보존 대조](parallel_stage_check_verification.json): 검토 시작 시 92개 source/test/common/handoff 파일의 SHA256 snapshot과 변경 0, 기존 S00/S01/S02/S05 검증 hash 일치, lock pin 일치.

### 실제 DAY4 연결 범위

manifest는 `docs/handoff/S01_artifacts/manifest.json`을 사용했다.

- manifest canonical SHA256: `3213ff94f3552c5bb05b02cc04a46ca2e7ae2ced1ca978f1dfd23ddf955f8644`.
- probe config SHA256: `41f1717f99e7927b36fbb1ea4da56ced26f63848881124edd9f39662d8f57586`.
- config는 **S00 합성 예시 설정을 API 검사에 사용**한 것이다. 30 ADC 등의 threshold를 실제 noise/physics cut으로 검증한 것이 아니다. 후보 선택/history/background 계산은 수행하지 않았다.
- 저장된 **58개 source metadata 모두** `AcquisitionSettings.from_metadata`로 수용됐고 획득 설정 fingerprint가 같았다. 전체 58 ROOT bytes 재검증을 뜻하지 않는다.

| part | 직접 비교한 source entry | ROOT chunk | 기존 cache chunk | 단일 사건 비교 | 마지막 record |
|---|---:|---:|---:|---:|---|
| 01 | `[0,8192)` | 4096 × 2 | 5003 크기에서 같은 prefix | 13개 | 보존 확인 |
| 29 | `[0,8192)` | 4096 × 2 | 5003 크기에서 같은 prefix | 13개 | 보존 확인 |
| 58 | `[0,8192)` | 4096 × 2 | 5003 크기에서 같은 prefix | 13개 | 보존 확인 |

각 S01 출력 batch를 **재구성 전에 S02.build_batch에 직접 전달**했다. nonzero entry_start인 두 번째 chunk도 포함했다. cache 경로는 첫 2개 batch를 읽어 동일한 8,192행 prefix를 비교한다. 따라서 비교량은 고유 **24,576행**이고, cache 실제 읽기량은 prefix보다 조금 크다.

27개 scalar 컬럼을 값/dtype 그대로 보존하고 9개 feature 컬럼까지 두 경로에서 일치했다. 배열은 read-only다. 각 part의 고정 표본 13개에는 chunk 경계 양쪽 entry 4095/4096을 포함했다. 이 39개는 S01 `read_record`의 SourceRecord → S02 `build_record` 결과와 batch feature를 대조했다. 각 part 마지막 entry 1개씩도 별도로 읽어 `local_ns == segment.elapsed_ns`를 확인했다. 마지막 record의 veto/multiplicity context를 통과시켰다는 뜻은 아니다.

각 part에서 실제 S02 event와 정확한 source의 missing WaveformLookup으로 S05 `EventDetail`을 생성했다. 이때 VetoTag는 **계약 연결 검사만을 위한 단일 record OR**이며, S03 history/selector를 대신 구현하지 않았다. 파형은 생성하거나 표시하지 않았다.

## 3. 공통 함수와 현재 구현의 대응

| 공통 경계 | 실제 구현 / 호환성 |
|---|---|
| `build_manifest(paths, *, dataset_label=None) -> DatasetManifest` | S01 `io.manifest.build_manifest`. 문서의 Sequence보다 넓은 Iterable[str\|Path]를 수용하므로 기존 호출과 호환 |
| `RecordReader.iter_batches(manifest, *, segment_ids=None, chunk_entries=100_000)` | S01 `RootReader`, Iterator[ColumnBatch]. ROOT/cache 같은 경계, 숫자 part/entry 순, 선택 segment를 구별 |
| `RecordReader.read_record(manifest, source_id) -> SourceRecord` | S01 `RootReader`. `register_sources`/`read_source`는 추가된 호환 확장. 불투명 ID의 cold lookup 성능은 아래 연결 주의 사항 참고 |
| `FeatureBuilder.build_batch(batch, config) -> ColumnBatch` | S02 `features.core.FeatureBuilder`. 원래 27개 + 공통 FEATURE_DTYPES 9개. raw row를 main cut으로 삭제하지 않음 |
| `FeatureBuilder.build_record(record, config) -> EventFeatures` | S02. source/segment/time, MeasuredEnergy, 개별 ChannelSignal, feature_config_hash 제공. constructor의 AcquisitionSettings/settings/calibrations 주입은 Protocol과 충돌하지 않음 |
| `WaveformProvider.locate(source_id) -> WaveformLookup`, `read(lookup) -> uint16[4,N]` | S02 `io.raw.WaveformProvider`. missing 정상 반환, 비가용 lookup의 read는 LookupError. 실제 full RAW 미연결 상태 유지 |
| `CandidateRows.row_count/get_rows/find_row` | S05 `FixtureRows`, 테스트용 virtual store, `CandidateTableModel`. 정렬·필터는 GUI local CandidateQuery/token 경계이며 공통 schema에 임의 필드 추가 없음 |
| GUI snapshot/detail | S05 dataclass view-model은 AnalysisResult/Manifest/EventFeatures/VetoTag/Lookup를 감싸는 전달 객체. 공통 분석 모델을 대체하거나 물리 결과를 계산하지 않음 |

S01이 제공하는 metadata와 S02를 연결하는 현재 DAY4용 코드는 다음과 같다. 이 값들을 scalar branch 이름으로 추정해서 채우지 않는다.

```python
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.io.cache import scalar_dependencies
from ibd_analysis.contracts import content_hash

source = next(f for f in manifest.files if f.file_id == batch.segment.file_id)
meta = source.metadata
acquisition = AcquisitionSettings.from_metadata(
    parameters=meta["parameters"],
    strings=meta["strings"],
    hardware=meta["run_metadata"]["hardware"],
)
builder = FeatureBuilder(acquisition)
features = builder.build_batch(batch, config)
dependencies = builder.dependency_snapshot(
    batch, config,
    scalar_dependency_hash=content_hash(scalar_dependencies(source, batch.segment)),
)
```

실제 루프에서는 동일 획득 조건의 builder를 재사용하고, source/acquisition/settings/calibration/legacy 문맥이 바뀌면 올바른 builder를 고른다. 한 source의 metadata나 gain 문맥을 다른 source에 무조건 전용하지 않는다.

## 4. 남은 문제와 최소 수정 범위

### PSC-01 — batch에서 main 품질 실패와 교정 실패를 분리할 수 없음

**영향:** 교정 단위를 사용하는 S03의 단계별 cutflow/모든 fail reason 계산에 중요하다. 현재 ADC 기본 경로 착수는 막지 않는다.

근거: [S02 core.py 179행](/home/sgwon/MD/analysis_code/IBD/src/ibd_analysis/features/core.py:179), [192행](/home/sgwon/MD/analysis_code/IBD/src/ibd_analysis/features/core.py:192), [S02 요청서](S02_requests.md).

height/asymmetry 등 일부 품질 실패는 별도 QualityFlag 없이 `valid=False`로만 계산한다. 교정기의 status를 받은 뒤 main 실패도 `energy_status=invalid`로 덮어쓴다. `build_batch`는 내부 main-valid 배열을 반환하지 않는다. 따라서 `main_quality_mask==0`은 통과가 아니고 `energy_status!=0`도 항상 main 실패라는 뜻은 아니다.

하나의 config·교정 artifact로 만든 두 합성 사건에서 재현했다:

| 사건 | 실제 실패 | main_quality_mask | energy_status | build_record.feature_status |
|---|---|---:|---:|---|
| A | main height만 미달, 교정 범위 정상 | 0 | 1 (invalid) | invalid |
| B | main 품질 정상, 교정 fit 범위 밖 | 0 | 1 (invalid) | valid |

batch의 기존 상태 컬럼만으로는 공통 `CutFlag.MAIN_QUALITY`와 `CALIBRATION`을 구분할 수 없다. 원래 scalar/config를 다시 분석하거나 모든 row를 build_record로 계산하면 알아낼 수 있지만, S03에 feature 판단을 중복 구현하거나 대규모 row 객체 계산을 강제하는 연결은 권하지 않는다. `feature_status=valid`인 row도 calibrated energy는 invalid일 수 있다.

**담당 / 최소 수정:** S02가 `features/core.py`의 이미 계산하는 main valid와 교정 원래 status를 보존해 **선택용 batch 진단 sidecar를 반환하는 추가 public method**를 제공한다. 예: 기존 build_batch는 유지하고 `build_batch_with_diagnostics`가 동일 ColumnBatch와 `main_quality_pass`, `calibration_pass`, 필요한 reason 배열을 반환. S02 전용 테스트에 A/B 및 두 조건 동시 실패를 추가한다. 기존 bit를 다른 뜻으로 사용하지 않는다. 공통 컬럼으로 승격한다면 S00 계약 담당이 decisions/API/version 영향을 먼저 정리해야 한다. S03은 이 전달값을 소비하고 feature 계산을 복제하지 않는다.

**수정 전 사용 조건:** `ADC_sample`에서는 교정 단계가 적용 불필요이므로 `energy_status==0`으로 main/유효 scalar 선택을 시작할 수 있다. observed tag는 이 필터 **이전 전체 stream**으로 만든다. MeV/NPE 경로의 분리된 cutflow를 검증 완료로 표시하기 전에는 이 항목을 해결한다.

### PSC-02 — FeatureSettings 등의 sidecar를 포함하는 실행 식별/저장 경계 미연결

**영향:** 같은 AnalysisConfig hash로 서로 다른 선택 입력이 만들어질 수 있다. 저장·재개·결과 재열기를 활성화하기 전 해결해야 하며, 기본 설정으로 S03 계산을 시작하는 것은 가능하다.

근거: [features/provenance.py](../../src/ibd_analysis/features/provenance.py), [AnalysisResult](../../src/ibd_analysis/contracts/results.py), [S02 요청서](S02_requests.md), [S05 요청서](S05_requests.md).

재현: 동일 AnalysisConfig를 유지하고 ch2의 SignalScope만 바꾸면 ch2 state가 `[no_signal, signal]`에서 `[invalid, invalid]`로 바뀐다. AnalysisConfig hash는 같고, S02의 feature/calibration/selection_input dependency hash는 올바르게 달라졌다. 즉 **S02의 dependency 계산 자체는 정상**이다. 아직 이를 실행 결과/디렉터리/checkpoint와 결합하는 S06 구현이 없다.

**담당 / 최소 연결:** S03은 selection 입력마다 `builder.dependency_snapshot()`과 실제 AcquisitionSettings/FeatureSettings/gain context 및 관련 artifact 참조를 함께 인계한다. S06은 이들 및 manifest/config를 실행 JSON으로 저장하고, 결과/재개 식별에 그 dependency를 사용한다. `<dataset>/<config_hash>`만으로 서로 다른 sidecar 실행을 같은 완료 결과로 취급하지 않는다. S05 widget이나 CandidatePair를 다시 작성할 필요는 없다. 실행 식별자/sidecar 참조를 공통 계약에 추가할 경우에만 S00 담당과 문서·버전 변경을 조율한다.

**검증 기준:** 같은 config + 다른 sidecar는 별도 실행/캐시로 구분; 저장 후 sidecar 복원; sidecar 또는 gain context가 바뀐 checkpoint의 재사용 거절. 기본 sidecar도 생략된 가정으로 두지 말고 명시적 snapshot을 저장한다.

### PSC-03 — S01이 허용하는 hardware-only metadata 표현을 S02가 거절

**영향:** 일부 지원 입력/합성 ROOT 연결의 호환성 차이다. 현재 58개 DAY4 입력에는 영향이 없음을 확인했다.

근거: [S01 metadata 검증 95행](/home/sgwon/MD/analysis_code/IBD/src/ibd_analysis/io/root_metadata.py:95), [S02 from_metadata 34행](/home/sgwon/MD/analysis_code/IBD/src/ibd_analysis/features/settings.py:34).

S01은 동일 schema/DSP 선언이 ROOT parameter/string **또는** embedded hardware에 있으면 수용하고 중복 선언은 교차 확인한다. 반면 S02는 parameters의 WaveformDspSchema 등과 strings의 semantics를 반드시 요구하며, baseline도 parameters만 읽는다. 검증된 동등 정보가 hardware에만 있는 소형 ROOT를 S01로 manifest화한 뒤 연결하면 다음 오류가 난다.

```text
unsupported/missing DSP metadata: WaveformDspSchema
```

probe는 S01 전용 ROOT fixture factory에 실제 획득 hardware 필드를 넣어 재현했다. 필요한 정보를 없는 채로 보충한 것이 아니라 **같은 값의 저장 위치가 다른 경우**다. 현재 DAY4는 양쪽이 요구하는 표준 ROOT parameter/string을 갖춰 58/58 수용됐다.

**담당 / 최소 수정:** S02 `AcquisitionSettings.from_metadata`에 verified hardware fallback과 중복 선언 충돌 검사를 추가하고 S01→S02 연결 테스트 하나를 추가하는 방식을 권한다. 실제 누락 정보는 계속 오류로 둔다. S01의 전체 ingestion이나 공통 schema를 다시 작성할 필요는 없다. hardware-only 입력을 의도적으로 S02 범위 밖에 둘 경우에는 두 세션 문서에 그 경계를 명확히 좁혀 기록한다.

## 5. S03 시작 시 적용할 연결 규칙

아래는 새 결함이 아니라 현재 API를 올바르게 사용하는 데 필요한 경계다.

1. 시작 경로는 실제 DAY4, `recorded_peak_or`, `ADC_sample`. signal2/3은 공통 `SIGNAL_CODES`를 사용하고 `observed_or`의 진리표대로 처리한다. main 부적합·포화 record도 history 입력에서 먼저 제거하지 않는다. `energy_status==0`은 후보/multiplicity용 main population을 만드는 단계에서 사용한다.
2. source ID는 S01 segment의 full SHA/tree/cycle/entry로 만들고, EventID·part를 source ID 대신 쓰지 않는다. 단일 사건 조회는 이미 가진 SourceEventRef를 `read_source`에 넘기거나 `register_sources` 후 `read_record`를 호출한다. [RootReader](../../src/ibd_analysis/io/root.py)의 미등록 hash 최초 탐색은 O(N)이므로 후보마다 반복하지 않는다.
3. TTT uint64를 보존하고 같은 segment에서 정수 local ns/차이를 사용한다. 8 ns/count와 16 ns resolution을 구별한다. 같은 segment의 chunk는 이어 처리하되 part/reset/stream-gap segment 경계는 연결하지 않는다.
4. `good_intervals=()`는 good time 없음이다. inclusive 마지막 record가 iterator에 남아도 half-open GTI 밖이거나 필요한 context가 잘리면 S03이 truncated/unknown으로 제외한다. S01이 마지막 record를 반환했다는 이유로 context complete를 가정하지 않는다.
5. source별 builder/context와 dependency snapshot을 유지한다. PSC-01 해결 전 교정 단위의 품질·교정 cutflow를 억지로 같은 bit로 채우지 않는다. PSC-02 해결 전 config hash 하나만으로 최종 결과의 재현성이 충분하다고 선언하지 않는다.
6. `legacy_inband_veto`는 provenance 검증된 S02 cache와 해당 capability를 갖춘 별도 profile이어야 한다. 현재 S01 manifest의 legacy capability는 unavailable이며 S02 검증 결과를 연결하기 전 단순히 available로 바꾸지 않는다. `recorded_pulse_or`의 검증된 pulse algorithm은 아직 미지원이고, full RAW도 없으므로 기본 경로에 섞지 않는다.
7. S05는 계산 backend에 의존하지 않는 표시 경계다. 실제 query/detail/job 연결은 S06 소유이며 S03이 GUI controller를 바꿀 필요가 없다. `EventFeatures.feature_config_hash`와 전체 AnalysisConfig hash는 다른 의미다. S05에 전달하기 전 공급자가 S02 dependency를 검증한다.

## 6. 범위·보존·최종 판정

검토 전후 source/tests/common/기존 handoff 92개 파일은 모두 그대로다. S00 원본 계획/조사/tool/상위 파일 11개의 기존 SHA도 유지됐다. DAY4 58개 size/mtime 변화가 없고, 이번 실제 reader가 읽은 3개 ROOT는 현재 content SHA도 manifest와 대조했다. 기존 분석·simulation 파일이나 기존 scalar cache를 수정하지 않았다. 전체 ROOT hash/모든 파형/전체 이전 분석을 새로 전수 감사했다는 뜻은 아니다.

이번 점검은 GUI 전체 live backend 연결, 실제 desktop/DPI 확인, full RAW 재검증, S03 pair oracle·veto union·chunk halo·multiplicity, S04 background, S06 cancel/resume를 수행하지 않았다. 이들은 각 담당 세션의 원래 완료 기준으로 남는다.

**최종 결정:** 기본 DAY4 scalar 경로는 인터페이스 충돌 없이 연결됐으므로 **S03 착수 가능**하다. 전면 재작성이나 dependency 재설치는 필요 없다. S02에는 PSC-01·PSC-03의 제한된 수정 범위를, S03/S06에는 PSC-02의 dependency 전달·실행 저장 경계를 인계한다. 교정 단위의 정확한 cutflow와 sidecar를 포함한 결과 재현까지 완료됐다는 판정은 각각의 후속 검증 후에 내린다.
