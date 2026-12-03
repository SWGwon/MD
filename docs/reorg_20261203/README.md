# 2026-12-03 폴더 정리 기록

- `moves.tsv`: 옮긴 534개 항목의 옛 경로 → 새 경로 (MD 루트 기준).
- `reorg.py`: 대응표 생성(`plan`), 이동(`move`), 경로 문자열 치환(`rewrite`)에 쓴 스크립트.
- `undo.sh`: 이동을 되돌린다. 코드 안의 경로 치환은 되돌리지 않는다.

## 바뀐 것
1. `results/` 루트에 흩어진 compton-edge 출력 496개 → `results/compton_edge/by_sample/<시료>/`.
2. 코드 폴더 안 결과물 → `results/` 아래:
   `analysis_code/compton_edge/results/*` → `results/compton_edge/`,
   `analysis_code/data_mc_systematics/results` → `results/data_mc/systematics`,
   `analysis_code/data_mc_systematics/trigger/results` → `results/data_mc/trigger_emulation`,
   `analysis_code/data_mc_template_fit/results` → `results/data_mc/template_fit`,
   `analysis_code/co60_blind_holdout/results` → `results/data_mc/co60_blind_holdout`,
   `results/analysis/data_mc_optical_gel` → `results/data_mc/optical_gel`.
3. `results/truck2_*` 11개 + zip → `results/truck2/<날짜>_<주제>/`.
4. `results/ibd_gui*`, `results/ibd_truck_integration_*` → `results/ibd/`.
5. `results/simulation/<타임스탬프>_*` 실행 4개 → `results/simulation/runs/`. `simulation/run.sh`도 이제 여기로 쓴다.
6. `analysis_code/truck2`, `analysis_code/truck2_<주제>` 6개 → `analysis_code/truck2/<주제>/`.
7. (같은 날 앞서) 10" 차기 모듈 설계 파일 → `design/10MD/`.

## 경로 치환
- MD 안의 코드·문서(.py .sh .C .cpp .md 등, `configs/*.json`) 92개 파일에서 옛 경로 문자열을 새 경로로 바꿨다.
- 스크립트 기준 상대 경로(`SCRIPT_DIR/results` 등)는 손으로 고쳤다: compton_edge, data_mc_systematics, co60_blind_holdout.
- 외부 프로젝트 스크립트 9개도 고쳤다: `~/Downloads/truck2_kps_oral`, `~/MD-truck_run`, `~/sejong_2027_proposal/figures`.
- 결과물과 기록 파일(`results/`, `generated/`, `validation/`, `runs/` 안의 manifest·preflight·로그)은 바이트 그대로 두었다.
  일부는 다른 파일에 SHA256이 기록돼 있어서 고치면 검증이 깨진다. 그래서 그 안에는 옛 경로가 남아 있다.

## 지운 것
- 빈 `rat.system.*.log` 2,833개 (모두 100바이트 미만, `data/` 제외)
- `__pycache__` 74개, ROOT ACLiC 산출물(`*_C.so`, `*_C.d`, `*.pcm`) 39개 (다시 실행하면 생긴다)
- 빈 폴더 `.agents`, `.codex`, `analysis_code/compton_edge/{.agents,.codex,.git}`
- `analysis_code/npe/` (코드 없이 `.venv` 16 MB만 있었음, 사용자 요청으로 삭제)
