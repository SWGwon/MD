import base64,html,json
from common import *

def table(head,rows):return '<table><tr>'+''.join('<th>'+html.escape(str(x))+'</th>' for x in head)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in rows)+'</table>'

def main():
 r=json.loads((OUT/'results.json').read_text());s=r['scope'];p=r['profiles'];fig=json.loads((OUT/'figure_manifest.json').read_text());fit=json.loads((OUT/'time_model_results.json').read_text());validation=json.loads((OUT/'verification.json').read_text());assert validation['status']=='passed'
 f=p['field']['gamma_capture'];iso=p['field']['gamma_capture_isolated'];cal=r['selection'];refs=r['capture_reference_validation']
 def image(name):
  q=next(f for f in fig if f['id']==name);return '<h2>'+q['title']+'</h2><img src="data:image/png;base64,'+base64.b64encode((OUT/q['png']).read_bytes()).decode()+'"><p>'+q['caption']+'</p>'
 source_rows=[]
 for name in ['Cf','AmBe','Cs','Co60','Ba133']:
  v=p[name]['gamma_capture'];source_rows.append([name,f"{v['background_subtracted_net_fast_Hz']:.3f} ± {v['background_subtracted_SE_Hz']:.3f}", '홀수30초 블록' if name in ['Cf','Co60'] else '독립 전체 run'])
 cut_rows=[[name,p['field'][name]['on_fast'],f"{p['field'][name]['near_scaled']:.1f}"] for name in ['time_only','gamma_gamma','gamma_capture','high_capture','gamma_capture_isolated']]
 body=f'''<h1>감마형 prompt → 중성자 포획 후보 delayed</h1>
<p>2026-10-07 분석 · {s['files']}개 ROOT · {s['records']:,}기록 · {s['recorded_hours']:.3f}시간<br>포함 기간: {s['start_KST']}–{s['end_KST']} · 이전 분석 대비 {s['new_files']}개 파일 추가</p>
<p><b>이번 수정의 핵심은 delayed를 선원 기반 포획 참조로 선별한 것이다.</b> 이전의 양쪽 감마형 PSD·시간 매칭에 더해, Cf에서 학습한 delayed 전하–PSD 우도 기준을 적용했다. 최종 주 표본은 {f['on_fast']:,}쌍이며 아래에 요청한2D 전하 그림과 시간차1D 히스토그램을 먼저 제시한다.</p>
<p>이전 delayed G&lt;16k 상한은 이번 선원 기반 포획 강화 영역 대부분을 제외했다. 이번에는 감마 PSD 참조를 G2–50k까지 평가하고, prompt는 감마형으로, delayed는 감마형 파형과 포획 참조 분포를 모두 만족하도록 나눴다. Gd 포획 신호도 감마를 통해 보이기 때문에 PSD의 긴 꼬리만으로 delayed를 정의하지 않는다. 이 물리적 구분은 <a href="https://arxiv.org/html/2211.07892v2">NEOS-II의 PSD 및 중성자 선원 지연 감마 설명</a>과도 일치한다.</p>
'''+image('09_prompt_delayed_before_capture_cut')+image('10_prompt_delayed_before_after')+image('04_prompt_delayed_2d')+image('06_capture_time_1d')+f'''
<h2>프레임워크가 포획에 민감한 선택으로 작동하는지 확인한 근거</h2>
<p>현장 그림 모양을 보면서 cut을 정하지 않았다. Co60 짝수30초 블록은 감마형 PSD를, Cf 짝수 블록은 포획 참조를 학습하는 데 썼다. Cf 홀수 블록과 별도 AmBe는 평가용이며, Cs·Co60·Ba는 감마 대조다. 결과는 다음과 같다. 모든 오차는 고정된 학습 결과에 조건부인 블록 통계 SE다.</p>
'''+table(['독립 평가 자료','가까운 시간 대조와 무선원 배경 차감 후 쌍/s','평가 범위'],source_rows)+f'''
<p>감마 대조 세 종류는0과 양립하고 중성자 선원에는 초과가 남는다. 포획 참조의 지연 후보를 남기는 비율은 학습에 사용하지 않은 Cf에서 {100*refs['Cf']['retained_signed_excess_fraction']:.1f}%, AmBe에서 {100*refs['AmBe']['retained_signed_excess_fraction']:.1f}%다. 이는 source의 high-tail-tagged 지연 초과에 대한 선택 비율이지, 실제 중성자 절대효율 또는 IBD 효율이 아니다.</p>
<p>Gamma prompt→capture-like delayed의2.08–100μs 초과 중30μs 이내 비율은 Cf {100*p['Cf']['gamma_capture']['fast_fraction_of_2p08_to_100us']:.2f}±{100*p['Cf']['gamma_capture']['fast_fraction_SE']:.2f}%, AmBe {100*p['AmBe']['gamma_capture']['fast_fraction_of_2p08_to_100us']:.2f}±{100*p['AmBe']['gamma_capture']['fast_fraction_SE']:.2f}%다. 시간은 분류 점수의 입력에 포함하지 않았으므로, 이 짧은 시간 구조를 점수 함수가 직접 만들어 낸 것은 아니다.</p>
<h2>고정한 선택 조건</h2>
<p>그림 축은 사용자의 요청에 따라 <b>Prompt charge / Delayed charge</b>로 표기한다. 계산은 동일하다. 이전 표기 G220은 각 채널에서 peak−20~+200ns, 즉220ns 동안 baseline을 뺀 파형을 적분한 Q0,220와 Q1,220의 기하평균 √(Q0,220·Q1,220)이다.220은 적분 시간이고 charge와 별개의 물리량 이름이 아니다. 현재 단위는 ADC sample이며 pC 또는 MeV로 보정하지 않았다. ROOT의 기존 Charge_CH0/CH1은60ns 적분과 변환 당시 baseline 설정으로 계산되어 이220ns 공통 재처리값과 숫자가 직접 같지는 않다.</p>
<ol><li>두 채널의 first100 baseline과 peak[−20,+200)ns 적분. 전하는 G=√(Q0Q1), ADC sample. 양의 전하·비포화·완전한 적분창·채널 피크 일치 등 기존 공통 waveform QC를 요구한다.</li>
<li>Prompt: G∈[2000,50000), 평균 P40=mean(1−Q40/Q220)가 G 구간별 Co60 학습1–95백분위 범위 안. 고에너지 source 표본은 순수 감마 truth가 아니므로 이 조건을 참조에 맞춘 gamma-like 선택이라고 부른다.</li>
<li>Delayed: 동일한 gamma-like 조건에 더해, Cf의 high-tail prompt 이후 지연 감마 참조와 무선원 감마형 singles의 G–P40 밀도비가 {cal['threshold']:.6f} 이상. 평균 PSD와 각 채널 tail을 이용한 high-tail prompt는 참조 구성용이며 현장 주 표본의 prompt 조건과 다르다.</li>
<li>참조는2.08–30μs의 unique delayed에서100–379.2μs의 같은 폭 대조창10개를 차감하고 무선원 배경을 차감했다. G2k·PSD0.02 bin, 각 축1bin Gaussian 평활, 배경0.5 pseudocount를 사용한다. 부호 있는 원본 참조를 보존했다. 평활 밀도에서 약50%를 남기도록 문턱을 정했고 현장 자료로 조정하지 않았다.</li>
<li>현장에서는 CH2 또는 CH3 peak≥30ADC 기록 주위 −20/+200μs veto를 두 끝에 적용한다. main trigger에 조건부인 기록 veto이며 모든 뮤온의 독립 이력은 아니다. source는 CH0/CH1만 있어 veto 적용이 불가능하다. source 기록은2.08μs holdoff로 맞춘다.</li>
<li>2D 주 그림의 시간창은2.08≤Δt&lt;30μs.1D는 같은 전하·PSD·veto 조건으로2.08–2000μs를 연다. 기존 IBD 코드의 ordered-pair 열거와 veto를 재사용했고, 고립 대조에는 공유 사건 제거도 재사용했다.</li></ol>
<p>이번 주2D는 capture-sensitive all ordered pairs다. 별도 ±200μs all-record 고립 조건을 적용한 표본은 {iso['on_fast']:,}쌍이고 원본 목록도 제공한다. 쌍 수를 unique neutron 수로 읽으면 안 된다.</p>
'''+table(['현장 선택 단계','2.08–30μs on쌍','100–379.2μs 대조 ×0.1'],cut_rows)+f'''
<h2>시간 대조를 어떻게 읽어야 하는가</h2>
<p>주 표본의 가까운 시간 대조는 {f['near_scaled']:,.1f}쌍에 해당하고, 차이는 {f['net_fast']:,.1f}±{f['net_fast_SE']:.1f}쌍이다. 이 값은 포획에 민감한 상관 초과이며 IBD 수 또는 순수 중성자 수가 아니다. 현장에서는100–379.2μs 자체에도 느린 상관 성분이 있어, 1–2ms 대조를 쓰면 추정되는 배경이 {f['far_scaled']:,.1f}쌍으로 달라진다. 따라서 “우연 일치가 정확히 {f['near_scaled']:,.1f}개”라는 의미도 아니다.</p>
<p>고립 조건 뒤에는 시간 간격에 따라 다른 기록이 끼어들 확률이 달라진다. 실제 Co60 고립 대조의 on−near−background는 {p['Co60']['gamma_capture_isolated']['background_subtracted_net_fast_Hz']:.3f}±{p['Co60']['gamma_capture_isolated']['background_subtracted_SE_Hz']:.3f}/s의 양의 잔여를 보인다. 이 단계에서 단순 폭 비율 차감을 검증된 방법으로 취급할 수 없어서, source null check를 통과한 gamma_capture를 주 그림으로 채택하고 고립 표본은 raw 진단으로 구분했다. 이 차이를 IBD 증거로 해석하지 않는다.</p>
<h2>Capture time에 대한 결론의 범위</h2>
<p>시간1D에는 선원에서 확인한 수~수십μs의 빠른 성분과 현장의 느린 성분이 함께 있다. 단일 capture lifetime을 읽어내는 단계는 아니다. 추가로 source 실측 시간 모양+느린 지수+상수 모형을 시험했지만,3/5/8–1000μs 범위의 적합 p는 {min(v['p'] for v in fit):.4f}–{max(v['p'] for v in fit):.4f}로 충분한 설명이 되지 않았다. 이 모형의 약140μs 느린 기울기를 Gd capture lifetime으로 발표하지 않으며, fast 진폭도 순수 neutron율로 환산하지 않는다. 실패한 적합도 time_model_results.json에 보존한다.</p>
<p><b>독립 선원에서 포획에 민감한 선택이 작동한다는 것은 검증됐다. 현장 후보의 전부가 포획 또는 IBD라는 것은 검증되지 않았다.</b> 특히2D의16k 아래 공백은 선택 경계의 결과이며 검출된 물리적 피크가 아니다. 실측 neutron-source의 delayed 전하 자체도 넓게 분포한다. 좁은 띠를 보기 좋게 만들기 위한 현장 기반 cut이나 에너지 환산은 하지 않았다.</p>
<h2>데이터·검증·재현</h2>
<p>새 {s['new_files']}개 ROOT의4채널 파형을 다시 읽고 Q40/Q60/Q220, PSD와 veto 특성을 추출했다. 이전138파일은 원본 크기·mtime와 기존 전수 검증/해시를 확인해 캐시를 재사용했다. 새 입력은 ROOT SHA256, TTT 증가, 이벤트/보드 카운터 연속성, metadata와 native charge 재구성을 검사했다. 설정 hash는 전체 {len(s['config_hashes'])}종이다. 모든 후보에 원본 SHA, tree cycle, entry, TTT, 전하, PSD, score가 있다.</p>
<p>추가 검증으로 새 파일의72개 파형을 독립 적분했고, 대표6개 파일에서24개의 시간·선택 구간을 독립 scalar 탐색과 대조했다. 전체 후보 수·시간차·중복 정책·2D 히스토그램 합과 source 학습/평가 분리도 확인했다. 마지막 목록 확인에서 snapshot 밖 새 파일은 {len(s['extra_files_since_snapshot'])}개다.</p>
<p>감마·중성자 선원 총 {s['source_records']:,}기록을 활용했다. source 위치는 중앙 윗면, 납 차폐만, HDPE 없음(사용자 확인). 선원 배치와 truck 환경의 효율·공간 분포가 같다고 가정하지 않는다. MC 기반 MeV 교정은 검증되지 않아 모든 charge 축은 G의 ADC sample 단위다. 예상 IBD0.6/day는 기존 효율 조건의 값이고 이 새로운 선택의 효율로 전용하지 않는다.</p>
'''
 for name in ['01_source_selection','02_source_validation','03_selection_progression','05_2d_controls','07_time_source_comparison','08_source_prompt_delayed']:body+=image(name)
 doc='<!doctype html><html lang="ko"><meta charset="utf-8"><title>Source-informed capture candidate analysis</title><style>body{font-family:sans-serif;max-width:1120px;margin:40px auto;line-height:1.65;color:#253441}h1,h2{color:#176d89}img{max-width:100%}table{border-collapse:collapse;width:100%;margin:18px 0}td,th{border:1px solid #ccd5df;padding:8px;text-align:left}th{background:#edf4f7}li{margin:9px 0}</style>'+body+'</html>'
 (OUT/'CAPTURE_REPORT.html').write_text(doc,encoding='utf-8')
 handoff=f'''이번 자료의 우선 목표: source + PSD로 gamma prompt와 capture-like delayed의 역할을 나눈 2D 및 시간1D.

핵심 파일
figures/09_prompt_delayed_before_capture_cut.png(.pdf) — 포획점수cut 적용 전206,161쌍
figures/10_prompt_delayed_before_after.png(.pdf) — 동일색범위의cut 전후 비교
figures/04_prompt_delayed_2d.png(.pdf) — 포획후보 선택 후 주2D
figures/06_capture_time_1d.png(.pdf) — 요청한 시간1D, 짧은 구간/긴 구간
figures/02_source_validation.png — 이 선택이 source에서 실제로 작동하는 근거
figures/05_2d_controls.png — 동일cut 시간대조와 부호 있는 잔여
figures/07_time_source_comparison.png — source와field의 모양 비교
CAPTURE_REPORT.html — 그림 포함 보고서; CAPTURE_FIGURES.pdf — 10개 그림

축 표기: 사용자의 최신 요청대로 Prompt charge / Delayed charge로 통일.
계산은220ns 기하평균 전하로 유지한다. G220 표기는 방법 설명에서만 사용.
cut 전 그림은delayed capture-score만 제거하며gamma PSD,시간창,veto,
기본전하2–50k 조건은유지한다. 전하2k 아래까지 복원한완전무선택 그림은아님.

현재 입력: {s['files']} ROOT, {s['records']:,}기록, {s['recorded_hours']:.3f}h.
최종 입력 끝: {s['end_KST']}. 이전 분석보다{ s['new_files']}개 추가.
source6완료파일4,291,886기록 활용. G=sqrt(Q0Q1), 220ns, ADC sample.

이전 그림이 부족했던 이유
양끝gamma PSD + 시간창만으로 delayed의capture 역할을 정의하지 못했다.
이전2–16k 상한은 이번source가 정한capture-enriched 영역 대부분을 잘랐다.
이번에는Co60의gamma참조를2–50k까지 평가하고, Cf high-tail-tagged delayed
초과의 G–PSD 분포를 background와 비교하는 score를 만들었다.
Prompt는gamma-like, delayed는gamma-like AND capture score를 요구한다.
포획gamma는gamma형 PSD이므로 delayed에proton-recoil형 PSD를 요구하지 않는다.

검증
학습Cf/Co60: 짝수30초. 평가Cf/Co60/무선원: 홀수30초. AmBe/Cs/Ba독립.
gamma→capture 선택의 source−background 초과:
Cf17.829±0.396/s, AmBe2.501±0.132/s.
Cs+0.029±0.100/s, Co60−0.097±0.184/s, Ba+0.087±0.104/s.
포획 참조의 지연 초과 보존율Cf49.64%, AmBe52.29%; IBD효율 아님.
source2.08–100us 초과의약96.5%가30us안. 이외 긴현장성분도 남음.

현장 주결과
2.08–30us gamma→capture 후보 {f['on_fast']:,}쌍.
near시간대조 {f['near_scaled']:,.1f}쌍, 잔여{f['net_fast']:,.1f}±{f['net_fast_SE']:.1f}(stat)쌍.
느린상관배경과veto수용률이 남으므로 잔여=IBD/순수중성자 아님.
G16k 아래 빈부분 및2D띠는선택영향. 좁은capture peak를발견했다고 쓰지 말 것.
현장이나시간값을capture score학습에 쓰지 않았음.

기존프레임워크 사용 범위
pair_indices, 기록veto, 고립대조의finish_graph를 재사용.
주gamma_capture는all ordered pairs이며 ±200us all-record 고립은미적용.
추가고립표본{iso['on_fast']:,}쌍은별도제공. Co60고립표본에서near차감null check가
깨져서 고립후폭비율차감을검증된IBD결과로발표하지않음.
source는CH0/1뿐이라fieldveto를적용할수없음. 절대효율동등성주장금지.

Capture time 발표문구
“선원으로 검증한capture-sensitive 선택 후 prompt–delayed 시간분포를 관측했다.”
단일Gd capture lifetime 측정이라는 문구는 쓰지 말 것.
source모양+느린지수+상수 적합도p=0.0037–0.0191로 실패했다.
약140us를capture lifetime으로 쓰거나 빠른진폭을neutron율로환산하지 말 것.

파일 재사용
aggregate.npz: 2D raw on/near/far, dt raw counts와block공분산.
capture_time_histogram.csv: 원bin counts와구간. source제외실제field값.
GAMMA_PSD.json / CAPTURE_MODEL.npz / CAPTURE_SELECTION.json: 고정선택과근거.
gamma_capture_candidates.parquet / gamma_capture_isolated_candidates.parquet:
원결과디렉토리의 전체추적가능후보. ZIP에는처음100쌍 예시만 포함.
analysis_code/README.md: 재현/추가자료절차. verification.json: 검증결과.
KPS본문은실제mobile operation중심을유지하고이그림을후보선별시연에사용.
IBD 검출/원자로신호관측이라고표현하지말것.
'''
 (OUT/'CLAUDE_HANDOFF.txt').write_text(handoff,encoding='utf-8')

if __name__=='__main__':main()
