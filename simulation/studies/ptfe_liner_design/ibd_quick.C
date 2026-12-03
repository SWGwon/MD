#include "/home/sgwon/MD/simulation/studies/ibd_module_size/analyze_module_size.C"
void ibd_quick(const char* dir){
  const char* vs[]={"","_ptfe5","_ptfe10","_ptfe5_b0","_ptfe10_b0"}; double tt[]={0,5,10,5,10}, bb[]={0,4.75,4.75,0,0};
  printf("%4s %5s %-10s %8s %7s %7s %8s %6s\n","S","L","var","V_act","eps_tr","eps6","Veff6","ratio");
  for(int s: {320,360,400}) for(int l: {2000,2500,3000}){ double ref=0;
    for(int k=0;k<5;k++){ Module m; m.stem=Form("array4x4_%d_L%d%s",s,l,vs[k]); m.w=4*s+12; m.length=l; m.pmt=10;
      std::string fe=std::string(dir)+"/"+m.stem+"_ibd_e.root", fn=std::string(dir)+"/"+m.stem+"_ibd_n.root";
      if(gSystem->AccessPathName(fe.c_str())||gSystem->AccessPathName(fn.c_str())) continue;
      m.e=Read(fe,m,true); m.n=Read(fn,m,false);
      double wa=s-2*(bb[k]+tt[k]), la=l-2*tt[k], V=16*wa*wa*la*1e-6; double e0=IbdEff(m,4), e6=IbdEff(m,4,0.06);
      if(k==0) ref=V*e6;
      printf("%4d %5d %-10s %8.0f %6.1f%% %6.1f%% %8.0f %6.3f\n",s,l,k?vs[k]+1:"ref",V,100*e0,100*e6,V*e6,ref>0?V*e6/ref:0);}}
}
