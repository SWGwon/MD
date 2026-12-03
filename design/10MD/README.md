# 10MD — 10" 차기 MD 모듈 설계 (모음)

2026-12-03에 흩어져 있던 10MD / 차기 모듈 설계 파일을 이 폴더로 모았다.
기준 문서는 **`10MD_SPEC.md`**다. 이어서 작업할 때는 이것부터 읽는다.

| 위치 | 내용 |
|---|---|
| `10MD_SPEC.md` | 마스터 명세 (S-xx 고정 조건, 제작사 재량, 결정 기록, 미결 사항, 재생성 명령) |
| `HANDOFF.md` | 인계 문서 (2026-11-17 라이너 A 단계부터의 경과) |
| `models/` | `10md_design.blend` 사용자 원본 (손대지 않음), `10md_design_v2.blend` 상세 모델 (폐기된 수준), `10md_concept.blend` 개념 모델 (현행) |
| `scripts/` | Blender·도면 생성 스크립트 (아래 표) |
| `results/` | 날짜 태그 결과 폴더 (아래 표) |

이전 위치: 스크립트는 `simulation/studies/ptfe_liner_design/`, 결과는 `results/simulation/ptfe_liner_design/`, 명세와 blend는 `design/`.
PTFE 두께 재스캔(시뮬레이션)은 상대 경로 의존성(`../ibd_module_size`, `../box_width_scan`, `../../env.sh`)과 결과 크기(8.6 GB) 때문에 원래 자리에 두었다.
- 스크립트: `/home/sgwon/MD/simulation/studies/ptfe_liner_design/`
- 결과: `/home/sgwon/MD/results/simulation/ptfe_liner_design/20261117_thickness_rescan/`

## 결과 (`results/`)

| 폴더 | 내용 |
|---|---|
| `20261123_10md_rfq/` | **제작사 전달용 (현행)** RFQ 패키지: `10MD-C-003_concept_drawing.pdf/.dxf`, `10MD-S-001_technical_spec.pdf` |
| `20261123_10md_geometry/` | 조립 지오메트리 `10md_geometry_v1.json` + 확인 그림 |
| `20261123_10md_maker_minimal/` | (대체됨) 최소 개념도 PDF + DXF |
| `20261120_10md_maker_package/` | 보충 자료 패키지 (5쪽 PDF + DXF) |
| `20261118_10md_concept/` | 개념도 `10md_concept_sheet.pdf`, 분해도, 렌더 |
| `20261118_10md_design/` | 상세 모델 렌더 + `DESIGN_NOTES.md` |
| `20261117_end_face_layout/` | (10MD 이전) 끝면 서비스 배치도 |
| `20261117_blender_end/` | (10MD 이전) 끝단 단면 모델 fixed / spring |
| `20261116_blender/` | (10MD 이전) 라이너 A 실물 모델 + 1:3 프린트 세트 |

## 스크립트 (`scripts/`)

실행: `blender -b --factory-startup --python <script> -- <args>` (Blender 스크립트), 나머지는 `python3 <script> <args>`.

| 스크립트 | 출력 |
|---|---|
| `make_10md_rfq.py OUT` | RFQ 패키지 (현행 전달본) |
| `make_10md_geometry_json.py OUT` | 조립 지오메트리 JSON + 확인 PNG |
| `make_10md_maker_minimal.py OUT` | 최소 개념도 (대체됨). 공통 도면 코드 `md10_drawing.py` |
| `make_10md_maker_package.py OUT [IMG_DIR]` | 5쪽 보충 패키지 (IMG_DIR 기본값 `results/20261118_10md_concept`) |
| `draw_10md_concept_sheet.py OUT` | A3 2쪽 개념도 + 분해도 |
| `build_10md_concept.py OUT BLEND` | 개념 모델 + 분해·4×4 적층 렌더 (Blender) |
| `build_10md_design.py OUT BLEND` | 상세 모델 (폐기된 수준, Blender) |
| `build_A.py OUT BLEND` | (10MD 이전) 라이너 A 실물 모델 (Blender) |
| `build_print.py OUT`, `build_print_v2.py OUT` | (10MD 이전) 1:3 프린트 세트 v1 / v2 (Blender) |
| `build_end_section.py OUT BLEND fixed\|spring` | (10MD 이전) 끝단 반 단면 모델 (Blender) |
| `draw_end_face_layout.py OUT` | (10MD 이전) 끝면 서비스 배치도 |

예 (개념 모델과 개념도 재생성):

```bash
D=/home/sgwon/MD/design/10MD/scripts
O=/home/sgwon/MD/design/10MD/results/20261118_10md_concept
blender -b --factory-startup --python $D/build_10md_concept.py -- $O /home/sgwon/MD/design/10MD/models/10md_concept.blend
python3 $D/draw_10md_concept_sheet.py $O
```
