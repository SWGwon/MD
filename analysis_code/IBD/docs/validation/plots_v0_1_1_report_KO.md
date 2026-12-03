# 분석 그래프 v0.1.1 검증 기록

검증일: 2026-09-12. GUI의 **분석 그래프** 탭과 현재 `.venv-s08` 설치를 v0.1.1로 업데이트했다. 후보 선택·배경 추정·교정·DAQ 효율 코드는 변경하지 않았다.

## 변경과 사용 범위

- 시간차, prompt/delayed 스펙트럼, 두 가지 2차원 분포, 우연배경 비교/차이, 대조 표본 시간차, 관측률 안정성, veto 비율/기록률, cutflow, shift별 배경 비교: 총 11종.
- 각 그림의 한국어 안내, 20/40/80 bin 집계, 로그 표시, 확대/이동, 별도 큰 창, PNG/PDF/CSV/JSON 저장.
- ON/OFF와 PSD는 필요한 추가 자료를 안내하며 미측정 분포를 만들지 않는다.
- 결과 재열기 worker에서 검증된 bundle의 후보·control을 순회하고, GUI에는 집계값만 전달한다. 새 그래프의 제어는 후보표 필터나 draft cut을 바꾸지 않는다.
- 차이 패널은 음수를 보존하고 로그로 바꾸지 않는다. 통계적 독립성이 없는 bin에 임의 Poisson 오차나 검출 유의도를 표시하지 않는다.

구현: `reporting/diagnostics.py`, `reporting/diagnostic_figures.py`, `gui/analysis_plots.py`. 연결: `gui/runtime.py`, `gui/viewmodels.py`, `gui/window.py`. 공통 분석 contract와 backend 파일은 그대로다. 설치 버전은 `pyproject.toml`, `ibd_analysis.__version__` 모두 0.1.1이다.

## 검증 결과

| 검증 | 결과 |
|---|---|
| 전체 pytest | **471 passed in 58.32s** |
| 그래프·기존 GUI·export 관련 별도 실행 | **36 passed in 16.22s** |
| `ruff check src tests` | 통과 |
| 실제 DAY4 XCB, 소스 환경 | 11종 생성·저장 통과 |
| 실제 DAY4 XCB, 설치 wheel, `/tmp`에서 실행 | 11종 생성·저장 및 확대 창 통과 |
| wheel 설치와 `pip check` | v0.1.1, 의존성 충돌 없음 |
| 설치/소스 대조 | 변경된 GUI·그래프 6개 모듈 byte 일치 |

전체 결과는 [pytest 로그](plots_v0_1_1_full_tests.log)와 [JUnit](plots_v0_1_1_full_tests.xml)에 있다. 별도 관련 테스트는 [JUnit](plots_v0_1_1_tests.xml)에 있다. 초기 전체 실행 하나는 assertion 실패 출력 없이 SIGTERM(143)으로 종료되어 완료로 세지 않았다. TTY 재실행에서 전체 471개가 통과했다. 일부 디렉터리를 나열한 별도 수집에서는 기존 S02 테스트의 `from conftest import ...` 이름 충돌이 발생했다. 표준 전체 수집·실행은 통과했으며 해당 기존 테스트의 import 코드는 변경하지 않았다.

새 테스트는 40 µs/전하 11942의 알려진 4개 합성 후보, 모든 rebin의 합계 보존, 2차원 합계, S03/S04 모집단 구분, 음수 차이와 선형 축, null α/0 노출/빈 상태, 단위 표시, GUI/CSV/JSON 수치 일치, 결과 폴더 덮어쓰기 방지, 확대 창을 검사한다.

## 실제 DAY4 수치 보존

| 항목 | 새 그래프 |
|---|---:|
| 후보표의 통과 쌍 | 207,215 |
| S04 block-matched forward | 207,213 |
| shift control 합 | 630,832 |
| 전체 α | 0.2521082264461511 |
| 차이 적분 | 약 48,175.0633 |

여기서 차이는 미검증 상관 excess이며 순수 IBD 수가 아니다. 모든 1차원·2차원 후보 그림은 해당 선택 범위의 전체 통과 후보를 집계하며 샘플링하지 않는다. 배경 그림은 S04 표본과 그 정규화를 사용한다. 과거 S08 보고서의 자동 bin 범위와 새 탭의 선택창 고정 bin 범위는 다를 수 있으나 총수는 보존한다.

실행 증거와 11종 PNG/PDF/CSV/JSON은 [설치 환경 검증 폴더](/home/sgwon/MD/results/ibd_gui/plots_v0_1_1/installed_desktop)에 있다. 대표 화면은 [우연배경 비교](/home/sgwon/MD/results/ibd_gui/plots_v0_1_1/installed_desktop/expanded_accidental.png), [2차원 분포](/home/sgwon/MD/results/ibd_gui/plots_v0_1_1/installed_desktop/expanded_pd_settled.png)다. 실제 XCB 검증은 자동 Qt 조작으로 수행했고 사람이 native 파일 선택창을 직접 조작한 검증은 아니다.

## 설치

[wheel](/home/sgwon/MD/results/ibd_gui/plots_v0_1_1/wheels/ibd_analysis-0.1.1-py3-none-any.whl)의 SHA256은 `2dbe49c98955cbcc3cb7fba083365fa76264a7c2f9fffe0344e4923b27a2fdbd`다. `.venv-s08`의 0.1.0을 이 wheel로 교체했다. 기존 S08 wheel·분석 결과는 보존했다. [설치 모듈 대조 기록](/home/sgwon/MD/results/ibd_gui/plots_v0_1_1/installation.json)을 참고한다.

현재 실행 명령과 그래프 해석은 [사용 설명](../ANALYSIS_PLOTS_KO.md)에 있다.
