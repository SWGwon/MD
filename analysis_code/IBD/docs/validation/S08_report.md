# S08 설치·export·로컬 GUI 검증 보고서

**판정: S08 로컬 GUI v0.1.0 완료. 필수 구현 검증 실패 0. S09 미착수.**

S07 gate의 완료 문구를 그대로 근거로 삼지 않고 gate에 연결된 증거/인계 checksum, 실제 full 결과, 현재 backend를 확인했다. S07 중요 미해결 구현 실패는 0이었다. S07의 물리적 미검증 범위는 완료된 것으로 바꾸지 않았다. S08에서는 물리 선택/통계를 수정하거나 58part 분석을 처음부터 반복하지 않고 기존 full 결과와 유효 cache를 재사용했다.

## 식별 정보와 변경 범위

|항목|식별 정보|
|---|---|
|workspace|`/home/sgwon/MD/analysis_code/IBD`|
|설치 환경|`.venv-s08`, CPython 3.12.3, Linux x86_64, non-editable wheel|
|lock SHA256|`847c530e18773d4b028305eb8ab8bf498ee9c94fe166a9484534fbf447e90cf5`|
|wheel|`/home/sgwon/MD/results/ibd_gui/S08/wheels/ibd_analysis-0.1.0-py3-none-any.whl`|
|wheel SHA256|`96efc4d8390ab2339fded43e6d98fd564174d6dde0ab60884fd91358ca5cf021`|
|S07 backend revision|`7d9bfd9528cf7c280daec1e7ee0b5f35821244b90cf898294886abf157765a63`|
|full execution ID|`6df59f81e10a4d25c931c1a04a3f4f5fee6264d668e5d5975b9274d176ef64d6`|
|manifest hash|`3213ff94f3552c5bb05b02cc04a46ca2e7ae2ced1ca978f1dfd23ddf955f8644`|
|config hash|`c5e3e322c1011ee7490552dbae41251b40cfd91b94def982c3a4380db9f44d33`|
|candidate Parquet SHA|`bc76a6fbf42238f4a48a7dde141bb36b4f74e089d9c9cd07f2ec460a255f8adb`|
|원본 index.json SHA|`7a79219acf786622d345a238a19f0d02ff8da14d942436b464f8637a89af4f74`|
|export catalog checksum|`2ce9a2a0c28eafb68a6f8b8a92a84d641e23178785b97f908008d2e7e82bfe83`|

`reporting/{bundle,csvio,plots,__init__}.py`를 추가했다. `cli.py`는 export/verify-export 명령, `gui/runtime.py`·`gui/window.py`는 worker export 연결, `gui/__main__.py`·`pyproject.toml`은 ibd-gui entrypoint와 명시적 fixture 선택/휴대 가능한 기본 출력만 변경했다. 소유권 인수 근거는 [decisions](../decisions.md)의 S08 항목이다. README·설치·사용·export 문서와 실제 검증 config 사본을 추가/갱신했다. 계획 문서 자체는 역사적 기록으로 보존하고 README에서 현재 문서와 구분했다.

기존 파일 638개 SHA 대조에서 변경은 위 7개 기존 파일(README, decisions, pyproject, CLI, GUI 3개)로 한정됐다. 원본 데이터/이전 분석/simulation과 S07 backend 47개 파일은 unchanged다. 설치된 Python 소스 63개도 workspace와 byte exact다. 증거: [초기 snapshot](S08_initial_snapshot.json), [package 대조](S08_package_verified.json), [DAY4 최종 대조](S08_day4_verified.json).

## 실제 실행과 결과

아래 수치 검사는 tolerance **0 / exact**다. 파일 무결성은 SHA256, CSV는 전체 행·전체 필드의 typed Arrow equality다. 그림은 저장 수치에 따른 bin count를 비교하며 이미지 pixel과 GUI 축 렌더링의 동일성을 주장하지 않는다.

|항목|예상|관측|판정/증거|
|---|---|---|---|
|별도 lock 환경|기존 `.venv` 유지, lock 38개 package 일치|Python 3.12.3 새 venv, 38/38 exact, pip check 정상|PASS [설치/미디어 확인](S08_media_install_verified.json)|
|wheel/entrypoint|site-packages에서 실행, 다른 cwd 허용|63 소스 exact, `/tmp`에서 ibd-gui 창 확인·정상 종료 0|PASS [entrypoint](S08_entrypoint.json)|
|S07 gate|필수 미해결 0, evidence/doc SHA 일치|일치, backend 47개 unchanged|PASS [초기 snapshot](S08_initial_snapshot.json)|
|실제 DAY4 폴더 연결|58파일/31,336,798 entry/elapsed_ns 208743099596752|같음|PASS [XCB](S08_gui_xcb/evidence.json)|
|part 1 preview/full|S07과 3,694후보 및 동일 science|GUI preview/full, CLI full, RAW 없는 CLI preview, GUI export 모두 exact|PASS [DAY4 대조](S08_day4_verified.json)|
|전체 묶음 후보|207,215 / ID 중복 0 / dt 정수 차분|같음, 모든 CSV field 역변환 exact|PASS [full export log](S08_full_export_final.log)|
|봉인된 full 결과 복사|원래 파일 byte exact|941개 original sealed 파일 exact|PASS [DAY4 대조](S08_day4_verified.json)|
|export checksum/링크|추가 파일까지 일치|968개 파일 검증, MD/HTML 상대 링크 유효|PASS [full export log](S08_full_export_final.log)|
|GUI/export dt|GUI 80 bin counts/centers 일치|exact, 양쪽 역할 전하·2D·part count 합 각각 207,215|PASS [DAY4 대조](S08_day4_verified.json)|
|veto 조건부 pair 수|417999→312652→254765→254765|동일|PASS, 이전 QA·범위·dt 고정; 효율 아님|
|control accepted histogram|F 207213, R 202105, tagged 71284, post 14657|동일|PASS|
|shift 1/2/5/10 ms|158149 /157372 /157547 /157764|동일|PASS|
|elapsed / analysis exposure|208743.099596752 /207007.017677440 s|동일 저장 float, export 변경 0|PASS|
|alpha/excess/variance|0.2521082264461511 /48175.06329452159 /248694.6301213321|동일|PASS, 물리 status unvalidated 유지|
|상태|DAQ null/unknown, MeV uncalibrated, PSD unavailable, acceptance unvalidated|GUI/summary/report에 유지|PASS|
|부분 cache 파형|source binding 검증된 진단 파형만 available|XCB 진단 3건 available, ch0–3 화면 확인|PASS [파형 smoke](S08_waveform_xcb/smoke.json), [화면](S08_waveform_xcb/four_channel_waveform.png)|
|RAW 없음|선택 source와 detail 일치, 파형 missing|실제 part 1 양쪽 source ID 일치, 양쪽 missing|PASS [DAY4 대조](S08_day4_verified.json)|
|검색/draft 후 export|필터 1행이어도 저장 전체 3,694행/config|같음; 미저장 profile 이름 배제|PASS [XCB](S08_gui_xcb/evidence.json)|
|새 GUI/CLI full 재열기|후보/config/cutflow/exposure/background 완전 복원|XCB·offscreen GUI snapshot 및 CLI 일치|PASS [CLI](S08_cli_reopen.json), [XCB full](S08_gui_xcb_full/evidence.json), [offscreen](S08_gui_offscreen/evidence.json)|
|worker 정리|남은 child 0|XCB part/full 및 offscreen 모두 0|PASS, 별도 console 창 close exit 0|
|없는 원본/cache|저장 후보 정상, notice, 존재하지 않는 상세를 생성하지 않음|fixture source/cache 삭제 후 open/verify 정상|PASS [tests](S08_final_regression.xml)|
|CSV 한계 정수/null|u64 max/i64 양끝/2^53+1/null/escape 보존|exact; CSV 변조 검출|PASS|
|빈 후보/손상/부분 결과|0행 정상, corrupt CSV 거절, 실패 최종 공개 금지|기대대로, simulated plot/disk failure 임시 정리|PASS|
|PNG/PDF|실제 데이터 그림 8종 각 1파일|PNG 8 decode, PDF 8개 각각 1page, charge PDF raster 재확인|PASS [미디어](S08_media_install_verified.json), [PDF](S08_pdf_charge.png)|
|HTML|표·그림·파일 링크 유효|4 tables, 8 images, 25 links; Firefox headless 표 렌더 확인|PASS [브라우저](S08_firefox_report.json), [화면](S08_firefox_report.png)|
|회귀/정적 검사|fail 0|**467 passed** / ruff 정상|PASS [pytest](S08_final_regression.xml), [ruff](S08_final_lint.log)|
|S08 새 58part physics 재계산|변경 영향 없으면 재사용|미실행, 검증된 S07 full 재사용|의도적 미실행; full 재열기/export는 실행|
|사람 수동/native dialog/HiDPI/다른 OS|별도 확인|미실행|미실행, 완료 주장에 포함하지 않음|

통계 alpha 불확도 `8.06418045131313e-7`는 저장된 block-bootstrap 통계 범위이며 total/model systematic은 null이다. 207,215 S03 후보와 207,213 matched F의 두 경계 사건 차이를 보존했다. threshold는 S07 탐색 profile 그대로다. 검증 상태 PASS는 구현/보존/재열기 검사 판정이며 acceptance 또는 excess 물리 모형의 인증이 아니다.

## 실제 명령

모든 상대 경로는 workspace 기준이다. 실행 명령에서 설치 경로·결과 경로를 임의 생략하지 않았다.

```bash
python3 -m venv .venv-s08
.venv-s08/bin/python -m pip install -r requirements.lock
.venv-s08/bin/python -m pip wheel --no-deps --no-build-isolation . --wheel-dir /home/sgwon/MD/results/ibd_gui/S08/wheels
.venv-s08/bin/python -m pip install --no-deps /home/sgwon/MD/results/ibd_gui/S08/wheels/ibd_analysis-0.1.0-py3-none-any.whl
# reporting 최종 수정 후 같은 build 명령과 다음 재설치를 실행했다.
.venv-s08/bin/python -m pip install --no-deps --force-reinstall /home/sgwon/MD/results/ibd_gui/S08/wheels/ibd_analysis-0.1.0-py3-none-any.whl
.venv-s08/bin/python -m pip check
.venv-s08/bin/ibd-analysis --version
.venv-s08/bin/ibd-gui --help

.venv-s08/bin/ibd-analysis run --job /home/sgwon/MD/results/ibd_gui/S07/inputs_verified/job_part01.json --output /home/sgwon/MD/results/ibd_gui/S08/part01_cli
.venv-s08/bin/ibd-analysis run --manifest /home/sgwon/MD/results/ibd_gui/S07/all58_cli_verified/manifest.json --config configs/day4_recorded_peak_or_exploratory.json --background configs/day4_background.json --parts 1 --preview --cache cache/S07/cold100000_verified --output /home/sgwon/MD/results/ibd_gui/S08/part01_cli_no_raw_preview

LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv-s08/bin/python -m tests.s08.gui_workflow --platform xcb --output /home/sgwon/MD/results/ibd_gui/S08/part01_gui --evidence docs/validation/S08_gui_xcb
.venv-s08/bin/ibd-analysis export /home/sgwon/MD/results/ibd_gui/S07/all58_cli_verified --output /home/sgwon/MD/results/ibd_gui/S08/day4_export
LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv-s08/bin/python -m tests.s08.gui_workflow --platform xcb --output /home/sgwon/MD/results/ibd_gui/S08/unused_xcb_full --evidence docs/validation/S08_gui_xcb_full --reopen /home/sgwon/MD/results/ibd_gui/S08/day4_export
.venv-s08/bin/python -m tests.s08.gui_workflow --platform offscreen --output /home/sgwon/MD/results/ibd_gui/S08/unused_offscreen --evidence docs/validation/S08_gui_offscreen --reopen /home/sgwon/MD/results/ibd_gui/S08/day4_export
LD_LIBRARY_PATH=/home/sgwon/MD/analysis_code/IBD/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu .venv-s08/bin/python -m tests.s06.gui_smoke --job /home/sgwon/MD/results/ibd_gui/S07/inputs_verified/job_all58.json --output /home/sgwon/MD/results/ibd_gui/S08/unused_waveform --evidence docs/validation/S08_waveform_xcb --platform desktop --reopen /home/sgwon/MD/results/ibd_gui/S08/day4_export
.venv-s08/bin/python -m tests.s08.entrypoint_smoke
.venv-s08/bin/python -m tests.s08.verify_day4_exports
.venv-s08/bin/python -m tests.s08.report_browser
.venv-s08/bin/python -m pytest -q --junitxml=docs/validation/S08_final_regression.xml
.venv-s08/bin/ruff check src tests
```

별도로 cwd `/tmp`에서 절대 경로의 `ibd-analysis open /home/sgwon/MD/results/ibd_gui/S08/day4_export`를 실행했다. 같은 cwd의 실제 `ibd-gui --result ...` 실행·XCB window close는 `entrypoint_smoke`의 [command 기록](S08_entrypoint.json)에 있다. PDF는 `pdfinfo` 8개 및 `pdftoppm -singlefile -scale-to 1400 -png .../figures/charge.pdf docs/validation/S08_pdf_charge`로 열었다. 설치/실행 stdout·stderr는 `S08_install_lock.log`, `S08_build_final.log`, `S08_install_wheel_final.log`, `S08_part01_cli.log`, `S08_no_raw_preview.log`, `S08_full_export_final.log` 등에 보존했다.

## 발견·수정·재검증과 실패한 시도

- **S08 report optional artifact 링크 결함:** RAW binding이 없는 fixture는 `waveform_verification.json`이 존재하지 않는데 첫 보고서가 고정 링크를 넣었다. 최소 재현 `tests/s08/test_export.py::test_bundle_reopen_missing_sources_and_corruption`, 수정 `reporting/bundle.py`에서 존재하는 선택 artifact만 링크. [초기 실패](S08_tests_initial.log) 보존. 이후 no-RAW/빈 후보/full DAY4 링크 모두 통과했다.
- **S08 GUI 취소 버튼 회귀:** cancel 활성화를 내부 `task` 존재로 제한하면 S05 presentation controller의 메시지 계약을 깨뜨렸다. `gui/window.py`에서 기존 running 메시지 계약을 유지하고 새 export stage만 취소 버튼을 비활성화했다. [회귀 실패](S08_regression.xml) → 해당 검증 및 전체 467개 통과. 분석 worker의 기존 취소·재개 동작/코드는 그대로다.
- CSV의 알 수 없는 alpha에서 shift 차이를 생성하지 않도록 null guard를 넣고 0후보 export fixture를 실행했다. 실제 물리 선택을 변경하지 않았다.
- 검증 script 자체의 `SourceFile.path` 오기는 실제 `input_fingerprint.path`로 수정했다. 초기 console smoke는 재열기 후 교체된 창 대신 이전 window ID에 close를 보내 timeout했다. 같은 PID의 현재 창을 다시 조회하도록 수정 후 exit 0. 제품의 사용자 창 close 실패로 분류하지 않는다. 로그 `S08_tests_round2.log`, `S08_entrypoint_initial.*`에 남았다.
- XCB 재열기 probe에서 로컬 runtime 경로를 빠뜨린 실행은 Qt 시작 실패했다. `S08_gui_xcb_missing_runtime.log`를 보존하고 문서의 정확한 `LD_LIBRARY_PATH`로 재실행해 통과했다. 설치 문서에 해당 시스템 의존성을 명시했다.
- 추가 Qt WebEngine HTML probe는 offscreen과 XCB에서 45 s timeout으로 실패했다(`S08_report_browser_offscreen_initial.*`, `S08_report_browser.*`). 원인은 확정하지 않았으며 GUI 제품은 WebEngine을 사용하지 않는다. 보고서 검증 도구를 Firefox headless로 바꿨다. Firefox의 최초 `/tmp` profile도 접근 오류가 있었으나 별도 workspace profile에서 정상 렌더됐다(`S08_firefox_initial.*`, `S08_firefox_report.*`). **Qt WebEngine 지원 통과를 주장하지 않는다.** HTML/Markdown 링크 및 실제 Firefox 보고서 확인은 통과했다.
- 초기 snapshot을 작성한 직후 `.venv-s08` 부재 assertion을 검사하는 동시에 별도 환경 생성 명령을 시작하여 그 최종 assertion은 경쟁 상태로 실패했다. snapshot 작성과 S07 SHA 대조 자체는 성공했고, 환경은 이 작업에서 새로 생성됐다. 기존 개발 `.venv`를 덮어쓴 것은 아니다.

처음 작성한 전체 묶음은 `S08/day4_export_initial`에 보존했다. 읽기 쉬운 표와 dataset 식별자를 보강한 최종 묶음이 **`S08/day4_export`**다. 두 export 사이에도 physics를 재계산하지 않았다. 최초 실제 GUI workflow가 만든 `part01_gui_export`는 최초 reporting 버전을 provenance에 기록하며 후보/통계 값은 최종과 동일하다.

## 실제 화면 범위와 남은 제한

XCB `DISPLAY=:1`에서 QTest로 실제 Qt 창의 탭/버튼/행 선택/검색/export/reopen을 실행했다. 폴더·part·export 목적지 dialog의 반환값은 고정했으며 사람의 native dialog 탐색을 재현했다고 표시하지 않는다. 실제 source detail 양쪽 파형 missing 상태와 별도로 연결된 진단 3건의 available 파형/ch0–3 화면을 확인했다. `S08_gui_xcb_full`과 `S08_gui_offscreen`은 각각 full 저장 snapshot 재열기 테스트다. Firefox는 별도 profile의 **headless HTML** 렌더이며 desktop 사용자 브라우저 클릭/인쇄는 미실행이다. PNG와 PDF raster는 실제로 열어 축/단위/범위/상태를 확인했다.

전체 RAW 재생, real MeV/검출 효율, 독립 veto trigger가 없는 complete muon history, DAQ live scaler, acceptance ratio/모형 systematic은 데이터 한계로 남아 있다. 절대 IBD rate·확정 IBD·검출 유의도를 추가하지 않았다. 과거 legacy forward의 provenance/ID 검증 범위와 R/off 원본 pair 표 부재는 S07 그대로다. 원본 경로 overlay 편집기는 없고 문서의 read-only mount/symlink 또는 새 manifest 및 명시적 binding으로 연결한다. export 취소 버튼은 제공하지 않으며 창 종료 시 worker는 정리되고 강제 중단 잔여 임시 폴더는 완성 결과로 사용하지 않는다.

이 범위를 명시한 **로컬 GUI 첫 버전은 완료**다. 사람의 실제 사용성·다른 디스플레이 환경과 물리 측정 후속 과제는 구분해서 남긴다. S09는 실행하지 않았다.
