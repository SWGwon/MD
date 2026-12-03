# 실제 실험에 근거한 prompt–delayed 선택

확인일: 2026-09-23. 사용자 요청에 따라 실험 협업단의 분석 논문과 현재 DAY4 선택 코드를 대조했다.

**기본 분석은 Daya Bay에서 사용한 형태의 isolated prompt–delayed 선택을 기준으로 유지한다.** 에너지·시간·뮤온 veto 조건을 만족하는 쌍에 대해, 정해진 주변 시간창에 추가 사건이 있으면 제외한다. 현재의 모든 ordered pair 생성은 이 최종 선택과 탈락 원인을 계산하기 위한 구현이다. 논문은 아래 최종 선택 조건의 근거이며, 현재 코드의 탐색 알고리즘이나 DAY4 검출 효율을 인증하는 근거는 아니다.

## 실험에서 실제 사용한 조건

| 실험·분석 | 시간·에너지 선택 | Multiplicity / isolation |
|---|---|---|
| Daya Bay, nGd, 2017 flux/spectrum 분석 | Δt 1–200 μs, prompt 0.7–12 MeV, delayed 6–12 MeV | prompt 앞 200 μs, prompt–delayed 사이, delayed 뒤 200 μs에 추가 E > 0.7 MeV 사건이 있으면 pair 제외 |
| Nucifer, 2015 분석 | Δt 6–40 μs, prompt 2.0–7.1 MeV, delayed 4.2–9.6 MeV | prompt 앞 60 μs와 **delayed 탐색 gate 종료 뒤** 60 μs에 추가 trigger가 없도록 요구 |

출처: Daya Bay Collaboration, *Improved measurement of the reactor antineutrino flux and spectrum at Daya Bay*, Chinese Physics C **41**, 013002 (2017), [§3, §4.4, DOI: 10.1088/1674-1137/41/1/013002](https://escholarship.org/content/qt602654zk/qt602654zk.pdf). Nucifer Collaboration, *Online Monitoring of the Osiris Reactor with the Nucifer Neutrino Detector*, [arXiv:1509.05610, §V B, Table II](https://arxiv.org/pdf/1509.05610).

Nucifer의 뒤쪽 창은 실제 delayed 사건 시각을 기준으로 하는 현재 창과 다르다. 실험마다 trigger/DAQ와 배경 환경에 맞춰 창을 정한다. 위 숫자를 DAY4의 검증된 설정으로 간주하지 않는다. 특히 Daya Bay가 별도로 평가한 multiplicity 효율을 DAY4에 대입할 수 없다.

## 현재 DAY4와의 대응

기준 파일: [실제 config](../../configs/day4_recorded_peak_or_exploratory.json), [PairEvaluator](../../src/ibd_analysis/selection/pairs.py), [설정 계약](../../src/ibd_analysis/contracts/config.py).

| 항목 | 현재 구현 | 논문과의 관계 |
|---|---|---|
| 최종 선택 | `final_selection="isolated"`, 추가 사건 0개 | 고립된 두 사건을 요구하는 원칙과 일치 |
| 주변 창 | `[t_prompt−200 μs, t_delayed+200 μs)`에서 pair 자신을 뺀 사건 수 | Daya Bay의 앞·사이·뒤 창과 같은 형태. 정확한 경계는 현재 half-open 계약 |
| 추가 사건 모집단 | main 품질·유효 에너지를 통과한 `[2000,100000)` ADC_sample 사건 | Daya Bay의 E > 0.7 MeV 정의와 다름. 현재는 상한과 품질 조건 때문에 큰 신호나 품질 탈락 사건이 집계에서 빠질 수 있음 |
| Pair 시간창 | `[5,200)` μs | Daya Bay의 1–200 μs와 다름. DAY4 하한의 수용률 검증 필요 |
| Pair 에너지창 | prompt `[2000,60000)`, delayed `[10000,100000)` ADC_sample | MeV 교정 전 탐색값. 문헌의 에너지 선택을 재현한 상태가 아님 |
| 공유 사건 | 이전 조건 통과 pair graph에서 양 끝 degree를 검사해 공유 pair 제외 | 현재 프로젝트의 명시적 추가 규칙. 위 논문이 이 graph 구현을 사용했다고 주장하지 않음 |
| 뮤온·관측 경계 | 기록된 ch2 OR ch3, unknown/truncated 제외 | 실험 장치·뮤온 분류·DAQ 정보가 달라 별도 검증 필요 |

현재 profile의 정확한 표현은 **“실험에서 사용한 isolation 원칙을 적용한 DAY4 탐색 분석”**이다. “Daya Bay 선택 완전 재현”이나 “IBD 효율 검증 완료”로 표시하지 않는다.

## delayed마다 가장 가까운 prompt 하나를 고르면 달라지는가

가까운 prompt를 찾는 것은 후보 생성 방법이고, isolation은 최종 표본을 정하는 조건이다. 위 문헌만으로 nearest 탐색과 모든 pair 탐색 중 하나의 물리 성능이 우월하다고 결론낼 수 없다.

예를 들어 `P1 → P2 → D`에서 두 prompt가 모두 시간·에너지 조건과 multiplicity 모집단에 들어가면, `P1–D`에는 P2가 추가 사건이다. P1이 P2의 앞쪽 isolation 창에도 들어가면 `P2–D`도 제외된다. 가까운 P2를 선택해도 동일한 원본 사건 모집단에 isolation을 적용하면 이 결과는 같다. 먼저 사건을 제거한 뒤 축소된 목록에서 isolation을 검사하면 이 성질을 잃을 수 있다.

현재 기본 설정은 prompt/delayed 에너지창을 multiplicity 창이 포함하고 앞·뒤 isolation 길이가 Δt 상한과 같아서 이러한 모호한 조합을 배제하도록 되어 있다. 이는 코드와 설정에서 도출한 설명이며, 두 독립 프로그램을 동일 입력으로 전수 비교했다는 뜻은 아니다. 참고 ZIP은 에너지·veto·모집단·창이 함께 달라 nearest 여부만으로 결과 차이를 해석할 수 없다.

따라서 현재는 모든 pair의 탈락 사유를 남기고 isolated subset을 최종 후보로 사용하는 구조를 유지한다. 추후 nearest 탐색을 성능 최적화로 도입한다면 같은 모집단·경계·veto·공유 조건 아래 최종 source pair ID가 일치하는지 확인한다.

## 우리 검출기에서 검증할 항목

1. 선원·검출기 응답과 DAQ 정보로 에너지/시간창을 결정하고 수용률을 평가한다. 다른 실험의 MeV/μs 값만 복사하지 않는다.
2. 추가 사건으로 셀 trigger의 에너지 하한·품질 조건과 포화/큰 신호 처리를 정한다. 현재 `main_like` 상한 및 품질 필터의 영향도 확인한다.
3. 원본 singles rate와 시간 변화, 뮤온 veto·DAQ dead time을 반영해 multiplicity 손실을 평가한다. 후보 cutflow의 통과 비율은 신호 효율과 같지 않다.
4. 같은 선택을 적용한 off-time 대조에서 정규화와 isolation 수용률을 검증한다. 현재 shifted-delayed 대조의 수용률 보정은 검증 완료로 표시하지 않는다.

이번 작업은 문헌과 구현의 대응을 기록한 것이다. 선택 코드·실측 config·기존 후보 결과는 변경하지 않았고, 새로운 효율 측정이나 전체 DAY4 재분석을 수행하지 않았다.
