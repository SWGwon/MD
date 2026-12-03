# IBD 로컬 GUI · CLI v0.4.0

트럭 ROOT 파형에서 전하·PSD, prompt–delayed **탐색 후보**, 배경 대조를 분석하고
사건 상세·파형·결과 보고서를 확인하는 로컬 프로그램이다.

**GUI는 데이터 선택 화면에서 시작한다.** 파일명이나 주차 위치에 관계없이 폴더 또는 여러 ROOT 파일을
선택하고, 분석 가능한 파일을 확인한 뒤 실행한다. 이전 결과의 설정이나 특정 선원 기준을 자동 적용하지 않는다.
[새 데이터 GUI 사용법](docs/GUI_NEW_DATA_KO.md)을 먼저 참고한다.

**트럭 0.6GdLS 파형 분석을 공통 파이프라인에 통합했다.** 새 입력은 `ibd-analysis truck-prepare`,
분석은 기존 `run`, 그림·보고서는 기존 `export`로 실행한다. 파형 기반 charge = √(Q0_220 Q1_220),
PSD, 선원 기준 prompt/delayed 선택, 시간 이동 배경, L 컷 전후 2D와 시간차 분포를 같은 경로에서 처리한다.
[트럭 실행·선택 정의·인계 문서](docs/TRUCK_PIPELINE_KO.md)를 먼저 참고한다.
기존 DAY4 scalar 결과와 프로필은 재열기·재현용으로 유지한다. 아래 DAY4 설명의 scalar PSD unavailable은
트럭 파형 프로필에는 해당하지 않는다.

## 바로 실행

**필드 측정** 탭에 검출기 Gd/DIN 조성·위치·run 등록, 교정 적용 조건 검사, 거리별 후보율 비교, ROOT 선원 파형 PSD 도구를 추가했다. [필드 측정 사용법](docs/FIELD_CAMPAIGN_KO.md)과 [v0.2.0 검증](docs/validation/campaign_v0_2_0/report_KO.md)을 참고한다. 기존 중앙 선원 4개 run의 프로젝트는 `configs/campaigns/container_a.json`에 준비되어 있다. 새 조성의 교정 fit·PSD 효율·절대 IBD 신호율 분석은 아직 별도 검증이 필요하다.

현재 workspace의 `.venv-s08`은 이 소스 디렉토리의 editable 설치를 사용한다. 실행 중인 GUI는 다시 열어야 변경이 적용된다.

**분석 그래프** 탭에서 시간차, prompt/delayed 스펙트럼, 2차원 분포, 우연배경 비교·차이, 시간 안정성, veto, cutflow 등 16종을 제공한다. **16번은 시간창만 만족하는 모든 pair의 ADC 2차원 분포**로, 전하·품질·veto·고립 조건을 적용하기 전의 모양을 확인한다. 04번의 최종 후보 분포와 비교할 수 있으며, 두 ADC 그림은 x·y축 0–100,000 및 기본 로그 색상축을 사용한다. 에너지 대조 3종과 16번은 결과에 연결된 검증된 feature 캐시가 필요하다. 각 그림의 한국어 설명, 구간 수 변경, 로그 표시, 확대·이동, PNG/PDF/CSV/JSON 저장을 제공한다. [그래프 사용법과 읽는 순서](docs/ANALYSIS_PLOTS_KO.md), [참고 프로젝트 비교·반영 내역](docs/inspection/ibd_testing_code_comparison_KO.md)을 참고한다. 기존 결과를 열면 되며 후보 분석을 다시 실행할 필요는 없다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
./run_gui.sh
```

`run_gui.sh`가 설치 환경과 Qt 라이브러리를 설정하고 빈 데이터 선택 화면을 연다.
데이터를 미리 지정하려면 `./run_gui.sh /데이터/폴더`, 저장한 결과를 열려면
`./run_gui.sh --result /결과/폴더`를 사용한다. 여러 폴더는
`./run_gui.sh --data /데이터/A /데이터/B`로 지정한다. 실행 옵션은 `./run_gui.sh --help`로 확인한다. 처음 설치하는 경우 [설치와 실행](docs/INSTALL_KO.md)을 먼저 읽는다. 지원 범위는 **Python 3.12.x / Linux x86_64**이며 `requirements.lock` 기반 별도 환경에 wheel로 설치한다.

[DAY4 사용자 흐름](docs/USER_GUIDE_KO.md): **DAY4 연결 → metadata·DQ → 단위·교정 → OR profile → preview → 전체 실행 → 후보·배경 → 사건 상세·파형 → export → 재열기** 순서와 입력/출력 경로를 설명한다. [Export 형식](docs/EXPORT_FORMAT_KO.md)은 ID·정수 시간·null·단위·경로 재연결을 설명한다.

## 과거 DAY4 결과와 명령

|항목|경로/값|
|---|---|
|원본 DAY4|`/home/sgwon/MD/data/field_test/DAY4` (읽기 전용 취급)|
|S07 전체 분석|`/home/sgwon/MD/results/ibd/gui/S07/all58_cli_verified`|
|S08 재열기 가능한 export|`/home/sgwon/MD/results/ibd/gui/S08/day4_export`|
|보고서|[HTML](/home/sgwon/MD/results/ibd/gui/S08/day4_export/report.html) · [Markdown](/home/sgwon/MD/results/ibd/gui/S08/day4_export/report.md)|
|검증 config|[recorded_peak_or / isolated](configs/day4_recorded_peak_or_exploratory.json) · [background](configs/day4_background.json)|
|범위|58파일 · 31,336,798 entry · 57번 part reset|
|결과|후보 207,215 · elapsed 208,743.099596752 s · analysis exposure 207,007.017677440 s|

기존 S07 RunSpec은 당시 코드가 고정된 기록이다. 새 CLI 분석은 아래처럼 manifest와 profile로 새 작업을 만든다. 과거 결과 재열기는 그대로 지원하며, 예전 checkpoint의 코드 일치 검사는 유지한다.

```bash
.venv-s08/bin/ibd-analysis run --manifest /home/sgwon/MD/results/ibd/gui/S08/day4_export/manifest.json --config configs/day4_recorded_peak_or_exploratory.json --background configs/day4_background.json --parts 1 --output /home/sgwon/MD/results/ibd/gui/S08/user_part01
.venv-s08/bin/ibd-analysis open /home/sgwon/MD/results/ibd/gui/S08/day4_export
.venv-s08/bin/ibd-analysis verify-export /home/sgwon/MD/results/ibd/gui/S08/day4_export
```

과거 job 파일은 당시 코드가 고정되어 있으므로 새 분석은 manifest와 config로 준비한다. 기존 full 결과를 읽을 때 대용량 분석을 다시 돌릴 필요는 없다. GUI와 CLI는 같은 backend/RunSpec을 사용하며 CSV/Parquet, manifest/config, cutflow, control·노출·불확도, PNG/PDF 8종, HTML/Markdown 보고서를 내보낸다. 결과 폴더 자체를 새 GUI/CLI에서 열 수 있다.

## 물리적 의미와 제한

- Pair 선택은 실험에서 사용한 isolation 원칙에 근거한다. [Daya Bay·Nucifer 문헌과 현재 구현의 대응](docs/research/PAIR_SELECTION_METHOD_KO.md)에 시간창·추가 사건 모집단의 차이를 정리했다. 현재 DAY4 설정의 물리 효율까지 검증됐다는 뜻은 아니다.
- Main ch0/1, veto **ch2 OR ch3**. 기록된 모든 source에서 main cut 전에 observed veto history를 만든다. `recorded_peak_or`와 과거 `legacy_inband_veto`는 별개다.
- Threshold는 명시적 탐색 설정이다. ADC_sample / 명목 NPE / 교정 MeV를 구분하며 DAY4 MeV는 **uncalibrated**다. schema3 scalar PSD는 unavailable이다.
- RAW 미연결 사건의 파형은 missing이다. 일부 검증된 historical cache만 있으며 전체 파형을 확보한 것이 아니다.
- **DAQ live time unknown**, observed muon history 불완전, pair acceptance/excess 물리 모형 미검증 상태를 GUI·export·보고서에 보존한다. Correlated excess를 순수 IBD 수/검출 유의도/절대 IBD rate로 해석하지 않는다.
- S07은 시간·veto·pair·통계 독립 검증을 수행했다. S08은 별도 lock 설치, 실제 part 1 GUI/CLI 흐름, full 결과 재열기와 export 전체 행 대조를 수행했다. [S08 검증 보고서](docs/validation/S08_report.md)와 [S08 인계](docs/handoff/S08.md)에 실제 실행/미실행 범위가 있다.
- 지원하지 않는 metadata/calibration, 손상된 입력/cache, stale checkpoint는 오류다. 원본 경로가 바뀌어도 저장 표·통계 열람은 가능하며 상세 조회 재연결은 사용자 문서를 따른다. 다른 OS, 수동 native dialog/HiDPI/다중 모니터 사용성은 추가 확인 대상이다.

## 개발 기록

[개발 계획](IBD_GUI_DEVELOPMENT_PLAN_KO.md)과 [세션 작업 계획](CODEX_SESSION_TASKS_KO.md)은 **계획 당시의 기록**이다. 과거의 계획/미구현 표현을 현재 기능 설명으로 사용하지 않는다. 현재 사용법은 이 README와 위 설치·사용 문서가 기준이다. 계약은 [contracts](docs/contracts.md), 변경 근거는 [decisions](docs/decisions.md), S00–S08 실행 증거는 [handoff](docs/handoff/)와 [validation](docs/validation/)에 있다. [S09 MC 연구](docs/research/S09_report_KO.md)는 조건부 truth 분석과 데이터 대조까지 부분 완료했으며 실제 DAY4 ADC 선택·veto·절대 IBD 효율은 미검증이다.
