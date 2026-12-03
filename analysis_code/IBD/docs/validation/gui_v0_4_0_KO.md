# v0.4.0 새 데이터 GUI 검증 — 2026-10-07

새 GUI는 특정 DAY4 결과나 선원 프로젝트 없이 시작한다. 폴더·파일 선택 → 사전 확인 →
프로필 선택 → 원본 검증 → 공통 분석 → 결과·그림·파형 조회까지 연결했다.

검증 산출물: `/home/sgwon/MD/results/ibd_gui_generalization_20261007`.
수정 전 백업: 같은 폴더의 `before_152658.tar.gz`.

## 실제 데이터

- 현재 `truck2`의 ROOT 184개 사전 확인 성공. 내장 메타데이터 63개, 외부 메타데이터 121개.
  전체 파형 분석을 184개 모두 실행했다는 뜻은 아니다. 목록은 `truck2_preflight.json`.
- 실제 주행 ROOT를 새 하위 폴더의 `이동 측정.ROOT`로 복사해 파일명·대문자 확장자·공백·한글·
  외부 메타데이터 자동 연결을 확인했다. 원본 파일은 수정하지 않았다.
- 88,292 records, trigger endpoint span 541.661492176 s.
- 기본 전하·PSD 프로필: GUI에서 새 분석을 준비·실행해 후보 192쌍. source PSD/L 선택 없음.
  설정과 결과 위치는 `gui_smoke.json`.
- 0.6GdLS gamma PSD + delayed L: 실제 Linux XCB GUI에서 후보 58쌍.
  설정과 결과 위치는 `gui_native.json`, 실행 기록은 `gui_native.log`.
- 실제 GUI 렌더러에서 최종 2D, 시간 조건만 적용한 2D, L 컷 전 2D,
  시간차, charge–PSD 그림의 available 상태와 이미지 생성을 확인했다.
- 후보 한 쌍의 prompt/delayed 원본 파형 조회 모두 `available` 확인.
- 결과 화면에서 **새 데이터 분석**을 열었을 때 빈 파일 목록·기본 프로필로 시작하는 것 확인.
- 과거 DAY4 export를 CLI에서 무결성 검증 후 재열기 성공: `legacy_open.json`.

후보 수의 차이는 적용한 조건의 차이이며 IBD 검출이나 효율 검증 결과가 아니다.

## 자동 검증

| 범위 | 통과 수 |
|---|---:|
| `tests/s01` 입력·manifest | 43 |
| `tests/truck` 파형·선원·입력·새 데이터 준비 | 18 |
| 기존 `tests/gui/test_s05_gui.py` | 26 |
| `tests/gui/test_start.py` 새 시작·선택·실행 진입 | 7 |
| `tests/s06` 공통 분석·worker·GUI 취소/재개 | 16 |
| `tests/s08` export | 4 |
| `tests/reporting` 결과 그림·보고서 | 10 |
| 합계 | 124 |

추가 검증: `ruff check`, `compileall`, `bash -n run_gui.sh`, CLI help/version,
editable v0.4.0 설치 및 `pip check` 성공. 새 의존성은 추가하지 않았다.

새 회귀 검증은 파일명/폴더에 독립적인 발견, 중복 경로, 외부 메타데이터 SHA·크기 결합,
수집 미완료·잘못된 파일의 제외, 선택 이후 파일 변경 거부, 고유 출력 폴더,
명시적 선원 모델 선택, 긴 시간창의 배경 이동값, 새로고침·취소 후 오래된 선택 재사용 방지,
이전 결과 없는 GUI 진입, 무시될 CLI 인자의 오류 처리를 확인한다.

지원 입력은 현재 DAQ의 2 ns·14-bit·음의 펄스·CH0–3 ROOT 파형이다.
다른 digitizer 포맷, raw-only 변환, 새로운 선원 기준의 자동 학습은 검증 범위에 포함하지 않는다.
