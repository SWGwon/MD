# DAY4 사용자 흐름

v0.2.0의 조성·거리·선원 등록과 비교는 [필드 측정 사용법](FIELD_CAMPAIGN_KO.md)을 참고한다. 기존 결과를 재열 때는 당시 설정을 보존하고, GUI에서 새 실행을 시작할 때만 현재 설치 코드로 새 작업을 만든다.

v0.1.1부터 **분석 그래프** 탭에서 11종의 진단 그림을 직접 생성하고 저장할 수 있다. 처음 분석한다면 [그래프 설명과 권장 확인 순서](ANALYSIS_PLOTS_KO.md)를 함께 읽는다.

먼저 [설치](INSTALL_KO.md)를 완료한다. 이 문서는 실제 관측 DAY4의 탐색 분석을 설명한다. fixture threshold나 simulation 값을 실제 입력으로 자동 대체하지 않는다.

## 1. DAY4 불러오기 → metadata·채널·DQ 확인

이미 완료한 전체 결과를 열면 58파일/207,215후보를 바로 확인할 수 있다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
./run_gui.sh
```

처음부터 작은 범위를 실행할 때는 다음 명령으로 고정된 실제 DAY4 설정을 연다.

```bash
./run_gui.sh --job /home/sgwon/MD/results/ibd/gui/S07/inputs_verified/job_part01.json --output /home/sgwon/MD/results/ibd/gui/S08/user_gui
```

`데이터·설정 → 데이터 폴더 연결`에서 `/home/sgwon/MD/data/field_test/DAY4`를 선택한다. 폴더의 `*_prod.root`를 조사한다. 선택한 모든 part가 분석 범위가 되므로 `분석 part 범위`를 눌러 우선 `1`을 입력한다. metadata 재조사 후에도 명시적으로 불러온 cut 설정은 유지된다. `실행 설정 불러오기`는 feature/background/seed/part 등을 포함한 RunSpec JSON을 읽는다. `Profile 불러오기`는 AnalysisConfig JSON만 읽는다.

DAY4 확인값: 58파일, 31,336,798 entry, 57번 part 경계 TTT 재시작, elapsed 합 208,743.099596752 s. `phys_tree;2`와 file SHA, entry 범위, GTI, KST anchor 정밀도를 확인한다. Main은 ch0/1, veto는 **ch2 OR ch3**다. ChannelMask는 기록 유무이며 hit 유무가 아니다. ch2-only와 ch3-only는 각각 tag할 수 있다. `데이터 품질`의 관측 ch2/3와 진단 record를 살핀다. 무신호, unknown, 포화 rail proxy, main QA와 veto tag는 구분한다. 모든 source record에서 main cut 이전에 veto history를 구성한다.

## 2. 단위·교정 상태 → OR veto와 profile

`교정·cut`과 상단의 **결과 config / 편집 config**를 확인한다. 편집해도 이미 표시 중인 결과는 바뀌지 않는다. 저장/복제로 다른 설정을 만들고 새 실행에 적용한다.

검증된 탐색 설정은 [configs/day4_recorded_peak_or_exploratory.json](../configs/day4_recorded_peak_or_exploratory.json), background는 [configs/day4_background.json](../configs/day4_background.json)이다. 실제 DAY4 S07 계산과 동일한 config이며, 물리 효율이 검증된 threshold를 의미하지 않는다.

|항목|검증된 탐색 설정|
|---|---|
|prompt / delayed|[2,000,60,000) / [10,000,100,000) ADC_sample|
|dt|[5,000,200,000) ns|
|veto|recorded_peak_or, ch2/3 각각 peak ≥30 ADC, OR|
|시간 veto|pre 20,000 ns / post 200,000 ns; 관측 interval 합집합|
|multiplicity|main-like [2,000,100,000) ADC_sample; prompt 전/delayed 후 각 200,000 ns; extra 0|
|최종 후보|isolated, shared-event reject|
|control|shift 1/2/5/10 ms, 60 s block, bootstrap 2,000회, seed 404|

30 ADC는 고정된 **탐색 benchmark**로 noise scan/검출 효율 인증값이 아니다. 새 threshold는 사용자가 근거와 함께 입력하고 별도 profile/config로 저장한다. 미입력/잘못된 설정이면 실행을 막는다. 과거 수를 맞추기 위한 cut 조정은 하지 않는다.

schema3의 Charge는 peak 기준 [-20,+40) ns signed ADC_sample이고 ShortCharge는 alias이므로 scalar PSD는 unavailable이다. PulseStart_T0는 peak index이며 onset/절대시각이 아니다. TTT 환산 8 ns/count와 observable resolution 16 ns를 혼동하지 않는다.

ADC_sample는 교정 에너지가 아니다. 명목 NPE도 검증된 MeV가 아니다. DAY4에는 검증된 MeV calibration이 없어 `uncalibrated`를 유지한다. MeV 선택에는 채널·source·유효 범위·ADC 단위·적분창·gain context가 맞는 calibration JSON과 SHA를 config/RunSpec에 명시해야 한다. [계약의 calibration 항목](contracts.md)을 따른다. 맞지 않는 calibration을 축 이름만 바꾸거나 fixture 교정으로 대체하지 않는다.

`legacy_inband_veto`는 과거 시간대 내부 peak 정책이며 scalar의 global peak로 복원할 수 없다. provenance가 맞는 실제 tag cache와 명시적 compatibility 설정이 필요하다. 새 recorded_peak_or/isolated 결과에 과거 tag 7,465,631 / F 235,987 / R 231,903 / A 160,316.2를 강요하지 않는다. 과거 R/off source pair 행이 없어 S07에서 직접 대조하지 못한 범위는 [S07 보고서](validation/S07_report_KO.md)를 따른다.

## 3. Preview → 전체 분석

`분석 part 범위`를 `1`로 두고 `Preview 실행`을 누른다. Preview는 선택한 part **전체 event와 내부 context**를 사용한다. event를 임의로 솎지 않는다. part/GTI 경계를 넘어 pair를 연결하지 않는다. 종료 후 상단에 preview 범위와 결과 hash가 표시된다.

같은 part 1로 `선택 범위 실행`을 누르면 해당 범위의 full 결과를 만든다. **`선택 범위 실행`의 full 실행은 현재 선택한 part 전체**다. DAY4 전체는 범위를 `1,2,...,58`로 바꾸거나 `job_all58.json`을 `실행 설정 불러오기`로 읽은 뒤 실행한다. 기존 출력 폴더가 있으면 GUI는 새 이름을 사용하며 job 화면에 실제 경로를 표시한다. 검증된 전체 결과를 읽는 경우 이 재계산 단계는 생략하고 `작업·결과 → 결과 재열기`에서 S07 full 또는 S08 export를 연다.

CLI preview를 직접 구성할 때는 다음처럼 입력을 모두 명시한다. manifest는 검증된 full 결과의 것을 재사용한다. 이 예시는 RAW binding 없이 실행하므로 파형은 missing으로 유지된다.

```bash
.venv-s08/bin/ibd-analysis run --manifest /home/sgwon/MD/results/ibd/gui/S07/all58_cli_verified/manifest.json --config configs/day4_recorded_peak_or_exploratory.json --background configs/day4_background.json --parts 1 --preview --cache cache/S07/cold100000_verified --output /home/sgwon/MD/results/ibd/gui/S08/user_preview
```

실행 상태는 `작업·결과`에서 본다. 취소는 checkpoint를 남기고 재개는 동일 dependency만 허용한다. config 변경/stale cache/손상된 입력은 오류로 표시한다. 분석에 실패한 `.work`를 완료 결과처럼 열지 않는다.

## 4. 후보·배경 대조 → 개별 사건·가능한 파형

`Coincidence·배경`에서 cutflow, elapsed, analysis exposure, opportunity와 control의 상태를 읽는다. 후보 표는 S03 accepted forward다. S04 matched forward는 추가 block 경계 때문에 전체 DAY4에서 207,213으로 2개 적다. 동일한 수를 강제로 만들지 않는다.

Off-time alpha는 block의 singles rate product와 source/shift 양끝의 기하학적 pair opportunity로 계산된다. multiplicity/기록 acceptance 및 시간변동 모형은 아직 미검증이다. joint block bootstrap의 통계 오차에는 사건 재사용·shift 공분산과 alpha 재추정이 들어가지만, 전체 model systematic을 측정한 것은 아니다. DAQ live time은 unknown이고 분석 exposure를 DAQ live time 또는 검출 효율로 해석하지 않는다. Correlated excess는 순수 IBD 수/검출 유의도가 아니다.

`후보표`는 pair/source ID로 검색하고 정렬할 수 있다. 한 행을 선택하고 더블클릭하거나 `사건 상세`로 이동한다. 정수 entry와 source SHA로 원본 scalar를 조회한다. EventID만으로 다른 part의 사건을 찾지 않는다. 파형은 해당 source/entry와 checksum 및 scalar 대응이 확인된 RAW/NPZ binding이 있을 때만 표시한다. 미연결 사건은 missing을 표시하며 결과 표 열람은 정상이다.

`데이터·설정 → RAW/cache binding 연결`은 [WaveformLinks 계약](contracts.md)에 맞는 JSON을 읽는다. 현재 실제 입력 예시는 `/home/sgwon/MD/results/ibd/gui/S06/inputs_release/waveforms.json`이다. 일부 historical cache 진단 사건만 연결되며 전 DAY4 RAW를 확보한 것이 아니다. CLI 상세도 가능하다.

```bash
.venv-s08/bin/ibd-analysis detail /home/sgwon/MD/results/ibd/gui/S08/day4_export --pair-id '후보표에서_복사한_전체_pair_id'
```

## 5. Export → 새 실행에서 다시 열기

`작업·결과 → 표시 결과 전체 Export`에서 **존재하지 않는 새 폴더 이름**을 입력한다. 현재 검색 결과/편집 config가 아닌 표시 중인 저장 결과의 전체 후보를 내보낸다. worker가 복사·그림 생성·전체 CSV 대조를 끝내면 보고서 경로가 표시된다. 완료 폴더의 `report.html`을 브라우저로 열거나 `report.md`를 읽는다. 계산 중에는 export를 시작하지 않는다.

```bash
.venv-s08/bin/ibd-analysis export /home/sgwon/MD/results/ibd/gui/S07/all58_cli_verified --output /home/sgwon/MD/results/ibd/gui/S08/user_export
.venv-s08/bin/ibd-analysis verify-export /home/sgwon/MD/results/ibd/gui/S08/user_export
.venv-s08/bin/ibd-analysis open /home/sgwon/MD/results/ibd/gui/S08/user_export
./run_gui.sh /home/sgwon/MD/results/ibd/gui/S08/user_export
```

이미 생성한 검증 묶음은 `/home/sgwon/MD/results/ibd/gui/S08/day4_export`다. full 후보/진단/control을 보존하므로 약 1 GB 이상의 여유 공간이 필요하다. [Export 형식](EXPORT_FORMAT_KO.md)에 정확한 단위·null·재연결 방법을 설명한다.

실제 XCB 테스트는 QTest로 창/버튼/탭/표를 조작하고 파일 선택 응답을 고정했다. 사람이 직접 native dialog를 탐색하는 동작, 다중 모니터/HiDPI, 다른 OS는 추가 확인 사항이다. offscreen 테스트 범위와 혼합하지 않는다.
