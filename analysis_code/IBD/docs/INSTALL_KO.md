# 설치와 실행 (v0.4.0)

지원 범위는 **CPython 3.12.x, Linux x86_64**다. 이 workspace에서는 Ubuntu 24.04 계열 / Python 3.12.3 / XCB에서 검증했다. Python 3.13, Windows, macOS는 검증하지 않았다. C++ ROOT/PyROOT 없이 Uproot로 ROOT를 읽는다. 기존 `.venv`는 개발 환경이며 아래 설치로 변경하지 않는다.

## 별도 환경에 lock 설치

프로젝트 루트에서 실행한다. `.venv-s08`이 이미 있으면 아래 생성·설치를 반복하지 않고 실행 단계로 간다. 다른 새 환경을 만들려면 모든 `.venv-s08` 경로를 동일한 새 이름으로 바꾼다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
python3.12 --version
python3.12 -m venv .venv-s08
.venv-s08/bin/python -m pip install -r requirements.lock
.venv-s08/bin/python -m pip wheel --no-deps --no-build-isolation . --wheel-dir dist
.venv-s08/bin/python -m pip install --no-deps dist/ibd_analysis-0.4.0-py3-none-any.whl
.venv-s08/bin/python -m pip check
.venv-s08/bin/ibd-analysis --version
.venv-s08/bin/ibd-gui --help
```

실제 검증에서는 같은 3.12.3을 가리키는 `python3 -m venv .venv-s08`으로 생성했다. wheel은 editable 설치가 아니므로 소스 수정 후에는 wheel을 다시 만들고 `pip install --no-deps --force-reinstall <wheel>`해야 한다. wheel SHA와 설치 package 경로는 [S08 검증 보고서](validation/S08_report.md)에 기록한다. `--no-build-isolation`은 lock으로 설치한 setuptools/wheel을 사용한다. build/runtime 의존성을 임의 최신 버전으로 추가하지 않는다.

`requirements.lock`은 runtime, test, build 의존성 전체 버전을 고정한다. 주요 의존성은 PySide6/pyqtgraph(GUI), Uproot/Awkward(ROOT), NumPy/SciPy(배열/수치), PyArrow(Parquet), Pydantic(계약), Matplotlib(PNG/PDF), pytest/ruff(검증)다. OS 라이브러리는 Python lock에 포함되지 않는다. 최초 설치에는 해당 wheel을 받을 수 있는 pip index/로컬 wheel cache가 필요하다.

v0.1.1의 그래프 기능은 기존 `.venv-s08`에 설치되어 있다. 실행 중인 GUI를 종료하고 다시 열면 적용된다. [업데이트 검증](validation/plots_v0_1_1_report_KO.md)과 [그래프 사용법](ANALYSIS_PLOTS_KO.md)을 참고한다. S08 문서의 v0.1.0 실행 기록은 과거 검증 당시의 값이다.

v0.2.0의 필드 측정 기능은 [사용법](FIELD_CAMPAIGN_KO.md)과 [검증·설치 SHA](validation/campaign_v0_2_0/report_KO.md)를 참고한다. 프로젝트를 명시적으로 열려면 `./run_gui.sh --campaign configs/campaigns/next_field_template.json`을 사용한다.

v0.4.0에서 `./run_gui.sh`는 빈 데이터 선택 화면으로 시작한다. 폴더 선택만으로 새 트럭 분석을 준비하고 실행할 수 있다. [새 데이터 GUI 사용법](GUI_NEW_DATA_KO.md)을 참고한다. 현재 workspace는 `.venv-s08`에 editable 설치되어 소스 수정이 적용된다.

**버전 변경 후 새 CLI 분석:** 과거 `--job`은 당시 코드가 고정되어 새 버전에서 실행을 거부할 수 있다. 아래 S07 job 실행 예시는 당시 기록이며, 새 실행은 `--manifest`, `--config`, `--parts`로 새 RunSpec을 만든다. 기존 결과 재열기와 과거 checkpoint의 코드 검사는 유지한다.

## Qt 데스크톱 런타임

실행 스크립트가 설치된 `.venv-s08`과 이 PC의 Qt 라이브러리 경로를 자동으로 사용한다. 가상환경을 직접 활성화하거나 긴 환경변수를 입력할 필요가 없다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
./run_gui.sh
```

인자를 생략하면 새 데이터 선택 화면을 연다. 데이터는 `./run_gui.sh /데이터/폴더` 또는
`./run_gui.sh --data /데이터/A /데이터/B`로 지정한다. 저장 결과는 `./run_gui.sh --result /결과/폴더`로 연다.
`job.json`과 `result.json`이 있는 결과 폴더를 위치 인자로 주는 이전 사용법도 유지한다. 기존 `--job`, `--result`, `--offscreen` 등의 옵션도 그대로 전달할 수 있고 `./run_gui.sh --help`로 확인한다. 다른 작업 폴더에서도 스크립트의 절대 경로로 실행할 수 있으며, 사용자가 입력한 상대 경로는 호출한 폴더를 기준으로 해석한다.

XCB 디스플레이와 Qt가 요구하는 X11/OpenGL 런타임은 필요하다. 스크립트는 S06에서 확보한 로컬 런타임이 있으면 기존 `LD_LIBRARY_PATH` 앞에 추가하고, 없으면 시스템 라이브러리를 사용한다. 로컬 라이브러리는 Ubuntu `libxcb-cursor0=0.1.4-1build1`이며 [S06 인계](handoff/S06.md)에 출처가 있다. 디스플레이 없는 테스트는 `./run_gui.sh /결과/폴더 --offscreen`을 사용한다. offscreen은 실제 사용자 화면 검증을 대신하지 않는다.

## CLI와 입력·출력

검증된 config, 전체 manifest, feature/background/RAW binding, backend SHA가 고정된 RunSpec으로 part 1을 분석한다. `--output`은 아직 없는 새 폴더여야 한다. 이미 검증한 S08 결과를 덮어쓰지 않도록 아래 예시는 별도 `user_part01`을 사용한다.

```bash
cd /home/sgwon/MD/analysis_code/IBD
.venv-s08/bin/ibd-analysis run --job /home/sgwon/MD/results/ibd/gui/S07/inputs_verified/job_part01.json --output /home/sgwon/MD/results/ibd/gui/S08/user_part01
.venv-s08/bin/ibd-analysis open /home/sgwon/MD/results/ibd/gui/S08/user_part01
```

58개 part 전체 실행 명령은 다음과 같다. 이미 완료한 DAY4 결과는 재열면 되며 불필요하게 다시 실행할 필요가 없다. 동일한 유효 S07 cache는 재사용된다.

```bash
.venv-s08/bin/ibd-analysis run --job /home/sgwon/MD/results/ibd/gui/S07/inputs_verified/job_all58.json --output /home/sgwon/MD/results/ibd/gui/S08/user_all58
```

실제 원본은 `/home/sgwon/MD/data/field_test/DAY4/*_prod.root`, 기존 유효 cache는 `cache/S07/cold100000_verified`, 저장 결과는 `/home/sgwon/MD/results/ibd/gui/S07/all58_cli_verified`다. `--job`은 정확한 snapshot이며 cut/part 등 다른 분석 입력과 혼합할 수 없다. chunk/cache 위치만 명시적으로 바꿀 수 있다. 입력을 바꾸려면 [사용 설명](USER_GUIDE_KO.md)의 manifest/config 방식 또는 GUI 설정을 쓴다. 원본과 결과 경로는 분리한다.

`Ctrl+C`는 worker에 취소를 요청한다. 미완료 데이터는 `OUTPUT.work`, 완료 결과는 `OUTPUT`다. 재개는 `ibd-analysis resume OUTPUT`. config·backend·입력 SHA가 달라진 checkpoint는 재개할 수 없다. GUI 종료는 worker를 정리한다. export 중 강제 종료는 최종 묶음을 공개하지 않으며 `.ibd-export-*` 임시 폴더가 남을 수 있다. 해당 worker가 종료한 것을 확인한 뒤 그 임시 폴더만 삭제하고 **새 출력 이름**으로 재실행한다.
