#!/usr/bin/env python3
"""Two-slide corrected Korean summary, detailed report, and evidence bundle."""
import csv,json,sys,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'/tmp/gdls_pptx_deps')
from PIL import Image,ImageDraw,ImageFont
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
BASE=Path('/home/sgwon/MD/data/container_a/comparison_0p1_vs_0p6')
OUT=BASE/'background_corrected'
FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
BOLD='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
INK='#172C43';MUTED='#53667C';BLUE='#087F9C';ORANGE='#E87932';BG='#F4F7FB';LINE='#DCE5ED'
def readcsv(name):
    rows=list(csv.DictReader((OUT/name).open(encoding='utf-8-sig')))
    for r in rows:
        for k,v in r.items():
            try:r[k]=float(v)
            except ValueError:pass
    return rows
R={(r['source'],r['liquid']):r for r in readcsv('net_rates.csv')}
H={(r['source'],r['liquid']):r for r in readcsv('common_holdoff_rates.csv') if r['holdoff_us']==2.08 and r['mode']=='nonparalyzable'}
C=readcsv('common_holdoff_pair_response.csv')
C0={(r['source'],r['liquid']):r for r in C if r['scale']==1.}
B=readcsv('net_charge_bands.csv');S=readcsv('response_scale_sensitivity.csv')
scales=json.loads((OUT/'empirical_response_scales.json').read_text())
low=next(r for r in B if r['source']=='AmBe' and r['low_adc']==0)
delta=R['AmBe',.6]['net_hz']-R['AmBe',.1]['net_hz']
low_share=(low['net_0p6_hz']-low['net_0p1_hz'])/delta
prs=Presentation();prs.slide_width=Inches(13.333333);prs.slide_height=Inches(7.5)
prs.core_properties.title='0.1% / 0.6% GdLS — 배경 차감 비교'
prs.core_properties.subject='개별 배경 차감, charge 분포 및 응답·기록간격 민감도'
prs.core_properties.author='Codex'
class Canvas:
    def __init__(self,num):
        self.num=num;self.slide=prs.slides.add_slide(prs.slide_layouts[6])
        self.im=Image.new('RGB',(1920,1080),BG);self.draw=ImageDraw.Draw(self.im)
        self.rect(0,0,1920,1080,BG)
    def rect(self,x,y,w,h,color,outline=None):
        s=self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x/144),Inches(y/144),Inches(w/144),Inches(h/144))
        s.fill.solid();s.fill.fore_color.rgb=RGBColor.from_string(color.lstrip('#'))
        if outline:s.line.color.rgb=RGBColor.from_string(outline.lstrip('#'));s.line.width=Pt(.6)
        else:s.line.fill.background()
        self.draw.rectangle((x,y,x+w,y+h),fill=color,outline=outline)
    def text(self,x,y,w,h,text,size=30,color=INK,bold=False):
        font=ImageFont.truetype(BOLD if bold else FONT,size=size)
        for line in text.split('\n'):assert self.draw.textlength(line,font=font)<=w+2,(text,w)
        assert len(text.split('\n'))*size*1.35<=h+size*.45,(text,h)
        box=self.slide.shapes.add_textbox(Inches(x/144),Inches(y/144),Inches(w/144),Inches(h/144))
        tf=box.text_frame;tf.clear();tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0;tf.word_wrap=False
        for i,line in enumerate(text.split('\n')):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph();p.text=line
            p.font.name='Noto Sans CJK KR';p.font.size=Pt(size/2);p.font.bold=bold
            p.font.color.rgb=RGBColor.from_string(color.lstrip('#'));p.space_before=Pt(0);p.space_after=Pt(0);p.line_spacing=1.15
            self.draw.text((x,y+i*size*1.35),line,font=font,fill=color,anchor='lt')
    def picture(self,path,x,y,w,h):
        self.slide.shapes.add_picture(str(path),Inches(x/144),Inches(y/144),Inches(w/144),Inches(h/144))
        self.im.paste(Image.open(path).convert('RGB').resize((int(w),int(h)),Image.Resampling.LANCZOS),(int(x),int(y)))
    def save(self,notes):
        self.slide.notes_slide.notes_text_frame.text=notes
        self.im.save(OUT/f'slide_{self.num}.png')
c=Canvas(1)
c.text(75,36,1770,45,'CONTAINER A  |  0.1% → 0.6% GdLS  |  배경 차감 결과',26,MUTED,True)
c.text(75,99,1770,80,'AmBe 증가는 유지, 중성자 효율 증가는 미확정',53,INK,True)
c.text(75,188,1770,50,'각 농도의 무선원 배경 차감 · 공통 60 ns 적분 · 동일 품질선별 · 선원 전체 기록 재분석',28,MUTED)
c.rect(75,270,1770,390,'#FFFFFF',LINE);c.rect(75,270,1770,70,INK)
xs=[105,385,835,1270,1570];ws=[250,420,410,280,220]
for x,w,t in zip(xs,ws,['선원','0.1% 순계수율 [Hz]','0.6% 순계수율 [Hz]','비율','변화']):c.text(x,292,w,45,t,28,'#FFFFFF',True)
for i,src in enumerate(['Cs','Co60','AmBe','Cf']):
    y=340+i*80
    if i%2==1:c.rect(76,y,1768,80,'#F5F8FC')
    aa,bb=R[src,.1]['net_hz'],R[src,.6]['net_hz'];ratio=bb/aa
    for j,(x,w,t) in enumerate(zip(xs,ws,[src,f'{aa:,.1f}',f'{bb:,.1f}',f'{ratio:.3f}×',f'{100*(ratio-1):+.1f}%'])):
        c.text(x,y+21,w,45,t,32,ORANGE if src=='AmBe' and j>=3 else INK,j==0 or j>=3)
c.text(85,673,1740,40,'순계수율 = 선원 선별 사건 / 선원 시간 − 배경 선별 사건 / 배경 시간. 중성자 수와 구분.',24,MUTED)
c.rect(75,740,865,210,'#FFFFFF',LINE);c.rect(975,740,870,210,'#FFFFFF',LINE)
c.text(100,764,815,44,'AmBe 증가분의 98.5%는 저전하 영역',31,BLUE,True)
c.text(100,819,815,113,'Q < 4,000 ADC·sample에서 증가가 집중됨.\n기록 최소 간격을 2.08 µs로 맞춰도\nAmBe 2.69배 / Cf 0.85배로 결론 유지.',27,INK)
c.text(1000,764,815,44,'고전하 증가량은 감마 응답 가정에 민감',30,ORANGE,True)
c.text(1000,819,815,113,'100k–150k 구간의 비율: AmBe 5.55 / Cf 2.96\n감마 분포 이동 배율 적용 시 0.54–1.15 / 0.39–0.66\n이 범위는 민감도 예시이며 에너지 보정 결과는 아님.',25,INK)
c.text(75,987,1750,70,'분리된 중성자 포획 피크는 식별되지 않음. 상관 성분은 보조 자료에 제시.\n배경 차감 후에도 선원 감마가 남으며, live time·포획 선택효율은 미측정.',23,MUTED)
c.save('''0.1% 배경: without_PE_2nd_run011_part42, 사용자 확인(2026-09-23). 0.6% 배경: without_PE_background_run001.
표는 사건 사이 시간 선택 없이 원래 기록의 동일60ns 전하·품질선별 후 각자 배경을 차감한 결과. 분모는 경과시간이며 hardware live time이 아니다. 원시 기록 전체의 차감 계수율과 선별 후 차감 계수율을 구분한다.
0.1 배경과Cf0.1은약3600s, 나머지 선원과0.6배경은약600s.
민감도 배율: 배경 차감 감마 분포의 중앙값 정렬, Co60 1.396465, Cs1.516833. 0.6% Q를 각각 배율로 나눠 같은 창에 계수. 감마 분포 폭도 달라 단일 스케일이 검증된 에너지 보정은 아니다. 배율 범위는 체계오차 신뢰구간도 아니다.
공통 간격 점검은 모든 기록에2.08us nonparalyzable holdoff를 적용한 뒤 charge선별 및배경차감. 실제 dead-time보정이나 소실사건 복원이 아니다.
세부 수식·불확도·포화·적분길이·시간창 검증: background_corrected/analysis_report.md.''')
c=Canvas(2);c.picture(OUT/'charge_spectra_normalized.png',0,0,1920,1080)
c.save('''각 액체 자체 무선원 배경을 시간 정규화 후 차감. 사건 사이 시간선택·상관 태깅 없음.
전하: CH0+CH1 합산. 첫100sample baseline; global minimum 기준peak-10부터peak+20까지60ns적분. 동일포화·품질선별.
Normalized fraction=(선원bin/s−배경bin/s)/(전체선별선원/s−전체선별배경/s). 밀도가 아닌bin별분율. 분모는표시범위밖포함. bin폭:Cs250,Co60500,AmBe500,Cf2000 ADC·sample. 패널간높이를직접비교하지않는다.
음수bin은0으로자르지않고유지. y축은0부근선형·그밖대칭로그(symlog,경계1e-4). Q50문구·선없음. 페이지는4개그래프만.
사건수비교용counts/s그림: AmBe_Cf_background_subtracted.pdf. 응답·기록간격민감도: analysis_evidence.pdf.''')
name='GdLS_background_subtracted_summary'
prs.save(OUT/f'{name}.pptx')
Image.open(OUT/'slide_1.png').convert('RGB').save(OUT/f'{name}.pdf',save_all=True,append_images=[Image.open(OUT/'slide_2.png').convert('RGB')],resolution=144)
lines=['# 0.1% / 0.6% GdLS: 확인된 두 배경을 차감한 재분석','',
'**이번 결과가 이전 배경 미차감 요약을 대체한다.** 0.1%의 `without_PE_2nd_run011_part42`는 사용자가 무선원 배경으로 확인했다. 0.6%의 `without_PE_background_run001`와 함께 각 액체의 선원 데이터에서 따로 차감했다.','',
'## 현재 데이터로 확인한 결과','',
'- 사건 사이 시간 선택 없이 charge만 비교해도 AmBe의 선원 관련 계수율 증가는 남는다. 증가분 대부분은 낮은 charge에 있다.',
'- Cf의 전체 순계수율은 감소한다. 고정 ADC의 고전하 구간만 선택하면 증가하지만, 감마 응답 이동을 반영하는 방법에 따라 증가/감소 판단이 바뀐다.',
'- **“0.6%에서 중성자 포획 피크가 커졌고 검출효율이 증가했다”는 결론은 확정할 수 없다.** 차감 분포와 상관 사건 charge에서 독립된 좁은 포획 피크가 식별되지 않는다.',
'- 중성자 선원에 연관된 상관 성분은 검출된다. 이를 charge 스펙트럼으로 추출하고 감마 대조군과 비교했다. 순수 Gd 포획 사건 수 또는 검출효율과는 구분한다.','',
'## 1. 시간 선택 없는 배경 차감','',
'각 bin에서 `r=N_source/T_source−N_background/T_background`. 독립 Poisson 근사에서 `Var(r)=N_source/T_source²+N_background/T_background²`. 음수 bin을 삭제하거나0으로 치환하지 않았다. 같은 액체의 동일 배경을 여러 선원에 재사용하므로 선원 간 결과는 배경 불확도를 공유한다. 서로 다른 선원 결과를 독립 측정처럼 합산하지 않았다.','',
'|선원|0.1% 순계수율 (Hz)|0.6% 순계수율 (Hz)|비율|변화|','|---|---:|---:|---:|---:|']
for src in ['Cs','Co60','AmBe','Cf']:
    aa,bb=R[src,.1]['net_hz'],R[src,.6]['net_hz'];ratio=bb/aa
    lines.append(f'|{src}|{aa:.3f}|{bb:.3f}|{ratio:.4f}|{100*(ratio-1):+.2f}%|')
lines+=['','공통60ns 전하 품질선별 후의 값이다. 모든 원시 기록을 세어 차감한 값은 `net_rates.csv`의 `net_all_hz`에 별도 저장했다. 선원8개 런은총7,750,731개, 배경2개 런은735,624개 기록이다.','',
'|선원|0.1% Poisson / 20블록 표준오차 (Hz)|0.6% Poisson / 20블록 표준오차 (Hz)|','|---|---:|---:|']
for src in ['Cs','Co60','AmBe','Cf']:
    vals=[f"{R[src,l]['se_poisson_hz']:.3f} / {R[src,l]['se_block_hz']:.3f}" for l in [.1,.6]]
    lines.append(f'|{src}|{vals[0]}|{vals[1]}|')
lines+=['','각 런을 동일 길이20구간으로 나눈 블록 오차는 런 내 변동과 사건 상관을 반영하는 점검값이다. 런 간 반복성·소실 사건 불확도까지 측정하는 것은 아니다. Cs0.1은 런 내 변화가 있어 Poisson 오차보다 블록 오차가 크다.','',
f'AmBe 순증가 {delta:.3f} Hz 중 Q<4,000 증가가 {100*low_share:.2f}%다.4,000은 사후 ADC 경계이며 입자 분류 기준이나 MeV 문턱값이 아니다.','',
'## 2. charge만으로 중성자 피크를 나눌 수 있는가','',
'무선원 배경 차감 후에도 선원을 놓아서 생기는 감마와 중성자 반응 성분은 함께 남는다. 잔차 전체를 중성자로 정의하지 않았다. Cs·Co60은 감마 응답 대조군이다. 서로 다른 감마 스펙트럼을 같은 것으로 가정해야 하는 임의 Cs/Co 템플릿 차감은 채택하지 않았다.','',
'Gd 포획의 총에너지 약8 MeV 감마 캐스케이드가 현재 장치에서 좁은 단일 ADC 피크로 측정된다는 뜻은 아니다. 관측한 넓은 분포의 특정 창을 Gd 포획 피크라고 부를 근거가 충분하지 않다. [NEOS GdLS 연구](https://arxiv.org/abs/1511.05551).','',
'배경 차감 감마 분포 중앙값을 맞추는 경험적 배율은 Co60 1.3965, Cs1.5168이다.10–90% 분위수의 배율은Cs1.323–1.638,Co601.341–1.494로 일정하지 않다. 한 배율만으로 두 분포가 일치하지 않는다. 아래는 **결론의 민감도 예시이며 검증된 에너지 보정이나 체계오차 신뢰구간이 아니다.**','',
'|100k≤기준 charge<150k|원래 ADC 창 비율|0.6 charge / Co60 배율|0.6 charge / Cs 배율|','|---|---:|---:|---:|']
for src in ['AmBe','Cf']:
    vals=[]
    for scale in [1.,scales['Co60'],scales['Cs']]:
        r=next(r for r in S if r['source']==src and abs(r['scale_0p6']-scale)<1e-9 and r['low_reference_adc']==100000)
        vals.append(f"{r['ratio']:.3f}")
    lines.append(f'|{src}|'+ '|'.join(vals)+'|')
lines+=['','charge-only 그림은 `AmBe_Cf_background_subtracted.pdf`, 감마 위치 맞춤은 `gamma_response_alignment.pdf`, 창·배율 민감도는 `response_scale_sensitivity.pdf`다. 고에너지 비선형성·분해능·포획 감마 포함효율은 결정되지 않아 MeV 축과 절대 중성자 효율을 만들지 않았다.','',
'## 3. 기록 간격 차이와 공통 조건 점검','',
'0.1% 모든 런과0.6% Cs·배경의 record length는1030samples,0.6% Co60·AmBe·Cf는520samples다. 실제 연속 기록 최소 간격은 각각2.080µs와1.072µs다. 특히 짧은 시간에 여러 반응이 일어나는 선원에서 이 차이가 비교에 영향을 줄 수 있다.','',
'charge 선별 전에 모든 기록에 공통2.08µs nonparalyzable 소프트웨어 holdoff를 적용했다. 유지한 사건의2.08µs 이내 후속 기록을 제외하고, 배경에도 같은 절차를 적용했다. paralyzable 방식 및4/10µs도 점검했다. **관측 간격을 맞춘 민감도 분석이며 hardware live time 측정이나 미기록 사건 복원은 아니다.**','',
'|공통2.08µs 적용 후|0.1% (Hz)|0.6% (Hz)|비율|','|---|---:|---:|---:|']
for src in ['Cs','Co60','AmBe','Cf']:
    aa,bb=H[src,.1]['net_hz'],H[src,.6]['net_hz']
    lines.append(f'|{src}|{aa:.3f}|{bb:.3f}|{bb/aa:.4f}|')
lines+=['','기본 요약과 charge-only 그림에는 이 추가 사건 간격 선택을 적용하지 않았다. 공통 간격 보조 분석에서도 AmBe 증가·Cf 감소 방향이 유지된다. `observed_trigger_gaps.csv`, `common_holdoff_rates.csv`, `matched_acceptance_charge.pdf` 참조.','',
'## 4. 중성자 관련 성분을 보는 보조 charge 추출','',
'최종 그림의 x축은 charge지만, 이 보조 분석에는 시간 정보를 사용했다. 공통2.08µs holdoff 후 두 사건 모두Q≥4,000인 모든 순서쌍을 세고, 앞 사건과2.08–100µs 떨어진 뒤 사건의charge를 채웠다. 같은 런의500–1500µs 쌍을97.92/1000배해 우연한 겹침을 차감하고, 무선원 런에 같은 처리를 한 실제 배경 상관 성분도 시간당 비율로 뺐다.','',
'한 사건이 여러 쌍에 참여할 수 있어 단위는 **pairs/s**다. 고유 중성자 수가 아니다. 각 런20블록의 가중 히스토그램으로 bin 간 공분산과 전체 오차를 구해 쌍들이 독립이라는 가정을 피했다.','',
'|공통 간격·실배경·우연배경 차감|0.1% (pairs/s)|0.6% (pairs/s)|','|---|---:|---:|']
for src in ['AmBe','Cf','Cs','Co60']:
    vals=[f"{C0[src,l]['net_pairs_hz']:.3f} ± {C0[src,l]['se_blocks_hz']:.3f}" for l in [.1,.6]]
    lines.append(f'|{src}|{vals[0]}|{vals[1]}|')
lines+=['','AmBe·Cf에서는 뚜렷한 상관 성분이 남는다. Cs0.6의 작은 잔차까지 완전히0이라고 단정하지 않는다. 선원 감마 동반 반응, 중성자 산란/포획, 기기 효과의 혼합을 독립적으로 결정하지 못해 순수 Gd 포획 템플릿으로 고정하지 않았다.','',
'시간창 시작을4/10µs로 바꾸면 특히0.6% 관측 쌍 수가 크게 변한다. 짧은 쪽의 상관 신호와 기기 수용 차이가 모두 중요하다. 우연배경 창도2000–3000µs 및10000–11000µs로 바꿔 비교했다. 유리한 시간창 하나만 골라 효율 증가를 주장하지 않았다. `correlation_window_sensitivity.csv`, `common_holdoff_pairs.csv`, `common_holdoff_pair_response.csv`에 모든 값을 저장했다.','',
'## 5. 추가 검증과 해석 범위','',
'- 220ns 적분, 포화 포함 여부를 바꿔도 전체 순계수율의 AmBe 증가·Cf 감소 방향은 유지됐다. 포화 적분은 잘린 전하이므로 에너지 복원으로 취급하지 않았다.',
'- 배경 차감 PSD proxy `(Q220−Q60)/Q220`는 감마·중성자 선원 분포가 넓게 겹쳤다. 신뢰할 두 입자 군의 분리가 확인되지 않아 임의 PSD 컷을 순수 포획 선택으로 쓰지 않았다.',
'- 입력 SHA256·기록 수·timestamp·공통 baseline/적분 검증은 기존 검증 캐시를 재사용했다. 차감 히스토그램 적분과 순계수율을 대조했고, 시간쌍 계수는 작은 배열 직접 열거와 대조했다.',
'- 현존 시뮬레이션은 현재 without_PE 조건의 기하·선원 배치·농도·ADC 응답을 검증한 포획 템플릿이 아니므로 대입하지 않았다.',
'- 정확한 포획 효율 개선에는 선원 감마·산란·H/Gd 포획·기기 성분을 나눌 수 있는 검증된 응답과 선택효율이 필요하다. 현재 기하·조성·배치의 수송/검출 모델과 감마·중성자 대조 데이터 검증이 남는다. 효율을 별도 보정한 사례: [Daya Bay neutron calibration](https://arxiv.org/abs/1808.10836).','',
'현재 보고 가능한 것은 배경 차감 선원 관련 계수율·분포 차이와 중성자 선원에서 나타나는 상관 성분이다. 중성자 검출효율 개선 비율은 확정하지 않았다.','',
'## 파일과 재현','',
'- `GdLS_background_subtracted_summary.pptx/.pdf`: 최신2장.2쪽은4개 그래프만, x축 `adc charge`, y축 `Normalized fraction`; Q50 문구 없음.',
'- `analysis_evidence.pdf`: charge-only, 응답 민감도, 공통 간격, 상관 charge, PSD 그림7쪽. 조건은 본 보고서/CSV 참조.',
'- `net_rates.csv`, `net_charge_bands.csv`: 차감 계수율과 charge 구간 비교.',
'- `background_subtracted_histograms.npz`: bin별 순계수율과 독립 계수 근사 분산.',
'- `correlation_tagged_charge.npz`: 원래 기록의 시간태깅 charge와 블록 공분산.',
'- `common_holdoff_masks.npz`: 공통 최소간격 선택 마스크.',
'- 상위 기본 이름의 요약 PPT/PDF도 최신본으로 갱신. 배경 미차감본은 `archive_before_background_subtraction/`에 보존.','',
'코드: `/home/sgwon/MD/analysis_code/gdls_comparison/`. 기존 검증 캐시를 입력으로 아래 순서대로 실행.','',
'```bash','PYTHON=/home/sgwon/MD/analysis_code/IBD/.venv/bin/python',
'$PYTHON /home/sgwon/MD/analysis_code/gdls_comparison/background_corrected.py',
'$PYTHON /home/sgwon/MD/analysis_code/gdls_comparison/response_and_tagged_charge.py',
'$PYTHON /home/sgwon/MD/analysis_code/gdls_comparison/common_holdoff.py',
'$PYTHON /home/sgwon/MD/analysis_code/gdls_comparison/background_report.py','```','']
(OUT/'analysis_report.md').write_text('\n'.join(lines),encoding='utf-8')
pdfs=['AmBe_Cf_background_subtracted','gamma_net_fine','gamma_response_alignment','response_scale_sensitivity','matched_acceptance_charge','correlation_tagged_charge_common_holdoff','background_subtracted_psd_check']
subprocess.run(['pdfunite']+[str(OUT/f'{n}.pdf') for n in pdfs]+[str(OUT/'analysis_evidence.pdf')],check=True)
archive=BASE/'archive_before_background_subtraction';archive.mkdir(exist_ok=True)
for old,new in [('GdLS_0p1_vs_0p6_summary.pptx',f'{name}.pptx'),('GdLS_0p1_vs_0p6_summary.pdf',f'{name}.pdf'),('slide_1.png','slide_1.png'),('slide_2.png','slide_2.png')]:
    if (BASE/old).exists() and not (archive/old).exists():shutil.copy2(BASE/old,archive/old)
    shutil.copy2(OUT/new,BASE/old)
for old in [BASE/'comparison_report.md',BASE/'charge_peak_study'/'charge_only_report.md',BASE/'neutron_study'/'neutron_comparison_report.md']:
    if old.exists():
        content=old.read_text();marker='> **이전 분석 기록:**'
        if not content.startswith(marker):
            rel='background_corrected/analysis_report.md' if old.parent==BASE else '../background_corrected/analysis_report.md'
            old.write_text(f'{marker} 두 농도의 확인된 무선원 배경을 차감했습니다. [최신 결과]({rel})를 사용하세요. 아래는 배경 미차감 또는 당시 제한된 분석의 보존 기록입니다.\n\n'+content)
(BASE/'LATEST_RESULTS.md').write_text('# 최신 결과\n\n두 농도의 확인된 무선원 배경을 차감한 [최신 보고서](background_corrected/analysis_report.md). 기본 이름의 요약 PPT/PDF도 최신2장으로 갱신했습니다. 이전 자료는 archive_before_background_subtraction에 보존했습니다.\n')
manifest=dict(background_0p1_confirmed_by_user=True,analysis_date='2026-09-23',primary_analysis='charge-only, own-background subtraction; no added event-interval cut',main_outputs=[f'{name}.pptx',f'{name}.pdf','analysis_report.md','analysis_evidence.pdf'],no_absolute_energy_calibration=True,no_neutron_efficiency_measurement=True)
(OUT/'analysis_manifest.json').write_text(json.dumps(manifest,indent=2))
print(OUT/f'{name}.pptx')
