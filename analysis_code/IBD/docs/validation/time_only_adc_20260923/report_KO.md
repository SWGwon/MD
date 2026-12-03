# 시간 조건만 적용한 ADC 2차원 분포 검증

2026-09-23. 기존 DAY4 S08 export의 58개 segment를 읽었으며 후보 분석은 다시 실행하지 않았다.

| 항목 | 결과 |
|---|---:|
| 시간쌍 전체, Δt `[5,200)` μs | 1,427,318 |
| 두 축 0–100,000 ADC_sample 안에 표시 | 809,689 |
| 전하값 누락/비유한 | 0 |
| 한 축 이상 표시 범위 밖 | 617,629 |
| 기존 선택 통과 후보 | 207,215 |
| 검증된 feature/pair 자료 | 58/58 segment |

- 20/40/80 bin에서 합계, 동일한 x/y 범위, 기본 로그 색상축을 확인했다.
- 독립 시간쌍 생성과 비교하는 합성 검증에 전하 cut 탈락, rail 품질, veto/unknown, multiplicity, 관측 경계, 음수/큰 전하/NaN 및 정확한 시간창 경계를 포함했다. 교정 에너지와 status가 invalid여도 원 ADC 전하를 사용함을 확인했다.
- 새 검증 및 기존 reporting/plots/export 테스트 18개 통과, ruff 검사·format 검사 통과.
- Qt offscreen에서 16번 선택, 로그 기본값, 전체/표시/누락/범위 밖 건수, 저장 기능을 확인했다. 설치 환경 `.venv-s08`에 반영했고 변경된 모든 Python 파일이 소스와 일치하며 설치 코드의 렌더링 범위·로그 색상축도 확인했다.

[컷 전 그림](time_only/pd_time_only.png) · [기존 최종 후보 그림](accepted/pd.png) · [GUI 화면](gui.png) · [수치·근거](time_only/data.json) · [검증 요약](verification.json)
