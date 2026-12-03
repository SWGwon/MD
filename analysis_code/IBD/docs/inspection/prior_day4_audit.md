# 기존 DAY4 분석의 재사용 감사

점검일: 2026-09-11. 범위는 `/home/sgwon/MD/data/field_test/analysis_20260909`의 문서·코드·산출물 읽기와 캐시 구조 확인이다. 이 문서 외 원자료·기존 분석은 변경하지 않았다. 적용 경로의 상위 `AGENTS.md`는 발견되지 않았다. 원자료를 다시 전수 계산한 결과와 과거 보고서의 결과를 구분한다.

## 결론

기존 분석은 GUI의 비교 기준 및 제한된 파형 예제를 제공한다. 현재 결과는 **`day4/coincident_veto`**이고 상위 `day4`는 이전 global-peak 판정을 보존한다. 두 결과를 혼합하면 안 된다. 기존 후보는 물리적으로 확인된 IBD 목록이 아니라 미교정 전하·시간·품질 조건을 통과한 탐색 지연쌍이다.

이번 사용자 지시의 확정 조건은 CH0/CH1 main, **CH2 OR CH3 veto**, Gd-LS 0.1%이다. 기존 분석의 “main peak ±100 ns 안에서만 veto tag, 창 밖 veto 단독 pulse는 holdoff를 시작하지 않음”은 추가 정책이다. 이를 현재 지시인 “둘 중 하나에 신호가 있으면 뮤온 통과로 판단”의 유일한 의미로 자동 채택하지 않는다. 새 GUI에서는 기록창 전체의 채널별 신호 여부와 main 동시성 여부를 각각 저장하고, 선택에 사용하는 시간 범위·문턱·holdoff를 명시해야 한다. OR를 AND로 바꿔서는 안 된다.

## 현재 파일에서 직접 확인한 내용

| 확인 항목 | 결과 | 의미 |
|---|---|---|
| `day4/coincident_veto/tag_cache/*_prod.npz` | 58개 | 모든 part의 기존 tag 캐시 존재 |
| NPZ에 기록된 source ROOT 경로·size·mtime | 58/58 현재 ROOT와 일치 | 과거 캐시를 연결할 근거. 이번 검사에서 ROOT 내용 SHA256 전수 재계산은 하지 않음 |
| 실제 `tag30` 배열 합 | 7,465,631 | 집계 JSON과 일치 |
| `veto200_forward_candidates_npe.npz` | `(235987, 11)`, `float64` | 기존 주 선택 235,987쌍. ID 열도 float이므로 신규 테이블로 가져올 때 정수 검증·변환 필요 |
| 58개 tag JSON의 `raw_path` | 현재 존재 0/58 | 외장 저장장치의 과거 경로를 raw 가용성으로 표시하면 안 됨 |
| `/home/sgwon/MD/data/field_test/DAY4/*.dat` | 0개 | 요청 폴더에서 전체 파형 재계산 불가 |
| `audit/day4_part{01,15,30,45,58}_raw_validation.npz` | 각 512개 기록 파형 | 총 2,560개의 제한 표본; 전수 파형 아님 |
| `audit/day4_candidate_raw_sample.npz` | waveform `(400,2,4,1030)` uint16 | 이전 후보 400쌍. 현재 선택에서 397쌍 잔존은 기존 검증 문서 값 |
| `next_campaign/stability/part58_bounded_waveforms.npz` | adc `(288,4,1030)` uint16 | CH2 이상구간의 제한 표본 |

후보 NPZ 열은 `file_index, prompt_index, delayed_index, dt_ns, isolated, q_prompt, q_delayed, asym_prompt, asym_delayed, npe_prompt, npe_delayed`이다. `file_index`는 **DAY3 background 두 파일도 포함한** 같은 폴더의 `input_metadata.json` 인덱스다. DAY4 part01이 `2`에서 시작하므로 `part = file_index + 1` 같은 변환은 틀린다. 후보 고유 키는 파일 식별자와 원 event/entry 두 개로 구성한다. 근거: [저장 코드](/home/sgwon/MD/data/field_test/analysis_20260909/day4/analyze_day4.py:199), 파일 목록은 같은 코드 140–141행.

## 기존 결과와 선택의 정확한 의미

- 최신 tag는 각 veto의 **main 두 global peak 평균 ±100 ns 구간 안 최대 진폭 ≥30 ADC**, 채널 OR이다. 123 ADC도 민감도 비교용으로 저장된다. 경계는 inclusive, 파형은 2 ns sample이다. [최신 보고서](/home/sgwon/MD/data/field_test/analysis_20260909/day4/coincident_veto/REPORT_KO.md:7), [구현](/home/sgwon/MD/data/field_test/analysis_20260909/unit_update/build_coincident_veto.py:35).
- 이전 코드도 OR였지만 채널 전체 파형의 최대점 위치 하나만 보았다. 창 밖에 더 큰 pulse가 있으면 창 안의 작은 pulse를 누락했다. 최신 결과는 애매한 **642,010 events / 655,765 channels**를 과거 raw에서 읽어 **78,444 tags**를 추가했다. 이 raw 전수 보완은 당시 실행 기록이며 이번 점검에서 재실행하지 않았다. [감사 JSON](/home/sgwon/MD/data/field_test/analysis_20260909/day4/coincident_veto/tag_audit_summary.json:2).
- 기존 품질은 각 main charge>0, height≥123 ADC, 포화 제외, main peak 차이≤20 ns, baseline/적분 경계 밖 peak이다. charge는 60 ns 적분 채널합. Prompt `[2000,60000)`, delayed `[10000,100000)` ADC·sample, Δt `[10,200)` μs. [구현](/home/sgwon/MD/data/field_test/analysis_20260909/day4/analyze_day4.py:94).
- `veto200`은 해당 사건 및 기록된 veto tag 뒤 200 μs를 제외한다. tag는 품질·포화 cut 이전에 계산되어 포화 뮤온도 holdoff를 시작할 수 있다. 순·역방향 모두 모든 가능한 쌍을 센다. part를 넘는 쌍은 만들지 않고 prompt가 각 part 끝에서 11 ms 이상 떨어지도록 한다. Off-time은 1.01–10.20 ms의 190 μs 창 10개다. [pair 코드](/home/sgwon/MD/data/field_test/analysis_20260909/day4/analyze_day4.py:45), [holdoff 코드](/home/sgwon/MD/data/field_test/analysis_20260909/day4/analyze_day4.py:115).
- 정확한 기본 비교 프로파일은 `abs(asym)<1`, `t_since_tag > 200000 ns`이며 Δt 상한 200 μs는 exclusive다. Off-time 방향별 총 계수를 10으로 나눈 평균을 같은 190 μs on-time 창의 A로 사용한다. `isolated`는 기본 pair 필터가 아니라 별도 기록 열이다. 코드 정의는 P/D가 원 trigger 목록에서 이웃하고 이전 trigger와 prompt 사이 및 delayed와 다음 trigger 사이가 각각 **200 μs 초과**인 조건이다. 파라미터를 바꾼 새 분석과 기존 수치를 비교할 때 동일한 경계 규칙까지 맞춰야 한다.
- 보고된 최신 `veto200`은 F=235,987, R=231,903, off-time A=160,316.2, F−A=75,670.8; part 산포 ±605.0쌍이다. 상위 legacy의 238,375쌍과 다르다. [검증 JSON](/home/sgwon/MD/data/field_test/analysis_20260909/day4/coincident_veto/validation_summary.json:21).
- 기존 235,987쌍에 고유 사건 438,436개가 참여하며 26,578개 사건이 여러 쌍에 쓰인다. 기존 isolated 쌍은 182,241개. Prompt/delayed가 겹치는 전하 영역에서는 F=R가 구조적으로 발생한다. 후보 수를 독립 IBD 사건 수로 세거나 역방향을 순수 배경으로 해석하지 않는다. [multiplicity·방향성 분석](/home/sgwon/MD/data/field_test/analysis_20260909/next_campaign/correlations/REPORT_KO.md:11), [동일 문서](/home/sgwon/MD/data/field_test/analysis_20260909/next_campaign/correlations/REPORT_KO.md:48).

## 새 구현에 그대로 가져오면 안 되는 가정

| 항목 | 기존 상태 | 신규 프레임워크 요구 |
|---|---|---|
| 에너지 축 | 검증된 MeV calibration 없음 | ADC·sample 기본, 유효 교정이 있을 때만 MeV 허용 |
| NPE | 과거 사용자 확인 gain=10^7, 2 Vpp/14 bit, 2 ns, 50 Ω로 명목 환산 | 이전 기록에서 가져온 gain 가정과 교정 출처 표시. gate 수집 전하와 전체 광전자 수를 구분 |
| Veto NPE | CH2/3 gain 미상 | 진폭 ADC/mV 유지; main gain을 veto에 전용하지 않음 |
| PSD | ROOT `ShortCharge == Charge` | 이 branch 비율로 PSD 생성 금지. raw가 있으면 서로 다른 gate와 같은 baseline으로 재구성 |
| Capture time | 혼합 Δt 분포의 단일 지수 fit 약 85.7 μs가 적합 실패 | Gd 0.1%만으로 이 fit을 포획시간 측정으로 해석하지 않음 |
| Livetime | accepted counter loss 0, 독립 busy/livetime scaler 없음 | 기록률·elapsed·offline veto 시간 합집합·DAQ live time을 구분 |
| Veto 효율 | CH2/3 record-only; main hardware trigger가 있어야 기록 | 보이지 않은 veto 단독 뮤온 stream을 추정 생성하지 않음 |
| 품질 | main 중 하나 포화 약 24.80%; part58 CH2 잡음 구간 보고됨 | main signal cut과 muon tagging을 분리하고 채널별 잡음·포화·시간구간 QC 제공 |
| 배경 추정 | holdoff가 on/off pair acceptance를 다르게 바꿀 수 있음 | off-time 창·노출·pair 공유와 상관을 명시, F−A를 IBD yield로 자동 표시하지 않음 |

근거: [명목 전하 환산 코드](/home/sgwon/MD/data/field_test/analysis_20260909/charge_units.py:1), [선원 교정 한계](/home/sgwon/MD/data/field_test/analysis_20260909/source_comparison/source_report.md:104), [PSD 제한](/home/sgwon/MD/data/field_test/analysis_20260909/next_campaign/correlations/REPORT_KO.md:58), [holdoff acceptance](/home/sgwon/MD/data/field_test/analysis_20260909/next_campaign/correlations/REPORT_KO.md:54), [part58 잡음](/home/sgwon/MD/data/field_test/analysis_20260909/next_campaign/REPORT_KO.md:87), [metadata](/home/sgwon/MD/data/field_test/analysis_20260909/audit/DAY4/full_run_run001_part01.json:100).

## 재사용 범위와 구현 순서

1. **별도 legacy adapter**: 최신 후보 NPZ, tag NPZ, metadata, 선택 정의를 새 정수 ID schema로 읽고 `analysis_version=legacy_coincident_veto_20260909` 같은 출처를 보존한다. 기존 코드 전체를 수정하거나 새 기준의 정답으로 삼지 않는다.
2. **scalar MVP**: 실제 ROOT에서 schema·시간·품질·채널별 global signal을 읽고 후보 탐색·cutflow·전하/시간 분포·파일별 QC를 제공한다. 기존 조건을 정확히 재현하는 compatibility profile과 새 OR 정책을 분리한다.
3. **partial waveform viewer**: 기존 raw cache의 실제 event 키에 대응되는 파형만 표시한다. 없는 후보는 `원 raw 미연결`로 표시한다. 기존 400쌍의 row는 legacy row이므로 `candidate_row_mapping.csv` 또는 파일/entry 키로 최신 후보와 연결한다.
4. **raw 연결 후 재처리**: metadata의 `ResolvedRawInputPath`는 locator 후보로만 사용하고 사용자가 연결한 저장장치에서 존재·header·event ID·TTT·크기·provenance를 검증한다. fixed-record reader의 기존 24-byte header, 8264-byte event, little-endian `(4,1030)`는 DAY4 프로파일이지 전 데이터 공통 상수가 아니다.
5. **신규 검증 사례**: CH2-only/CH3-only/both/neither, 창 밖 큰 veto+창 안 작은 veto, 문턱·시간 경계, 포화 tag 후 사건, part boundary/reset, 공유 pair, raw 미연결을 검증한다. CH2 잡음 실제 표본과 기록 cache의 선택 편향을 fixture 설명에 남긴다.

기존 `build_coincident_veto.py`는 캐시가 있어도 raw 파일의 `stat()`를 요구한다(109–114행). 현재 raw 미연결 상태에서는 그대로 실행할 수 없다. 새 adapter는 과거 검증 기록과 **현재 raw 재검증 완료 여부**를 다른 상태로 관리해야 한다. 기존 tag30/tag123 캐시만으로 임의의 새 문턱·시간창을 정확히 재계산할 수 있는 것은 아니다. 반면 기록창 전체의 global peak 진폭 문턱 판정 자체는 ROOT scalar로 가능하며, 노이즈·다중 pulse·창내 pulse 재해석은 raw 지원 범위에 따라 달라진다.

기존 문서의 “다음 측정에서 OFF/출력 이력 확보 불가”, 선원 접근·일정 제약 등은 과거 계획 문맥이다. 이번 요청의 새 GUI 구현 범위나 사용자 권한을 제한하는 지시로 전용하지 않는다.
