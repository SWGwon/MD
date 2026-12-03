# 필드 측정 확장 v0.2.0 검증

확인일: 2026-09-15. 기존 DAY4 분석을 유지하며 측정 조건·선원 작업·거리 비교를 추가하고 `.venv-s08`에 wheel로 설치했다.

## 구현 범위

- 검출기 구성: Gd/DIN 농도와 기준, 액체 배치·충전량·HV·차폐·geometry 메모. 미확정 수치는 null.
- 측정 위치: 거리·불확실성·기준점·방향·주변 차폐.
- run: 원자로 ON/OFF, 선원, 선원 제거 배경, 환경 배경, 시운전. 일반 ROOT 파일명과 명시적 part 순서 지원.
- 새 입력에 DAY4의 0.1%/차폐를 자동으로 넣지 않음. 기존 파일의 직렬화와 fingerprint는 보존.
- 한 manifest에 서로 다른 run·구성·위치를 섞을 수 없음. 조건은 결과·job·manifest와 새 export의 summary/보고서로 전달.
- 교정 artifact를 run별로 선택하고 검출기 fingerprint·DSP·DAQ config에 연결. 기존 segment/이득/범위 검사는 유지.
- 선원 ROOT ch0/1 파형의 total/tail 적분, 품질 상태, PSD 산점도·공통 bin histogram. 단일/두 run 비교와 PNG/PDF/CSV/JSON 저장.
- 검증된 전체 run 결과의 거리별 후보율. preview, 조건 불일치, 중복 원본 결과를 제한. 합성 결과는 SYNTHETIC 표시.
- 기존 결과 없이 여는 `ibd-gui --campaign <JSON>` 및 GUI `필드 측정` 탭.

## 검증 결과

|검증|결과|
|---|---|
|소스 전체 회귀|513 passed, 61.85 s (`source_regression.log`)|
|설치본 전체 회귀|514 passed, 60.30 s (`installed_regression.log`)|
|추가 영향 범위 검사|48 passed, 9.78 s (`affected_regression.log`)|
|GUI 작업 상태·수명·새 실행/재개 검사|8 passed, 4.76 s (`gui_regression.log`)|
|최종 GUI 미확정/품질 문구 변경 뒤 검사|6 passed, 0.26 s (`gui_text_regression.log`)|
|Ruff|소스 전체와 새 테스트 통과|
|설치 의존성|`pip check` 통과|
|소스–설치본 일치|Python 파일 71개 SHA256 일치|
|기존 S08 export|968개 파일 및 CSV 전체 typed round trip 통과|
|기존 DAY4 결과|58 files / 207,215 candidates 유지|
|실제 데스크톱|설치본, XCB, 9개 탭, 독립 측정 창, 정상 종료|
|실제 GUI PSD worker|Cf/Co60 각 5000개 record의 모든 출력 row가 CLI와 일치|

초기 PSD 설정 테스트에서 `max_records` 상한의 Pydantic 제약이 적용되지 않는 문제를 발견하여 수정했다. 이후 전체 회귀와 설치본 검증을 통과했다. 최종 문구 변경은 화면에 `None%`나 내부 상태 dictionary를 노출하지 않도록 미확정·제외 사유를 한국어로 표시한 변경이며, 해당 GUI 검사와 실제 XCB worker 검증을 다시 수행했다.

## 실제 선원 입력

원자료를 읽기 전용으로 취급해 4개 ROOT 전체 SHA256, 최신 tree와 기록 수, 메타데이터·시각을 확인했다. `configs/campaigns/container_a.json`에 선원으로 등록했다. 배경으로 복사 중이거나 조건이 확인되지 않은 다른 파일은 자동 분류하지 않았다.

|Run|기록 수|
|---|---:|
|Cf_centre|1,678,098|
|AmBe_centre|694,575|
|Co60_centre|614,650|
|Cs_centre|1,145,031|

사용자 확인값인 DAY4와 동일한 검출기, Gd 0.1%, HDPE 100 mm + Pb 50 mm, 중앙 선원 배치를 반영했다. Gd의 농도 기준·DIN 혼합비·충전량·HV 등 미확정 값은 임의로 채우지 않았다. Cf와 Cs의 동위원소는 파일명만으로 확정하지 않았다.

Cf와 Co60의 첫 5000개 record에서 기본 탐색 gate로 양 채널 적분을 계산할 수 있었던 기록은 각각 4437, 4674개였다. 나머지는 포화, 적분 구간 잘림 등으로 구분했다. 이 비율은 **선택한 기록 구간의 파형 품질 비율**이며 중성자 분율·IBD 효율·PSD 입자 분리 성능이 아니다. PSD cut을 후보 선택에 적용하지 않았다.

## 재현 자료

- [사용법](../../FIELD_CAMPAIGN_KO.md)
- [설치·원본 SHA256 증거](release_evidence.json)
- [XCB 검사](desktop_checks.json)
- [기존 export 검증](legacy_export.json)
- [선원 PSD CLI 출력](source_psd.log)
- 등록 manifest: `/home/sgwon/MD/results/ibd_gui/campaign_v0_2_0/container_a_manifests/`
- 최종 PSD 그림·원본 row: `/home/sgwon/MD/results/ibd_gui/campaign_v0_2_0/source_psd_final/`
- 최종 화면: `/home/sgwon/MD/results/ibd_gui/campaign_v0_2_0/desktop_final/`
- 재현 driver: `tests/campaign/desktop_smoke.py`

설치 wheel: `ibd_analysis-0.2.0-py3-none-any.whl`.

SHA256: `a8fe6334e5bbe6ed4a5314b0e48f2eecab99f64cfeb7c3473c87fa71da5e5004`.

## 해석 범위

새 조성의 에너지 교정 fit, 포획시간 fit, PSD의 에너지별 수용률/누설 및 cut 연결, 새로운 독립 veto/live-time 형식, 원자로 ON/OFF 배경 차감·효율 보정·거리 의존성 fit은 아직 별도 작업이다. 새 run을 등록하는 것만으로 교정이나 IBD 검출이 검증되지 않는다. 현재 거리 그래프는 분석 노출당 후보율이며 절대 IBD 신호율이 아니다.
