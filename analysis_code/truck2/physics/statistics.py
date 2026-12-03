import csv,json
import numpy as np
from scipy.optimize import curve_fit
from scipy.stats import chi2
from analyze import OUT,PREV,DT,WINDOWS,GE,DU,PE

def writecsv(path,rows):
 with path.open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def fitting(edges,y,cov,lo,hi,linear=False):
 m=(edges[:-1]>=lo)&(edges[1:]<=hi);x=np.array([edges[:-1][m],edges[1:][m]]);yy=y[m];cc=cov[np.ix_(m,m)]
 # Coarser boundaries reduce source-control covariance dimension below the
 # 20 independent time-block limit. Retain the off-diagonal covariance.
 coarse=np.array([5,10,15,20,30,40,50,75,100,150,200,300,500,750,1000,1500,2000])
 intervals=[(a,b) for a,b in zip(coarse[:-1],coarse[1:]) if a>=lo and b<=hi]
 W=np.array([((x[0]>=a)&(x[1]<=b)).astype(float) for a,b in intervals]);xx=np.array(intervals).T;yy=W@yy;cc=W@cc@W.T
 def model(x,area,tau,c,*extra):
  a,b=x;v=area*(np.exp(-a/tau)-np.exp(-b/tau))+c*(b-a)
  if extra:v+=extra[0]*((b-50)**2-(a-50)**2)/2
  return v
 npar=4 if linear else 3
 try:
  eig=np.linalg.eigvalsh(cc);assert eig.min()>0
  p0=[max(yy.sum(),.01),8 if hi<=100 else 200,0]+([0] if linear else [])
  pp,vc=curve_fit(model,xx,yy,p0=p0,sigma=cc,absolute_sigma=True,bounds=([0,1,-np.inf]+([-np.inf] if linear else []),[np.inf,2000,np.inf]+([np.inf] if linear else [])),maxfev=30000)
  resid=yy-model(xx,*pp);stat=float(resid@np.linalg.solve(cc,resid));df=len(yy)-npar
  return dict(tau_us=float(pp[1]),tau_stat_SE_us=float(np.sqrt(vc[1,1])),chi2=stat,ndof=df,p_gof=float(chi2.sf(stat,df)),parameters=pp.tolist(),fit_window_us=[lo,hi],model='exponential integral + '+('linear' if linear else 'constant')+' density',bin_edges=intervals,covariance_eigenvalue_min=float(eig.min()))
 except Exception as e:return dict(error=str(e),fit_window_us=[lo,hi])

def two_scale_fit(edges,y,cov):
 coarse=np.array([5,10,15,20,30,40,50,75,100,150,200,300,500,750,1000])
 x=np.array([coarse[:-1],coarse[1:]]);W=np.array([((edges[:-1]>=a)&(edges[1:]<=b)).astype(float) for a,b in zip(*x)]);yy=W@y;cc=W@cov@W.T
 def model(x,a,ta,b,tb,c):return a*(np.exp(-x[0]/ta)-np.exp(-x[1]/ta))+b*(np.exp(-x[0]/tb)-np.exp(-x[1]/tb))+c*(x[1]-x[0])
 try:
  pp,pc=curve_fit(model,x,yy,p0=[.3,7,1,150,0],sigma=cc,absolute_sigma=True,bounds=([0,1,0,30,-np.inf],[np.inf,30,np.inf,1000,np.inf]),maxfev=30000);res=yy-model(x,*pp);chi=float(res@np.linalg.solve(cc,res));df=len(yy)-5
  return dict(fast_tau_us=float(pp[1]),fast_tau_stat_SE_us=float(np.sqrt(pc[1,1])),slow_tau_us=float(pp[3]),slow_tau_stat_SE_us=float(np.sqrt(pc[3,3])),chi2=chi,ndof=df,p_gof=float(chi2.sf(chi,df)),parameters=pp.tolist(),fit_window_us=[5,1000],interpretation='Phenomenological two timescales, not identified particle lifetimes.')
 except Exception as e:return dict(error=str(e))

def main():
 rows=json.loads((OUT/'file_summary.json').read_text());aggregate={};summary=[];fits={}
 names=list(dict.fromkeys(r['group'] for r in rows))
 for group in names+['all_truck']:
  rr=[r for r in rows if (not r['source'] if group=='all_truck' else r['group']==group)]
  T=sum(r['T_s'] for r in rr);h={}
  for r in rr:
   with np.load(OUT/'per_file'/(r['name']+'.npz')) as z:
    for key in z.files:
     if key.endswith('_edges'):continue
     h[key]=h.get(key,0)+z[key]
  h['T_s']=T
  aggregate[group]=h
 # Each source has both its own shifted control and measured no-source
 # background subtracted. Rates use their actual recording durations.
 bg=aggregate['background']
 for source in ['AmBe','Cf','Cs','Co60']:
  s=aggregate[source];h={}
  for k in s:
   if k=='T_s':continue
   if k.endswith('_cov'):h[k]=s[k]/s['T_s']**2+bg[k]/bg['T_s']**2
   else:h[k]=s[k]/s['T_s']-bg[k]/bg['T_s']
  h['T_s']=1.;aggregate[source+'_net']=h
 for name,h in aggregate.items():
  T=h['T_s'];source=name in ['AmBe_net','Cf_net','Cs_net','Co60_net'];profiles=['pair','veto_pair'] if 'veto_pair_dt_net' in h else ['pair']
  for profile in profiles:
   net=h[profile+'_counts_net']/T;cov=h[profile+'_counts_cov']/T**2;on=h[profile+'_counts_on']/T;off=h[profile+'_counts_off']/T
   for i,window in enumerate(WINDOWS):
    grad=np.zeros(6);grad[i+3]=1/net[i];grad[i]=-net[i+3]/net[i]**2
    summary.append(dict(group=name,profile=profile,window=window,on_hz=float(on[i]),off_hz=float(off[i]),net_hz=float(net[i]),stat_SE_hz=float(np.sqrt(cov[i,i])),close_delta_u_fraction=float(net[i+3]/net[i]),close_fraction_stat_SE=float(np.sqrt(max(0,grad@cov@grad))),off_close_fraction=float(off[i+3]/off[i])))
   fits[name+'_'+profile+'_short']=fitting(DT,h[profile+'_dt_net']/T,h[profile+'_dt_cov']/T**2,5,100,linear=not source)
   if source:
    for low in [10,20]:fits[f'{name}_{profile}_short_{low}']=fitting(DT,h[profile+'_dt_net']/T,h[profile+'_dt_cov']/T**2,low,100,False)
   if name in ['A','B','all_truck']:
    fits[name+'_'+profile+'_two_scale']=two_scale_fit(DT,h[profile+'_dt_net']/T,h[profile+'_dt_cov']/T**2)
    for lo,hi in [(30,1000),(50,1500),(100,1000)]:fits[f'{name}_{profile}_long_{lo}_{hi}']=fitting(DT,h[profile+'_dt_net']/T,h[profile+'_dt_cov']/T**2,lo,hi)
  if 'tag_tags' in h:
   n=h['tag_tags'];m=(DT[:-1]>=5)&(DT[1:]<=200);ct=h['tag_dt_net'][m].sum();se=np.sqrt(h['tag_dt_cov'][np.ix_(m,m)].sum());mult=h['tag_multiplicity'];h['tag_yield5_200_per1000']=1000*ct/n;h['tag_yield5_200_SE_per1000']=1000*se/n
   h['tag_multiplicity2plus_on_per1000']=1000*mult[0,2:].sum()/n;h['tag_multiplicity2plus_off_per1000']=1000*mult[1:5,2:].sum()/4/n
   fits[name+'_tag_short']=fitting(DT,h['tag_dt_net']/n,h['tag_dt_cov']/n**2,5,100,True)
 np.savez_compressed(OUT/'aggregate.npz',**{f'{name}__{k}':v for name,h in aggregate.items() for k,v in h.items()},G_edges=GE,DT_edges=DT,DU_edges=DU,PSD_edges=PE)
 writecsv(OUT/'correlation_summary.csv',summary)
 result=dict(correlations=summary,fits=fits,tag_results={name:{k:float(v) for k,v in h.items() if k.startswith('tag_') and np.ndim(v)==0} for name,h in aggregate.items() if 'tag_tags' in h},scope={'files':sum(not r['source'] for r in rows),'records':sum(r['records'] for r in rows if not r['source']),'recorded_hours':sum(r['T_s'] for r in rows if not r['source'])/3600})
 (OUT/'results.json').write_text(json.dumps(result,indent=2,default=lambda x:x.item()));print(json.dumps(result,indent=2,default=lambda x:x.item()))
if __name__=='__main__':main()
