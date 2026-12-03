import numpy as np
from scipy.optimize import curve_fit,least_squares
from scipy.stats import chi2
from common import *
from precision import DT,GE,PE,RGE

COARSE=np.array([2.08,3,4,5,7,10,15,20,25,30,40,50,75,100,150,200,300,500,750,1000,1500,2000])

def rebin(y,cov,lo,hi):
 edges=COARSE[(COARSE>=lo)&(COARSE<=hi)];a,b=edges[:-1],edges[1:]
 W=np.array([((DT[:-1]>=x)&(DT[1:]<=z)).astype(float) for x,z in zip(a,b)])
 return np.array([a,b]),W@y,W@cov@W.T

def exponential(x,area,tau,c):
 a,b=x;return area*(np.exp(-a/tau)-np.exp(-b/tau))+c*(b-a)

def fit_one(y,cov,lo,hi):
 x,v,C=rebin(y,cov,lo,hi)
 try:
  assert np.linalg.eigvalsh(C).min()>0
  p,pc=curve_fit(exponential,x,v,p0=[max(v.sum(),.1),7 if hi<=100 else 150,0],sigma=C,absolute_sigma=True,bounds=([0,1,-np.inf],[np.inf,2000,np.inf]),maxfev=20000)
  res=v-exponential(x,*p);stat=float(res@np.linalg.solve(C,res));ndf=len(v)-3
  return dict(window_us=[lo,hi],area=p[0],tau_us=p[1],tau_stat_SE_us=np.sqrt(pc[1,1]),constant_density=p[2],parameters=p,covariance=pc,chi2=stat,ndof=ndf,p=chi2.sf(stat,ndf))
 except Exception as e:return dict(window_us=[lo,hi],error=str(e))

def two_fixed_fast(y,cov,tauf,lo=5,hi=1000):
 x,v,C=rebin(y,cov,lo,hi)
 def model(x,af,ass,ts,c):return exponential(x,af,tauf,c)+exponential(x,ass,ts,0)
 p,pc=curve_fit(model,x,v,p0=[.2,2,150,.006],sigma=C,absolute_sigma=True,bounds=([0,0,40,-np.inf],[np.inf,np.inf,1000,np.inf]),maxfev=30000)
 res=v-model(x,*p);stat=float(res@np.linalg.solve(C,res));ndf=len(v)-4
 af,ass,ts,c=p
 return dict(fixed_fast_tau_us=tauf,window_us=[lo,hi],fast_area_hz=af,fast_area_stat_SE_hz=np.sqrt(pc[0,0]),slow_area_hz=ass,slow_tau_us=ts,slow_tau_stat_SE_us=np.sqrt(pc[2,2]),constant_density=c,chi2=stat,ndof=ndf,p=chi2.sf(stat,ndf),parameters=p,covariance=pc)

def normalized(y,C):
 total=y.sum();J=np.eye(len(y))/total-y[:,None]/total**2
 return y/total,J@C@J.T

def shape_test(y,C,v,V,cross=None):
 # Merge to predefined broad G bins. Drop one dependent bin after normalization.
 W=np.array([((GE[:-1]>=a)&(GE[1:]<=b)).astype(float) for a,b in zip(RGE[:-1],RGE[1:])]);y=W@y;C=W@C@W.T;v=W@v;V=W@V@W.T
 yy,cc=normalized(y,C);vv,cv=normalized(v,V);delta=(yy-vv)[:-1];combined=cc+cv
 if cross is not None:
  J=np.eye(len(y))/y.sum()-y[:,None]/y.sum()**2;K=np.eye(len(v))/v.sum()-v[:,None]/v.sum()**2;XY=J@(W@cross@W.T)@K.T;combined-=XY+XY.T
 cov=combined[:-1,:-1]
 stat=float(delta@np.linalg.solve(cov,delta));return dict(chi2=stat,ndof=len(delta),p=chi2.sf(stat,len(delta)),G_edges=RGE,first_fraction=yy,second_fraction=vv)

def main():
 z=load(OUT/'precision_aggregate.npz')
 def rate(n,k):return z[n+'__'+k]/z[n+'__exposure_s']
 def cov(n,k):return z[n+'__'+k+'_cov']/z[n+'__exposure_s']**2
 def net(n,k):
  y,C=rate(n,k),cov(n,k)
  if n in ['AmBe','Cf','Cs','Co60','Ba133']:y=y-rate('background',k);C=C+cov('background',k)
  return y,C
 result={'unique_rates':[],'time_fits':{},'field_mixture_fits':{},'charge_shape_tests':{},'interpretation':{'neutron_source_rates':'Unique delayed excess 2.08–30us, G220[2000,50000), own equal-width local controls and measured background subtracted. Not absolute neutron yield.','IBD':'Negligible contribution in this background study; not a zero-event assertion.'}}
 for n in ['background','Cs','Ba133','Co60','AmBe','Cf','early','A','B','driving','all_truck']:
  for mode in ['near','mid','far']:
   y,C=net(n,'unique_'+mode+'_count');result['unique_rates'].append(dict(group=n,control=mode,net_Hz=float(y[0]),stat_SE_Hz=float(np.sqrt(C[0,0]))))
  for profile in ['base','both4k','close_u']:
   y,C=net(n,'dt_'+profile)
   windows=[(3,50),(5,100),(10,100),(20,100)] if n in SOURCES else [(100,1000),(200,1500)]
   for lo,hi in windows:result['time_fits'][f'{n}_{profile}_{lo}_{hi}']=fit_one(y,C,lo,hi)
  if n in ['A','B','all_truck']:
   y,C=net(n,'dt_base')
   for tau in [5,6,7,8,10]:
    for lo in [3,5,10]:result['field_mixture_fits'][f'{n}_tf{tau}_lo{lo}']=two_fixed_fast(y,C,tau,lo)
   for i in range(5):
    y,C=net(n,f'dt_G{i}');result['time_fits'][f'{n}_G{i}_100_1000']=fit_one(y,C,100,1000)
 for a,b in [('AmBe','Cf'),('all_truck','Cf'),('all_truck','AmBe'),('A','B')]:
  y,C=net(a,'unique_near_Gd');v,V=net(b,'unique_near_Gd');cross=cov('background','unique_near_Gd') if a in ['AmBe','Cf'] and b in ['AmBe','Cf'] else None;result['charge_shape_tests'][a+'_vs_'+b]=shape_test(y,C,v,V,cross)
 result['source_short_fraction']={}
 for name in ['AmBe','Cf']:
  y,C=net(name,'dt_base');off=((DT[:-1]>=100)&(DT[1:]<=200)).astype(float)/100
  v=((DT[:-1]>=2.08)&(DT[1:]<=30)).astype(float)-27.92*off
  w=((DT[:-1]>=2.08)&(DT[1:]<=100)).astype(float)-97.92*off
  f=(v@y)/(w@y);grad=v/(w@y)-(v@y)*w/(w@y)**2
  result['source_short_fraction'][name]=dict(fraction=float(f),stat_SE=float(np.sqrt(grad@C@grad)),definition='Ratio of signed source-minus-background excess in 2.08–30us to 2.08–100us, after subtracting the local 100–200us pair density.')
 result['scope']=dict(truck_files=138,source_completed_files=6,source_raw_records=sum(v['records'] for v in json.loads((OUT/'source_inventory.json').read_text())['included']))
 savejson(OUT/'precision_results.json',result)
 print(json.dumps(result,indent=2,default=lambda v:v.tolist() if isinstance(v,np.ndarray) else v.item()))
if __name__=='__main__':main()
