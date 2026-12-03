# 필드 측정 프레임워크 확장 — v0.2.0

검출기 조성, 측정 위치, run 종류를 저장하고 분석 결과까지 추적한다. 기존 DAY4 결과와 후보 선택 알고리즘은 유지한다. **새 조성의 물리 교정과 절대 IBD 효율이 완료됐다는 뜻은 아니다.**

## GUI에서 시작

```bash
./run_gui.sh
```

오른쪽 **필드 측정** 탭을 연다. 이 PC의 기본 실행은 중앙 선원 프로젝트도 함께 불러온다. DAY4 결과 없이 측정 도구만 열려면 `./run_gui.sh --campaign configs/campaigns/next_field_template.json`을 사용한다. 내부에 `측정 등록`, `거리 비교`, `선원 파형·PSD` 화면이 있다.

1. `프로젝트 열기`로 다음 중 하나를 선택하거나 `새 측정 프로젝트`를 만든다.
   - `configs/campaigns/container_a.json`: 사용자 확인을 반영한 기존 검출기의 중앙 선원 4개 run. 배경으로 추측한 파일을 자동 등록하지 않는다.
   - `configs/campaigns/next_field_template.json`: 새 Gd/DIN 구성과 위치 A의 빈 양식. 농도·거리·HV 등의 실제 수치는 미확정이다.
2. 검출기 구성을 추가한다. Gd 농도와 그 질량/부피 기준, 원소 Gd/화합물 기준, DIN 혼합비와 기준, 액체 배치·충전량·HV·차폐·geometry 버전을 기록한다. **모르는 수치는 빈칸, DIN 미사용이 확인됐으면 0**을 입력한다.
3. 측정 위치를 추가한다. 거리, 거리 불확실성, 기준점, 검출기 방향과 주변 차폐를 기록한다.
4. run을 추가하고 종류를 선택한다: 원자로 ON/OFF, 선원, 선원 제거 배경, 환경 배경, 시운전. 선원 run에는 선원 이름과 배치가 필요하다. 동일 ROOT를 여러 run에 중복 등록할 수 없다.
5. 같은 run의 ROOT 파일을 선택한다. 여러 파일이면 **part 순서를 실제 시간 순서로 지정**한다. 파일명에 `partNN`이 없어도 된다. 서로 다른 거리·액체·선원 상태의 파일을 한 run에 넣지 않는다. 이동·설정 변경 시 새 run을 만든다.
6. `ROOT 검증·등록`으로 새 manifest JSON을 만든다. 파일 전체 SHA256, 최신 ROOT tree, 메타데이터, 시간 역행·경계 검사를 실행한다. 기존 manifest를 덮어쓰지 않는다. 여러 파일의 순서가 기록된 측정시간과 충돌하면 등록이 실패한다.
7. `프로젝트 저장 / 다른 이름`으로 등록 경로까지 저장한다. GUI의 편집은 메모리에 유지되므로 종료 전 저장한다.

시각은 선택 항목이며 입력할 때 `2026-09-15T10:00:00+09:00`처럼 시간대를 명시한다. 이 시각과 온도·출력은 사용자 측정 기록이다. ROOT에 기록된 DAQ 시간이나 live time을 대신하지 않는다.

## 일반 측정 run 분석

`이 run 분석 준비`에서 이 측정에 사용할 분석 profile JSON을 직접 선택한다. 기존 `교정·cut` 화면에서 검토한 뒤 전체/preview 분석을 실행한다. 새 조건이 manifest와 job, 결과 fingerprint에 포함된다. **측정 정보를 등록해도 energy/time cut은 자동 최적화되지 않는다.**

선원과 선원 제거 배경은 일반 IBD 선택으로 실행하지 않는다. 미기록 veto를 무신호로 바꾸거나 ch2 OR ch3 규칙을 변경하지 않는다. 현재 파형 작업은 선원 종류에 관계없이 단일 기록의 응답을 조사하는 별도 도구다.

새 측정 조건이 포함된 결과를 export하면 `summary.json`의 `measurement_context`와 HTML/Markdown 보고서에도 조성·위치·run 종류가 표시된다. 기존 결과 파일은 수정하지 않는다.

## 교정 적용 조건

교정은 run의 `calibration_artifacts`에 명시적으로 선택한다. 다른 run을 위해 새 교정을 등록해도 기존 run의 조건은 바뀌지 않는다.

기존 교정 artifact의 SHA256, DSP 정의, 유효 segment·에너지 범위·이득 조건 검사를 유지한다. 새 측정 프로젝트에는 추가로 `CalibrationBinding`이 필요하다.

- 교정 artifact SHA256
- 검출기 구성 전체의 fingerprint
- DSP fingerprint
- 적용을 허용한 정확한 DAQ config SHA256 목록
- 해당 적용을 뒷받침하는 측정 근거

`교정 적용 조건 등록`에서 artifact와 근거를 입력한 뒤 **새 manifest를 생성**한다. 등록 버튼이 새로운 에너지 교정을 fit하거나 기존 교정의 유효 segment를 늘려주지는 않는다. 실제 새 교정 artifact는 새 측정과 그 유효 구간으로 작성해야 한다.

조성·HV·광학 조건이 바뀌면 새 구성 ID를 사용한다. 기존 구성이나 위치를 수정하면 그 조건으로 저장했던 manifest/결과는 현재 프로젝트와 불일치하게 되어 분석 준비·비교에서 차단된다. 이전 결과를 유지하려면 당시 구성을 남기고 새 구성을 추가한다.

## 선원 파형·PSD

1. `측정 등록`에서 검증된 선원 run을 선택한다.
2. `선원 파형·PSD`에서 필요하면 동일 구성의 감마 선원 또는 선원 제거 배경 run을 비교 대상으로 선택한다.
3. total/tail 구간, baseline 길이, 시작 entry와 최대 record 수를 정한다.
4. 그래프 생성 후 PNG/PDF/CSV/JSON을 새 폴더에 저장한다.

현재 구현은 **ROOT 내부의 ch0/1 파형**을 읽는다. RAW에만 파형이 있는 입력은 이 도구에서 아직 지원하지 않는다. 전체 ROOT SHA256을 등록 값과 확인하고, 등록된 tree cycle의 정확한 entry를 읽는다. 두 채널만 기록한 선원 데이터도 분석할 수 있다.

기본값은 2 ns/sample, 14 bit, falling pulse, 첫 100 samples baseline, peak 기준 total `[-20,300)` ns, tail `[40,300)` ns, 앞에서 최대 5000 records다. 모든 gate는 2 ns 격자에 맞아야 한다. **이 값은 탐색 시작값이며 새 액체에 최적화된 값이 아니다.** `entry_start`는 part 순서대로 연결한 run의 record 순번이고, 출력에는 원본 part·entry·source ID와 실제 읽은 구간을 보존한다.

각 채널에서 baseline 평균을 빼고 polarity를 맞춘 뒤 적분한다. 두 채널의 total 및 tail 전하를 각각 합산하여 `sum(Q_tail) / sum(Q_total)`을 그린다. 기존 schema3 60 ns `Charge`와 다른 관측량이므로 기존 교정을 그대로 적용하지 않는다. 단위는 MeV가 아닌 ADC sample이다.

미관측 채널, 짧거나 비정상인 파형, ADC rail, baseline과 겹치거나 끝이 잘린 gate, 양수가 아닌 total을 구분한다. 기본 최소 peak는 10 ADC이면서 baseline RMS의 5배 이상이다. 상세 설정은 CLI의 `PsdSettings` JSON에서 바꿀 수 있다. 잘린 tail을 0으로 채우거나 비율을 임의로 0–1로 잘라내지 않는다. 포화 검사는 기록 전체에 적용하는 보수적인 탐색 조건이다.

표시하는 것은 선택한 연속 entry 구간의 산점도와 비정규화 histogram이다. 전체 run의 대표 표본·입자 분율·중성자 검출률이 아니다. 자동 pileup 분류, 전자/중성자 truth 라벨, 에너지별 PSD 효율·누설 검증, 학습/검증 분리, PSD cut 적용은 아직 구현하지 않았다. **IBD 분석 설정의 `psd_enabled=False`는 유지한다.** 포획 delayed 감마까지 중성자 산란 파형으로 라벨링하지 않는다.

## 거리별 결과 비교

각 run에서 `완료 결과 연결`을 실행한다. 결과의 무결성과 측정 조건, 원본 파일, 전체 run 범위를 검사한다. preview와 일부 part 결과는 전체 run 결과로 연결할 수 없다. 같은 원본 내용이 중복된 결과도 중복 합산하지 않는다.

`거리 비교`에서 결과를 검증하고 그래프를 만든다. 점을 검출기 구성·run 종류·cut 정의별로 구분하고 거리 불확실성을 가로 오차막대로 표시한다. 거리나 양의 분석 노출이 없으면 점은 그리지 않지만 표/JSON에는 상태를 남긴다. 오류가 난 run은 제외 이유를 표시한다.

세로축은 다음 값이다.

```text
통과 후보 수 / analysis_exposure_s × 86400
```

DAQ live time과 analysis exposure를 구분하여 내보낸다. 원자로 출력도 기록값으로 보존하지만 자동 보정하지 않는다. **배경 제거 IBD 신호율, ON/OFF 차감, 효율 보정, 거리 비율 fit, 통계 유의도가 아니다.** 표에는 config·calibration·manifest fingerprint가 남는다. 서로 다른 조성·교정·cut의 후보율을 직접 IBD 효율이나 1/r² 검증으로 해석하지 않는다.

## CLI

```bash
.venv-s08/bin/ibd-analysis campaign-validate configs/campaigns/container_a.json

.venv-s08/bin/ibd-analysis campaign-import configs/campaigns/container_a.json \
  --run Cf_centre --output /새/결과/경로/Cf_manifest.json

.venv-s08/bin/ibd-analysis campaign-psd configs/campaigns/container_a.json \
  --runs Cf_centre Co60_centre --output /새/결과/경로/psd

.venv-s08/bin/ibd-analysis campaign-compare /프로젝트/campaign.json \
  --output /새/결과/경로/comparison
```

CLI `campaign-import`는 성공 시 프로젝트의 manifest 경로도 갱신한다. `campaign-psd`에서 비교할 모든 run은 먼저 검증·등록해야 한다. `--settings settings.json`으로 `PsdSettings`를 지정할 수 있다. 기존 `run`, `gui`, `export`, `verify-export` 명령은 계속 사용할 수 있다.

## 다음 개발에 남은 범위

새 액체에 대한 에너지 응답 fit, 중성자 포획시간 fit, 에너지별 PSD 수용률/누설 평가와 검증된 cut 연결, 독립 veto 시각/DAQ live-time 입력 어댑터, 위치별 ON/OFF·우연쌍·상관 배경 모델과 오차 전파, 새 조성의 검증된 MC·절대 효율은 별도 작업이다. 현재 reader는 기존 DT5730/schema3 시간·ADC 정의를 검사하며 새 DAQ 형식까지 일반화된 것은 아니다.

원자료 저장 방식은 현장 출발 전에 실제 DAQ로 점검해야 한다. 등록된 원자로 출력 로그 경로와 geometry 참조는 사용자 참고 정보이며, 현재 버전은 해당 외부 파일의 내용으로 물리 계산을 수행하지 않는다.
