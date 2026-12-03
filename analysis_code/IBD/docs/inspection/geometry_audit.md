# DAY4 분석 계획용 geometry 점검

점검일: 2026-09-11 (Asia/Seoul). 범위: `/home/sgwon/MD/simulation`의 `.geo`, 연결 RATDB, 초기화 및 IBD study macro를 읽기 전용으로 확인했다. 시뮬레이션 실행·수정은 하지 않았다. 상위 경로 및 simulation 내부에서 적용 가능한 `AGENTS.md`는 발견하지 못했다.

## 핵심 판정

1. 사용자가 지정한 DAY4 실제 설정은 **0.1% Gd-LS**, HDPE **10 cm** + Pb **5 cm**, 차폐 뒤에 나란히 둔 veto, **main ch0/1**, **veto ch2 OR ch3**이다. 이것을 DAY4 분석 configuration의 우선 기준으로 둔다. 여기서 0.1%의 기준은 별도 확인 전 `user_reported`로 보존한다.
2. 현행 `MD.geo`는 길이 1 m, 단면 17 × 17 cm의 주 검출기와 전면을 감싸는 HDPE/Pb 중첩 상자를 정의한다. 차폐 두께는 사용자 설명과 일치하지만 실제 차폐의 모든 면, 틈, 방향, veto 상대 위치까지 같다는 근거는 없다.
3. **`GdLS_RENE`의 Gd 질량분율은 0.00499250, 즉 약 0.49925 wt%**이다. 사용자 DAY4의 0.1%를 질량 기준으로 해석하면 약 4.9925배 차이가 난다. 파일 이름에 GdLS가 있다는 이유로 DAY4 조성과 같다고 취급하면 안 된다.
4. **활성 geometry에 veto 검출기/PMT ch2/3가 배치되어 있지 않다.** 가져온 `SHAPES.ratdb`에 legacy veto polygon이 있으나 `MD.geo`에서 사용하지 않는다.
5. 기존 IBD fill study는 **neutron을 명시적으로 비활성화한 prompt-only MC**다. 이 결과로 delayed capture spectrum·시간분포·prompt–delayed coincidence 효율·veto 효율을 검증할 수 없다.

## 실제 파일에서 확인한 크기와 배치

모든 크기는 full dimensions로 환산했다. `box.size`는 mm 단위 half-length이며 x는 길이 방향, y는 수평 횡방향, z는 수직 방향이다. 근거: [MD.geo:1](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:1).

| 항목 | 확인한 값 | 근거 |
|---|---|---|
| 주 Gd-LS target | 1000 × 170 × 170 mm, global 중심 (0,0,0) | [MD.geo:64](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:64) |
| end-port Gd-LS | 각 반경 71.5 mm, 길이 2 mm, x=±501 mm | [MD.geo:99](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:99) |
| LS full-fill 부피 | 직육면체 28.900 L + 두 원통 port 0.064242428 L = **28.964242428 L** (geometry로 계산) | 위 target/port 치수 |
| full-fill MC 질량 | 밀도 0.860 kg/L 적용 시 **24.909248488 kg**; 실제 DAY4 충전량은 미확인 | [MATERIALS.ratdb:271](/home/sgwon/MD/simulation/ratdb/MD/MATERIALS.ratdb:271) |
| stainless vessel | 두께 2 mm, 외부 1004 × 174 × 174 mm; end aperture 직경 143 mm | [MD.geo:134](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:134) |
| acrylic 창 | 각 5 × 174 × 174 mm, 중심 x=±504.5 mm | [MD.geo:228](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:228) |
| optical gel | 각 직경 143 mm × 2 mm, RTV27905 effective material | [MD.geo:260](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:260) |
| main PMT | H6527 2개, 서로 마주보며 장축 양끝에 위치 | [MD.geo:331](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:331) |
| 내부 차폐 cavity | 2000 × 200 × 200 mm, global 중심 z=+13 mm | [MD.geo:18](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:18) |
| HDPE | cavity 바깥 모든 면 100 mm, 외곽 2200 × 400 × 400 mm | [MD.geo:37](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:37) |
| Pb | HDPE 바깥 모든 면 50 mm, 외곽 2300 × 500 × 500 mm | [MD.geo:23](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:23) |

중첩은 중심에서 바깥으로 `검출기/air cavity → HDPE 100 mm → Pb 50 mm`다. 차폐 중심의 +13 mm 이동과 target의 local z=-13 mm가 상쇄되어 검출기 중심은 global z=0이다. 주 vessel 바닥 z=-87 mm는 cavity 바닥과 같다. 실제 현장 쌓기 순서·방향을 이 중첩 구조로 확정해서는 안 된다.

## 물질, 광학, fill 상태의 주의점

- [MATERIALS.ratdb:273](/home/sgwon/MD/simulation/ratdb/MD/MATERIALS.ratdb:273)의 `GdLS_RENE`는 `materials: ["G4_Gd", "0_ppo", "0_bisMSB", "1_LAB"]`, `matprop: [0.00499250, 0.00149775, 2.99550e-7, 0.99360925]`이다. `matprop`를 그대로 `G4Material::AddMaterial`에 전달하는 코드는 [Materials.cc:376](/home/sgwon/MD/.deps/ratpac/src/src/geo/src/Materials.cc:376)에 있고, 해당 API의 인자가 질량분율이라는 선언은 [G4Material.hh:162](/usr/local/include/Geant4/G4Material.hh:162)에 있다. 따라서 0.49925 wt% 해석은 이름 추측이 아니라 local 코드 계약에 근거한다.
- baseline은 full fill이고 2 L underfill headspace는 기본 비활성화다: [MD.geo:79](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:79). 별도 [initialize_underfill_2L.mac:11](/home/sgwon/MD/simulation/studies/ibd_fill_comparison/initialize_underfill_2L.mac:11)가 target 높이·위치를 바꾸어 global z=-85…+73.235294118 mm, air 11.764705882 mm를 만든다. 실제 DAY4가 어느 fill 상태인지는 확인되지 않았다.
- PTFE는 유효 광학 border surface이며 고체 liner가 아니다. `ptfe_500um`이라는 이름은 실제 0.5 mm 두께를 입증하지 않는다. 설치 제품·두께·wet/dry 측정 조건은 불명이라는 주석이 있다: [MD.geo:161](/home/sgwon/MD/simulation/ratdb/MD/MD.geo:161).
- gel, PMT case 등의 물질·광학 모델에도 provisional 가정이 있으므로 MC NPE를 DAY4 charge나 MeV로 바로 변환하면 안 된다: [README.md:380](/home/sgwon/MD/simulation/README.md:380).

## 채널과 veto

활성 `pos_table`은 `PMTINFO_MD_5inch`이다. [PMTINFO.ratdb:45](/home/sgwon/MD/simulation/ratdb/MD/PMTINFO.ratdb:45)는 다음을 명시한다.

| simulation channel | global origin (mm) | 보는 방향 |
|---|---|---|
| 0 | (+513, 0, 0) | −x |
| 1 | (−513, 0, 0) | +x |

이것은 MC 채널 배치이며 실제 DAY4 케이블의 좌·우 순서에 대한 검증은 아니다. PMTINFO 입력 좌표는 global이지만 RAT run-level PMT metadata는 cavity local z=-13 mm로 저장될 수 있다는 기록이 있어 MC/data 위치 비교 시 좌표계를 보존해야 한다: [PROVENANCE.md:72](/home/sgwon/MD/simulation/ratdb/MD/PROVENANCE.md:72).

`MD.geo`에는 veto geometry나 veto sensitive detector가 없다. [SHAPES.ratdb:97](/home/sgwon/MD/simulation/ratdb/MD/SHAPES.ratdb:97)의 `VP_Atype_shape`는 legacy 데이터이며, [PROVENANCE.md:39](/home/sgwon/MD/simulation/ratdb/MD/PROVENANCE.md:39)에도 SHAPES가 새 geometry에서 참조되지 않는다고 명시되어 있다.

DAY4 분석에서는 사용자 지시에 따라 `muon_tag = valid_signal(ch2) OR valid_signal(ch3)`로 정의한다. 어느 한쪽만 신호가 있어도 veto tag를 설정해야 하며 ch2 AND ch3 coincidence를 요구하면 안 된다. `valid_signal` 판정에는 채널별 baseline/noise/threshold와 사용 가능한 시간 정보가 필요하다. 두 채널이 모두 미관측·손상된 경우를 “신호 없음”과 동일시하지 않도록 coverage/status를 별도 저장한다. 단측 veto 구성의 실제 뮤온 coverage/efficiency를 100%로 가정하지 않는다.

## 기존 IBD MC가 제공하는 것과 추가 검증 범위

[ibd_prompt.mac:19](/home/sgwon/MD/simulation/studies/ibd_fill_comparison/ibd_prompt.mac:19)는 `ibd:regexfill:poisson`, `spectrum default`, `neutron false`, `positron true`를 쓴다. [study README:25](/home/sgwon/MD/simulation/studies/ibd_fill_comparison/README.md:25)는 site-specific reactor/burnup/baseline/oscillation 모델이 아니라고 명시한다. 현재 결과는 prompt positron 광학 응답의 참고 자료다.

향후 DAY4용 MC 효율 검증은 별도 configuration에서 실제 0.1% 조성의 기준, fill, shielding/veto 배치를 확인하고 neutron 및 capture를 포함한 시간정보, 광학/DAQ/trigger 모델을 검증해야 한다. 이것은 GUI 초기 개발의 필수 선행조건은 아니지만 MC 기반 delayed cut 효율이나 절대 IBD rate를 보고하기 전 필수 검증이다. delayed energy/시간 및 muon-veto window를 현 MC로 고정하지 말고 측정 분포·calibration·control sample에 근거한 versioned 설정으로 둔다.

## 계획에 넣을 configuration/provenance 항목

- 실제 DAY4 run metadata와 simulation reference를 분리하고 각각 출처·확인 상태·hash를 저장한다.
- `main_channels=[0,1]`, `veto_channels=[2,3]`, `veto_logic="OR"`, 채널별 threshold/time offset 및 veto observation coverage.
- `gd_concentration_reported=0.1%`, concentration basis 미확인 상태, 실제 fill/질량, detector axis와 실제 channel side mapping.
- HDPE 100 mm, Pb 50 mm라는 사용자 정보와 실제 차폐면·순서·veto 위치를 분리한 surveyed configuration. 현재 geometry를 실제 배치로 자동 덮어쓰지 않는다.
- MC 기반 cut efficiency를 표시할 때 geometry/material/macro hash 및 prompt-only/full IBD 여부를 함께 표시한다.

## 점검 시점 파일 SHA-256

| 파일 | SHA-256 |
|---|---|
| `simulation/ratdb/MD/MD.geo` | `5143ddf855af150120fbbc12d6ea0b14108b1ba16eb90dc6e49c4d4a4768f3dc` |
| `simulation/ratdb/MD/MATERIALS.ratdb` | `027509003801d9377746c70353d0151323550dac08a0c58891b2ee6f18914faa` |
| `simulation/ratdb/MD/PMTINFO.ratdb` | `a865280ac4db162e9197d37463d8565f1d6aa74748c0001833fd6fd0f74c6e9f` |
| `simulation/studies/ibd_fill_comparison/ibd_prompt.mac` | `abe8099fe9e6bd09e72747727459c4d16c16d8da9b19d35dcd91f7e41cc82c30` |

파일 내용 기준의 점검이다. 해당 파일들이 Git에서 untracked로 표시되어, 상위 repository commit 하나만으로 이 geometry snapshot을 재현할 수 있다고 간주하지 않았다.
