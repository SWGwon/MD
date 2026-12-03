# Export 형식과 재열기

`ibd-analysis export RESULT --output NEW_DIRECTORY`와 GUI의 `표시 결과 전체 Export`는 같은 reporting 함수를 사용한다. 완료/preview 결과를 checksum 검증한 뒤 봉인된 결과 파일을 **byte copy**하고 아래 파일을 추가한다. 원본 결과, config, selection, background 계산은 변경하지 않는다. 실패하면 최종 폴더를 공개하지 않는다. 대상은 원본 밖의 아직 존재하지 않는 폴더여야 한다. 검색 필터·정렬·미저장 draft는 내보내기에 적용하지 않는다.

## 파일

|파일|내용|
|---|---|
|candidates.parquet|원래 nested schema 그대로. 모든 accepted S03 forward 후보|
|candidates.csv / candidate_schema.json|모든 행·필드를 평탄화한 CSV / 타입·단위·null 규칙·Arrow schema|
|manifest.json / config.json / job.json|선택 범위 source SHA/tree/cycle/entry/GTI, 사용 config, full dataset을 포함한 실행 snapshot|
|result.json / background.json|후보 수, cutflow, 노출, capability, 모든 control/alpha/공분산/bootstrap/acceptance 상태|
|segments/|원래 selection 진단 행, control별 source pair 행, cutflow 및 block 자료|
|candidates.sqlite|GUI lazy 후보 조회·검색에 쓰는 원본 index|
|summary.json|노출/배경/교정 상태·기하학적 opportunity·검증 한계 모음. 값은 저장 결과에서 가져옴|
|cutflow.csv / reasons.json|population·entered/passed/rejected/unknown / 실패 bit 정의와 config|
|background_controls.csv|off-time/reverse/muon-tagged/post-muon의 count, alpha, excess, variance, 상태|
|shift_normalizations.csv|각 shift의 count/alpha/variance/통계 alpha 불확도와 표시용 F−alpha×C|
|provenance.json|분석/backend/algorithm/reporting 식별 정보와 calibration 참조 SHA. 사용 가능한 교정 파일은 calibrations/에 추가 복사|
|figures/*.png, *.pdf / plot_data.json|실제 후보/진단/control로 계산한 그림 8종과 그림의 수치 입력|
|report.html / report.md|그림·표·정규화·단위·상태·파일 링크를 포함한 보고서|
|index.json / export.json|원래 분석 결과의 checksum 봉인 / 추가 파일까지 포함한 export checksum catalog|

외부 전체 RAW·feature cache·historical waveform cache는 복사하지 않는다. 선택된 개별 파형을 임의로 생성하거나 결과 그림으로 대체하지 않는다. 결과에 연결 정보가 있으면 그 checksum/검증 상태는 보존하지만 파형 availability는 **사건별**로 다시 확인한다.

## CSV를 손실 없이 읽기

UTF-8, comma separator, CSV quote 규칙을 사용한다. nested struct는 `prompt.source_id`, `prompt.entry_index`, `prompt_energy.unit` 같은 점 경로다. 모든 정수는 **10진 문자열**, boolean은 `true`/`false`, float는 binary64 round trip 가능한 표현이다. `\N`은 null이며 빈 문자열/0/false와 다르다. 실제 문자열이 backslash로 시작하면 backslash를 하나 더 붙여 null과 구별한다.

Excel의 자동 숫자 변환이나 float로 time/ID를 읽으면 큰 정수의 정밀도를 잃을 수 있다. CSV schema의 정수/ID 열을 문자열 또는 정수형으로 명시해 읽는다. 일반적인 분석에는 원래 nested 타입을 가진 **Parquet를 우선 사용**한다. 내보내기와 `verify-export`는 CSV를 Arrow 타입으로 역변환해 모든 행·모든 필드를 원래 Parquet와 exact 비교한다. uint64 최대값, int64 양끝, 2^53+1, null, 따옴표/개행 문자열 fixture도 검사한다.

```python
from pathlib import Path
import pyarrow.parquet as pq
from ibd_analysis.reporting.csvio import verify_candidates

root = Path('/home/sgwon/MD/results/ibd/gui/S08/day4_export')
table = pq.read_table(root / 'candidates.parquet')
print(table['pair_id'][0].as_py())
print(verify_candidates(root / 'candidates.parquet', root / 'candidates.csv',
                        root / 'candidate_schema.json'))
```

`source_id`는 file SHA/tree/cycle/entry에 결합되고 pair ID는 ordered source pair에 결합된다. config_hash/segment_id는 별도 열로 보존한다. EventID를 고유 key로 대신 사용하지 않는다. `entry_index`는 zero-based ROOT entry다. `prompt_local_ns`, `delayed_local_ns`, `dt_ns`, `*_since_observed_muon_ns`는 정수 ns다. local time은 각 segment의 first_ttt 기준이며 part 재시작을 이어 붙이지 않는다. since-muon null은 이전 관측 tag 정보가 없음을 뜻한다. TTT는 8 ns/count지만 실제 observable resolution은 16 ns다.

전하 열 `*_qsum_adc_sample`는 main ch0+ch1 signed peak-gate [-20,+40) ns ADC_sample이다. `*_energy.value`는 같은 struct의 unit/status/calibration_id/reason과 함께 읽는다. `ADC_sample`, 명목 `nominal_NPE`, 검증된 `calibrated_MeV`는 다르다. unavailable/uncalibrated/null을 0 MeV 또는 PSD 값으로 변환하지 않는다.

Cutflow의 records 행은 병렬 검사이고 pairs 행은 순차 선택이다. entered = passed + rejected + unknown이며 하나의 event가 여러 독립 QA 실패를 가질 수 있다. `failed_mask`는 bit order를 `reasons.json`에서 확인하고 `evaluated_mask` 및 context와 함께 해석한다. compact 진단 pair에는 전체 energy feature를 복제하지 않는다. 완전한 탈락 전하 분포는 이 표만으로 복원되지 않는다.

## 그림과 통계의 의미

전하/Δt/2D는 accepted S03 후보의 raw count다. Δt 80 bins는 GUI와 동일하다. veto 전후는 prompt/delayed QA·범위·dt가 같은 population에서의 조건부 cutflow이며 검출 효율이 아니다. control 그림은 각 control의 실제 accepted view_dt raw count다. 역방향의 source signed dt와 양의 view_dt를 구별한다. muon 대조는 veto를 명시적으로 완화한 진단 표본이며 순수 accidental background가 아니다. part/block 안정도는 관측 raw count로, 서로 다른 elapsed 길이와 part reset을 함께 읽는다.

S03 후보 207,215와 S04 matched F 207,213은 block 경계가 달라 구분한다. alpha와 F−alpha×C, variance는 저장된 계산에서 가져오고 shift별 차이만 저장값의 단순 표시 산술로 만든다. alpha의 통계 불확도와 total/model 불확도(null)는 다르다. bootstrap 공분산과 model 가정은 `background.json`에 보존한다. count의 sqrt를 임의로 차감 오차로 추가하지 않는다. elapsed [s], analysis exposure [s], pair opportunity [s²], DAQ live time unknown, acceptance unvalidated를 구별한다.

## 새 실행 및 경로 변경

```bash
.venv-s08/bin/ibd-analysis verify-export /home/sgwon/MD/results/ibd/gui/S08/day4_export
.venv-s08/bin/ibd-analysis open /home/sgwon/MD/results/ibd/gui/S08/day4_export
```

GUI의 `결과 재열기` 또는 `ibd-gui --result DIRECTORY`도 같은 저장 후보/config/cutflow/exposure/background를 복원한다. 기본 open은 원래 분석 파일의 봉인을 검증한다. 추가 CSV/PNG/PDF/보고서까지 검사하려면 `verify-export`를 실행한다. catalog SHA는 무결성 검사이며 서명된 외부 인증은 아니다.

묶음은 통째로 옮길 수 있다. 원본 ROOT/cache가 없거나 경로가 달라지면 notice를 내고 저장된 표·통계·그림은 정상 열람한다. source scalar 상세 재조회에는 원래 manifest가 가리키는 ROOT가 필요하다. 현재 버전에는 원본 경로 overlay 편집기가 없다. 연결 방법은 다음과 같다.

1. 원래 경로가 없는 경우 동일 SHA의 새 데이터 위치를 **원래 경로에서 읽을 수 있도록** read-only mount 또는 symbolic link를 설정한다. 예: 원래 DAY4 디렉터리가 없는 경우 `ln -s /new/location/DAY4 /home/sgwon/MD/data/field_test/DAY4`. 존재하는 원본 디렉터리에 실행하지 않는다. 이후 detail은 실제 파일 SHA와 entry를 검사한다.
2. 새 위치에서 새 분석을 하려면 GUI `데이터 폴더 연결`로 manifest를 다시 만들고 profile을 명시적으로 불러온다. cache 이동은 새 RunSpec의 `cache_directory` 또는 CLI `--job ... --cache NEW_CACHE`로 지정한다. 저장 결과의 manifest/index/job을 손으로 고쳐 봉인을 무효화하지 않는다.
3. RAW/cache 경로만 바뀌면 기존 결과와 별도의 새 WaveformLinks JSON을 만든 뒤 GUI `RAW/cache binding 연결` 또는 CLI `detail --waveforms NEW_JSON`으로 전달한다. source/entry/checksum 검증이 일치해야 available로 표시한다. 외부 RAW 연결은 후보/배경 결과를 재계산하지 않는다.

원본이 전혀 없을 때 열 수 있는 것은 저장된 후보 값·config·통계·그림까지다. 없는 source scalar 상세·파형을 복원했다고 표시하지 않는다.
