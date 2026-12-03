# DAY4 IBD GUI 계획을 위한 기존 코드 조사

조사일: 2026-09-11. 이 문서는 **기존 소스의 읽기 전용 조사** 결과이며 분석 구현이나 원본 데이터 변경은 수행하지 않았다. 현재 DAQ 소스 체크아웃은 `/home/sgwon/CPNR_dt5730s`, HEAD `cdcb701db24d69d78f1215814fca9016aeea0ad7`이며 조사 시 작업 트리는 깨끗했다. 실제 DAY4 변환 실행 파일의 commit/hash와 대조하기 전까지 현재 소스만으로 과거 실행을 입증한 것으로 취급하지 않는다. 상위/대상 경로의 `AGENTS.md`는 발견하지 못했다.

## 1. 계획을 좌우하는 확인 사항

독립 데이터 조사에서 전달받은 DAY4 part01 메타데이터와 아래 소스를 함께 해석하면 다음과 같다. part01 관측을 다른 57개 파일에 자동 전파하지 말고 파일별 메타데이터 동질성을 확인해야 한다.

| 항목 | DAY4 part01 관측 / 코드 확인 | 개발상의 의미 |
|---|---|---|
| Trigger | `SelfTriggerMask=3`, pair `AND`; CH2/3 `trigger_enabled=false`, `not_used_record_only`; record mask `15` | CH0&CH1이 획득 trigger를 만들고 CH2/3은 그때 함께 읽히는 채널이다. 기록된 사건 안의 `CH2 hit OR CH3 hit`는 사용자 정의 muon tag로 적용하지만, standalone veto-only muon의 전체 시간 기록은 확보되지 않는다. |
| DSP | `WaveformDspSchema=3`, short alias, peak time | `ShortCharge/Charge`로 PSD를 만들면 안 된다. `PulseStart_T0`를 leading-edge 또는 CFD time으로 설명하면 안 된다. |
| Waveform | part01에는 waveform branch 없음; scalar 46개 | 실제 파형 재구성, tail PSD, pileup pulse 분리, waveform-level 재적분은 ROOT만으로 불가능하다. raw 접근은 별도 capability이다. |
| TTT | raw LSB 8 ns, observable resolution 16 ns, ADC 2 ns | 16 ns를 raw count 배율로 쓰면 시간과 노출이 2배가 된다. |
| 노출 | hardware busy/live scaler 없음 | elapsed span, 분석 선택에 따른 exposure, 실제 DAQ livetime을 구분한다. deadtime 보정 정밀 rate는 아직 미확정이다. |
| `SoftwareCoincidenceWindowNs` | producer에서는 검증/저장만 하고 선택에 사용하지 않음 | 예를 들어 20 ns 값이 있더라도 “offline 20 ns cut이 이미 적용된 ROOT” 또는 “IBD prompt-delayed window”로 해석하지 않는다. |

가장 큰 제한은 **기록되지 않은 독립 muon**이다. 과거의 기록된 tagged event 이후 veto 구간은 계산할 수 있지만 전체 muon veto 효율이나 전체 우주선 시간 이력을 복원한 것처럼 표시하지 않는다. `ChannelMask`는 채널의 readout 존재 여부이며 실제 hit mask가 아니다. `Pattern`도 PMT firing mask로 임의 해석하면 안 된다.

## 2. ROOT producer와 획득의 정확한 의미

### 2.1 모든 정상 RAW 사건을 ROOT에 보존

현재 producer는 `phys_tree`에 header scalar 6개와 8채널 × DSP scalar 5개를 만든다. `-w`일 때만 waveform branch를 추가한다.

- [production_dt5730.cpp:2192](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2192): `EventID`, `SyncTime_TTT`, `ChannelMask`, `RecordLength`, `Pattern`, `BoardEventCounter`와 채널 DSP branch 생성.
- [production_dt5730.cpp:2321](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2321): 각 사건에서 미활성 채널은 charge/height/baseline 0, time -1로 초기화. channel mask에 따라 RAW waveform을 읽고 DSP를 계산.
- [production_dt5730.cpp:2371](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2371): 정상 RAW payload 처리 이후 무조건 `tOut->Fill()`을 호출. 주 PMT charge threshold, veto 또는 시간 coincidence에 의한 물리 선택 없음.
- [production_dt5730.cpp:860](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:860), [production_dt5730.cpp:2161](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2161): software coincidence window는 metadata 일치 검사와 저장에만 등장.
- [DAQManager.cpp:3275](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:3275): hardware가 반환한 event header와 활성 채널 waveform을 RAW buffer로 복사한 뒤 [DAQManager.cpp:3304](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:3304)에서 저장. DSP coincidence cut이 이 경로에 없음.

즉 현재 코드의 ROOT 변환은 hardware가 애초에 받지 않은 veto-only event를 복원하지 못하지만, 정상 RAW event에서 veto-only 여부를 이유로 추가 삭제하지도 않는다. 잘못된 header/payload/timing은 조용히 skip하는 방식이 아니라 conversion failure로 처리한다.

### 2.2 Hardware trigger와 기록 채널을 분리

- [DAQManager.cpp:1809](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:1809): 별도 `self_trigger_mask`로 self trigger 설정.
- [DAQManager.cpp:1832](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:1832): 인접 CH0/1, CH2/3 등 pair별 comparator AND/even/odd/OR 설정 및 readback.
- [DAQManager.cpp:1857](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:1857): enabled pair 사이에는 global OR 사용. **pair 내부 AND**와 **pair 사이 OR**는 다른 연산이다.
- [RootValidator.cpp:1700](/home/sgwon/CPNR_dt5730s/src/RootValidator.cpp:1700): pair readback에서 양 채널 사용 시 AND=field4, OR=field7 검증.
- [EventHeader.h:8](/home/sgwon/CPNR_dt5730s/include/EventHeader.h:8): `ChannelMask`=active channels, `Pattern`=TRG-IN/board-specific patterns, `BoardEventCounter`=hardware 24-bit counter.

사용자의 `CH2 OR CH3`는 **analysis hit 분류**로 반드시 유지한다. 데이터의 CH0/1 hardware AND를 offline CH2/3 AND로 잘못 옮기지 않는다. active veto 채널은 noise라도 schema3 peak/charge를 갖게 되므로 단순 `Charge>0`나 `T0>=0`만으로 hit라 부르지 않는다. 채널별 noise를 검증한 signal threshold가 필요하다.

## 3. DSP / 시간 / 단위의 함정

### 3.1 Schema3 branch 의미

- [WaveformDsp.h:11](/home/sgwon/CPNR_dt5730s/include/WaveformDsp.h:11): schema1=clamped charge, schema2=signed threshold gates, schema3=peak-centered signed charge.
- [WaveformDsp.h:17](/home/sgwon/CPNR_dt5730s/include/WaveformDsp.h:17): peak 전 10 sample, 후 20 sample, 즉 **[-20,+40) ns, 30 sample** 적분. short charge는 alias, pulse time은 polarity-corrected peak sample이라는 문자열 의미를 제공.
- [WaveformDsp.cpp:70](/home/sgwon/CPNR_dt5730s/src/WaveformDsp.cpp:70): baseline samples의 평균.
- [WaveformDsp.cpp:75](/home/sgwon/CPNR_dt5730s/src/WaveformDsp.cpp:75): schema3 peak search는 전체 record 대상. quiet waveform에도 maximum은 존재한다.
- [WaveformDsp.cpp:101](/home/sgwon/CPNR_dt5730s/src/WaveformDsp.cpp:101): ADC-baseline의 polarity-corrected signed sample sum. charge 단위는 ADC-count × sample. gate는 waveform 경계에서 clip.
- [WaveformDsp.cpp:112](/home/sgwon/CPNR_dt5730s/src/WaveformDsp.cpp:112): short=charge, T0=`2 ns * peak_sample`.
- [README.md:261](/home/sgwon/CPNR_dt5730s/README.md:261): schema3에서는 `ShortGate`, `LongGate`, `PulseStartThresholdAdc`를 적분에 사용하지 않음을 명시.

따라서 GUI에는 schema별 capability를 보여주어야 한다. DAY4 scalar-only mode에서는 tail PSD를 비활성화하고, waveform 없는 preview는 scalar 사건 요약으로 명시한다. Saturation은 baseline/height로 보수적인 가능성 flag를 만들 수 있지만 saturated sample 개수, flat-top, baseline RMS 등 파형 정보가 필요한 값은 계산했다고 주장하지 않는다. Peak가 record edge에 가까운 경우 gate clipping 후보는 record length와 peak time으로 flag 가능하다.

### 3.2 TTT 정수 연산과 구간 연결

- [DT5730Timing.h:10](/home/sgwon/CPNR_dt5730s/include/DT5730Timing.h:10): 31-bit TTT raw count는 8 ns, 관측 분해능은 16 ns, ADC sample은 2 ns.
- [DT5730Timing.h:40](/home/sgwon/CPNR_dt5730s/include/DT5730Timing.h:40): 31-bit counter는 약 17.18 s마다 wrap; 단일 wrap 복원은 사건 간 간격에 대한 외부 상한이 필요.
- [DAQManager.cpp:3193](/home/sgwon/CPNR_dt5730s/src/DAQManager.cpp:3193): wall observation gap으로 wrap ambiguity 검사. 반복/ambiguous TTT를 fatal 처리.
- [production_dt5730.cpp:2271](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2271): 저장된 `ExtendedTTT`를 직접 사용하며 file 내부 strict monotonicity 확인.
- [production_dt5730.cpp:2261](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2261): software EventID가 파일 stream 0-based index인지 확인하므로 `EventID`만 전 데이터의 unique key로 사용하면 안 됨.

권장 canonical key는 `(input_file_id, tree_entry)`와 원본 `(run, part, EventID, BoardEventCounter, SyncTime_TTT)` 동시 저장이다. `delta_t_ns = integer(delta_ttt) * 8 + local_peak_delta_ns` 식의 **정수 차분 후 변환**을 사용하고 absolute uint64 timestamp를 먼저 float로 바꾸지 않는다. Peak 시간은 waveform 시작 기준이며 hardware trigger와 waveform 시작의 offset, posttrigger/readback, 채널 cable delay는 별도 항이다. 동일 획득 설정의 사건 간 차분에서 상수 offset은 소거될 수 있으나 조건 변화·서로 다른 segment·channel 간에는 검증이 필요하다.

파일명 part 순서만으로 시간 연결을 가정하지 말고 head/tail TTT, EventID, counter, start/stop metadata와 gap을 검증한다. 획득 재시작 또는 공백이면 segment를 나누고 그 경계를 건너 prompt-delayed pairing하지 않는 것이 기본이다. 연속성이 입증된 경계에만 buffer를 넘긴다.

## 4. 손실, elapsed time, deadtime

- [production_dt5730.cpp:2285](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2285): 24-bit BoardEventCounter 차분으로 accepted-trigger gap을 센다. duplicate/backward/reset은 오류, 양의 gap은 `lost_events` 누적.
- [production_dt5730.cpp:2513](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2513): lost counter gap의 원인을 추정하지 않음; record window sum은 overlap 가능하며 deadtime이 아님; hardware busy/live scaler 없음.
- [production_dt5730.cpp:2525](/home/sgwon/CPNR_dt5730s/src/production_dt5730.cpp:2525): `TimingSummarySchema`, LSB/resolution/sample period, `RealTime_sec`, `RecordedWindowSum_sec`, `DeadTimeMeasurementAvailable=0`, `DeadTimeMethod` 저장.
- [DT5730Timing.h:84](/home/sgwon/CPNR_dt5730s/include/DT5730Timing.h:84): elapsed=`(last-first)*8 ns`; recorded window sum=`Nevent*record_length*2 ns`.

GUI 결과는 최소한 elapsed observed span / excluded bad intervals / recorded-muon veto union / resulting analysis exposure를 각각 표시한다. Veto window가 겹치면 union을 빼고 합을 그대로 빼지 않는다. 이것만으로 미측정 hardware deadtime 또는 unrecorded muon veto 효율이 보정된 것은 아니다. `LostEvents_count=0`이어도 trigger 조건 아래의 미검출 사건이나 hardware busy에서 거절된 trigger가 없었다는 뜻은 아니다.

기존 Compton tool의 [plot_compton_edge.C:60](/home/sgwon/MD/analysis_code/compton_edge/plot_compton_edge.C:60)는 TTT max-min을 `get_live_seconds`라고 부른다. 이 함수의 **명칭과 physical livetime 해석은 IBD에 그대로 재사용하지 않는다**.

## 5. 기존 분석 / GUI의 재사용 범위

| 기존 코드 | 재사용 가치 | 그대로 가져오면 안 되는 점 |
|---|---|---|
| [spe_fit_common.h:11](/home/sgwon/MD/analysis_code/spe/fitting/spe_fit_common.h:11) | `phys_tree`/legacy charge tree 구분, ADC integral→pC 수식, per-channel SPE 분석 입구 | 기본 2 V/2 ns/50 Ω/14 bit와 오래된 gain을 DAY4 확정값으로 쓰지 않음. |
| [plot_compton_edge.C:50](/home/sgwon/MD/analysis_code/compton_edge/plot_compton_edge.C:50) | branch-selective ROOT cache, histogram, source/background 비교 | elapsed를 true livetime으로 명명하는 기존 습관, 8개 채널 합산. IBD energy는 CH0/1로만 구성. |
| [plot_compton_edge.C:233](/home/sgwon/MD/analysis_code/compton_edge/plot_compton_edge.C:233) | ADC charge→pC→NPE conversion 구조 | gain=1e7 기본은 DAY4 calibration 아님. NPE 또한 MeV가 아님. |
| [run_compton_edge_gui.py:1](/home/sgwon/MD/analysis_code/compton_edge/run_compton_edge_gui.py:1) | Tkinter + subprocess + progress/log + static plot 구조 | 장시간 IBD pairing을 UI thread에 넣지 않음. |
| [run_compton_edge_web.py:1](/home/sgwon/MD/analysis_code/compton_edge/run_compton_edge_web.py:1) | 의존성 적은 local browser fallback의 prior art | production IBD job model/취소/캐시/interactive candidate 탐색은 별도 설계 필요. |
| [run_gui.py:1](/home/sgwon/MD/simulation/run_gui.py:1) | simulation Tk GUI의 queue/subprocess/config 구조와 친숙한 사용자 흐름 | simulation launcher와 분석 core를 직접 결합하지 않음. |
| [requirements.txt:1](/home/sgwon/CPNR_dt5730s/requirements.txt:1), [MonitorTab.py:6](/home/sgwon/CPNR_dt5730s/gui/widgets/MonitorTab.py:6) | 별도 DAQ 앱은 PyQt6+pyqtgraph를 사용하므로 고속 desktop plot prior art 존재 | CPNR 요구 버전이 IBD의 설치 환경에 이미 있다는 뜻은 아님. backend와 GUI는 독립 설치/검증. |
| [view_waveforms.C:8](/home/sgwon/MD/analysis_code/view_waveforms.C:8) | 일반적인 ROOT waveform viewer UI 아이디어만 | 실제 구현은 `T/ADC[8][100]` legacy 포맷으로 DAY4 `phys_tree`와 불일치. 그대로 열면 안 됨. |
| [trigger/README.md:27](/home/sgwon/MD/analysis_code/data_mc_systematics/trigger/README.md:27) | MC front-end sensitivity 틀, gain/threshold dependence 기록 | 문서의 CH0 OR CH1 및 과거 source-run setting은 DAY4의 AND trigger에 적용 불가. H6527 measured electronics도 아닌 provisional model. |

ADC conversion에는 작은 convention 차이도 있다. 기존 SPE/Compton helper는 full-scale divider로 `2^14-1`을 쓰지만 [CPNR README.md:257](/home/sgwon/CPNR_dt5730s/README.md:257)의 hardware threshold LSB는 `2000/16384` mV다. Calibration manifest에 변환 convention과 채널별 input range를 고정해 중간 단계마다 다른 수식을 섞지 않는다. 더 큰 문제는 **DSP 적분 구간 변경**이다. 기존 source/SPE calibration이 schema1/2의 긴 charge gate에서 얻은 값이면 DAY4 schema3 60 ns peak gate에 바로 옮길 수 없다. 같은 PMT/HV뿐 아니라 integration definition까지 맞는 calibration 또는 교차 검증이 필요하다.

기존 Cs137 template fit 및 Co60 holdout는 low-energy response, 위치/광수집 비균일성, background profile 및 validation 설계를 참조할 수 있다. 그러나 파일별 charge estimator, acquisition setting, 광결합 조건의 동등성과 high-energy response가 확인되기 전에는 DAY4 delayed MeV calibration으로 채택할 수 없다.

## 6. 바로 연결할 수 있는 검증 도구

[root_validate_dt5730.cpp:38](/home/sgwon/CPNR_dt5730s/src/root_validate_dt5730.cpp:38)의 read-only validator는 다음 인터페이스를 제공한다.

```bash
/home/sgwon/CPNR_dt5730s/bin/root_validate_dt5730 \
  -i /path/to/input_prod.root \
  --max-events 10000 \
  --report /path/to/new_validation_report.json
```

exit status는 PASS=0, WARN=1, FAIL=2, CANCELLED=3이다. `--raw-fidelity`는 RAW 경로가 실제 존재하고 historical provenance 대조가 가능할 때 사용한다. Prefix 검증을 full validation이라고 표시하지 않으며, metadata나 raw sidecar relocation warning과 물리적으로 분석 불가능한 오류를 구분한다. 별도 report 경로를 사용하고 원본 ROOT를 변경하지 않는다. 현 조사에서는 이 validator를 실행하거나 전체 DAY4를 재변환하지 않았다.

## 7. 후속 세션에 전달할 필수 인수 조건

1. Reader는 파일별 schema/timing/trigger/record masks를 읽고, CH2/3이 record-only인 실제 acquisition contract를 보존한다.
2. 독립 veto pulse history가 불완전하다는 flag가 candidate table, summary, export manifest까지 전파된다. `CH2 OR CH3`는 noise를 검증한 threshold 기반이다.
3. `ShortCharge==Charge`일 때 PSD 값 또는 성능을 만들어 내지 않는다. schema3 local time 이름은 peak임을 표시한다.
4. 모든 valid recorded event를 먼저 시간 순으로 검사한 뒤 main-event selection과 별개의 muon-tag stream을 구성한다. Main selection을 먼저 적용해 기록된 veto tag까지 제거하지 않는다.
5. Integer TTT 차분, counter wrap/gaps, segment 경계, cross-chunk prompt-delayed pair를 검증한다.
6. 데이터 checksum/metadata/analysis config/calibration ID/코드 revision을 저장하여 이후 여러 Codex 세션의 결과를 비교할 수 있다.
7. 실제 waveform capability와 scalar-only capability를 구분하며 GUI의 unavailable 기능은 이유를 설명한다.
8. DAQ trigger acceptance, MeV calibration, muon coverage, true livetime이 해결되지 않은 상태의 출력은 **IBD-like candidates**이며 발견/확정 IBD rate로 부르지 않는다.
