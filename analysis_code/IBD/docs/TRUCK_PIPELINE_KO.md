# 트럭 데이터 공통 파이프라인 · v0.3.0

GUI에서 새 데이터를 분석하려면 `./run_gui.sh`를 실행하고 폴더를 선택한다.
[새 데이터 GUI 사용법](GUI_NEW_DATA_KO.md)에 자동 탐색·선원 기준 선택·출력 폴더를 설명했다.
아래 CLI의 `truck-prepare`는 기존 0.6GdLS 선원 프로필 준비 명령이며,
새 GUI의 기본값은 **선원 컷 없는 전하·PSD 분석**이다.


2026-10-07 통합. 별도 `truck2/capture` 스크립트가 IBD 함수 일부를 호출하던 경로를 넘어,
**기존 IBD의 입력 → feature → selection → background → 저장 → GUI/export 전체 경로**에서
트럭 파형과 선원 기준을 처리한다. 이후 같은 검출기 조건의 데이터에는 이 경로를 사용한다.

## 실행

현재 설치 환경 `.venv-s08`은 이 디렉토리를 editable 설치로 연결했다.
새 환경에는 Python 3.12에서 기존 설치 문서에 따라 패키지를 설치한다.
의존성은 추가하지 않았고 선원 기준 JSON도 패키지에 포함된다.

아래는 실제 검증한 파일을 사용하는 예이다. `inputs_oct07`과 `run_oct07`은 새 폴더여야 한다.
추가 데이터 분석에서는 ROOT 입력 목록과 출력 이름을 바꾼다. 쉘 glob은 따옴표로 감싸도 된다.

```bash
cd /home/sgwon/MD/analysis_code/IBD

.venv-s08/bin/ibd-analysis truck-prepare \
  '/home/sgwon/MD/data/truck2/parking_1_mod_run005_part47_prod.root' \
  --metadata-directory /media/sgwon/ed91ed45-edc5-4a79-8af1-290480619b03/truck2 \
  --label truck_oct07 \
  --output /home/sgwon/MD/results/ibd/truck/inputs_oct07

.venv-s08/bin/ibd-analysis run \
  --manifest /home/sgwon/MD/results/ibd/truck/inputs_oct07/manifest.json \
  --config /home/sgwon/MD/results/ibd/truck/inputs_oct07/gamma_score.json \
  --background /home/sgwon/MD/results/ibd/truck/inputs_oct07/background.json \
  --cache /home/sgwon/MD/results/ibd/truck/cache \
  --output /home/sgwon/MD/results/ibd/truck/run_oct07

.venv-s08/bin/ibd-analysis export \
  /home/sgwon/MD/results/ibd/truck/run_oct07 \
  --output /home/sgwon/MD/results/ibd/truck/export_oct07

./run_gui.sh /home/sgwon/MD/results/ibd/truck/run_oct07
```

- 여러 ROOT 경로나 `'/home/sgwon/MD/data/truck2/*_prod.root'`를 사용할 수 있다.
  완료된 ROOT만 입력한다. 진행 중이거나 손상·누락된 파일은 묵시적으로 제외하지 않고 오류로 알린다.
- ROOT에 RunMetadata가 없으면 `--metadata-directory`의 `.dat.run.json` 및 `.dat.config.conf`를 읽는다.
  ROOT BasicConversion의 원시 파일 SHA256·크기, sidecar 원시 파일 SHA256·크기가 일치해야 한다.
  config SHA256, 기록 수, 처음·마지막 TTT도 검증한다. 원본 메타데이터를 ROOT 안에 있는 것처럼 꾸미지 않는다.
- 파일명 정렬 대신 측정 시작 시각으로 정렬한다. run 재시작에 따른 part 번호 중복도 처리한다.
  manifest의 part는 이 입력 목록 내 순번이다. 원래 파일명은 보존하고 사건 ID는 ROOT SHA·tree·entry로 식별한다.
- 원본 ROOT/RAW 및 과거 분석 산출물은 변경하지 않는다. 실행 중 입력이 변경되면 오류다.
- 파일이 추가되면 새 입력 스냅샷과 출력 폴더를 만들고 같은 cache 폴더를 사용한다.
  파일 내용·DSP·선원 기준·컷·코드 의존성이 맞는 단계만 재사용한다. 코드가 바뀐 checkpoint는 새 작업으로 실행한다.

## 준비되는 프로필

| 파일 | 선택 | 시간창 |
|---|---|---|
| `time_only.json` | 기본 품질·전하·veto 조건, PSD 선택 없음 | 2.08 ≤ Δt < 30 μs |
| `gamma.json` | prompt와 delayed 모두 감마 적합 PSD | 동일 |
| `gamma_score.json` | 감마 적합 prompt, 감마 적합 delayed + 경험적 L 컷 | 동일 |
| `gamma_score_isolated.json` | 위 조건 + 고립/공유사건 제외 | 동일 |
| `gamma_wide.json` | L 없는 감마 역할 선택 | 2.08 ≤ Δt < 2,000 μs |
| `gamma_score_wide.json` | L 포함 역할 선택 | 동일 |

`*_wide.json` 실행 시 **`--background .../background_wide.json`**을 함께 지정한다.
기본 배경 이동값은 1, 2, 5, 10 ms, wide 배경은 5, 10, 20, 50 ms이다.
일치 시간창 안으로 들어오는 이동값은 거부한다.

`time_only.json`이라는 프로필 이름은 “역할 PSD 선택 없음”을 뜻한다.
보고서의 `pulse_time_only` 그림은 별도로 **품질·전하·veto 컷 전의 모든 시간쌍**을 표시한다.

기본은 모든 허용 쌍이며 multiplicity 상한을 비활성화하고 공유사건을 허용한다.
따라서 쌍 수와 고유 사건 수는 다르다. 고립 프로필에서는 모든 기록을 추가 사건 모집단으로 사용하여
prompt 이전 200 μs부터 delayed 이후 200 μs까지 추가 사건 0개, 공유사건 제외를 적용한다.

## 계산과 선택

1. ROOT에서 네 채널의 파형을 최대 4,096건씩 읽는다. scalar의 원래 DSP 메타데이터는 유지한다.
2. 처음 100 samples의 평균을 baseline으로, 전체 파형의 최솟값을 음의 펄스 peak로 삼는다.
   표본 간격은 2 ns이다.
3. 채널별 Q220은 peak 기준 −20 ≤ t < +200 ns, Q40은 −20 ≤ t < +20 ns이다.
   기존 선원 기준의 수치 정밀도를 맞추기 위해 적분값은 float32 후 float64로 사용하고,
   Q40 계산은 float32 baseline을 사용한다. **charge = √(Q0_220 × Q1_220)**이며 전하 합을 컷에 쓰지 않는다.
4. PSD는 각 채널의 `1 − Q40/Q220`을 평균한다. native ShortCharge=Charge alias에서 PSD를 만들지 않는다.
5. 두 main 채널의 양의 전하·높이, rail·잘린 gate 제외, peak ≥ 110 samples,
   Q60 > 0, peak 차 ≤ 20 ns를 확인한다. 파형 밖 표본을 반복해서 적분하던 옛 Q40 동작은 제거했다.
   그 차이는 어차피 제외되는 잘린 gate 사건에만 발생한다.
6. 모든 기록에서 CH2 OR CH3의 재계산 높이 ≥ 30 ADC를 tag한다.
   관측 tag 기준 `[tag−20 μs, tag+200 μs)`를 제외한다. main 품질 컷으로 veto 이력을 먼저 줄이지 않는다.
7. prompt/delayed 전하는 각각 2,000 ≤ charge < 50,000 ADC sample이다.
   감마 적합 PSD는 Co60 짝수 30 s 블록의 전하 구간별 1–95 percentile 기준이다.
   delayed L은 Cf의 중성자 관련 시간 상관 참조와 배경 참조의 경험적 밀도비이며 기본 임계값은
   `1.4931426676422894`이다. 프레임워크에서 PSD 실패는 전하 범위 실패와 별도 bit/cutflow로 남긴다.
8. 기존 PairEvaluator가 시간쌍, 품질, 역할, veto, 관측 경계, multiplicity, 공유사건을 평가한다.
   같은 역할 조건을 시간 이동 배경에도 적용하며 역순 대조에서는 prompt/delayed PSD 역할도 뒤집는다.
   배경 정규화·노출·공동 block bootstrap은 기존 S04 계산을 사용한다.

전하의 MeV 변환은 추가하지 않았다. 기존 전하 합용 에너지 교정을 기하평균 Q220에 연결하면 오류다.

## 출력과 GUI

일반 후보 표의 `prompt_energy.value`, `delayed_energy.value`가 트럭 프로필의 **charge**이고 단위는
`ADC_sample`이다. `*_qsum_adc_sample`은 과거 표 형식 호환용 보조 필드이며 트럭 선택·전하 그림에 사용하지 않는다.

- `candidates.parquet`, `candidates.sqlite`: 기존 GUI/CLI에서 열 수 있는 최종 후보.
- `segments/*/selection/diagnostic_pairs.parquet`: 생성된 모든 시간쌍의 실패 mask.
- `segments/*/selection/pulse_diagnostics.npz`: 같은 축의 시간쌍/품질·veto/감마 PSD/L 적용 후 2D,
  각 시간차 히스토그램, main 품질 통과 단일 사건의 charge–PSD. 결과 자체에 포함되어 외부 캐시 없이 재열기 가능.
- `segments/*/binding.json`이 가리키는 feature cache: 채널별 Q220·Q40, PSD, baseline·RMS,
  기하평균 charge, source score, 역할 통과 여부 및 전체 기록. 소스별 상세 추적용이며 대용량이므로 export에 복제하지 않는다.
- `segments/*/background/controls/`: 시간 이동·역순·뮤온 관련 대조 및 원래/유효 실패 mask.
- `export/report.html`, `report.md`, `plot_data.json`: 선택 정의·제한 및 재현 가능한 그림 수치.
  `figures/pulse_time_only`, `pulse_quality_veto`, `pulse_before_score`, `pulse_selected`, `pulse_dt`, `pulse_psd`의 PNG/PDF도 생성한다.

GUI의 분석 그래프에는 **L 컷 전 2D**와 실제 **charge–PSD**를 연결했다.
프로필 편집에는 현재 역할 조건을 표시하고 전체 JSON에서 수정할 수 있다.
사건 상세는 ROOT 원본 파형을 SHA/tree/entry로 검증해 열며, 220 ns 적분창을 표시한다.

L 컷 전 비교는 단순히 최종 mask의 bit만 지우지 않는다.
각 비교 조건에서 공유사건 graph를 다시 계산하므로 고립 프로필에서도 일관되게 비교한다.
축의 낮은 부분을 그림에서 잘라서 감추지 않는다.

## 선원 기준과 해석

`src/ibd_analysis/resources/truck_source_reference.json`에 기존 Co60 감마 밴드와 Cf 기반 L 표를
동결해 포함했다. 원래 `GAMMA_PSD.json`, `CAPTURE_MODEL.npz`, `CAPTURE_SELECTION.json`,
`reproducibility.json`의 SHA256과 학습 조건을 기록했다. 실행 프로필에는 수치가 직접 들어가므로
과거 `truck2/capture` 폴더의 코드나 cache를 import할 필요가 없다.
새 선원 기준은 같은 PsdSelection 형식의 JSON으로 만들고 `truck-prepare --reference ...`로 지정한다.
이번 통합은 **기존 검증 기준을 적용하는 경로**이며 원시 선원 자료에서 새로운 기준을 자동 재학습하는 기능은 추가하지 않았다.

적용 조건은 현재 0.6GdLS 모듈, 같은 gain·HV·DSP이다. 선원은 중앙 윗면, 납 차폐, HDPE 없음이다.
다른 검출기 조건에서 이 기준의 유효성을 자동 보증하지 않는다.

- 소스 prompt는 IBD 양전자가 아니며 Cf 다중 중성자의 capture→capture 쌍도 들어갈 수 있다.
- L은 중성자나 IBD 확률이 아니다. 높은 전하 선호 효과와 PSD 자체의 개선 효과도 분리 검증되지 않았다.
- 최종 2D의 낮은 delayed charge 경계는 컷의 결과일 수 있다.
- 시간차 분포에 순수 포획시간 또는 IBD 유의도를 자동 fit하지 않는다.
- 노출은 DAQ live time이 아니며, observed veto 이력은 불완전하다.
  과거 `0.6/day`를 새 컷의 기대값으로 환산하지 않는다.
- 기존 별도 분석의 60 s 공통 경계와 현재 전체 segment 후보 선택의 경계 정의는 일반적으로 다르다.
  S04는 block-matched 대조를 별도로 보존한다. 다른 파일에서도 후보 수가 항상 같다고 가정하지 않는다.

## 정리한 부분과 유지한 부분

제거·대체: PSD를 항상 false로 제한한 계약, 트럭의 native 60 ns scalar 전하 합 고정 경로,
PSD 불가라는 고정 안내, export에서 트럭 전하를 합으로 그리던 경로,
트럭 분석이 외부 폴더의 함수를 동적으로 import해야 하는 실행 의존성.
기존 12-bit 전용 mask 처리가 새 PSD 실패 bit를 지워버리지 않도록 정리했다.

유지: DAY4 scalar·명목/검증 에너지 교정·legacy 재현 기능과 과거 산출물.
현재 트럭 분석에 쓰지 않더라도 과거 결과 재현에 필요하므로 삭제하지 않았다.
새 source model 없이 단순 scalar alias로 PSD를 켜는 경로는 허용하지 않는다.
기존 standalone truck 분석은 역사적 재현 자료로 남기고, 이후 생산 분석에서는 사용하지 않는다.

## 검증과 다음 작업 인계

검증 폴더: `/home/sgwon/MD/results/ibd/20261007_truck_integration`.

- 주차 A / 주행 / 주차 B 3개 실제 ROOT, 총 801,044건·4,947.094 s 관측 시간을 끝까지 실행했다.
  기하평균 전하는 전체 기록, 품질 판정은 전체 기록, PSD는 품질 통과 기록에서 기존값과 정확히 일치했다.
- 후보는 A 110쌍, 주행 58쌍, B 444쌍, 합계 **612쌍**이며 기존 결과와 사건 entry까지 모두 일치했다.
- 배경·Cs·Ba133·Co60·AmBe·Cf 원시 파일 전체 SHA256을 확인하고 각 파일의 처음/중간/끝에서
  12,288건씩, 총 73,728개 기록의 파형을 대조했다. Q220 전체 및 품질 통과 Q40·PSD가 정확히 일치했다.
  잘린 gate의 과거 Q40 표본 반복 차이는 `migration_verification.json`에 별도 기록했다.
- 기존 회귀 테스트 403개 + 새 파형/PSD/외부 메타데이터 검증 5개 통과.
  새 실패 경계, 잘못된 교정 연결, PSD 모델 변경, 시간 이동/역순/뮤온 대조의 PSD 조건을 확인했다.
- 검증 export 후보 CSV 612행의 전체 필드가 Parquet과 정확히 일치, 묶음 101개 파일 검증 통과.
  과거 DAY4 export 재열기도 통과했다. 새 그래프 4종은 GUI와 같은 렌더러로 확인했다.

코드 진입점:
`jobs/truck.py`(입력·프로필), `contracts/pulse.py`(정의), `features/pulse.py`(공통 DSP/선원 반응),
`selection/pairs.py`(공통 역할 컷), `selection/pulse_diagnostics.py`(컷 비교),
`reporting/pulse.py`(통합·그림). 이들을 우회한 별도 타임매칭 스크립트를 추가하지 않는다.

재검증 도구는 `tools/validate_truck_migration.py --help`에 있다.
pytest는 기존 폴더 간 `conftest` 이름 충돌 때문에 폴더별로 실행한다.
새 테스트는 `.venv-s08/bin/python -m pytest tests/truck -q`이다.

이번 실행은 통합 검증 표본이며 현재/향후 전체 트럭 데이터의 최종 물리 분석을 다시 끝낸 것은 아니다.
다음 분석자는 완료된 파일 전체로 새 입력 스냅샷을 만들어 실행하고,
주차 위치·주행 구간·측정 종료 시각을 별도의 운용 기록과 함께 해석해야 한다.
