#!/usr/bin/env python3
"""Build a prospective KPS analysis plan; keep preliminary results distinct."""
import base64,csv,hashlib,html,json
from pathlib import Path

OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability');DEST=OUT/'kps_plan'
CODE=Path('/home/sgwon/MD/analysis_code/truck2/time_stability')

def table(headers,rows):
    return '<table><tr>'+''.join('<th>'+html.escape(x)+'</th>' for x in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in rows)+'</table>'

def csvwrite(path,headers,rows=()):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(rows)

def main():
    DEST.mkdir(exist_ok=True)
    summary=json.loads((OUT/'summary.json').read_text());rate=json.loads((OUT/'expected_ibd_rate.json').read_text())
    days=summary['elapsed_s']/86400
    plan={
      'status':'prospective analysis plan based on already-inspected initial data; future multi-site outcomes not yet observed',
      'date':'2026-10-02',
      'confirmed_schedule':[{'site':'A','additional_calendar_days':2},{'site':'B','additional_calendar_days':4},{'site':'C','additional_calendar_days':4}],
      'confirmed_control':'User will change location only and keep all other measurement conditions identical. Actual power interruptions and environmental changes must still be logged.',
      'site_separation_user_statement':'Less than 1 km; absolute distances to each reactor core not supplied.',
      'reference_measurement_availability':'pending user reply',
      'initial_recording_window_days':days,
      'IBD_expected_rate_A_per_day':rate['expected_IBD_per_day'],
      'IBD_expected_rate_includes_detection_and_selection_efficiency':True,
      'IBD_counts_scenario_same_rate_all_sites_full_additional_exposure':{'additional_10_days':6,'combined':.6*(days+10),'each_four_day_site':2.4},
      'IBD_scenario_caveat':'B/C rates unknown; these are illustrative expectations, not site-specific flux predictions. Operational gaps and changed selection efficiency reduce or modify them.',
      'primary_questions':['Document deployment and usable recording exposure at three sites.','Quantify detector response changes associated with restarts, environmental variation and two relocations.'],
      'secondary_questions':['Compare measured spectra and conditional veto/background observables at matched run age, local time and overlapping temperatures.','Characterize correlated-pair backgrounds using fixed source/control comparisons.'],
      'selection_policy':'Keep hardware/configuration fixed as instructed. Use existing selections consistently at all sites. Initial A data are exploratory; future data validate those choices. Deviations and additional exploratory cuts are reported explicitly.',
      'causal_limit':'A→B→C is sequential with no site return: site and calendar epoch are confounded. Covariate matching does not establish a location-only causal effect.',
      'proposed_main_title_ko':'트럭 탑재 GdLS 검출기의 다지점 현장 운용 및 응답 특성 평가',
      'proposed_main_title_en':'Field Deployment and Operational Characterization of a Truck-Mounted GdLS Detector',
      'source_code_sha256':{name:hashlib.sha256((CODE/name).read_bytes()).hexdigest() for name in ['time_series.py','muon_stability.py','baseline_diagnostic.py','temporal_followup.py','sensitivity.py','source_comparison.py']},
      'references':[{'title':'MiniCHANDLER field deployment','url':'https://arxiv.org/abs/1812.02163'},{'title':'ROADSTR prototype performance and correlated backgrounds','url':'https://arxiv.org/abs/2505.05696'}]
    }
    (DEST/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n')
    metrics=[
      ['P1','운용 실증','지점 수·이동 횟수·측정 재개 시간','이동 및 DAQ 상태 로그, 파일 시간축','장소별 예정 정차시간·실제 기록시간·분석 사용시간을 분리','세 장소에서 운용한 실적과 중단 원인; DAQ live-time 효율과 구분'],
      ['P2','이동 전후 응답','baseline/RMS, 채널 전하 비대칭, 시간 일치; 가능하면 기준 신호 응답','5분·파일별 요약, 동일 배치 기준 측정','일반 run 재시작 곡선과 이동 직후의 추가 편차 비교','관측된 이동 두 번에서의 변화량과 불확실성; 기준 신호가 없으면 gain 재현성으로 부르지 않음'],
      ['P2','환경·재시작 안정성','CH0 run-age 곡선, CH1 RMS–온도 관계, 저전하 기록률','기존 A에서 정의한 지표를 미래 A/B/C에 적용','run 경과시간·낮/밤·온도 공통 범위 비교; 원자료와 조정 결과 병기','응답의 반복성과 잔여 변화; 보정으로 원래 잃은 trigger 효율을 복원했다고 주장하지 않음'],
      ['S1','지점별 배경','전체율·고정 전하구간 스펙트럼·strong timed veto tag','동일 선택, 관측 시간 분모; 30 ADC tag는 약한 신호 대조','공통 온도·시간대·run-age를 맞춘 비율과 95% 구간','서로 다른 지점/기간에서 관측된 배경 차이; 위치만의 인과 효과 아님'],
      ['S2','상관 배경','prompt/delayed 전하·시간차·파형 꼬리, 큰 신호/기록된 veto 이후 분포','기존 wave_matched와 사전 지정 변형, shifted/reverse/source 대조','같은 시간·품질 조건; 시간 블록 오차와 선택 민감도 포함','상관 배경의 크기와 성격; neutron truth 또는 IBD 수 아님'],
      ['Context','IBD 전망','예상 0.6/day와 잔여 배경·효율의 비교','A 예측은 효율 포함, B/C 원자로 거리·상태 별도 필요','새 cut을 적용하면 예상 효율도 갱신','현재 통계·배경 수준의 한계와 다음 개선 우선순위']
    ]
    csvwrite(DEST/'analysis_matrix.csv',['priority','question','observable','input','comparison','claim_scope'],metrics)
    # Empty forms only; do not manufacture field observations or exact site times.
    if not (DEST/'site_manifest_template.csv').exists():
        csvwrite(DEST/'site_manifest_template.csv',['site_id','planned_additional_days','arrival_kst','departure_kst','measurement_start_kst','measurement_stop_kst','latitude_deg','longitude_deg','parking_orientation_deg','nearby_structure_notes','core_distance_notes_m','expected_selected_IBD_per_day','configuration_hash','notes'],[['A',2,'','','','','','','','','',0.6,'',''],['B',4,'','','','','','','','','','','',''],['C',4,'','','','','','','','','','','','']])
    if not (DEST/'operations_log_template.csv').exists():
        csvwrite(DEST/'operations_log_template.csv',['timestamp_kst','site_id','event_type','run_file','power_state','HV_state','generator_state','generator_distance_m','HV_CH0_V','HV_CH1_V','configuration_hash','reference_measurement_id','notes'])
    if not (DEST/'environment_log_template.csv').exists():
        csvwrite(DEST/'environment_log_template.csv',['timestamp_kst','site_id','truck_air_temperature_C','outside_temperature_C','pressure_hPa','digitizer_CH0_temperature_C','digitizer_CH1_temperature_C','air_conditioning_state','generator_state','sensor_or_metadata_source','notes'])
    abstract='''Field Deployment and Operational Characterization of a Truck-Mounted GdLS Detector

We present the initial field operation of a truck-mounted gadolinium-loaded liquid scintillator detector near the Hanbit nuclear power plant. An initial dataset comprising 62.2 hours of recorded exposure is used to characterize data acquisition, baseline stability, environmental dependence, and correlated-event backgrounds. A reproducible acquisition-start dependence is observed in the CH0 baseline and noise, while slower variations in CH1 noise track the recorded digitizer temperature. A further ten-day campaign is planned at three nearby locations, with two additional days at the initial site and four days at each of two other sites, under the same detector settings. The analysis will quantify operational exposure and response changes across relocations and compare background observables with common event selections and acquisition-age controls. The expected selected inverse-beta-decay rate at the initial location is 0.6 events per day. The presentation therefore emphasizes field operability and background characterization. Multi-site measurements will determine the reproducibility and limitations of the mobile system under the tested conditions.

Draft status: initial results plus prospective campaign plan. Update tense and replace planned statements with measured values after the campaign; no multi-site result is claimed here.
'''
    (DEST/'abstract_draft_en.txt').write_text(abstract)
    t='''<h1>트럭 탑재 GdLS 검출기: KPS 발표를 위한 측정·분석 계획</h1>
<p class="sub">2026-10-02 · 현재 자료에 근거한 계획. 앞으로 받을 데이터의 성능 수치나 결론 방향은 아직 측정되지 않았다.</p>
<div class="lead"><b>발표의 중심:</b> 동일한 이동형 검출기를 세 지점에서 실제 운용하고, 재배치 전후 응답과 현장 배경을 정량 평가한다. 현재 데이터에서 발견한 재시작·환경 의존성을 다지점 운용 평가에 반영한다.</div>
<h2>1. 확정된 측정 조건과 이야기의 범위</h2>
<p>추가 일정은 <b>A 2일 → B 4일 → C 4일</b>이다. 사용자는 위치만 바꾸고 나머지 측정 조건은 동일하게 유지한다고 확인했다. 이 계획에서는 전압·trigger·차폐·DAQ 재시작 방식을 바꾸는 실험을 추가하지 않는다. 이동 중 실제 전원/HV 중단이나 예상 밖 설정 변경은 상태 로그에 기록한다. 지점 사이 거리가 1 km 미만이라는 사실만으로 배경 환경이나 원자로 flux가 같다고 가정하지 않는다.</p>
<div class="schedule"><div style="flex:2.59">기존 A<br>기록 2.59일</div><div style="flex:2">추가 A<br>예정 2일</div><div style="flex:4">B<br>예정 4일</div><div style="flex:4">C<br>예정 4일</div></div>
<p>운용 목적의 발표 제목: <b>트럭 탑재 GdLS 검출기의 다지점 현장 운용 및 응답 특성 평가</b><br>영문: <b>Field Deployment and Operational Characterization of a Truck-Mounted GdLS Detector</b></p>
<p>이동형 검출기 현장 실증은 MiniCHANDLER 선행 연구가 있으므로 “최초 mobile detector”를 novelty로 삼지 않는다(<a href="https://arxiv.org/abs/1812.02163">MiniCHANDLER, 2020</a>). 이번 장치의 GdLS 구성, 실제 트럭 운용, 동일 설정으로의 반복 재배치, 현장에서 드러난 응답과 배경 특성이 이 발표의 구체적 기여다. 검출기 성능과 상관 배경 자체를 연구 대상으로 삼은 ROADSTR 사례도 있다(<a href="https://arxiv.org/abs/2505.05696">ROADSTR, 2025</a>). 세계 최초·국내 최초 또는 장기간 검증을 주장할 근거는 별도로 확보하지 않았다.</p>
<h2>2. 분석과 최종 산출물을 먼저 고정</h2>'''
    t+=table(['우선순위','질문','측정량','입력','비교 방법','결론 범위'],metrics)
    t+='''<h2>3. 세 지점을 비교하는 공통 규칙</h2>
<ol>
<li><b>관측 시간의 분모를 명확히 한다.</b> 장소별 예정 정차시간, 실제 기록 구간 합, 품질 조건을 적용한 사용 구간을 각각 보고한다. 전체 캠페인 duty factor와 정차 중 기록 비율도 구분한다. accepted-trigger counter 누락이 0인 것과 DAQ dead time이 0인 것은 다르다.</li>
<li><b>사건 선택은 장소마다 바꾸지 않는다.</b> 기존 파형 처리와 charge 단위를 유지하고 MeV 교정이 없으면 ADC·sample로 표시한다. main CH0/CH1 시간 일치·비포화 조건, 전하 구간, veto 진단 조건, pair profile을 공통 적용한다. strong timed veto는 CH2 또는 CH3 높이 ≥300 ADC이며 main 평균 peak와 ±100 ns인 기존 진단 지표다. 독립 뮤온 flux로 부르지 않는다. 기존 30 ADC tag는 민감한 대조 지표로 함께 남긴다.</li>
<li><b>일반 재시작과 이동 직후 효과를 분리한다.</b> 각 run의 경과시간을 5분 구간으로 나누어 같은 경과시간끼리 비교한다. 이동 직후 첫 run과 해당 지점의 이후 run들을 비교해 보통의 CH0 시작 곡선을 넘는 추가 변화가 있는지 본다. 큰 첫 30분 효과를 숨기기 위해 임의로 버리지 않는다. 전체 자료가 주 분석이며 모든 지점의 같은 30–60분 구간 비교는 미리 정한 민감도 대조로 병기한다. 30분이면 완전히 안정화됐다고 가정하지 않는다.</li>
<li><b>현재 A 자료와 미래 자료의 역할을 구분한다.</b> 이미 본 자료로 정한 재시작 곡선·진단 지표를 문서화하고, 추가 A/B/C에서는 재현 여부를 먼저 평가한다. B/C에 맞춰 다시 학습한 보정으로 재현성을 주장하지 않는다. 기존 run001/mod004/mod005 차이는 별도 epoch로 유지하며 배경 변화나 온도 차이로 임의 흡수하지 않는다.</li>
<li><b>시간대와 환경이 겹치는 범위에서 비교한다.</b> 공통 local-time 구간·run-age·온도 범위의 exposure를 맞춘 비율과 조정 전 값을 함께 제시한다. 기존 온도는 run 최고값으로 순간 온도 보정에 사용할 수 없다. 새로운 연속 환경 로그가 있으면 별도 모형으로 사용한다. 공통 범위가 없으면 외삽으로 “같은 조건”을 만들지 않는다. 오차는 시간 상관을 고려한 블록 방법으로 산출하고 시간 블록 길이에 대한 민감도를 점검한다.</li>
<li><b>장소는 날짜와 함께 바뀐다.</b> A→B→C에 재방문이 없으므로 시간 drift와 장소 효과를 완전히 분리할 수 없다. 장소와 임의의 장기 시간함수를 동시에 자유롭게 적합하면 둘의 효과를 식별하기 어렵다. 결과 명칭은 “지점·기간별 관측 차이”로 두고, 알려진 환경·재시작 효과를 통제한 뒤에도 위치만의 인과 효과라고 단정하지 않는다.</li>
<li><b>재현성은 차이와 구간으로 제시한다.</b> reference response의 비율·차이와 95% 구간을 보고한다. 차이 검정에서 유의하지 않았다는 사실만으로 동일함을 입증했다고 쓰지 않는다. 허용 오차가 필요한 경우 향후 데이터 공개 전에 calibration 요구 수준으로 정하고, 그 허용 오차 안에 신뢰구간이 드는지 평가한다. 현재 임의의 합격 숫자를 만들지 않는다.</li>
</ol>
<h2>4. 현장에서 남길 최소 기록</h2>
<p><b>필수:</b> 도착·출발, 첫/마지막 정상 기록, 실제 전원/HV 상태 변화, 발전기 ON/OFF, 예상 밖 설정 변경의 한국시간과 대응 파일명. 동일 설정은 각 파일의 config hash와 하드웨어 readback으로 확인한다. 주차 방향·주변 건물 및 바닥 조건·전원/발전기 위치는 장소마다 한 번 기록하고 배치 사진을 남긴다. 비교 범위는 주차 후 취득 자료이며, 운송 중 데이터를 분석하지 않으면 운송 중 계측 성능을 주장하지 않는다.</p>
<p><b>가능하면:</b> 1분 간격 트럭 내부 온도·기압·digitizer 온도와 냉방 상태. 이미 있는 run 최고 온도를 연속 온도나 트럭 공기 온도로 대체하지 않는다. 50/60 Hz 검사의 무검출만으로 발전기 영향 부재를 주장하지 않는다. 발전기 ON/OFF 로그가 확보된 구간만 동일 지점 내부 대조에 사용한다.</p>
<p><b>기준 측정:</b> 현장 가능 여부는 사용자 답변 대기 중이다. 동일 선원 배치 또는 반복 가능한 LED/펄서 측정이 있으면 각 이동 전후 같은 절차로 응답의 위치·폭·채널 비대칭을 비교한다. 선원은 검출기 전체 응답을, 전자 펄서는 자신이 주입된 이후의 전자계통만 점검하므로 검증 범위를 구분한다. 이것이 없으면 자연 배경 스펙트럼의 변화를 gain 변화와 환경 변화로 유일하게 분리할 수 없다. 그 경우 baseline·RMS·시간 일치 등 응답 지표의 일관성까지만 주장한다.</p>
<h2>5. 결론 문장과 필요한 증거</h2>'''
    t+=table(['발표에 가져갈 문장 틀','채워야 할 실제 값/근거'],[
      ['동일한 트럭 탑재 검출기를 3개 지점에 순차 배치하여 총 T시간의 현장 자료를 취득했다.','실제 완료된 지점 수, 2회 이동 기록, 지점별 예정/기록/사용 시간. 계획을 실적으로 쓰지 않는다.'],
      ['관측한 재배치 전후에 응답 지표가 Δ만큼 변했으며 불확실성은 U였다.','일반 run-age 변화와 온도를 고려한 차이·95% 구간. 기준 측정이 없으면 절대 gain 안정성 주장을 제외한다.'],
      ['재시작과 환경에 연동된 변화가 나타났으며, 이를 고려한 비교에서 잔여 변동은 R였다.','CH0 시작 곡선의 지점 간 재현성, CH1 RMS/온도 관계, 원자료와 조정 후 비교.'],
      ['지점·기간별 배경 스펙트럼과 상관 사건을 측정하여 후속 IBD 탐색의 배경 요구를 평가했다.','공통 선택의 스펙트럼·veto/pair 대조와 추정 오차; 신호 효율 변화는 별도로 평가한다.']])
    t+='''<p>응답이 유지되면 관측된 두 차례 재배치에서의 재현성을 수치로 보고한다. 이동 뒤 추가 변화가 확인되면 그 크기와 운용상 제약을 보고한다. 두 경우 모두 현장 운용 결과가 되지만, 데이터를 보기 전에 “안정적으로 운용됐다” 또는 “장소 영향이 없다”는 방향을 확정하지 않는다.</p>
<h2>6. 발표 그림과 흐름</h2>'''
    t+=table(['순서','그림/내용','메시지'],[
      ['1','트럭·검출기 구성, 설치 사진, 간단한 지점 지도','무엇을 실제로 운용했는가. 시스템 구성은 확인된 사양만 사용한다.'],
      ['2','A/B/C 측정·이동·중단 timeline과 지점별 exposure 표','실제 운용 규모와 재배치 실적'],
      ['3','run 시작에 정렬한 CH0/CH1 baseline·RMS; 이동 직후 표시','반복 시작 효과와 이동에 따른 추가 응답 변화'],
      ['4','CH1 RMS–온도 및 지점별 잔여 응답 비교','실외 운용의 환경 의존성과 재현 범위'],
      ['5','지점별 공통 선택 전하 스펙트럼 비율과 strong timed veto tag','지점·기간별 배경 특성'],
      ['6','시간차/지연 전하의 on·shifted·reverse·선원 대조','상관 배경 및 IBD 탐색을 제한하는 요소'],
      ['7','측정된 운용 성능·확인된 제약·다음 개선 항목','실증 결과 중심 결론; IBD 예측은 맥락으로 제시']])
    t+='''<p>우선 준비할 핵심 결과는 2–5번이다. 발표 시간이 짧으면 상관 배경의 세부 선택·모형은 보충 자료로 두고, 장치/운용·재현성·환경/배경·결론에 시간을 배분한다. 발표 형식과 시간은 아직 지정되지 않았다.</p>
<h2>7. IBD의 역할</h2>'''
    t+=f'''<p>A에서 효율 포함 예상 IBD는 0.6/day다. 기존 기록 구간은 {days:.3f}일로 약 {days*.6:.2f}개에 해당한다. 모든 지점에서 같은 예상률이고 추가 10일을 모두 관측한다는 가정이면 추가 6개, 전체 약 {(days+10)*.6:.2f}개이며 4일 지점은 각각 2.4개다. <b>B/C 예측률이 같다는 확인은 없고, 실제 노출과 선택 효율에 따라 값이 달라진다.</b> 지점 간 1 km 미만 이동을 원자로 OFF 대조로 사용하지 않는다. 이 통계 규모에서는 원자로 기원 IBD의 검출 또는 거리 의존성이 발표의 성립 조건이 되어서는 안 된다.</p>
<p>현재 pair 초과는 검증된 IBD 수가 아니며, source 표본의 선택 보존율도 IBD 효율과 동일하지 않다. IBD 파트는 잔여 상관 배경의 정량화와 다음 검출 단계의 요구사항을 제시하는 데 사용한다.</p>
<h2>8. 이미 확보한 예비 결과</h2>
<p>기존 62.2시간 자료: CH0 baseline의 반복 하락 약 13 ADC, RMS 증가 약 0.52 ADC; CH1 RMS와 run 최고 채널 온도의 상관 r≈0.95(run001 47파일). 큰 일중 veto 변화는 약한/시간 불일치 tag에서 두드러진다. 이 예비 결과는 미래 지점 결과가 아니라 분석 설계를 위한 근거다.</p>'''
    for rel,title in [('temporal_followup/restart_and_temperature.png','예비 자료: 재시작 효과와 온도 동반 변화')]:
        t+=f'<figure><img alt="{title}" src="data:image/png;base64,'+base64.b64encode((OUT/rel).read_bytes()).decode()+f'"><figcaption>{title}</figcaption></figure>'
    t+='<h2>9. KPS 초록 초안 — 현재 결과와 향후 계획을 구분한 버전</h2><div class="abstract">'+html.escape(abstract).replace('\n','<br>')+'</div>'
    t+='''<p>산출물: <a href="analysis_matrix.csv">분석 항목 표</a> · <a href="site_manifest_template.csv">지점 기록 양식</a> · <a href="operations_log_template.csv">운용 로그 양식</a> · <a href="environment_log_template.csv">환경 로그 양식</a> · <a href="abstract_draft_en.txt">영문 초록 초안</a> · <a href="plan.json">계획과 분석 코드 버전</a></p>'''
    doc='<!doctype html><html lang="ko"><meta charset="utf-8"><title>KPS 현장 운용 분석 계획</title><style>body{max-width:1180px;margin:36px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#193747}h1{line-height:1.35}h2{margin-top:36px}p{margin:14px 0}.sub{color:#59737d}.lead{padding:20px;background:#eaf3f5;border-left:5px solid #176b87}.schedule{display:flex;gap:5px;margin:24px 0}.schedule div{background:#176b87;color:white;text-align:center;padding:16px 4px;border-radius:5px}.schedule div:nth-child(3){background:#a65d26}.schedule div:nth-child(4){background:#597347}table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.6}th,td{text-align:left;vertical-align:top;padding:9px;border-bottom:1px solid #cedadd}th{background:#edf3f5}li{margin-bottom:12px}img{max-width:100%}.abstract{padding:20px;background:#f3f5f6;font-size:15px}@media print{body{font-size:11pt;max-width:none;margin:0}h2{break-after:avoid}tr,figure{break-inside:avoid}.schedule{break-inside:avoid}a{color:inherit}}</style>'+t+'</html>'
    (DEST/'analysis_plan.html').write_text(doc,encoding='utf-8')
    assert sum(r['additional_calendar_days'] for r in plan['confirmed_schedule'])==10
    assert len(plan['confirmed_schedule'])==3 and plan['IBD_expected_rate_includes_detection_and_selection_efficiency']
    checks=dict(status='passed',schedule_days=10,site_count=3,initial_exposure_days=days,notes='Plans and illustrative expected counts are explicitly distinguished from completed measurements.',artifacts={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DEST.iterdir() if p.is_file() and p.name!='verification.json'})
    (DEST/'verification.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(DEST/'analysis_plan.html')

if __name__=='__main__':main()
