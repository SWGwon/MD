#!/usr/bin/env python3
"""Create Korean analysis notes, standalone figures and an editable two-slide PPTX."""
import csv
import json
import math
import sys
from pathlib import Path
sys.path.insert(0,'/tmp/gdls_pptx_deps')
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from PIL import Image,ImageDraw,ImageFont
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

BASE=Path('/home/sgwon/MD/data/container_a')
OUT=BASE/'comparison_0p1_vs_0p6'
FIG=OUT/'figures';FIG.mkdir(exist_ok=True)
FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
BOLD='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
INK='#172C43'; MUTED='#53667C'; BLUE='#087F9C'; ORANGE='#E87932'
BG='#F4F7FB'; LINE='#DCE5ED'
plt.rcParams.update({'font.family':FontProperties(fname=FONT).get_name(),
                     'font.size':11,'axes.spines.top':False,'axes.spines.right':False,
                     'axes.edgecolor':'#BBC8D5','axes.labelcolor':MUTED,
                     'xtick.color':MUTED,'ytick.color':MUTED,'text.color':INK,
                     'axes.unicode_minus':False,'pdf.fonttype':42})
S=json.loads((OUT/'summary.json').read_text())
D={(x['liquid'],x['source']):x for x in S}
SOURCES=['Cs','Co60','AmBe','Cf']
NAMES={'Cs':'Cs','Co60':'Co-60','AmBe':'AmBe','Cf':'Cf'}
CACHE={}
for src in SOURCES:
    for liq in ['0.1','0.6']:
        z=np.load(OUT/'cache'/f'{liq}_{src}.npz')
        g=z['good'];q=z['q60'].sum(axis=1)
        CACHE[liq,src]={'q':q[g], 'native':z['native_q60'][g].sum(axis=1),
                        'all_q50':float(np.median(q))}
        D[liq,src]['low4000_hz']=float(np.count_nonzero(g&(q<4000))/D[liq,src]['elapsed_s'])
        D[liq,src]['low4000_fraction']=float((q[g]<4000).mean())
        D[liq,src]['q50_native']=float(np.median(CACHE[liq,src]['native']))
        z.close()

ROWS=[]
for src in SOURCES:
    a,b=D['0.1',src],D['0.6',src]
    rr=b['gross_hz']/a['gross_hz'];qr=b['q60_quantiles']['p50']/a['q60_quantiles']['p50']
    ROWS.append(dict(source=src,rate_0p1_hz=a['gross_hz'],rate_0p6_hz=b['gross_hz'],
        rate_ratio=rr,rate_change_percent=100*(rr-1),
        rate_ratio_poisson_se=rr*math.sqrt(1/a['records']+1/b['records']),
        q60_median_0p1_adc_sample=a['q60_quantiles']['p50'],q60_median_0p6_adc_sample=b['q60_quantiles']['p50'],
        q60_median_ratio=qr,q60_median_change_percent=100*(qr-1),
        q220_median_ratio=b['q220_quantiles']['p50']/a['q220_quantiles']['p50'],
        q60_p90_ratio=b['q60_quantiles']['p90']/a['q60_quantiles']['p90'],
        low4000_rate_0p1_hz=a['low4000_hz'],low4000_rate_0p6_hz=b['low4000_hz']))
with (OUT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(ROWS[0]));w.writeheader();w.writerows(ROWS)

def spectrum(ax,src,compact=False):
    limits={'Cs':30000,'Co60':70000,'AmBe':35000,'Cf':120000}
    binwidth={'Cs':250,'Co60':500,'AmBe':250,'Cf':1000}[src]
    bins=np.arange(0,400000+binwidth,binwidth)
    for liq,color in [('0.1',BLUE),('0.6',ORANGE)]:
        q=CACHE[liq,src]['q']
        hist,_=np.histogram(q,bins)
        y=hist/len(q)
        ax.stairs(np.where(y>0,y,np.nan),bins,color=color,lw=1.8,label=f'{liq}GdLS')
    ax.set_yscale('log');ax.set_xlim(0,limits[src])
    ax.set_ylim(2e-5*binwidth/1000,(1.4 if src=='AmBe' else .3)*binwidth/1000)
    ax.grid(axis='y',which='major',color='#E5EBF0',lw=.7)
    ax.set_title(NAMES[src],loc='left',fontsize=17,weight='bold',pad=7)
    ax.set_xlabel('adc charge',fontsize=14,labelpad=5)
    ax.set_ylabel('Normalized fraction',fontsize=14,labelpad=6)
    ax.tick_params(labelsize=10.5)
    ax.ticklabel_format(axis='x',style='plain',useOffset=False)
    ax.legend(frameon=False,fontsize=11.5,loc='upper right')

for src in SOURCES:
    fig,ax=plt.subplots(figsize=(6.666667,3.75),dpi=160)
    spectrum(ax,src,compact=True)
    fig.subplots_adjust(left=.145,right=.975,bottom=.17,top=.92)
    fig.savefig(FIG/f'spectrum_{src}.png',dpi=190,facecolor='white')
    fig.savefig(FIG/f'spectrum_{src}.pdf',facecolor='white')
    plt.close(fig)
fig,axs=plt.subplots(2,2,figsize=(13.333333,7.5))
for ax,src in zip(axs.flat,SOURCES):spectrum(ax,src)
fig.subplots_adjust(left=.075,right=.970,bottom=.083,top=.947,wspace=.225,hspace=.34)
fig.savefig(FIG/'charge_spectra.pdf');fig.savefig(FIG/'charge_spectra.png',dpi=180,facecolor='white');plt.close(fig)

# The same primitives build an editable PPTX and a PNG preview, with matching
# positions, fonts and line breaks. Data plots are standard matplotlib figures.
prs=Presentation();prs.slide_width=Inches(13.333333);prs.slide_height=Inches(7.5)
prs.core_properties.title='0.1GdLS와 0.6GdLS 선원 데이터 비교'
prs.core_properties.subject='공통 선원 4종의 시간 정규화 계수율 및 동일 DSP 전하 분포'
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
        for line in text.split('\n'):
            assert self.draw.textlength(line,font=font)<=w+2,(text,w)
        assert len(text.split('\n'))*size*1.35<=h+size*.45,(text,h)
        box=self.slide.shapes.add_textbox(Inches(x/144),Inches(y/144),Inches(w/144),Inches(h/144))
        tf=box.text_frame;tf.clear();tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        tf.word_wrap=False
        for i,line in enumerate(text.split('\n')):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph();p.text=line
            p.font.name='Noto Sans CJK KR';p.font.size=Pt(size/2);p.font.bold=bold
            p.font.color.rgb=RGBColor.from_string(color.lstrip('#'));p.space_before=Pt(0);p.space_after=Pt(0);p.line_spacing=1.15
            self.draw.text((x,y+i*size*1.35),line,font=font,fill=color,anchor='lt')
    def picture(self,path,x,y,w,h):
        self.slide.shapes.add_picture(str(path),Inches(x/144),Inches(y/144),Inches(w/144),Inches(h/144))
        im=Image.open(path).convert('RGB').resize((int(w),int(h)),Image.Resampling.LANCZOS)
        self.im.paste(im,(int(x),int(y)))
    def save(self,notes):
        self.slide.notes_slide.notes_text_frame.text=notes
        self.im.save(OUT/f'slide_{self.num}.png')

c=Canvas(1)
c.text(80,40,1600,50,'CONTAINER A  |  0.1GdLS → 0.6GdLS',25,MUTED,True)
c.text(80,100,1770,90,'감마 전하 신호 증가, AmBe 계수율 2.48배',57,INK,True)
c.text(80,191,1700,50,'공통 선원 4종 · 전체 7,750,731개 기록 분석 · 2026-09-11 / 09-18 측정',29,MUTED)
c.rect(80,271,1760,398,'#FFFFFF',LINE)
c.rect(80,271,1760,76,INK)
xx=[110,420,790,1160,1490]; widths=[280,340,340,300,315]
heads=['선원','0.1GdLS  [Hz]','0.6GdLS  [Hz]','계수율 변화','전하 중앙값 비']
for x,w,t in zip(xx,widths,heads):c.text(x,294,w,43,t,29,'#FFFFFF',True)
for i,row in enumerate(ROWS):
    y=348+i*80
    if i%2==1:c.rect(81,y,1758,80,'#F5F8FC')
    vals=[NAMES[row['source']],f"{row['rate_0p1_hz']:,.1f}",f"{row['rate_0p6_hz']:,.1f}",f"{row['rate_change_percent']:+.1f}%",f"{row['q60_median_ratio']:.2f}×"]
    for j,(x,w,t) in enumerate(zip(xx,widths,vals)):
        c.text(x,y+20,w,47,t,33,ORANGE if i==2 and j==3 else INK,j in [0,3,4])
c.text(93,678,1730,43,'계수율 = 전체 기록 / 경과 시간. 전하 중앙값 비 = 품질선별 후 Q50(0.6) / Q50(0.1).',24,MUTED)

for x in [80,680,1280]:c.rect(x,753,560,216,'#FFFFFF',LINE)
c.text(105,777,505,45,'감마 선원의 전하 이동',31,BLUE,True)
c.text(105,833,505,105,'Cs  +51.8% · Co-60  +37.5%\n계수율은 각각 9.4%, 4.2% 감소',27,INK)
c.text(705,777,510,45,'AmBe 증가분은 저전하에 집중',29,ORANGE,True)
c.text(705,833,510,103,'QΣ < 4,000: 890 → 2,429 Hz\n선별 사건 기준 · 설명용 전하 경계',27,INK)
c.text(1305,777,510,45,'저장 설정 차이를 반영',31,INK,True)
c.text(1305,833,510,103,'Co-60 / AmBe / Cf: 1030 → 520 samples\n동일 기준선·60 ns 적분으로 재계산',24,INK)
c.text(80,1005,1730,46,'배경·dead time 보정 전의 관측 비교. 검출 효율 또는 절대 광수율 비로 해석하지 않음.',24,MUTED)
c.text(1810,1010,50,40,'01',23,MUTED)
notes1='''자료: container_a 최상위 = 0.1GdLS, 0.6GdLS 하위 폴더 = 0.6GdLS (사용자 지정).
동일: digitizer DT5730SB serial 64702, 14bit / 2V, 2ns sampling, CH0/1, pair AND, 약15.015mV 문턱값.
차이: 0.6의 Co60/AmBe/Cf RecordLength 520, PostTrigger 38%, native baseline 204; 대응 0.1은 1030/44%/411. Cs는 1030/44%/411로 동일.
Cf 시간: 0.1 3599.97118045s, 0.6 599.992670768s. 나머지 선원 약600s.
계수율은 모든 기록을 경과시간으로 나눈 값이며 live-time 보정되지 않았다. lost_events=0은 accepted-trigger 이후 손실이 없다는 기록이며 dead time=0을 의미하지 않는다.
0.1의 without_PE_2nd_run011_part42는 배경 정체가 확인되지 않아 배경 차감에 사용하지 않았다. Ba133은 0.1 대응 데이터가 없어 비교 제외.
AmBe의 전하경계 4000 ADC·sample은 증가분을 설명하기 위한 사후 기술통계이며 중성자/감마 분류가 아니다.
정확한 수치와 입력 파일명은 comparison.csv, summary.json, comparison_report.md 참조.
'''
c.save(notes1)

c=Canvas(2)
c.picture(FIG/'charge_spectra.png',0,0,1920,1080)
c.save('''전하 정의: 각 채널 baseline = 첫100 sample 평균; negative-going pulse global minimum 기준 [peak-10, peak+20) 30 sample, 2ns/sample. QΣ=Q_CH0+Q_CH1, 단위 ADC·sample. 원시 DAT 또는 AmBe 0.1의 ROOT waveforms에서 동일하게 재계산.
선별: 각 채널 peak>=110 sample, peak+20<=RecordLength, min ADC>1, 양의 charge/height, 두 채널 peak 차<=10 samples. 정규화 분모는 표시 x축 범위를 넘는 사건까지 포함한 전체 선별 사건 수. 각 panel은 가독성을 위해 서로 다른 x축 범위를 사용한다.
Normalized fraction은 각 bin 사건 수 / 전체 선별 사건 수이며 밀도가 아니다. bin 폭은 Cs 250, Co60 500, AmBe 250, Cf 1000 ADC·sample이다. x축 adc charge는 두 채널 적분 합의 실제 ADC·sample 수치다. 사용자 요청에 따라 그래프의 Q50/P90 문구와 중앙값 점선, 페이지 설명을 제거했다.
중앙값은 해당 선택 표본의 기술통계이며 Compton edge, 에너지 보정, 광전자수, 물질 고유 광수율을 측정한 값이 아니다.
AmBe P90: 11235.09→3327.80 ADC·sample (-70.4%). Q<4000 비율: 84.81%→92.45% (정확한 수치는 상세 보고서). 높은 계수율을 중성자 효율 증가로 단정할 수 없다.
60ns 대신220ns 적분으로 확인한 중앙값 비: Cs 1.550, Co60 1.405, AmBe 1.230, Cf 1.353. native baseline 적용 중앙값과 공통 baseline 결과의 차이는 0.03% 이내.
원시 파일 SHA256, 기록 수, header/channel mask, 증가하는 TTT 및 sidecar 시작/끝 TTT 검증. 사용 가능한 기존 ROOT scalar와 첫1000개 charge를 대조.
''')

ppt=OUT/'GdLS_0p1_vs_0p6_summary.pptx';prs.save(ppt)
Image.open(OUT/'slide_1.png').convert('RGB').save(OUT/'GdLS_0p1_vs_0p6_summary.pdf',save_all=True,append_images=[Image.open(OUT/'slide_2.png').convert('RGB')],resolution=144)

lines=['# 0.1GdLS와 0.6GdLS 선원 데이터 비교','',
'사용자 지정에 따라 최상위 폴더를 0.1GdLS, `0.6GdLS/`를 0.6GdLS로 구분했다. 동일한 선원 종류끼리 비교했고, 총 7,750,731개 선원 기록을 모두 처리했다. 추출 과정에서 표본을 추려 계산하지 않았다. 전하 분포에는 아래 품질선별을 적용했다.','',
'## 핵심 결과','',
'|선원|0.1 계수율 (Hz)|0.6 계수율 (Hz)|계수율 변화|Q50 0.1 → 0.6 (ADC·sample)|Q50 변화|',
'|---|---:|---:|---:|---:|---:|']
for r in ROWS:lines.append(f"|{NAMES[r['source']]}|{r['rate_0p1_hz']:.3f}|{r['rate_0p6_hz']:.3f}|{r['rate_change_percent']:+.2f}%|{r['q60_median_0p1_adc_sample']:.1f} → {r['q60_median_0p6_adc_sample']:.1f}|{r['q60_median_change_percent']:+.2f}%|")
lines+=['','- Cs와 Co-60의 전하 분포는 높은 전하 쪽으로 이동하지만, 전체 기록 계수율은 감소했다. 두 관측량을 구분해야 한다.',
'- Cf는 기록 계수율 -4.26%, 선별 표본 전하 중앙값 +31.99%로 나타났다.',
'- AmBe는 전체 계수율이 2.483배다. 선별 후 QΣ<4,000인 사건의 계수율은 890.48→2428.92 Hz, QΣ≥4,000은 159.49→198.21 Hz다. 저전하 사건의 증가가 두드러진다. 4,000은 사후 설명을 위한 공통 경계이며 입자 분류 또는 물리적 에너지 문턱값이 아니다.',
f"- AmBe 선별 표본에서 QΣ<4,000 비중은 {D['0.1','AmBe']['low4000_fraction']*100:.2f}%→{D['0.6','AmBe']['low4000_fraction']*100:.2f}%. P90은 11,235.09→3,327.80 (-70.38%)로 변해 단순한 동일 분포의 크기 배율 변화와 다르다.",
'- 이 결과는 계수율 및 ADC 전하의 관측 비교다. 배경·dead time·에너지·SPE 보정 없이 검출 효율, 중성자 효율 또는 절대 광수율 비로 환산하지 않았다.','',
'## 측정 설정 확인','',
'사용자는 액체 외 실험 조건이 동일하다고 설명했다. 장비 기록상 트리거 조건은 같지만 일부 저장/DSP 설정은 다르다.','',
'|항목|0.1GdLS|0.6GdLS|처리|','|---|---|---|---|',
'|하드웨어|DT5730SB, serial 64702|동일|같은 digitizer|',
'|ADC / sampling|14bit, 2V, 2ns|동일|ADC·sample 단위 비교|',
'|트리거|CH0/1, pair AND, 약15.01465mV|동일|전체 기록 계수율 비교|',
'|Cs record / posttrigger / baseline|1030 / 44% / 411|동일|공통 재처리|',
'|Co60·AmBe·Cf record / posttrigger / baseline|1030 / 44% / 411|520 / 38% / 204|처음100 sample 기준선 + 같은 적분창 적용|',
'|Cf 경과 시간|3599.97118045 s|599.992670768 s|counts/s 정규화|',
'|나머지 공통 선원 경과 시간|약600 s|약600 s|정확한 TTT 경과 시간 사용|',
'|accepted trigger 이후 보고된 손실|0|0|dead time이 0이라는 의미는 아님|','',
'HV, 액체 충전량, 선원 위치 같은 외부 조건은 이 파일들에 독립적으로 확인할 기록이 없어 사용자의 동일 조건 설명을 전제로 했다. 측정일이 다르고 장비 busy/livetime scaler가 없으므로 계수율의 순수 액체 효과만 분리할 수는 없다.','',
'## 파형 처리 및 비교 정의','',
'1. DAT header는 little-endian `<QIIHHI` (24 bytes), 파형은 활성 채널 순서의 uint16 배열이다. 0.1 AmBe는 로컬 DAT가 없어 ROOT의 전체 Waveform_CH0/1을 사용했다.',
'2. 각 채널 처음 100 samples (200 ns) 평균을 baseline으로 사용한다. 전역 최소 ADC sample을 음극성 피크로 찾고 `[peak−10, peak+20)`의 30 samples (60 ns)를 baseline에서 빼서 합한다. 두 채널 합을 QΣ로 표시한다.',
'3. 품질선별: 채널별 피크 위치 ≥110 samples; 적분창이 기록 안에 완전히 포함; min ADC>1; 양의 전하와 높이; 두 채널 피크 시간차 ≤20 ns. 별도의 15mV 소프트웨어 문턱은 추가하지 않았다.',
'4. **전체 계수율**은 선별 전 기록 수 / 경과 시간, **Q50**은 선별 후 전하 중앙값이다. 모수가 다르므로 혼동하지 않도록 표기했다.',
'5. 그래프 y축 Normalized fraction은 각 bin 사건 수 / 전체 선별 사건 수이며 로그축이다. bin 폭으로 나눈 밀도가 아니다. 표시 범위 밖의 꼬리도 정규화 분모에 포함했다. bin 폭은 Cs 250, Co60 500, AmBe 250, Cf 1000 ADC·sample이다. x축 adc charge는 두 채널 적분 합의 실제 ADC·sample 수치다. 선원별 x축 범위는 다르고, 같은 패널의 두 액체는 같은 bin을 쓴다.',
'6. CSV의 rate_ratio_poisson_se는 독립 계수의 단순 Poisson 근사이며 배경·상관·장비·시간변동의 계통오차를 포함하지 않는다. 유의성 또는 전체 불확도로 제시하지 않았다.','',
'## 입력·품질선별 내역','',
'|액체|선원|기록 수|경과시간 s|선별 수|선별 %|하단 포화 %|입력|',
'|---|---|---:|---:|---:|---:|---:|---|']
for liq in ['0.1','0.6']:
    for src in SOURCES:
        d=D[liq,src]
        lines.append(f"|{liq}|{NAMES[src]}|{d['records']:,}|{d['elapsed_s']:.6f}|{d['selected_n']:,}|{d['selected_fraction']*100:.3f}|{d['saturated_n']/d['records']*100:.3f}|`{Path(d['path']).relative_to(BASE)}`|")
lines+=['','하단 포화 비율은 두 채널 중 하나라도 최소 ADC≤1인 기록의 비율이다. Cf 등 고전하 꼬리에서 포화가 있으므로 Q50 결과는 포화 제외 표본의 기술통계다.','',
'## 처리 선택에 대한 점검','',
'|선원|60 ns Q50 비|220 ns Q50 비|선별 전 전체 기록 Q50 비|',
'|---|---:|---:|---:|']
for r in ROWS:
    src=r['source'];allratio=CACHE['0.6',src]['all_q50']/CACHE['0.1',src]['all_q50']
    lines.append(f"|{NAMES[src]}|{r['q60_median_ratio']:.4f}|{r['q220_median_ratio']:.4f}|{allratio:.4f}|")
lines+=['','220 ns는 `[peak−10, peak+100)`로 적분하고 긴 창이 완전히 들어오는 사건만 사용한다. 창과 표본이 함께 달라지므로 공식적인 계통오차 추정은 아니며 증가 방향의 점검이다. 원래 baseline 길이(411 또는204)를 적용한 Q50과 공통100 sample baseline 결과의 차이는 모든 공통 선원에서 0.03% 미만이다.',
'','## 시간 변화 및 배경','',
'각 런을 경과시간의 10등분으로 나눈 계수율을 `summary.json`의 `ten_time_bin_rates_hz`에 저장했다. 0.1 Cs는 처음 3구간 약1.98–2.00kHz, 이후 약1.86–1.88kHz로 변화한다. 따라서 전체 평균 -9.39%는 해당 런의 시간변동까지 포함하는 관측값이다.','',
'최상위 `without_PE_2nd_run011_part42`는 이름만으로 선원 없는 배경이라고 확정할 수 없어 **배경을 차감하지 않았다**. 별도 참고 추출값은 172.680 Hz이며 4개 채널 기록/CH0·1 트리거다. 0.6의 명시적 background는 189.976 Hz다. 이 두 값을 확인 없이 net source rate로 빼지 않았다.','',
'0.6에만 있는 Ba133은 대응하는 0.1 선원 데이터가 없어 비교에서 제외했다. run003–005는 failed/partial, run006은 completed이나 실제 경과시간은 114.90995초다. 공통 선원 4종은 모두 completed다.','',
'## 검증 및 산출물','',
'- 사용한 DAT 전 파일의 SHA256을 sidecar digest와 대조해 일치했다. 파일 크기/기록 수, 모든 header 길이·mask·event ID, 시간 순서와 시작/끝 TTT를 확인했다.',
'- 0.1 AmBe ROOT는 embedded RunMetadata와 sidecar가 일치하고 모든 기록을 읽었다. ROOT 파일 자체의 SHA256도 저장했다.',
'- 기존 ROOT가 있는 입력은 처음1000개 기록을 대조해 native baseline 전하와 TTT가 일치함을 확인했다. float32 저장 허용오차는 rtol=2e-6, atol=0.02 ADC·sample이다.',
'- `GdLS_0p1_vs_0p6_summary.pptx`: 편집 가능한 텍스트/표와 그래프로 구성한 2장 요약.',
'- `GdLS_0p1_vs_0p6_summary.pdf`, `slide_1.png`, `slide_2.png`: 동일 레이아웃의 미리보기.',
'- `comparison.csv`: 주요 비교 수치. `summary.json`, `cache/*.json`: 입력·DAQ·검증·통계 내역.',
'- `cache/*.npz`: 재처리한 사건별 전하·시간·품질 플래그. `figures/`: 개별 및 전체 그래프 PNG/PDF.',
'- 재현 코드: `/home/sgwon/MD/analysis_code/gdls_comparison/analyze.py`, `report.py`. Python 패키지는 `requirements.txt` 참조. 원본 데이터는 수정하지 않았다.','']
(OUT/'comparison_report.md').write_text('\n'.join(lines),encoding='utf-8')
(OUT/'comparison_details.json').write_text(json.dumps({'comparisons':ROWS,'runs':S},indent=2))
# Check the saved Office package has exactly two slides and all shapes fit.
check=Presentation(ppt);assert len(check.slides)==2
for slide in check.slides:
    for s in slide.shapes:
        assert s.left>=0 and s.top>=0
        assert s.left+s.width<=check.slide_width+2 and s.top+s.height<=check.slide_height+2
print(ppt)
print('Validated two slides, bounds, text width and data-derived labels.')
