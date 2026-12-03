#!/usr/bin/env python3
"""Explicit follow-up note on restart-associated drift and veto-tag modulation."""
import base64,csv,html,json
from pathlib import Path
import numpy as np
OUT=Path('/home/sgwon/MD/results/truck2/20261002_time_stability')

def main():
    b=json.loads((OUT/'baseline_diagnostic/summary.json').read_text())
    m=json.loads((OUT/'muon_stability/summary.json').read_text())['fits']
    def table(head,rows):return '<table><tr>'+''.join(f'<th>{html.escape(x)}</th>' for x in head)+'</tr>'+''.join('<tr>'+''.join(f'<td>{html.escape(str(x))}</td>' for x in row)+'</tr>' for row in rows)+'</table>'
    text='''<h1>추가 진단: CH0 baseline/RMS와 veto-tag의 시간 변화</h1>
<p>2026-10-02 · 기존 63파일 분석에 대한 후속 점검. 사용자 확인: 영광 한빛 원자로 근처, 실외 트럭 내부 설치. 현장 기압·기온·트럭 내부 온도는 아직 대조하지 않았다.</p>
<div class="finding"><b>CH0의 넓게 흩어진 점은 대부분 run 시작 후 반복되는 변화다.</b> 각 5분 점은 사건별 잡음의 분산 그 자체가 아니라, 그 5분간 사건별 RMS의 중앙값이다. 연결한 큰 점은 파일 전체 중앙값이다. 이 두 시간척도를 한 그림에 표시해 CH0가 무작위로 흩어진 것처럼 보였다. 최초 보고서에서 이 반복 구조를 충분히 분리하지 못했다.</div>
<h2>1. 각 run 시작에 맞춰 겹치면 보이는 패턴</h2>
<p>run001의 완전한 1시간 파일 47개와 mod005 14개, 총 61개를 사용했다. 짧은 run001 part48과 다른 경과 양상을 보이는 mod004는 이 공통곡선 적합에서 제외했다. 원본 전체 분석에서는 두 파일도 포함되어 있다.</p>'''
    tab=[]
    for key,label in [('common_baseline0_median','CH0 baseline'),('common_baseline1_median','CH1 baseline'),('rms0_median','CH0 RMS'),('rms1_median','CH1 RMS')]:
        r=b[key];tab.append([label,f"{r['first5_median']:.3f}",f"{r['last5_median']:.3f}",f"{r['paired_change_median']:+.3f}",f"{r['within_file_variance_explained_by_common_run_age']*100:.1f}%"])
    text+=table(['지표 [ADC]','시작 0–5분 중앙값','55–60분 중앙값','파일별 변화의 중앙값','공통 경과시간 곡선이 설명하는 run 내 분산'],tab)
    text+=f'''<p>CH0 RMS는 약 20% 증가하며 다음 파일에서 다시 낮아진다. CH0 baseline은 약 13 ADC 감소한다. CH1 RMS는 거의 일정하다. CH0 baseline 중앙값 곡선은 지수적 완화 형태로, 적합 시정수는 약 {b['folded_baseline_exponential']['tau_minutes']:.1f}분이다. 이는 경험적 모양의 요약이며 특정 회로의 RC 상수를 측정했다는 뜻이 아니다. run 경과시간은 CH0 RMS의 run 내부 변동 중 약 97.6%를 설명한다. 이는 외부 발전기·기압의 절대시각보다 재시작에 연동된 전자계통 효과를 우선 조사해야 한다는 강한 근거다.</p>
<p><b>baseline 이동만으로 RMS가 증가하는 것은 아니다.</b> RMS를 계산할 때 각 파형의 평균을 빼므로 일정한 DC 이동은 제거된다. 이번에는 평균 DC와 파형 안의 잡음 크기가 함께 변한다.</p>
<h2>2. 원본 파형으로 확인</h2>
<p>6개 파일의 시작 후 0·5·15·30·55분 부근에서 각각 원본 2,048개 기록을 읽었다. 그 안에서 이전 기록과 1 ms 이상 떨어지고 주 채널 합산 전하가 4,000–60,000 ADC·sample인 사건을 골라 비교했다. 기준은 순수 pedestal truth 선택이 아니라 신호 꼬리 오염을 줄이는 대조다.</p>
<p>part01에서 CH0 RMS는 시작 약 2.59 → 55분 약 3.12 ADC로 증가했다. baseline 창을 sample 0–99에서 150–249 또는 300–399로 옮겨도 약 2.57–2.59 → 3.09 ADC로 재현된다. 창 내 직선 기울기를 제거해도 약 2.58 → 3.10 ADC다. CH1은 약 2.87 ADC로 유지된다. 첫 100 samples만의 계산 오류·시간에 따른 평균 pedestal 이동·직전 사건의 꼬리 하나로 설명되지 않는다.</p>
<p>원인 부품은 아직 특정하지 않았다. 채널별 입력/offset 회로, ADC 동작점·잡음, PMT/HV/케이블 응답을 구분해야 한다. 로컬 DAQ 소스는 acquisition 설정 때 board reset 후 채널 DC offset 및 baseline-relative trigger를 설정한다. metadata의 config도 시작 시 DC offset 조정과 3초 대기·baseline 안정성 검사를 기록한다. 로컬 소스 commit은 recorded commit과 같지만 recorded binary가 +dirty이므로 실행 바이너리의 모든 구현이 완전히 같다고 주장하지 않는다. 현재 확인된 것은 run 시작과의 재현성이다.</p>
<p>실제 threshold register가 run 동안 고정되어 있으므로 CH0 baseline 하락은 pulse 높이 기준의 유효 하드웨어 threshold도 약 13 ADC 낮출 수 있다. 2 V/14 bit에서 약 1.6 mV이며 명목 15 mV의 약 11%다. 파형마다 baseline을 빼서 charge를 구해도 이미 기록되지 않은 사건의 trigger 효율은 복원되지 않는다. 저전하율 안정성·효율 판단에서 이 영향을 따로 다뤄야 한다.</p>
<h2>3. ‘뮤온 Hz’처럼 보인 주기 변화의 재검사</h2>
<p>기존 지표는 main CH0 AND CH1 trigger가 발생한 기록에서 CH2 또는 CH3 global pulse height가 30 ADC 이상인지 센 것이다. 연속적 독립 뮤온 카운터나 검증된 순수 뮤온 표본이 아니다.</p>'''
    tab=[]
    for key,label in [('or30','기존 OR ≥30 ADC'),('or300','OR ≥300 ADC'),('or1000','OR ≥1,000 ADC'),('timed_or30','OR ≥30, main peak ±100 ns'),('timed_or300','OR ≥300, main peak ±100 ns'),('untimed_only30','OR ≥30, 시간 일치 tag 없음')]:
        r=m[key];tab.append([label,f"{r['mean_hz']:.3f}",f"{r['amplitude_percent']:.3f} ± {r['amplitude_se_percent']:.3f}%"])
    text+=table(['선택','평균 Hz','24시간형 항의 반진폭/평균, 통계 HAC 오차'],tab)
    text+='''<p>24시간을 고정하고 선형 추세·run 그룹 offset을 함께 적합했다. 1시간 HAC 오차를 썼다. 약 2.7일 데이터이므로 주기를 측정·확정한 검정이 아니다. 서로 다른 선택은 통계적으로 독립이 아니며 모든 선택의 뮤온 순도·효율은 미검증이다.</p>
<p><b>큰 일중 변화는 약한 신호와 시간 불일치 tag에서 크게 줄어든다.</b> 높이 30→300 ADC 또는 main과의 시간 일치를 요구하면 반진폭이 1.66%에서 약 0.34–0.39%로 줄어든다. 따라서 원래 큰 흔들림 전체를 실제 우주선 뮤온 flux 변화라고 부르면 안 된다. 온도에 따른 전자잡음/작은 펄스/검출효율 변화 등이 우선 후보이며, 잡음이라고 확정한 것은 아니다. run001에서 CH1 RMS와 약한 tag 계수율의 상관계수는 약 0.69지만 환경·공통 추세와 분리한 인과 증거는 아니다. CH0의 매시간 재시작 패턴과 이 일중 변화는 시간척도가 다른 문제다.</p>
<p>실제 지표면 뮤온율도 기압과 대기 온도에 따라 변할 수 있다. 한 지표면 측정에서는 기압 계수 −0.21%/hPa를 관측했다(<a href="https://arxiv.org/abs/2403.13978">Martínez Montiel et al.</a>). 에너지·고도·각도·차폐에 따라 계수가 달라지므로 한빛 검출기에 그대로 넣을 수 없다. 저에너지와 전체 하전입자의 기압 민감도가 다르다는 측정도 있다(<a href="https://arxiv.org/abs/1304.4945">Bernero et al.</a>). 남은 약 0.3–0.4% 변화는 물리적으로 가능하지만 이 자료만으로 기압 효과·검출기 온도 효과 중 하나로 결정하지 못한다.</p>
<h2>4. 원인을 구분하는 다음 확인</h2>
<p>파일을 나누되 acquisition/reset/offset 조정을 반복하지 않는 대조 측정이 CH0 패턴의 원인을 좁히는 데 직접적이다. CH0/CH1 입력 케이블 교환 또는 동일한 종단 입력 대조로 현상이 PMT/케이블을 따라가는지 digitizer 채널에 남는지 확인할 수 있다. 설정 변경은 아직 하지 않았다. 대기 효과 검증에는 현장 기압과 트럭 내부 온도, 가능하면 PMT/HV 및 ADC 온도 로그가 필요하다.</p>
<p>새 조건은 진단용으로만 계산했다. 기존 IBD profile이나 전체 후보 결과를 조용히 바꾸지 않았다. 기존 보고서의 상관 초과를 IBD로 판정하지 않는 결론도 유지된다.</p>'''
    for path,title in [('baseline_diagnostic/run_age_fold.png','run 시작에 맞춘 CH0/CH1 비교'),('baseline_diagnostic/raw_noise_comparison.png','원파형과 잡음 스펙트럼'),('muon_stability/threshold_channel_timing.png','veto 문턱값·채널·시간일치 대조')]:
        img=base64.b64encode((OUT/path).read_bytes()).decode();text+=f'<h2>{title}</h2><img src="data:image/png;base64,{img}" alt="{title}">'
    document='<!doctype html><html lang="ko"><meta charset="utf-8"><title>CH0 및 veto 후속 진단</title><style>body{max-width:1100px;margin:40px auto;padding:0 24px;font:16px/1.75 sans-serif;color:#183642}h2{margin-top:36px}img{max-width:100%}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:9px;border-bottom:1px solid #ccc;text-align:left}.finding{background:#edf4f7;border-left:5px solid #176b87;padding:20px}</style>'+text+'</html>'
    (OUT/'baseline_veto_followup.html').write_text(document,encoding='utf-8')
    metadata=dict(location_user_confirmed='Near Hanbit nuclear power plant, Yeonggwang; detector inside an outdoor truck',
        independent_muon_flux_measured=False,raw_waveform_sample_files=6,records_read_per_sample=2048,samples_per_file=5,
        baseline_fold_full_regular_files=61,original_IBD_selection_unchanged=True)
    (OUT/'diagnostic_metadata.json').write_text(json.dumps(metadata,indent=2))
    # Link the correction visibly; preserve the original report body and a pre-note snapshot.
    report=OUT/'analysis_report.html';original=report.read_text();marker='id="baseline-veto-followup"'
    if marker not in original:
        (OUT/'analysis_report_before_followup.html').write_text(original)
        note='<div id="baseline-veto-followup" class="finding"><b>추가 진단:</b> CH0 RMS의 넓은 점 분포는 대부분 매 run 시작 뒤 반복되는 변화입니다. 기존 veto-tag의 큰 일중 변화는 약한·시간 불일치 tag에서 주로 나타나므로 순수 뮤온율로 해석하면 안 됩니다. <a href="baseline_veto_followup.html">원파형을 포함한 후속 분석 보기</a></div>'
        report.write_text(original.replace('<h1>',note+'<h1>',1))
    print('Saved',OUT/'baseline_veto_followup.html')

if __name__=='__main__':main()
