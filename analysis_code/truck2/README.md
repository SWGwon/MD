# truck2 — 트럭 탑재 현장 측정 분석 (2026-09 ~ 10)

입력 원본: `/home/sgwon/MD/data/truck2`. 결과: `/home/sgwon/MD/results/truck2/<날짜>_<주제>/`.
2026-12-03 정리 전에는 `analysis_code/truck2`, `analysis_code/truck2_<주제>`로 흩어져 있었다.

| 폴더 (코드) | 내용 | 결과 폴더 |
|---|---|---|
| `time_stability/` | 시간 안정성과 탐색적 IBD 탐색 (첫 분석) | `results/truck2/20261002_time_stability/` |
| `campaign/` | 확장 현장 캠페인, 2026-10-06 스냅숏 | `results/truck2/20261006_campaign/` |
| `physics/` | campaign의 물리 중심 개정판 | `results/truck2/20261006_physics/` |
| `source_precision/` | 선원 정보를 쓴 배경 분석 | `results/truck2/20261006_source_precision/` |
| `kps/` | KPS 중간 분석, 2026-10-06 동결 | `results/truck2/20261006_kps/` |
| `capture/` | 선원 기반 prompt / delayed 포획 후보 분석 | `results/truck2/20261007_capture/` |

코드가 없는 결과 폴더(외부 발표 작업물 등): `20261007_2d_story`, `20261014_update`, `20261014_kps_full`,
`20261015_conference_figures`, `20261015_timeseries`.

각 폴더의 `README.md`와 `run.sh`가 실행 방법을 담고 있다. 공용 파이썬 환경은 `analysis_code/IBD/.venv-s08`이다.
