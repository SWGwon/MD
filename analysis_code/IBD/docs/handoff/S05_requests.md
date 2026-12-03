# S05 요청 / S06 연결 사항

- S05 완료에 필요한 **공통 schema·dependency 변경 요청 없음**. contract 1.0.0과 S00 `.venv`로 구현·검증했다. `pyproject.toml`, `requirements.lock`, 공통 contracts/fixture/CLI는 변경하지 않았다.
- 아래 항목은 S06/S08 통합 범위다. GUI 안에서 대체 분석 계산이나 process 제어를 구현하지 않았다.

| 담당 | 필요한 연결 / 이유 |
|---|---|
| S06 후보 저장소 | `CandidateRows`의 세 메서드에 실제 indexed/paged store 연결. 정렬·필터를 받는 공통 API는 없으므로 `gui.viewmodels.CandidateQuery`와 controller의 `query_requested(token, query)` → `deliver_rows(token, rows)`를 사용한다. `QSortFilterProxyModel`로 전체 후보를 Qt thread에서 스캔하지 않는다. 공통 계약을 바꿀 필요는 없다. |
| S06 사건 상세 | `detail_requested(token, pair)`를 받아 S01/S02의 정확한 source ref, config에 맞는 feature/tag와 검증된 lookup/samples를 준비하고 `deliver_details`로 전달한다. `feature_config_hash`는 전체 `AnalysisConfig.fingerprint()`와 동일하다고 가정할 수 없다(S00 fixture도 다름). feature dependency hash/artifact 검증은 공급 단계에서 수행한다. |
| S06 실행·상태·재열기 | `action_requested(action, draft_config)`와 `JobView`를 실제 jobs에 연결한다. 취소/재개/checkpoint, 캐시 무효화, artifact 검증, 원자적 완료 처리는 S06 소유다. 현재 실행 버튼은 미연결 상태로 비활성이다. |
| S06 차트·DQ | 실제 histogram/rate/채널·OR 비율, rail 비율, cutflow, background, exposure는 backend 결과를 공급해야 한다. S00에 없는 통계는 GUI가 계산하지 않는다. GUI `PlotView`는 준비된 좌표와 단위를 받는다. |
| S06 DQ interval 편집 | 기존 interval은 표시하고 part/진단 record를 선택할 수 있다. 새 제외 구간 저장 버튼은 비활성이다. 공통 `AnalysisConfig`에는 선택 GTI/DQ 수정 필드가 없으므로, 실행 범위/manifest 수정과 재현 hash를 어떻게 묶을지 통합 시 결정해야 한다. GUI가 임의 JSON 필드를 덧붙이거나 기존 manifest를 수정하지 않았다. |
| S08 export | CSV/Parquet 후보·보고서 export는 reporting 연결 뒤 활성화한다. 현재 저장 기능은 검증된 cut profile JSON이다. |

S06이 공통 계약 변경을 실제로 선택한다면 계약 소유자와 근거·호환성 영향을 조율해야 한다. S05는 `docs/contracts.md`나 `docs/decisions.md`를 수정하지 않았다.
