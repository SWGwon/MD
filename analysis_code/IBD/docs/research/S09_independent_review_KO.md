**S09 독립 물리 검토 — 설치 경로의 결함은 재현됐으나 DAY4 효율은 미검증**

작성일: 2026-09-12. 검토 대상은 [인계](../handoff/S09.md), [연구 보고서](S09_report_KO.md), [연구 코드](../../studies/day4_mc/README.md), 기존 `response_efficiency.json`과 `run_dispositions.json`, 원시 ROOT/JSONL, 실제 설치 RAT/Geant4와 핵자료다. 보고서의 `validated` 또는 자체 검사 PASS를 물리적 정답으로 사용하지 않았다.

**판정:** 설치 Shielding의 capture 동위원소 선택 결함, RAT stacking enum 불일치, 새 isotope XS 클래스의 Doppler 이상은 독립 실행으로 확인됐다. 따라서 S09가 설치 기본 결과를 폐기한 데에는 실질적 근거가 있다. 그러나 `recomputed_hp_static + named_enum`을 물리적으로 검증된 대체 모델로 승인할 수는 없다. 채택 baseline에서 DICEBOX 교체 후 반동핵과의 운동량 불일치를 새로 확인했고, 결합 열산란 미적용, 실제 273.15 K 설정, 질소 10 wt%의 `stainless_steel` 입력도 후속 검증이 필요하다. 기존 효율 수치는 **그 입력과 모델에서 집계된 조건부 truth 수치**로 보존할 수 있다. 실제 DAY4 보정값으로 사용할 근거는 없다.

**검토 산출물과 실행 범위**

추가 산출물은 모두 [별도 결과 폴더](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912)에 저장했다. 아래에서 `REVIEW`는 이 경로다. 기존 S09 production, GUI, S07/S08, simulation 원본 및 설치 라이브러리는 변경하지 않았다. 기존 S09의 분석·finalize·환경 wrapper는 원래 결과 폴더에 쓰기를 수행하므로 직접 실행하지 않았다. `enable_gui_correction=false`를 유지했다.

| 수행한 대조 | 크기와 목적 | 직접 증거 |
|---|---|---|
| 설치 라이브러리에 직접 연결한 XS/stacking probe | Gd/H 각 2조건×10,000 isotope draw; H-1 7에너지×2,000 Doppler 호출; 합성 γ/e 상태 분류 | [소스](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/xs_probe.cc), [출력](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/xs_probe.jsonl) |
| 원래 S09 binary의 작은 transport 대조 | 동일 seed 2026091202, 100 events씩 5개 설정, 총 500 events | [driver](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/run_controls.py), [실행 로그](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/controls.log) |
| 온도와 파일 접근 경로 확인 | 온도 출력만 추가한 사본, seed 2026091204, 1 event; `strace openat` | [runtime](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/runtime_probe/runs/temperature_and_files/runtime.json), [실제 open 기록](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/runtime_openat.log) |
| Maxwell 열운동 적분 | 독립 3차원 수치적분, 273.15/293.15 K; 상대속도 가중치와 해석적 1/v 대조 | [소스](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/freegas.py), [수치](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/freegas.json) |
| 결합 열산란 대조 | 실제 material/element 이름 28쌍 검사; polyethylene-H와 자유기체 5에너지 대조 | [소스](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/thermal_probe.cc), [수치](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/thermal_probe.jsonl) |
| 기존 raw 결과 재독해 | baseline 5,000개 JSONL 전체, 채택 6개 run의 효율 집계, baseline 앞 500개 ROOT의 운동량 | [raw audit](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/raw_audit.json), [통계](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/statistics_audit.json), [운동량](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/root_momentum.json) |

새 transport는 합계 **501 events**다. 100-event 대조끼리의 효율 차이는 모델 systematic의 정량값으로 사용하지 않았다. 설정이 달라지면 같은 seed도 난수 소비가 달라지므로 event별 대응 표본이라고 가정하지 않았다. 큰 production 재실행은 하지 않았다.

![설치 동위원소 선택 및 H-1 Doppler 최소 재현](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/independent_physics_checks.png)

그림 왼쪽은 설치된 XS Data 경로의 Gd isotope draw와 존재비×isotope XS 기대확률, 오른쪽은 H-1 isotope Doppler API와 독립 Maxwell 적분의 차이다. 그림의 probe 온도는 293.15 K이며, 기존 RAT 물질의 실제 273.15 K와 구분한다. [PDF](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/independent_physics_checks.pdf)도 보관했다.

**1. “설치 RAT/Geant4 경로 문제”는 어디까지 입증됐는가**

**동위원소 선택 결함은 재현됐다. 원인을 `nRadCaptureHP`의 이름만으로 설명하면 불충분하다.** 실제 연결은 다음과 같다.

`RAT PhysicsList → Shielding → G4NeutronPHPBuilder → G4NeutronHPCaptureData + G4NeutronRadCaptureHP → G4CrossSectionDataStore::SampleZandA`

`G4NeutronHPCaptureData`의 출력 이름은 `NeutronHPCaptureXS`다. 이것은 별도 클래스 **`G4NeutronHPCaptureXS`와 다르다**. 전자의 `GetIsoCrossSection`은 Z, A, isotope 인자를 무시하고 원소 전체 XS를 반환한다. 이어지는 isotope-wise sampling이 모든 isotope에 같은 값을 곱하므로 확률이 자연 존재비로 돌아간다. 구형 `G4NeutronHPCapture` final state는 자체 isotope 선택을 하지만, 여기 연결된 `G4NeutronRadCaptureHP`는 전달받은 nucleus를 사용한다. 문제는 이 조합에서 드러난다. [설치와 일치한 builder 원문](https://github.com/Geant4/geant4/blob/v11.4.0/source/physics_lists/builders/src/G4NeutronPHPBuilder.cc), [Data 원문](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/models/particle_hp/src/G4NeutronHPCaptureData.cc), [sampling 원문](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/cross_sections/src/G4CrossSectionDataStore.cc).

순수 자연 Gd, 0.0253 eV의 최소 재현에서 모든 A에 반환된 Data 값은 48,717.6213 barn으로 같았다. 실제 isotope XS는 A155=60,886.74 barn, A157=253,686.6 barn 등으로 크게 다르다. 올바른 정지 표적 가중치에서 A155+A157 확률은 **0.99990905**인데, 설치 경로의 10,000회 draw에서는 **3,101회**였다. 자연 존재비 합 0.3045와 맞는다. Doppler를 켠 별도 10,000회에서도 3,017회였다. 데이터 누락이나 RAT geometry 없이도 재현된다.

원소 평균 XS 자체는 위 isotope XS의 존재비 가중합과 일치했다. 따라서 이 재현은 **동위원소 선택/모델 연결의 결함**을 입증하며, 설치의 모든 단면적이 틀렸다는 주장은 지지하지 않는다. 별도 `installed_enum` 100-event transport에서도 Gd capture 73개 중 A155/A157은 13개였다. 원래 보고서의 isotope gross sanity 실패와 같은 방향이다.

이 결과는 파일 설치 손상, 모든 Geant4 버전/physics list의 실패, 다른 실험의 결과 무효를 뜻하지 않는다. 조사한 **11.4.0의 특정 연결**에 관한 결론이다.

**2. 실제 source·binary·핵자료 연결**

| 대상 | 독립 확인 결과 |
|---|---|
| RAT | 2.1.3, commit `77524271ed1d26c9d5793280f541c89fe0ecc00f`. `/home/sgwon/MD/.deps/ratpac/src` 및 lock 일치. 로컬 modern-stack 변경은 시각화/Python/GDML 3파일이며 조사한 capture·stacking·generator 4개 파일은 공개 commit 원문과 동일 |
| Geant4 | `/home/sgwon/geant4`가 `v11.4.0`; tracked source 변경 없음. 실제 build cache의 source 경로와 `/usr/local` 설치 prefix 확인. 핵심 8개 파일을 공식 tag에서 새로 받아 로컬과 바이트 비교, 전부 일치 |
| ROOT/컴파일러 | ROOT 6.39.01, GCC 13.3.0, 기존 lock 및 CMake 기록과 일치 |
| 채택 S09 binary | 현재 `day4_rat.cc`를 별도 CMake build로 재컴파일한 binary가 기존 production과 **바이트 동일**. SHA256 `d8932b3da7c558ecb7cdd667b2bca2de292eb8bfe2d01b96386f9dced45b228b` |
| 동적 라이브러리 | `ldd`, 실행 `openat`, 설치/build 라이브러리 section 비교 수행. Geant4 4개 핵심 .so 및 RATPAC의 `.text`, `.rodata`, `.data`, `.data.rel.ro` 모두 일치. 전체 파일 SHA는 설치 시 RUNPATH 제거 등 메타데이터 차이로 다르므로 전체 byte 동일이라고 쓰지 않음 |
| 핵자료 | G4NDL4.7.1, PhotonEvaporation6.1.2, RadioactiveDecay6.1.2, G4ENSDFSTATE3.0 등 S09 등록 12 datasets, **43,526파일** 전부 현재 해시 일치. 환경 증거 **152파일**, bundle 내 fingerprint **110개**도 일치 |

증거: [provenance](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/provenance.json), [라이브러리 section](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/library_sections.json), [Geant4 원문 대조](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/upstream_comparison.json), [RAT 원문 대조](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/rat_upstream_comparison.json), [production ldd](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/production_ldd.txt).

G4NDL의 실제 `README`/`README.old3`에 따르면 capture/핵 XS는 G4NDL4.6의 JEFF-3.3 계보를 이어받고, 4.7.1은 Ar36/38 제거 및 thermal 파일 재처리를 포함한다. 단순히 “ENDF”라고만 적으면 이 실행의 자료 계보를 충분히 특정하지 못한다. [IAEA 변환 자료](https://nds.iaea.org/records/2hkkr-epe74)를 함께 확인했다. XS의 파일 경로는 probe의 `openat`로 확인했고, 1-event RAT 추적에서 run 사본의 `DICEBOX158GD.ratdb`, 설치 PhotonEvaporation 및 ENSDF 파일의 실제 읽기를 확인했다.

채택 final state 전체가 G4NDL `Capture/FS`를 따르는 것은 아니다. `nRadCaptureHP`는 가벼운 핵의 단일 γ 처리와 PhotonEvaporation을 사용하고, Gd157은 RAT의 고정 DICEBOX table로 다시 교체된다. **XS 자료 버전, level/decay 자료 버전, DICEBOX table 버전은 별개로 기록해야 한다.** DICEBOX 파일 헤더의 모델 설명과 파일 hash는 있으나, 그 table을 생성한 DICEBOX 프로그램 버전·전체 매개변수·독립 실험 검증의 연결은 부족하다.

baseline 실행 당시의 핵심 C++/launcher/analyze hash는 현재와 일치한다. README·audit_inputs·compare는 이후 바뀌었고 bundle은 최신 hash를 따로 갖는다. 이를 소급해서 모두 같은 실행 snapshot이라고 부르면 안 된다. 과거 폐기 binary들에는 hash만 있고 모든 당시 binary/source 내용이 남아 있다는 보장은 없다. 이번 대조는 **현재 byte 재현된 binary의 각 옵션**으로 수행했다. 과거 실행 각각을 bitwise 재현했다고 주장하지 않는다.

**3. `recomputed_hp_static`과 `named_enum`의 필요성·타당성**

**`named_enum`: 필요성이 입증됐다.** 설치 `StackingAction.cc`는 track status를 숫자 5와 비교한다. 설치 Geant4에서 5는 `fSuspendAndWait`, `fPostponeToNextEvent`는 6이다. 합성 γ/e track을 실제 설치 `StackingAction`에 넣으면 status=6인데도 `fUrgent`를 반환했다. [RAT 원문](https://github.com/rat-pac/ratpac-two/blob/77524271ed1d26c9d5793280f541c89fe0ecc00f/src/core/src/StackingAction.cc), [Geant4 enum 원문](https://github.com/Geant4/geant4/blob/v11.4.0/source/track/include/G4TrackStatus.hh).

동일 static XS 설정의 100-event 대조에서 legacy stacking의 Gd157 capture 51개는 모두 직접 EM 에너지가 Q를 약 **7.9373 MeV 초과**했다. named enum 대조에서는 Gd157 50개가 원래 cascade와의 중복 없이 DICEBOX EM 합 약 7.937390 MeV를 보였다. 따라서 중복 제거는 타당하다. 단, enum 수정은 DICEBOX cascade와 반동핵의 물리적 일관성까지 고치지 않는다. 현재 RAT stacking과 같은 범위에서는 변경이 작지만, 장기적으로는 모든 postponed γ/e가 아니라 **이 capture 교체가 표시한 secondary**임을 확인해 제거하는 방식이 더 명확하다.

**`recomputed_hp_static`: 가중 선택을 회복하는 우회는 타당하지만 유일한 해법이나 검증된 물리 모델은 아니다.** 정지 표적에서 원소 XS와 isotope 선택에 같은 존재비×XS를 사용하므로 둘의 대수적 일관성은 있다. 설치의 잘못된 isotope 연결을 피해야 한다는 점도 입증됐다. 그러나 wrapper는 isotope 선택만 고치는 대신 capture XS의 온도 처리를 함께 바꾼다. 올바른 열적분과 일관된 final state를 갖춘 대체 경로, 또는 정상 원소 XS를 보존한 좁은 수정과 비교할 필요가 있다.

구현상 `materials[element]`가 마지막 material 문맥을 저장하고 `SelectIsotope`에서 다시 XS를 계산한다. static·동일 조성 조건에서는 문제가 드러나지 않았지만, 재료마다 다른 온도 또는 공유 element, MT 적용까지 보장하는 설계는 아니다. non-static 모드는 원소 XS 계산과 isotope draw 때 서로 다른 확률적 Doppler 계산을 사용한다. 동적 전역 `NeglectDoppler` 토글도 현재 단일 프로세스 사용 범위를 넘어 검증되지 않았다. 모든 Z≤100에 적용되지만 기존 독립 보간 검사는 H/Gd만 다룬다. C의 natural 파일 취급, 누락 isotope/fallback, Fe/Cr/Pb 등의 선택과 20 MeV 경계도 별도 검사해야 한다.

**4. 단면적·동위원소·final state 일관성**

정상적인 isotope 선택은 정지 표적에서 `P(A|Z,E)=a_A σ_A(E)/Σ a_i σ_i(E)`, 원소별 경쟁은 원자수밀도를 포함한 `n_Z σ_Z(E)`를 따라야 한다. finite-temperature에서는 두 식에 같은 유효 XS를 써야 한다. 실제 wrapper의 static 가중치는 이 정의와 맞는다. 반면 설치 Data+RadCapture 조합은 원소 XS를 isotope XS로 재사용한다.

외부 자료와의 독립 규모 대조도 수행했다. NIST의 2200 m/s 표는 H-1 흡수 약 0.3326 barn 및 Gd155/157의 압도적으로 큰 흡수를 제시한다. 이는 H-1의 빈번한 0 또는 자연 존재비대로의 Gd capture를 지지하지 않는다. 다만 오래된 요약표는 정밀 모델 검증 자료를 대신하지 않는다. [NIST 표](https://www.ncnr.nist.gov/resources/n-lengths/list.html). 실제 n_TOF 측정은 0.0253 eV에서 Gd155=62.2(2.2) kb, Gd157=239.8(9.3) kb를 보고하여 평가자료 차이도 보여준다. 이번 G4NDL 값과의 차이를 곧바로 detector efficiency 오차로 환산하지 않았다. [Mastromarco 외의 측정](https://arxiv.org/abs/1805.04149).

채택 baseline의 4,887 capture를 raw에서 다시 세면 Gd157=2,526, Gd155=550, H1=1,586이며 나머지 225개는 Fe/Cr/C/Pb/N/Si 등이다. 선택 isotope가 기록된 nucleus와 연결된다는 사실과, 해당 nucleus의 γ/e spectrum이 옳다는 주장은 다르다. Gd155의 직접 γ 평균 다중도는 9.631, Gd157은 3.893이었다. 이 차이만으로 오류라고 단정하지 않지만, 서로 다른 cascade 모델을 쓰므로 독립 γ 에너지·다중도·상관 검증이 필요하다. Gd157에는 실제 ANNRI 측정 spectrum 등 비교 가능한 원자료가 있다. 이번에는 그 측정 detector response까지 구현한 비교는 수행하지 않았다. [Hagiwara 외의 측정](https://arxiv.org/abs/1809.02664).

classic HP의 배제 사유는 핵종과 stacking 조건을 구분해서 적어야 한다. `classic_hp + named_enum`의 작은 대조에서는 Gd157의 MeV 중복은 없었지만, **Gd155 12개에서 직접 EM−Q−KE_n 잔차가 −2.933~+2.546 MeV**였다. 따라서 Gd energy 상한 실패도 enum으로 중복을 제거한 조건에서 독립 재현됐으며, 배제 사유가 stacking 문제 하나에만 의존하지 않는다. 같은 실행의 H1 capture 27개는 **7–20개의 직접 γ**를 만들었다. `classic_hp_pe + named_enum`도 H1 36개에서 6–18개였다. 예를 들어 classic event 3은 1.17883 및 0.98411 MeV γ를 포함한 13개 γ였다. 이는 단일 2.223 MeV 부근 capture γ를 대신한 큰 continuum 분할이며, 단순한 저에너지 원자방출 추가로 설명되지 않는다. 해당 설정들의 물리 응답은 채택할 수 없다. 이 판정은 조사한 version/data/final-state 조합에 관한 것이며 다른 모든 classic HP 구성으로 일반화하지 않는다. [대조 raw 결과](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/raw_audit.json).

**5. Doppler·thermal scattering·정지 표적 가정**

**isotope XS의 Doppler 이상은 독립 재현됐다.** 순수 H, 293.15 K, 0.0253 eV에서 `G4NeutronHPCaptureXS`의 Doppler 호출 2,000회 평균은 **0.186590 barn**, 표준편차 0.116763 barn, 정확한 0은 **10회**였다. 0.001 eV에서는 평균 0.198393 barn이고 0은 183/2,000회였다. 같은 파일을 쓰는 static 값은 각각 0.332013, 1.671157 barn이다. 구형 Data의 원소 평균 Doppler 값은 열에너지에서 약 0.332160 barn이었다. 따라서 “설치 Doppler가 전부 실패한다”가 아니라 **새 isotope API의 이 계산 경로가 실패한다**고 특정해야 한다.

실제 [G4CrossSectionHP.cc](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/models/particle_hp/src/G4CrossSectionHP.cc)의 열적분 루프에는 입사 `lv`를 반복해서 변경하는 `lv.boost(...)`, 변환 후 pz≤0 표본 제외, 속도 분산 `2kT/(3M)`, 상대속도 인자 없는 σ 평균이 있다. Maxwell 표적의 충돌률을 계산하는 표준 적분과 일치하지 않는다. 각 코드 항목의 오류 기여율을 분리한 패치 검증은 하지 않았으므로, 특정 한 줄만 수정하면 완전히 해결된다고 단정하지 않는다.

독립 대조는 `σ_eff(v,T)=∫f_T(u) σ(E_rel)|v-u|/v d³u`를 Gauss–Hermite 적분했다. 해석적으로 σ∝1/v이면 이 값은 온도에 무관하게 같은 입사 속도의 static σ가 된다. 이 oracle는 상대오차 약 10⁻¹⁵ 수준으로 통과했다. 실제 H 표로 293.15 K, 0.0253 eV를 적분하면 **0.332171 barn**이다. 원래 설치 isotope Doppler 결과와 큰 차이가 있어 단순 재보간 자기 일치 검사보다 강한 반증이다. 계산은 비상대론적 `M/m_n≈A` 근사이고, 32/48차 적분 차이도 파일에 남겼다. 정밀 평가자료 처리 코드나 bound scattering 검증을 대신하지 않는다.

실제 RAT 입력의 **GdLS, HDPE, vessel, dynode 온도는 모두 273.15 K**였다. `Materials.cc`가 미지정 온도에 STP 값을 쓰며, 새 1-event runtime 출력으로 확인했다. 측정된 DAY4 온도라는 뜻은 아니다. 실제 온도를 보고서/provenance에 명시해야 한다. 273.15 K, 0.0253 eV의 독립 유효/static XS 비는 H1=1.000493, Gd155=0.998122, Gd157=0.998904였다. 이 제한된 capture XS 대조는 static 우회의 규모가 작을 수 있음을 보이지만, 모든 에너지·물질·이동시간·누설에 대한 효율 systematic 상한은 아니다.

**결합 열산란은 실제로 적용되지 않는다.** 설치 thermal name resolver에 실제 28 material/element 쌍을 넣었을 때 등록 0개였다. `hdpe/Hydrogen`은 `G4_POLYETHYLENE/H` 또는 `TS_H_of_Polyethylene`와 다르다. 미등록 물질은 thermal process 안에서 자유기체 HP elastic으로 fallback한다. 따라서 thermal process가 목록에 있다는 사실만으로 LAB/HDPE S(α,β)가 켜졌다고 표현하면 안 된다. [매핑 원문](https://github.com/Geant4/geant4/blob/v11.4.0/source/processes/hadronic/models/particle_hp/src/G4ParticleHPThermalScatteringNames.cc).

293.15 K, 0.0253 eV에서 H의 자유기체 산란 XS는 반복 호출 평균 **30.332 barn**, polyethylene 결합 산란은 **55.182 barn**이었다. 미등록/등록 applicability도 각각 false/true였다. 이 차이는 적어도 HDPE bound scattering을 무시할 수 있다는 주장을 지지하지 않는다. LAB에 polyethylene kernel을 그대로 적용하는 것도 정당하지 않다. LAB의 결합 상태를 반영한 자료 또는 검증된 surrogate를 선택하고, 재진입·capture time·누설을 작은 transport benchmark로 비교해야 한다. capture XS의 Doppler 토글은 이 문제를 해결하지 않는다.

**6. 에너지 보존·γ/e 중복 제거·parentage·시간**

기존 검사 `prompt_target_edep + neutron_family_target_edep = total_target_edep`는 동일 step 침적의 ancestry 분할 합이다. 이것은 **입사 에너지+반응 Q에 대한 보존 검사와 다르다**. EM 상한 `ΣKE_γ,e ≤ Q+KE_n+1 keV` 역시 반동핵, 운동량, 잔류 여기, 원자 relaxation, 경계 유출 및 시간 밖 후손을 모두 닫는 검사가 아니다.

독립 raw 재집계에서 parent 누락 0, capture와 EM 집계 불일치 0, capture 직접 자식의 음수 birth delay 0이었다. H1은 직접 γ 하나와 deuteron 반동을 합치면 Q와 열운동 규모에서 일치했다. H의 γ만 보면 Q보다 약 1.32 keV 낮은 것은 반동 때문이므로 결함으로 분류하지 않았다. Gd155의 직접 EM+반동 잔차도 평균 약 0.045 eV였다.

**새로 확인한 DICEBOX 문제:** RAT stepping은 기존 Gd158 반동핵을 남기고 γ/e만 교체한다. DICEBOX는 새 방출 방향들을 독립 등방으로 만들고 반동핵 4-vector를 재계산하지 않는다. baseline 앞 500개 ROOT에서 Gd157 252 capture의 `|Σp_secondary−p_neutron,pre|`는 평균 **6.200 MeV/c**, 범위 1.049–13.795 MeV/c였다. 같은 방식으로 Gd155는 평균 0.1094, H1은 0.008916 MeV/c였다. 273.15 K의 Gd 열운동 RMS는 약 **0.102 MeV/c**이므로 Gd157 잔차를 기록하지 않은 표적 열운동으로 설명할 수 없다. [직접 ROOT 검사 소스](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/root_momentum.py), [결과](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/root_momentum.json), [RAT 교체 코드](https://github.com/rat-pac/ratpac-two/blob/77524271ed1d26c9d5793280f541c89fe0ecc00f/src/core/src/GLG4SteppingAction.cc).

전체 baseline Gd157 2,526개에서 직접 EM 합은 거의 고정 7.937390 MeV이고, `EM+기존 반동 KE−Q−KE_n`는 평균 **+0.0722 keV**, 최대 **+0.2028 keV**다. 기존 1 keV 상한은 이를 통과시킨다. MeV 단위 중복 방출과는 규모가 다르지만, exact conservation을 검증했다는 주장은 성립하지 않는다. 이를 곧바로 수% detector efficiency 오차라고 주장할 근거도 없다.

DICEBOX table은 K/L conversion을 구분한 type=1/2에도 예시 전이 0.07951 MeV를 그대로 전자 KE로 넘긴다. 코드에는 이에 대응하는 원자 vacancy/형광 X-ray/Auger 생성이 없다. 전이 에너지를 전자 하나로 묶은 근사로 해석될 수 있으나, 별도 원자 relaxation을 포함한 물리적 γ/e spectrum 검증은 아니다. 고정 table의 독립 방향·prompt 시간·conversion 처리를 함께 검토해야 한다. [DICEBOX 구현](https://github.com/rat-pac/ratpac-two/blob/77524271ed1d26c9d5793280f541c89fe0ecc00f/src/physics/src/Dicebox158Gd.cc).

시간은 event 내부 source=0, capture process의 global time 기준이다. Gd157 DICEBOX γ는 capture와 정확히 동시이며, Gd155 직접 γ는 이번 전체 baseline에서 최대 약 22.55 ns의 지연을 보였다. raw 결과에서는 중복된 시간 offset 또는 음수 직접 birth time은 발견하지 못했다. 그러나 물리적 level lifetime을 모두 검증한 것은 아니다. 1 µs capture-family 침적은 DAY4의 peak 기준 60 ns 적분과 동일하지 않으며, positron ancestry 침적도 DAQ gate를 모사하지 않는다. 기존 동일-seed event-window replay는 절단 여부를 제한적으로 검사할 뿐 전자회로의 deadtime/기록 확률을 검증하지 않는다.

생성 pair도 “공통 vertex/시간”과 exact 4-momentum 보존을 구분했다. 기존 ROOT 앞 500개에서 `|p_e+p_n|`로 복원한 입사 ν 에너지와 최종 에너지 합의 차이는 실제 설치 질량을 사용해 평균 −0.135 keV, 최저 −1.624 keV였다. RAT의 positron 에너지가 1/M 차수 근사이고 neutron 에너지는 운동량으로 다시 정해지는 구현과 부합한다. 이를 중대한 DAY4 편향으로 판정하지는 않지만, generation 검사 PASS를 exact kinematics 검증으로 읽어서는 안 된다.

**7. run 채택/폐기, 효율 분모, 통계오차**

29개 run 모두 실행 returncode=0이고 원시 event 수가 설정과 일치했다. 채택 production 6개=15,000 events, 폐기 진단 21개=31,700 events, pilot/replay 2개=400 events로 합계 47,100이다. 채택 production seed는 서로 다르다. replay는 독립 통계로 합산되지 않았고, 6개 서로 다른 물질/geometry 시나리오도 baseline 분모에 합치지 않았다.

| baseline 양 | 독립 raw 집계 | binomial SE |
|---|---:|---:|
| primary target capture / generated | 3,737/5,000 = 74.74% | 0.6145%p |
| target Gd capture / generated | 3,076/5,000 = 61.52% | 0.6881%p |
| truth [5,200) µs / target capture | 3,345/3,737 = 89.5103% | 0.5013%p |
| target capture AND truth window / generated | 3,345/5,000 = 66.90% | 0.6655%p |
| prompt≥0.5, delayed≥1 MeV 예시+위 조건 / generated | 1,703/5,000 = 34.06% | 0.6702%p |

원래 수치는 이 정의에서 재현됐다. `sqrt[p(1−p)/N]`와 z=1 Wilson 구간은 현재의 unweighted independent-source 가정에서 타당하다. 시간창 조건부 효율과 capture 효율의 오차를 서로 독립으로 곱해 전체 오차로 만들면 안 되며, 전체 통과 수/생성 수로 직접 계산해야 한다. 평균 capture time 38.0583 µs도 재현되지만 물질 내 고유 τ 또는 단일 지수 fit과 동일하지 않다.

`events.jsonl`의 weight=1은 C++ 출력에서 상수로 쓰므로 `all_unit_weights` 검사는 실제 transport weight를 읽는 검사가 아니다. 현재 generator는 unweighted rejection sampling이고 importance weighting을 추가한 증거가 없어 이 분모를 폐기할 이유는 발견하지 못했다. 향후 weighted source에 재사용하려면 실제 source/track weight 및 effective sample size를 기록해야 한다.

**분류 구현의 제한:** `finalize.py`의 채택 가능 여부는 static+enum 옵션 및 hard-coded 검사에 의해 결정되고, production/pilot은 `accepted_` 접두사로 나뉜다. 통계적 성능을 이유로 seed를 골라 채택한 증거는 찾지 못했지만, 이 규칙 자체가 물리 모델의 독립 검증은 아니다. 명시적 run ID/config hash allowlist, 검증 버전과 component별 판정을 따로 두는 편이 낫다. 이전 `classic_hp` 등의 reason 문자열은 실제 실패 항목과 stacking 조건을 구분하도록 수정할 필요가 있다. 기존 파일의 분류는 이번 검토에서 변경하지 않았다.

**추가로 드러난 물질 입력 문제:** runtime의 `stainless_steel`은 Fe 71%, Cr 19%, **N 10% 질량분율**이며 vessel과 PMT dynode에 사용된다. 실제 강종을 확인하지 않은 채 일반 stainless steel로 해석할 수 없다. Ni를 의도한 오기일 가능성은 확인 대상이지 확정 사실이 아니다. baseline의 primary neutron 종료 61개(`neutronInelastic`)는 vessel 52개, dynode 9개이며 모두 직접 proton+C14를 만들었다. 즉 현재 모형에서는 N14(n,p)가 61/5,000=1.22%의 종료 경로다. 이 수치가 재료 수정 후 target capture 효율 변화와 같지는 않다. 조성 수정 후 산란·재진입도 달라지기 때문이다. [원시 조사](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/inelastic_terminal_audit.json). 임의로 설치/simulation의 N을 Ni로 바꾸지 않았다.

**8. 기존 “독립 검증”이 보장하는 범위**

| 검사 | 실제로 보장하는 것 | 보장하지 않는 것 |
|---|---|---|
| `verify_root.py` | 동일 simulation의 ROOT와 JSONL 직렬화, count/parent/time/침적 집계의 일치 | 수송·핵반응·geometry·검출기 효율의 진실성 |
| `verify_isotopes.py` | 동일 G4NDL H/Gd 표의 별도 Python 보간과 static 확률의 일치 | Doppler, 원소별 경쟁/mean free path, 선택 draw 전체 통계, 다른 isotope, final state의 옳음 |
| parentage 및 침적 합 | 후손 분할/저장 누락을 찾는 내부 일관성 | 4-vector/Q/원자 relaxation을 포함한 전체 에너지 보존 |
| 동일-seed window replay | 그 표본에서 event window 변경이 저장 결과를 바꾸지 않음 | 독립 표본 증가, 실제 DAQ recording 또는 muon/veto history |
| S07/S08 export 일치 | 기존 데이터 산출물의 보존과 비교 pipeline 일치 | correlated excess가 순수 IBD임, ADC↔MeV/효율 보정 |

이 검사들은 유용하므로 폐기할 이유가 없다. 다만 대부분 내부 일관성/회귀 검사다. 이번 검토에서는 설치 class 직접 호출, 데이터/geometry 없는 isotope 최소 재현, 해석적 1/v oracle와 별도 Maxwell 적분, 외부 측정값, raw ROOT 운동량 budget을 추가했다. 특히 **기존 PASS 표본에서 운동량 불일치를 찾은 것**이 검사 독립성이 필요한 이유다. 이번 검토도 검출기 실측 calibration 또는 별도 검증된 수송 코드와의 detector-level benchmark를 수행한 것은 아니다.

**9. DAY4에 적용할 수 있는 결론과 적용할 수 없는 결론**

사용 가능한 결론은 다음과 같다.

- 현재 입력과 모델에서의 집계 수치, ancestry·시간창 정의 및 실행 자원 규모는 재현 가능하다.
- 설치 기본 capture isotope 연결과 legacy stacking을 그대로 쓰는 후속 연구는 피해야 한다. 수정 사유와 최소 재현을 유지해야 한다.
- Gd 농도/채움/차폐 시나리오는 후속 검증 설계를 위한 비교 자료로 쓸 수 있다. 실제 공차 또는 신뢰구간이라는 해석은 할 수 없다.
- 입출력과 physics component를 분리한 작은 benchmark부터 개선해야 한다. 현재 표본 수 증가보다 재료·온도·열산란·cascade 검증의 우선순위가 높다.

아직 적용할 수 없는 결론은 실제 DAY4의 절대 IBD 효율, S03 ADC 선택 효율, veto 효율, 후보 수의 순수 IBD 환산, flux, MeV calibration, 측정된 capture τ다. generic IBD spectrum은 `IBD[default]`의 1.85–8.15 MeV 표×단면적이며 원자로 고유 spectrum이 아니다. 생성 위치는 가정한 liquid volume의 균일 분포이고 입사 방향도 등방 가정이다. 실제 Gd 질량기준·fill·온도·veto geometry·차폐 틈·광학·gain·trigger/recording 등이 없으므로 연구 효율을 자동 보정으로 활성화할 수 없다.

**수정 필요사항 및 다음 측정·검증 순서**

1. **물리 provenance와 판정 문구부터 보완:** XS Data와 XS 클래스의 혼동을 제거하고 실제 연결을 명시한다. `validated`는 기술 검사인지 물리 benchmark인지 분리한다. 실제 273.15 K, stainless 구성, DICEBOX 고정 table 및 recoil/atomic 처리의 제한을 입력 등록부와 보고서에 추가한다. 이번 발견을 기존 bundle의 물리 검증 완료로 덮어쓰지 않는다.
2. **측정/도면 확보:** Gd 농도의 기준과 화학조성·동위원소 가정, LS 실제 질량/fill/온도, vessel/dynode 강종, HDPE 조성/밀도, 차폐 면·틈 및 veto 치수/좌표를 우선 확인한다. 특히 N 10 wt%의 근거를 먼저 확인한다.
3. **독립 최소 물리 benchmark:** H1, Gd155, Gd157 단일 물질에서 σ(E,T), `nσ` mean free path, isotope frequency, capture γ/e/recoil 4-vector를 검사한다. Doppler는 해석적 1/v 및 올바른 Maxwell convolution, 가능하면 별도 검증된 수송 코드와 비교한다. 수정 단일 항목별 기여를 분리하고 동일 energy/temperature 표를 보관한다.
4. **cascade 수정·검증:** DICEBOX 교체 후 recoil을 보존식에 맞추거나, 검증된 일관된 cascade 경로를 사용한다. conversion shell/원자 relaxation, multiplicity, line/continuum, angular/time correlations를 검사한다. H의 단일 γ sanity와 Gd155/157 외부 측정 비교를 분리한다. 단순히 `EM<Q+1 keV` 통과로 승인하지 않는다.
5. **결합 산란과 작은 geometry 대조:** HDPE의 올바른 S(α,β) 매핑 및 실제 온도를 반영한다. LAB은 적합한 자료/검증된 surrogate를 확보한다. 물질별 scattering XS뿐 아니라 moderation spectrum, capture 시간·위치, target exit/re-entry를 작은 neutron source 실행으로 비교한다. static capture XS, corrected thermal XS, thermal kernel 변경을 한꺼번에 튜닝하지 않는다.
6. **검출기 측정:** 알려진 neutron source로 공간별 capture-time와 γ 응답/escape를 측정한다. 동일 DAY4 채널의 SPE/광원·γ-source energy/position response, 포화, double-pulse trigger/recording, DSP gate와 deadtime를 측정한다. 외부 muon/veto는 독립 계측한다.
7. 이 단계들을 통과한 뒤 소규모 광학·digitization·동일 DSP/S03 end-to-end pilot을 수행하고, 모델 systematic과 적용 범위가 있는 효율 파일을 정의한다. 그때 별도 GUI 계약을 검토한다. 현재 단계에서 production 통계를 크게 늘릴 필요는 없다.

**재현 방법과 보존 기록**

검토용 [sources 폴더](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources)에 probe 및 분석 스크립트가 있다. 재실행 시 이 폴더를 새 결과 루트 아래에 복사하고 그 루트에서 다음 순서로 실행한다. driver는 기존 run을 덮어쓰지 않는다. 환경은 원본을 읽되 작업 디렉터리는 새 결과 폴더다.

```bash
source /home/sgwon/MD/simulation/env.sh
cmake -S sources -B build -DCMAKE_PREFIX_PATH=/home/sgwon/MD/.deps/ratpac/install/cmake
cmake --build build -j 2
./build/xs_probe
PYTHONDONTWRITEBYTECODE=1 python3 sources/run_controls.py
PYTHONDONTWRITEBYTECODE=1 python3 sources/runtime_probe.py
PYTHONDONTWRITEBYTECODE=1 /home/sgwon/MD/analysis_code/IBD/.venv/bin/python sources/raw_audit.py
PYTHONDONTWRITEBYTECODE=1 /home/sgwon/MD/analysis_code/IBD/.venv/bin/python sources/freegas.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/usr/local/lib python3 sources/root_momentum.py
PYTHONDONTWRITEBYTECODE=1 python3 sources/statistics_audit.py
```

thermal probe에는 [runtime_material_elements.txt](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/runtime_material_elements.txt)를 새 루트에 복사한 뒤 `./build/thermal_probe`를 실행한다. 이는 기존 runtime의 이름만 추출한 목록이다. source-to-binary 재빌드는 `cmake -S /home/sgwon/MD/analysis_code/IBD/studies/day4_mc -B rebuild_s09 -DCMAKE_PREFIX_PATH=/home/sgwon/MD/.deps/ratpac/install/cmake` 및 `cmake --build rebuild_s09 -j 2`로 수행했다. `provenance.py`는 이 binary와 기존 원자료를 읽어 새 결과 루트에만 기록한다. 1-event runtime probe는 원본 C++의 물리 동작을 유지하고 temperature 출력만 추가한 [명시적 사본](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/sources/day4_rat_instrumented.cc)을 사용한다. launcher가 기록하는 원래 연구 코드 fingerprint와 이 추가 instrumentation source는 구분한다.

작업 전후 보존 대상 **14,708파일**을 SHA256으로 비교했고, 변경·누락은 **0개**다. 이 목록은 기존 S09 전체 산출물/코드/보고서, S09 이전 preservation 목록의 GUI·S07/S08·simulation 원본 및 환경 증거를 포함한다. 별도 핵자료 43,526파일도 S09 기록과 모두 일치했다. [작업 전 manifest](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/preservation_before.json), [작업 후 검사](/home/sgwon/MD/results/ibd/gui/S09_independent_review/20260912/preservation_after.json). GUI 보정은 활성화하지 않았으며 기존 GUI 전체 테스트 suite를 이번 독립 물리 검토의 검증으로 재명명하지 않았다.
