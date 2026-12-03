# DAY4 기반 IBD 후보 분석 GUI 개발 계획

작성: 2026-09-11 KST · 작업 위치: `/home/sgwon/MD/analysis_code/IBD` · 상태: **데이터 조사와 개발 계획 완료, GUI 구현 전**

이 문서는 후속 Codex 세션의 공통 작업 명세다. 세션별 그대로 사용할 지시문은 [CODEX_SESSION_TASKS_KO.md](CODEX_SESSION_TASKS_KO.md)에 있다. 구현 중 새로운 증거가 나오면 이 문서와 결정 기록을 갱신하되, 확인된 사실·사용자 입력·탐색용 설정을 구분한다.

## 1. 목표와 첫 버전의 완료 조건

DAY4 ROOT를 읽고, 채널 품질·시간·교정을 확인한 뒤 prompt–delayed coincidence와 **ch2 OR ch3 뮤온 veto**를 적용해 재현 가능한 IBD 신호 **후보**를 추출하는 로컬 데스크톱 GUI를 만든다. 사용자는 후보 한 쌍이 왜 남았는지, 어떤 cut에서 제외되는지, 우연동시계수 배경을 빼면 어떤 시간상관이 남는지를 직접 확인할 수 있어야 한다.

첫 버전의 결과 명칭은 `탐색적 IBD 후보` 또는 `prompt–delayed 후보`다. 에너지 교정과 상관 배경 검증 없이 검출된 중성미자 수·순수 IBD rate로 표시하지 않는다. 이는 GUI 개발을 막는 조건이 아니라 결과 해석의 단계 구분이다.

완료 조건:

1. 전체 58파일을 메모리 제한 안에서 처리하고 입력 누락·중복·시간 재시작을 진단한다.
2. CLI와 GUI가 같은 설정으로 정확히 같은 후보 ID 집합·cutflow·노출시간 계산을 만든다.
3. ch2 단독, ch3 단독 신호가 모두 뮤온 tag를 만든다. 두 채널 AND나 두 veto의 시간 일치를 요구하지 않는다.
4. 후보표, prompt/delayed 분포, 시간차, veto 이전/이후 비교, 배경 대조, part별 안정도를 탐색하고 저장할 수 있다.
5. 후보에서 원본 파일·entry·채널값을 찾을 수 있다. RAW가 연결된 사건은 4채널 파형을 볼 수 있고, 없는 사건은 그 상태를 표시한다.
6. 데이터·교정·cut·코드 버전과 배경 정규화까지 저장하여 GUI 없이 동일 결과를 재생성할 수 있다.
7. RAW 미연결, PSD 부재, 미측정 DAQ dead time 상태에서도 가능한 scalar 분석이 정상 작동한다.

이번 작업에서는 계획과 조사 자료만 생성했다. 기존 raw/ROOT, 이전 분석 결과, simulation 파일은 수정하지 않았다.

## 2. 실제 조사 결과

### 2.1 입력과 시간

이번에 직접 ROOT를 열어 얻은 수치다. 모든 파일의 metadata와 전체 사건의 TTT·ID·counter·mask·record length를 검사했다. 전하·진폭·peak time·baseline은 **part01/29/58의 전체 사건**을 검사했고, 그 분위수는 각 파일에서 101 entry 간격의 표본이다. 이 세 파일의 품질 수치를 전 기간 전수 결과로 해석하지 않는다.

| 항목 | 확인값 | 개발상의 의미 |
|---|---|---|
| 입력 | `.../data/field_test/DAY4/full_run_run001_part01_prod.root` ~ `part58` | 숫자 part 순으로 inventory 생성 |
| 파일 수·크기 | 58개, 2,740,790,142 bytes ≈ 2.553 GiB | 전체 배열 적재 대신 선택 branch와 chunk 사용 |
| 총 사건 | **31,336,798** | 실제 scale을 수용하는 cache·worker 설계 |
| tree | `phys_tree`, 46개 scalar branch, 동일 schema | `phys_tree;2` 최신 cycle만 읽음; `;1`을 추가 입력으로 세지 않음 |
| run number | 모든 파일 1 | RunNumber+EventID만으로 전역 ID를 만들 수 없음 |
| 기록 채널 | 모든 entry `ChannelMask=15` = ch0–3 | mask는 기록 유무이며 hit bit가 아님 |
| record length | 1030 samples, 2 ns/sample = **2.060 μs** | ROOT에는 파형 sample 자체가 없음 |
| TTT 단위 | raw count **8 ns**, observable resolution **16 ns** | TTT에 16 ns를 곱하지 않음 |
| part별 elapsed 합 | **208,743.099596752 s = 57.984194 h** | 이는 측정된 DAQ live time이 아님 |
| 전체 관측 평균율 | **150.1214 records/s** | 위 elapsed 합 기준 |
| metadata 시각 | 2026-09-05 09:22:15 ~ 09-07 19:34:47 KST | 초 단위 절대시각은 장기 안정도 그림용 |
| part 사이 | 57번 TTT 재시작, metadata 공백 13–14 s씩 총 752 s | DAY4 part를 서로 다른 시간 segment로 취급 |
| 파일 내부 | TTT 역전/동일값 0, EventID·board counter 불연속 0, 읽기 오류 0 | 검사한 컬럼의 연속성 확인; 모든 파형 품질 확인을 뜻하지 않음 |
| 손실 metadata | 58개 모두 lost_events=0 | accepted trigger counter 누락 기준이며 trigger busy 손실과 다름 |
| DAQ dead time | 모든 파일 `DeadTimeMeasurementAvailable=0` | 손실 0을 100% live time으로 바꾸지 않음 |
| recorded windows 합 | 64.55380388 s | record 길이×개수이며 live time·뮤온 관측 효율이 아님 |

파일 내부 **인접 기록** 간격이 2 μs 미만인 경우는 0, 5 μs 미만 55,893, 200 μs 미만 1,275,648회다. 에너지·veto·multiplicity cut 전 수치이고 모든 조합의 pair 수나 IBD 후보 수가 아니다. 짧은 간격의 수용률은 trigger/recording 제약을 별도로 검증해야 한다.

독립 조사 근거: [day4_summary.json](docs/inspection/day4_summary.json), 파일별 전체 metadata/검사값 [day4_inventory.json](docs/inspection/day4_inventory.json), 실행 코드 [inspect_day4.py](tools/inspect_day4.py).

### 2.2 채널·트리거·DSP

| 항목 | 확인 결과 | 반드시 지킬 해석 |
|---|---|---|
| 사용자 채널 정의 | main ch0/1, veto ch2/3 | 역할을 자동 추정해서 바꾸지 않음 |
| self trigger | mask=3, pair logic=AND, global trigger readback=1 | main 두 채널로 받아들여진 트리거에 편향된 데이터 |
| veto trigger | ch2/3 `trigger_enabled=false`, `not_used_record_only` | 독립적인 veto-only 뮤온 history는 없음 |
| main HW threshold | 15 mV, delta 123 ADC, falling polarity | 오프라인 cut이나 veto threshold와 구분 |
| DSP | `WaveformDspSchema=3` | schema별 adapter 필요 |
| `Charge_CH*` | baseline을 뺀 signed 합, global peak 기준 `[-20,+40) ns`, 30 samples | ADC·sample 단위이며 MeV 아님 |
| `ShortCharge_CH*` | `alias_of_charge` | `1-ShortCharge/Charge`를 PSD라고 만들지 않음 |
| `PulseStart_T0_CH*` | 실제로 waveform 안의 polarity-corrected peak sample 시각 | onset/CFD/절대시각으로 오인하지 않음 |
| `SoftwareCoincidenceWindowNs=20` | metadata; producer는 이 값으로 사건을 필터하지 않음 | 원하는 main timing cut은 분석에서 별도 정의 |

현재 로컬 producer 코드에서 확인한 생성 의미와 실제 DAY4 embedded schema/semantics가 일치한다. 로컬 HEAD와 DAY4 생성 commit은 구분해서 provenance에 남긴다. 상세 경로·줄 번호: [existing_code_audit.md](docs/inspection/existing_code_audit.md).

**중요한 품질 관찰:** 대표 세 part에서 `baseline−pulse_height≤1 ADC`인 비율은 main ch0 약 17%, ch1 약 20%다. ADC 하한 도달의 scalar proxy이며, 파형의 plateau 길이까지 확인한 saturation label은 아니다. 후보 에너지 분석에서 이 사건을 보정 없이 정상 에너지로 다루지 않는다. 다만 큰 뮤온 tag를 잃지 않도록 veto tag는 에너지·saturation cut보다 먼저 만든다.

part58의 ch2 `height>30 ADC` 비율은 약 20.43%로, part01 13.58%, part29 13.83%보다 높다. 30 ADC는 여기서 분포 점검용 값이다. 원인은 전수 파형 분석으로 확정하지 않았으며, 잡음/threshold 안정도와 구간별 품질을 확인할 필요가 있다. ch2에 잡음이 있다는 이유로 ch3만 사용하는 설정으로 자동 변경하지 않는다.

### 2.3 geometry와 실제 설치의 구분

실제 DAY4 기준은 사용자 설명인 **0.1% Gd-LS, HDPE 100 mm + Pb 50 mm, 차폐 뒤 나란한 veto, ch2 OR ch3**다. 0.1%의 질량/부피 기준과 실제 충전량은 아직 문서화되지 않았다.

`/home/sgwon/MD/simulation/ratdb/MD/MD.geo`에서 확인한 내용:

- 주 LS volume: 1000×170×170 mm, end ports 포함 full-fill 약 **28.964 L**. 실제 DAY4 full-fill 여부는 별도 확인한다.
- 현 MC는 모든 면의 HDPE 100 mm 바깥에 Pb 50 mm를 둔 중첩 geometry다. 현장 차폐의 면·틈·방향까지 같다고 가정하지 않는다.
- **veto volume/PMT ch2·3가 활성 geometry에 없다.** 따라서 현재 MC로 veto coverage를 계산하지 않는다.
- `GdLS_RENE`의 Gd 질량분율은 **0.00499250 ≈ 0.49925 wt%**로, DAY4 0.1%와 다르다.
- MC ch0=+x, ch1=−x지만 실제 케이블 방향의 근거는 없다.
- 기존 `studies/ibd_fill_comparison/ibd_prompt.mac`은 **`neutron false`인 prompt-only MC**다. delayed capture·capture time·IBD selection 효율 검증에 바로 쓰지 않는다.

치수, material API 근거, SHA256: [geometry_audit.md](docs/inspection/geometry_audit.md). 초기 GUI에는 사용자 설정과 simulation reference를 나란히 표시하되, 실제 배치를 모르는 부분을 정확한 3D 모델처럼 그리지 않는다.

### 2.4 기존 DAY4 분석의 재사용 범위

`/home/sgwon/MD/data/field_test/analysis_20260909`에 이전 분석과 후보·tag·일부 파형 cache가 있다. 새 framework는 이를 검증 가능한 **이전 분석 가져오기** 기능으로 수용한다.

- 최신 과거 결과 경로는 `day4/coincident_veto`, 과거 global-peak 결과는 상위 `day4`다. 전자는 235,987쌍, 후자는 238,375쌍의 탐색 후보를 보고한다. **새 분석이 반드시 맞춰야 할 정답 수치는 아니다.**
- 과거 최신 tag에는 main에 대한 ±100 ns 조건이 있다. 이번 사용자 지시의 채널 OR에 그 시간 조건을 몰래 추가하지 않는다. `legacy_inband_veto`라는 별도 재현 profile로만 유지한다. 상위의 과거 global-peak 버전도 peak 위치에 시간 조건을 적용했으므로, 새 기록창 전체 OR 기본 정책과 같지 않다.
- 기존 58개의 in-band tag cache는 scalar에 없는 waveform-derived 정보를 담는다. 매칭된 원본 fingerprint, 알고리즘·threshold·시간창을 보존해야 한다. 저장된 30/123 ADC·±100 ns 조건 외의 임의 threshold/시간창으로 재해석하지 않으며, `recorded_peak_or`에 주입하지 않는다. 필요한 RAW가 없으면 변경한 in-band 모드는 unavailable이다.
- 과거 NPZ 후보는 float64 행렬에 ID를 포함한다. 새 테이블에서는 ID를 integer/string으로 저장하고, 과거 `file_index`는 이전 input manifest로 해석한다. DAY4 part 번호와 동일하지 않다.
- 현재 58파일의 `ResolvedRawInputPath`가 모두 존재하지 않으며 DAY4 폴더에도 `.dat`가 없다. 일부 검증용 파형 cache는 있다. **모든 후보에 파형을 제공할 수 있다고 약속하지 않는다.**
- 이전 charge→NPE는 gain=10⁷ 가정의 **명목 NPE**다. 측정 SPE 보정이나 MeV 교정과 구별한다.

세부 cut·cache·재현 제약: [prior_day4_audit.md](docs/inspection/prior_day4_audit.md). 기존 산출물은 읽기 전용으로 두고, 새 결과는 새 configuration hash의 디렉터리에 쓴다.

## 3. 핵심 분석 원칙

### 3.1 시간축과 사건 ID

- 한 `phys_tree` entry는 이미 4채널 record다. ch0와 ch1을 별개의 사건처럼 다시 시간 매칭하지 않는다.
- 입력 ID는 `file_sha256 + tree_name/cycle + entry_index`로 구성한다. EventID·BoardEventCounter·part·run은 별도 보조 필드다. 실제 hash 계산은 새 ingestion에서 한 번 수행하고 cache한다.
- `SyncTime_TTT`는 uint64로 보존한다. segment 안에서 정수 차를 낸 뒤 8 ns를 곱한다. 큰 Unix float에서 두 시각을 빼는 방식은 쓰지 않는다.
- DAY4 각 part를 독립 `segment_id`로 둔다. 현재 57개 경계에서는 pairing·veto window·off-time shift를 연결하지 않는다.
- chunk 경계는 물리적 segment 경계가 아니다. 같은 segment의 chunk 경계에서는 pairing·veto·multiplicity 상태를 이어가야 한다.
- v1 pair 기준은 trigger TTT다. peak 시각 보정은 record reference·trigger 위치·채널 offset을 검증한 선택 기능으로 둔다. wall-clock은 초 단위 metadata로 그리되 μs 정밀 동기 시각처럼 사용하지 않는다.

### 3.2 veto: 사용자 OR를 모든 처리 단계에서 보존

```text
signal_c = 해당 채널이 기록·해석 가능하고, 설정한 유효 pulse 판정을 만족
muon_tag = signal_ch2 OR signal_ch3
```

기본 signal 판정의 시작점은 채널별 noise 분포를 보고 정한 peak-height threshold다. baseline 근처의 양수 최대값이나 `Charge>0`만으로 신호라고 하지 않는다. veto는 기록만 된 채널이므로 main HW threshold 123 ADC를 그대로 복사하지 않는다.

**기본 정책:** 기록된 waveform 구간 어디에서든 ch2 또는 ch3의 유효 신호가 확인되면 tag한다. ROOT-only일 때는 global peak-height를 이용한 `recorded_peak_or` 모드로 구현하고, timing/multipulse 검증 수준을 표시한다. RAW 연결 시 pulse 탐색으로 보강한다. ±100 ns in-band는 과거 결과를 비교하는 명시적 옵션이며 기본 판정의 필수 조건이 아니다. 어느 모드에서도 ch2 AND ch3를 요구하지 않는다.

| ch2 상태 | ch3 상태 | 결과 |
|---|---|---|
| 신호 | 무신호/미관측 | tag=true |
| 무신호/미관측 | 신호 | tag=true |
| 유효한 무신호 | 유효한 무신호 | tag=false |
| 미관측/손상 | 무신호/미관측/손상 | tag=unknown |

`unknown`은 조용히 무신호로 변환하지 않는다. 기본 후보 선택에서는 제외 사유로 집계하고, 사용자가 진단 표에서 확인할 수 있게 한다.

veto 처리는 두 요소를 분리한다.

1. **동일 record 제외:** prompt 또는 delayed record에 muon_tag가 있으면 제외.
2. **기록된 뮤온 전후 제외:** 기본 기준시각은 해당 record의 trigger TTT이고 구간은 `[t_mu−pre_ns, t_mu+post_ns)`다. 이 구간의 합집합을 만들고 prompt와 delayed 양쪽을 확인한다. pulse 기준시각으로 바꾸려면 record/trigger offset 검증과 별도 config가 필요하다. 필요 시 pair 사이의 muon 및 multiplicity도 검사한다. pre-veto가 양수이면 미래 tag를 확인하는 lookahead 전에는 pair를 확정하지 않는다.

veto history는 모든 원시 record에서 먼저 만들어야 한다. main 에너지·품질 cut 후 남은 사건만으로 history를 만들면 큰 뮤온이나 포화 사건을 잃는다. 여러 veto 창이 겹칠 때 합집합으로 시간을 계산한다. 동일 record 안에 복수 veto pulse가 있으면 RAW 모드에서 pulse 시간을 보존하며, scalar 모드는 global-peak 시각/record 기준의 제한을 남긴다.

**해석 한계:** ch2/3는 독립 trigger를 만들지 않으므로 이 history는 `observed_muon_tags`다. tag가 없다는 것은 기록된 window 안에서 tag되지 않았다는 뜻이다. 모든 통과 뮤온 제거, 완전한 cosmogenic veto 효율 또는 veto singles rate라고 표시하지 않는다.

이 데이터 전체의 물리적 관측 한계와 **기록 stream의 손상·누락·잘린 history**는 구분한다. 정상적인 모든 trigger 사이를 unknown 구간으로 만들면 분석이 성립하지 않는다. observed-tag 분석은 기록 stream을 대상으로 작동하고, veto 채널/시각의 손상이나 구간 시작·끝에서 필요한 context가 없을 때 별도 unknown/truncated를 둔다. main만 품질 부적합인 record의 유효 veto tag는 계속 사용한다.

### 3.3 전하·교정·품질

우선 사용할 main 관측량은 `Q0`, `Q1`, `Qsum=Q0+Q1`, 비대칭 `(Q0−Q1)/(Q0+Q1)`, main peak time difference, 채널별 height/baseline이다. 분모가 0 이하이거나 비유한 값이면 invalid status를 둔다. geometric-mean charge와 위치 proxy는 유효성과 교정이 검증된 후 추가한다.

관측량은 `ADC_sample`, `nominal_NPE`, `calibrated_NPE`, `calibrated_MeV`와 각각의 교정 근거를 구분한다. 검증된 직접 ADC-charge→MeV 교정도 허용하며 SPE/NPE 중간 단계를 의무화하지 않는다. 에너지 cut UI는 사용하는 단위를 항상 보여주고, MeV calibration이 없으면 MeV cut 실행을 허용하지 않는다. ADC 또는 명목 NPE 탐색은 계속 가능하다.

교정 파일에는 채널, 적용 시간/part, HV/gain 근거, DSP schema, `[-20,+40) ns` 적분 정의, input range·sample period·termination, fit 범위·불확도·유효 에너지 범위를 저장한다. 기존 SPE/Compton/MC 보정은 적분창·광학·위치·트리거 차이를 확인한 후 가져온다. source edge를 photopeak로 임의 취급하지 않는다.

품질 항목: 누락 채널, 비유한 값, baseline drift/outlier, record 경계 peak 및 적분창 잘림, ADC rail proxy, main timing, threshold turn-on, pileup/afterpulse 의심, 시간 구간별 rate 변화. ROOT scalar로 판단 불가능한 baseline RMS·pileup·정확한 plateau 길이는 `unavailable`로 둔다. schema3의 ShortCharge alias를 이용한 PSD 기능은 비활성 상태로 표시한다.

### 3.4 prompt–delayed 선택

IBD의 prompt와 neutron capture delayed의 시간상관을 탐색한다. Gd capture의 총 γ cascade 에너지가 약 8 MeV여도 작은 단면의 검출기에서는 γ escape 때문에 보이는 에너지가 달라진다. 큰 검출기의 6–12 MeV delayed cut을 이 데이터에 그대로 이식하지 않는다. 이 방향은 compact Gd-LS 검출기의 누설 에너지와 배경 분석 사례를 참고한 설계 판단이다. [Nucifer 원 논문, 에너지 선택과 배경](https://arxiv.org/html/1509.05610v2)

선택 순서:

1. 입력·시간 validity와 선택한 good-time interval 결정.
2. 모든 record에서 veto tag/history 생성.
3. main 품질과 교정 유효성에 따라 single-event features 생성.
4. prompt-like, delayed-like charge/energy 범위를 각각 선택.
5. 같은 segment의 유효한 연속 관측 구간에서 `dt_min ≤ t_delayed−t_prompt < dt_max`인 쌍 생성.
6. 양쪽 record tag 및 관측된 muon veto interval 적용.
7. multiplicity·모호한 pair 정책 적용.
8. 단계별 cutflow와 모든 탈락 이유 mask를 저장.

pair 정책은 먼저 **가능한 모든 ordered pair**를 생성하고, 기본 최종 profile은 명시된 multiplicity window에서 추가 main-like 사건이 없는 isolated pair로 제한한다. multiplicity가 세는 event population·에너지 문턱·시간 범위, prompt/delayed 공유 정책을 config에 둔다. 가까운 사건 하나만 고르는 greedy 알고리즘은 기본값으로 쓰지 않는다. 탐색용 all-pairs 표와 isolated 후보표는 서로 구분한다.

같은 segment여도 중간에 필요한 관측을 보장하지 못하는 bad-time interval이 있으면 연결하지 않는다. pair·multiplicity·관측 veto context가 segment/GTI 경계에서 잘리면 `truncated/unknown`으로 집계해 기본 제외한다. 경계 clipping만 하고 통과시키지 않는다. 대안 acceptance 정책은 별도 profile로 검증한다. event 하나의 main 품질 cut이 자동으로 veto history 전체의 시간 공백이 되는 것은 아니다.

초기 탐색 예시: `dt=5–200 μs`, threshold·동일 record veto를 적용한 charge-space 분포부터 확인한다. 하한 2/5/10 μs, 상한 100/200/500 μs와 관측 muon 후 veto 길이를 비교할 수 있게 한다. **이 수치들은 선택 완료값·효율 보장값이 아니다.** Gd 농도만으로 capture time을 고정하지 않고, control sample과 지연 분포·DAQ 수용률로 결정한다. 최종 cut은 개발용 part와 검증용 part를 분리한 뒤 동결한다. 검증용 데이터에서 결과가 좋아지도록 반복 최적화하지 않는다.

## 4. 배경과 시간 정규화

GUI에서 최소한 다음 네 가지를 나란히 비교한다.

| 대조 | 목적 | 처리 조건 |
|---|---|---|
| off-time / time-shift | 우연동시계수 추정 | 여러 shift, 같은 segment 및 안정 구간, 유효 pair 기회와 veto/multiplicity 수용률 보정 |
| 역방향 prompt/delayed | 시간상관 비대칭 점검 | 동일 에너지·품질 정의; 단순한 완전 배경으로 가정하지 않음 |
| muon-tagged / post-muon | cosmogenic correlated sample 확인 | 불완전한 observed muon coverage를 유지 |
| reactor OFF / 조건 맞춘 background | reactor-independent 성분 점검 | 실제 운전 로그와 detector setting이 확인될 때만 비교 |

time shift는 같은 event를 여러 번 사용하여 표본 간 상관이 생길 수 있다. 창 길이 비율만으로 무조건 정규화하거나 `sqrt(N)/Nshift` 오차를 붙이지 않는다. segment/시간 블록별 유효 노출 및 동일 cut 수용률을 평가하고 block bootstrap 또는 재사용 공분산을 포함한 방법으로 오차를 확인한다. 작은 합성 표본에서 독립 Poisson 기대값을 검증한다.

`N_excess = N_onwindow − α N_offwindow`의 α 정의와 불확도를 출력한다. 독립 표본일 때의 분산과 shared-event covariance가 필요한 경우를 구분한다. **isolated profile의 on/off multiplicity 수용률이 검증되지 않으면 해당 excess를 검증된 보정 결과로 출력하지 않고 미검증 상태로 둔다.** 우연동시계수 배경을 뺀 excess에도 fast-neutron, cosmogenic capture, afterpulse/pileup 등 correlated background가 남을 수 있다. capture-like 시간상관만으로 IBD를 확정하지 않는다. 이 배경 구분은 [Nucifer 원 논문 §V](https://arxiv.org/html/1509.05610v2)의 분석 사례를 참고한다.

시간량은 다음을 별도 컬럼으로 저장한다.

- `elapsed_observed_s`: 각 segment first–last TTT span.
- `good_time_s`: 명시적으로 제외한 bad intervals 이후 시간.
- `observed_veto_excluded_s`: good intervals 안의 veto interval 합집합 길이.
- `analysis_exposure_s`: 적용한 시간 제외 후 분석 노출. pair/multiplicity/edge 수용률의 계산 정의도 별도 저장.
- `daq_live_time_s`: 측정 근거가 없으면 null.
- `pair_acceptance`: dt·segment edge·multiplicity·veto의 유효 pair 관측 기회. single-event exposure와 같다고 가정하지 않음.

DAQ dead time, 하한 시간 수용률, trigger 효율이 미검증이면 보정된 절대 IBD rate를 출력하지 않는다. observed candidate rate는 분모의 정확한 이름과 함께 제공한다. 전체 record window 합 64.55 s를 분모로 쓰거나 57.98 h를 측정된 DAQ live time이라고 부르지 않는다.

## 5. GUI 설계

초기 대상은 이 Linux workstation의 로컬 데스크톱 분석이다. 권장 구조는 **Python 분석 backend + PySide6/Qt Widgets + PyQtGraph + Matplotlib export**다. 큰 파일 처리와 수십만 후보 표 탐색이 필요하므로 GUI와 계산을 분리한다. Uproot의 branch/chunk 읽기와 Qt의 worker signal 구성을 활용하는 설계다. [Uproot iterate 문서](https://uproot.readthedocs.io/en/latest/uproot.behaviors.TTree.TTree.html#iterate), [Qt QThread 문서](https://doc.qt.io/qtforpython-6/PySide6/QtCore/QThread.html)

| 화면 | 필수 내용 | 사용자 행동 |
|---|---|---|
| 데이터·설정 | part inventory, 채널 역할, geometry 차이, 교정·RAW 연결 상태, 시간 공백 | 폴더 불러오기, profile 선택, RAW root 경로 연결 |
| 데이터 품질 | part/시간별 rate·baseline·height·rail proxy, CH2/3 각각과 OR 비율 | 구간 선택, 제외 이유 확인, DQ interval 저장 |
| 교정·cut | ADC/NPE/MeV 단위, main/veto threshold, timing, Δt, multiplicity, muon window | profile 복제·비교, preview 후 전체 실행 |
| coincidence·배경 | Qp–Qd 또는 Ep–Ed, Δt, 전후 cutflow, off-time/역방향/뮤온 대조 | bin/구간 선택, 설정별 차이 보기 |
| 후보 탐색 | 안정 ID, part·entry, Q/E, Δt, veto 정보, QC·제외 사유 | 정렬·필터, 후보 선택, CSV/Parquet 내보내기 |
| 사건 상세 | prompt/delayed 각각 ch0–3, baseline·peak·적분창·threshold·veto pulse 표시 | 원본 열기, 파형 확대, 이전 분석 후보와 비교 |
| 작업·결과 | 진행량, 취소, stage 상태, 설정 ID, 산출물 경로 | 저장·재개, 결과 재열기, 보고서 export |

주요 동작 규칙:

- GUI main thread는 표시·상호작용만 담당한다. 긴 읽기/전처리/배경 계산은 별도 process로 실행하고, Qt worker는 메시지 전달을 담당한다. GUI 위젯 갱신은 main thread에서 한다.
- 후보 수십만 행은 Qt model/view와 page/virtual loading으로 표시한다. 전 행 위젯 생성이나 매 클릭 ROOT 재스캔을 하지 않는다.
- 빠른 preview는 histogram cache 또는 명시된 일부 part로 처리하며 대상·표본 비율을 표시한다. **무작위 single-event thinning으로 coincidence를 만들지 않는다.** 시간 구간 preview에는 필요한 halo를 포함한다.
- cut을 바꾸면 이전 결과를 그대로 현재 결과처럼 보여주지 않는다. pending/실행 중/완료된 profile을 구분한다.
- 취소 시 checkpoint만 남기고 완료 표시를 하지 않는다. 결과는 임시 경로 작성 후 atomic 완료 처리한다.
- RAW 미연결 사건은 scalar 카드가 정상 작동하고, 파형 패널에는 `이 사건의 파형 미연결`을 표시한다. 보간·합성 파형으로 대체하지 않는다.
- 장기 시간축은 KST, pair 차이는 μs, 파형은 ns, 전하는 실제 단위를 사용한다. 필터 설정은 결과에 항상 묶인다.

## 6. 공통 데이터 계약과 코드 경계

아래는 **앞으로 만들 디렉터리**이며 현재 구현되어 있다는 의미가 아니다.

```text
IBD/
  pyproject.toml, README.md
  configs/                         # 검증된 설정 + 명시적 exploratory/legacy profile
  docs/contracts.md, decisions.md, handoff/
  src/ibd_analysis/
    contracts/                     # 타입, 단위, schema version, capability 정의
    io/                            # ROOT metadata, inventory, cache, RAW index, legacy import
    timebase/                      # segment, integer timing, good intervals
    features/                      # main QC, charge, veto hit feature, calibration
    selection/                     # observed muon history, pairs, multiplicity, cutflow
    background/                    # off-time, reverse, exposure, uncertainty
    jobs/                          # 실행 stage, 취소, 재개, progress
    gui/                           # view-model, widgets, plotting, candidate browser
    reporting/                     # tables, static plots, HTML/Markdown report
    cli.py
  tests/fixtures/                  # 생성 가능한 작은 synthetic 자료; 큰 원본 복사 금지
  tools/inspect_day4.py             # 현재 생성한 계획용 audit; 정식 backend와 구분
```

분석 산출물은 `/home/sgwon/MD/results/ibd/gui/<dataset_id>/<config_hash>/`에 두는 것을 기본 제안으로 한다. 경로는 설정 가능하며 원본 디렉터리에 cache를 쓰지 않는다. 현재 상위 MD repository에 기존 미커밋 변경과 untracked 연구 파일이 많으므로, 후속 세션은 자신의 파일만 수정·stage하고 `git add .`, reset, clean으로 주변 작업을 건드리지 않는다.

| 계약 | 필수 필드 |
|---|---|
| `DatasetManifest` | file_id/hash/path/size, latest tree cycle, entry count, schema/producer hash, config snapshot, geometry/user setup, RAW/cache mapping |
| `Segment` | segment_id, file/entry 범위, first/last TTT, 8 ns unit, wall-clock anchor와 precision, gaps, GTI, dead-time capability |
| `EventFeatures` | file_id, entry_index int64, EventID, segment_id, ttt uint64, local_ns int64, ch mask, Q/H/peak/baseline ch0–3, QC bitmask, calibration ID |
| `VetoTag` | event/pulse ID, ch2/ch3 상태, OR 결과 true/false/unknown, threshold unit, 알고리즘, pulse/record reference time, observed coverage |
| `CandidatePair` | stable pair_id, prompt/delayed source IDs, dt_ns int64, Q/E와 단위, muon distances/status, multiplicity, cut pass/fail mask, config hash |
| `ExposureSummary` | elapsed/good/observed-veto/analysis exposure, unknown DAQ live time, segment-edge 처리, pair acceptance·α와 오차 |
| `AnalysisResult` | manifest/config/calibration/algorithm version, cutflow, candidates, background control, uncertainty, completed stages, warnings/capabilities |

캐시는 file hash + branch selection + DSP/feature version + 계산에 영향을 준 **feature/veto 설정 hash**에 의존하는 immutable scalar layer, calibration layer, selection layer, background layer로 나눈다. pair cut 변경은 selection 이후만, calibration 변경은 calibration 이후만, signal threshold/시간창 변경은 해당 tag/feature와 그 이후를 무효화한다. 원본 fingerprint가 바뀌면 과거 cache를 그대로 사용하지 않는다. metadata-only preview fingerprint와 전체 SHA 검증 상태를 구분한다. 고정된 과거 bool tag는 저장 당시 알고리즘·30/123 ADC·±100 ns 조건에서만 재사용한다.

권장 저장은 Parquet(typed table) + JSON/YAML 설정·manifest + 필요한 일부 waveform의 별도 index/cache다. waveform 전체 58파일을 GUI가 복제하지 않는다. numeric vector 처리에는 NumPy, 통계에는 SciPy를 사용하고, profiling으로 필요성이 확인될 때 pair loop에 Numba 또는 C++을 제한 도입한다. package 버전은 S00에서 실제 환경 검증 후 lock한다.

현재 조사에는 설치된 ROOT 6.39.01/PyROOT를 사용했다. `PYTHONPATH=/usr/local/lib python3`로 접근된다. 기존 field 분석에는 Uproot/NumPy 환경과 requirements가 있지만 새 GUI 환경은 독립 venv로 만든다. 기존 env에 새 패키지를 설치해 과거 분석을 바꾸지 않는다.

## 7. 개발 순서와 병렬 세션 배분

모든 세션(S00–S09)의 추론 수준은 사용자 지시에 따라 **xhigh**로 통일한다. 실행 명령과 CLI 설정에도 `model_reasoning_effort="xhigh"`를 사용한다. `model_reasoning_effort` 설정과 model별 지원 차이는 [OpenAI 공식 Codex 설정 문서](https://learn.chatgpt.com/docs/config-file/config-reference)를 확인했다.

| 세션 | 추론 수준 | 책임 / 소유 경로 | 선행 조건 | 완료 기준 |
|---|---|---|---|---|
| **S00** | xhigh | 공통 계약·scaffold·환경, `contracts/`, pyproject, docs/contracts | 이 계획 | typed schemas/units/capabilities, fixture, package import·CLI stub, dependency lock |
| **S01** | xhigh | ROOT ingestion·timebase·GTI, `io/root*`, `io/manifest*`, `io/cache*`, `timebase/` | S00 | 58파일 inventory 일치, 57 reset 분리, chunk parity, metadata 검증 |
| **S02** | xhigh | signal/QC/교정·RAW/과거 cache adapter, `features/`, `io/raw*`, `io/legacy*` | S00 | schema3 의미, OR용 채널 feature, 단위·교정·RAW 부재 처리 |
| **S03** | xhigh | veto·pair·multiplicity·cutflow, `selection/` | S01+S02 계약·출력 | OR truth table, interval union, brute-force pair parity, reset/chunk 경계 검증 |
| **S04** | xhigh | 배경·노출·오차, `background/` | S03 | off-time/역방향·acceptance·공분산 검증, excess 해석 제한 |
| **S05** | xhigh | GUI shell·표·plot·상세 뷰, `gui/` | S00 fixtures | mock 결과로 화면·가상표·설정 serialization·RAW 상태 검증 |
| **S06** | xhigh | job orchestration·실제 GUI/CLI 연결, `jobs/`, cli, GUI controller | S01–S05 | preview/full/cancel/resume, 같은 config로 GUI=CLI 결과 |
| **S07** | xhigh | 독립 물리/통계·회귀 검증, `tests/acceptance/`, 검증 보고서 | S06 | 전체 DAY4 end-to-end, 합성 진실값, 과거 결과 차이 설명 |
| **S08** | xhigh | 설치·사용 설명·report/export 마무리, `reporting/`, README | S07 | 깨끗한 env 실행, 결과 재열기, 재현 명령과 한계가 든 보고서 |
| **S09 (후속)** | xhigh | 실제 설치와 맞춘 neutron 포함 MC/교정 연구 | 별도 연구 입력 확보 | 0.1%/fill/veto/trigger 검증 및 selection efficiency; v1 GUI와 별도 |

```mermaid
flowchart LR
  S00["S00 계약·환경"] --> S01["S01 입력·시간"]
  S00 --> S02["S02 신호·교정"]
  S00 --> S05["S05 GUI fixture"]
  S01 --> S03["S03 veto·pair"]
  S02 --> S03
  S03 --> S04["S04 배경·노출"]
  S04 --> S06["S06 통합"]
  S05 --> S06
  S06 --> S07["S07 독립 검증"]
  S07 --> S08["S08 배포 가능한 로컬 앱"]
```

권장 실행 묶음: S00 단독 → **S01/S02/S05 병렬** → S03 → S04 → S06 → S07 → S08. S04는 S03 계약이 고정되면 synthetic 테스트부터 선행할 수 있지만 실제 결과 통합은 S03 검증 후 한다. 동시에 세 세션 정도면 파일 소유권을 단순하게 유지할 수 있다.

공유 계약 변경은 담당 세션이 `docs/decisions.md`에 제안하고 통합 담당자가 반영한다. 여러 세션이 pyproject/config/schema를 동시에 수정하지 않는다. 별도 worktree를 사용할 경우 시작 기준 commit에 공통 계획·scaffold가 포함되도록 하고, untracked 기존 연구 파일을 worktree에 있다고 가정하지 않는다. data/simulation은 절대경로로 읽기 전용 참조한다. 커밋/브랜치 생성은 해당 후속 세션의 작업 범위에서만 수행한다.

각 세션 종료 시 `docs/handoff/Sxx.md`에 입력·수정 파일·검증 명령과 결과·미확정 가정·다음 세션 영향·계약 변경을 기록한다. 세션을 바꿔도 이 파일과 계획으로 작업을 이어가게 한다. 상세 지시문과 실행 예: [CODEX_SESSION_TASKS_KO.md](CODEX_SESSION_TASKS_KO.md).

## 8. 의미 있는 검증과 성능 목표

### 정확성 검증

1. **OR/unknown truth table:** ch2 only·ch3 only·둘 다·둘 다 없음·누락·NaN·포화 hit. OR tag 생성이 main energy cut보다 먼저임을 검증.
2. **시간:** 8 ns count와 16 ns resolution 구분, uint64 차 연산, 같은 EventID가 다른 part에 존재, 동일 timestamp tie, reset/gap/중복파일, chunk halo, 경계 pair의 정확히 한 번 출력.
3. **pair oracle:** 작은 손계산·brute-force 자료와 optimized all-pair/multiplicity 구현의 ID 집합 일치. 동일 사건 self-pair 금지, 조건 경계의 포함/제외, prompt 공유 등 명시된 정책 검증.
4. **관측 muon window:** 겹치는 구간 합집합·GTI 교집합, prompt/delayed 각각 및 사이의 tag, segment 끝 clipping, 잘린 관측 이력의 unknown 상태. invalid DQ 구간도 veto history coverage에 반영.
5. **교정/DSP:** schema3 Short alias로 PSD 불가, peak time/onset 혼동 방지, 적분창 불일치 calibration 거절, MeV 미교정 표시, 비유한/음수 charge 및 rail proxy 처리.
6. **배경:** independent singles synthetic에서 expected accidentals 확인, 주입한 correlated pairs+known veto를 회수, shift reuse/segment edges/시간변동에서 α·오차 검증. 단순 동일 구현 복사 테스트 대신 별도 oracle 사용.
7. **실데이터:** 새 inventory가 31,336,798 records·58파일·57 resets를 재현. 동일 config·part·GTI에서 단독 처리 결과가 전체 58 part 결과의 해당 part 부분집합과 동일하며, chunk size를 달리해도 후보 ID와 cutflow가 같음. 과거 profile 재현과 새 OR profile은 서로 다른 검증 항목. 정확한 과거 in-band QA·cut·경계·off-time 규칙과 cache를 사용한 compatibility 모드에서는 tag 7,465,631, F=235,987, R=231,903, A=160,316.2 및 후보 source ID를 대조한다. 새 isolated/record-any profile에 이 수치를 강요하지 않는다.
8. **GUI/작업:** fixture가 아닌 실제 1 part smoke, 전체 run GUI/CLI parity, 작업 중 취소/재개·stale cache·RAW 없음·malformed config·없는 채널 처리.

합성 IBD 주입은 구현이 선택 규칙을 수행하는지 검증한다. 실제 검출기 효율, 모든 뮤온의 tag efficiency, IBD 발견 유의도의 검증으로 해석하지 않는다.

### 초기 성능 목표 — 측정 후 조정

- histogram/cache를 이용한 일반 cut preview 약 1초 이내, 후보 행 선택·기존 scalar 표시 약 200 ms 이내.
- 전체 scan 중에도 GUI 조작 가능, 진행률·취소 요청을 약 1초 안에 반영하고 다음 안전 checkpoint에서 종료.
- 기본 chunk 범위 100k–500k entries, worker peak RSS 목표 2 GiB 이하에서 시작. actual machine·동시 worker 수를 측정하여 조정한다.
- candidate search는 정렬된 시간축의 sweep/searchsorted 기반으로 `O(N+K)` 또는 `O(N log N+K)`를 목표로 한다. 모든 event 쌍의 `N²` matrix 금지. K가 급증하면 streaming output·예상량 표시·중단 가능성을 제공하고 임의 절단을 숨기지 않는다.
- 전체 실행시간 목표는 S01/S03의 실제 part benchmark 후 정한다. 지금 근거 없는 처리속도를 약속하지 않는다.

## 9. 지금 없는 정보와 진행 가능한 범위

| 미확정 항목 | 영향 | 확보 전 진행 |
|---|---|---|
| DAY4 raw 외장디스크 연결 | 전 후보 파형·재적분·multipulse/PSD 복원 | ROOT scalar와 provenance가 맞는 일부 cache로 v1 구현 |
| 0.1% 조성 기준, 실제 fill·질량 | capture simulation·target proton 수 | 사용자 입력 그대로 저장, 절대 효율은 미정 |
| veto 치수·위치·실제 차폐면/틈 | geometric coverage·MC | OR tag 기능 구현, coverage를 100%로 표시하지 않음 |
| 채널별 HV/gain/SPE·같은 적분창 energy calibration | MeV cut·위치/에너지 응답 | ADC 또는 명목 NPE 탐색 |
| reactor ON/OFF·출력·거리 로그 | reactor-correlated 비교·예상 IBD 수율 | 로그 상태 unknown, 후보·control 분석 가능 |
| independent veto trigger와 busy/live scaler | 완전한 muon history·DAQ live time | 관측 tag·관측 exposure만 계산 |
| neutron 포함·실제 조건 MC 또는 neutron calibration | delayed selection efficiency | Δt/charge 탐색 및 배경 대조; 효율 확정은 후속 |

계획대로 구현을 시작하기 위해 이 항목들을 모두 먼저 답할 필요는 없다. 해당 기능의 검증 단계에서 필요한 입력만 요청한다. DAY3나 실험실 자료를 reactor OFF로 자동 분류하지 않는다.

## 10. 다음 세션의 첫 작업

**S00을 xhigh로 시작한다.** 이 문서, 세션 지시문, `docs/inspection/`을 읽고 schema/capability·ID·시간·단위·OR veto 계약과 작은 fixtures를 만든다. 그 다음 S01/S02/S05를 병렬로 시작한다. S00 공통 계약과 S03/S04 분석 검증을 통합의 완료 gate로 삼는다.

현재 제공한 조사 코드를 다시 실행할 경우:

```bash
cd /home/sgwon/MD/analysis_code/IBD
PYTHONPATH=/usr/local/lib python3 tools/inspect_day4.py
```

이 명령은 DAY4를 읽고 이 프로젝트의 조사 JSON만 갱신한다. IBD 후보 추출이나 GUI 실행 명령이 아니다.
