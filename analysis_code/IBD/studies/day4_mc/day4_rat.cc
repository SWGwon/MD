// Research-only RAT front end. No transport, generator, or GUI code is replaced.
#include <RAT/AnyParse.hh>
#include <RAT/Rat.hh>
#include <RAT/Processor.hh>
#include <RAT/ProcBlockManager.hh>
#include <RAT/DB.hh>
#include <RAT/GLG4PrimaryGeneratorAction.hh>
#include <RAT/GLG4SteppingAction.hh>
#include <G4PhysicalVolumeStore.hh>
#include <G4LogicalVolume.hh>
#include <G4Material.hh>
#include <G4Element.hh>
#include <G4Isotope.hh>
#include <G4Neutron.hh>
#include <G4ProcessManager.hh>
#include <G4HadronicProcess.hh>
#include <G4VSolid.hh>
#include <G4Box.hh>
#include <G4RunManager.hh>
#include <G4Run.hh>
#include <G4GenericMessenger.hh>
#include <G4Step.hh>
#include <G4EventManager.hh>
#include <G4Nucleus.hh>
#include <G4NeutronHPCapture.hh>
#include <G4NeutronHPCaptureData.hh>
#include <G4ParticleHPManager.hh>
#include <G4UserStackingAction.hh>
#include <G4NucleiProperties.hh>
#include <G4NeutronHPCaptureXS.hh>
#include <G4DynamicParticle.hh>
#include <Randomize.hh>
#include <sstream>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <map>
#include <set>
#include <stdexcept>

static std::string q(const std::string& s) {
  std::ostringstream o; o << std::quoted(s); return o.str();
}
static bool target(const std::string& s) {
  return s == "target_GdLS" || s == "target_GdLS_port_plus" || s == "target_GdLS_port_minus";
}
static int killed_replaced_secondaries=0;
static bool static_capture_xs=false, named_stacking=false;
struct CaptureXSGuard {
  bool previous=G4ParticleHPManager::GetInstance()->GetNeglectDoppler();
  CaptureXSGuard() { if(static_capture_xs) G4ParticleHPManager::GetInstance()->SetNeglectDoppler(true); }
  ~CaptureXSGuard() { G4ParticleHPManager::GetInstance()->SetNeglectDoppler(previous); }
};
// Explicitly recompute abundance * isotope XS when selecting a capture nucleus.
// Keep the installed nRadCaptureHP final state (including its H single-gamma path).
class RecomputedCaptureXS : public G4VCrossSectionDataSet {
  G4NeutronHPCaptureXS hp;
  std::map<const G4Element*, const G4Material*> materials;
 public:
  RecomputedCaptureXS():G4VCrossSectionDataSet("DAY4_recomputed_capture_isotope_XS") {}
  G4bool IsElementApplicable(const G4DynamicParticle* p,G4int z,const G4Material*) override {
    return z>=1 && z<=100 && p->GetKineticEnergy()<=20*CLHEP::MeV;
  }
  G4double GetElementCrossSection(const G4DynamicParticle* p,G4int z,const G4Material* mat) override {
    CaptureXSGuard guard;
    for(auto e:*mat->GetElementVector()) {
      if(e->GetZasInt()!=z) continue;
      materials[e]=mat; double sum=0;
      for(size_t i=0;i<e->GetNumberOfIsotopes();++i) {
        auto iso=e->GetIsotope(i);
        sum+=e->GetRelativeAbundanceVector()[i]*hp.GetIsoCrossSection(p,z,iso->GetN(),iso,e,mat);
      }
      return sum;
    }
    throw std::runtime_error("Capture XS element missing from material");
  }
  const G4Isotope* SelectIsotope(const G4Element* e,G4double energy,G4double) override {
    CaptureXSGuard guard;
    if(!materials.count(e)) throw std::runtime_error("Capture isotope material context missing");
    G4DynamicParticle p(G4Neutron::Definition(),G4ThreeVector(0,0,1),energy);
    std::vector<double> cumulative;double sum=0;
    for(size_t i=0;i<e->GetNumberOfIsotopes();++i) {
      auto iso=e->GetIsotope(i);
      sum+=e->GetRelativeAbundanceVector()[i]*hp.GetIsoCrossSection(&p,e->GetZasInt(),iso->GetN(),iso,e,materials.at(e));
      cumulative.push_back(sum);
    }
    if(sum<=0) throw std::runtime_error("Nonpositive isotope capture XS");
    double draw=G4UniformRand(), pick=draw*sum;size_t chosen=cumulative.size()-1;
    for(size_t i=0;i<cumulative.size();++i) if(pick<=cumulative[i]) {chosen=i;break;}
    static std::ofstream log("isotope_draws.jsonl");log << std::setprecision(17);
    log << "{\"event_id\":" << G4EventManager::GetEventManager()->GetConstCurrentEvent()->GetEventID()
      << ",\"Z\":" << e->GetZasInt() << ",\"chosen_A\":" << e->GetIsotope(chosen)->GetN()
      << ",\"draw\":" << draw << ",\"probabilities\":[";
    for(size_t i=0;i<cumulative.size();++i) {if(i)log << ','; log << '[' << e->GetIsotope(i)->GetN() << ',' << (cumulative[i]-(i?cumulative[i-1]:0))/sum << ']';}
    log << "]}\n";log.flush();
    return e->GetIsotope(chosen);
  }
  void BuildPhysicsTable(const G4ParticleDefinition& p) override { hp.BuildPhysicsTable(p); }
};
class NamedEnumStacking : public G4UserStackingAction {
 public:
  G4ClassificationOfNewTrack ClassifyNewTrack(const G4Track* t) override {
    const auto name=t->GetDefinition()->GetParticleName();
    if(t->GetTrackStatus()==fPostponeToNextEvent && (name=="gamma" || name=="e-")) {
      ++killed_replaced_secondaries; return fKill;
    }
    return fUrgent;
  }
};
// Delegates every step to the installed RAT action before making read-only observations.
class Day4Stepping : public GLG4SteppingAction {
  std::ofstream capsteps{"capture_steps.jsonl"}, boundaries{"boundary_steps.jsonl"};
 public:
  Day4Stepping() { capsteps << std::setprecision(17); boundaries << std::setprecision(17); }
  void Flush() { capsteps.flush(); boundaries.flush(); }
  void UserSteppingAction(const G4Step* s) override {
    GLG4SteppingAction::UserSteppingAction(s);
    auto tr=s->GetTrack(); auto pre=s->GetPreStepPoint(); auto post=s->GetPostStepPoint();
    int eid=G4EventManager::GetEventManager()->GetConstCurrentEvent()->GetEventID();
    auto proc=post->GetProcessDefinedStep();
    if(proc && proc->GetProcessName()=="nCapture") {
      auto h=dynamic_cast<const G4HadronicProcess*>(proc); auto nucleus=h->GetTargetNucleus();
      capsteps << "{\"event_id\":" << eid << ",\"track_id\":" << tr->GetTrackID()
        << ",\"time_ns\":" << post->GetGlobalTime() << ",\"Z\":" << nucleus->GetZ_asInt()
        << ",\"A\":" << nucleus->GetA_asInt() << ",\"material\":" << q(pre->GetMaterial()->GetName())
        << ",\"capture_Q_MeV\":" << G4NucleiProperties::GetNuclearMass(nucleus->GetA_asInt(),nucleus->GetZ_asInt())
              + G4Neutron::Definition()->GetPDGMass() - G4NucleiProperties::GetNuclearMass(nucleus->GetA_asInt()+1,nucleus->GetZ_asInt())
        << ",\"volume\":" << q(pre->GetPhysicalVolume()->GetName())
        << ",\"neutron_pre_ke_MeV\":" << pre->GetKineticEnergy()
        << ",\"model\":" << q(h->GetHadronicInteraction()->GetModelName()) << "}\n";
    }
    if((tr->GetDefinition()->GetPDGEncoding()==2112 || tr->GetDefinition()->GetPDGEncoding()==22)
       && (post->GetStepStatus()==fGeomBoundary || post->GetStepStatus()==fWorldBoundary)) {
      boundaries << "{\"event_id\":" << eid << ",\"track_id\":" << tr->GetTrackID()
        << ",\"pdg\":" << tr->GetDefinition()->GetPDGEncoding() << ",\"time_ns\":" << post->GetGlobalTime()
        << ",\"from\":" << q(pre->GetPhysicalVolume()->GetName())
        << ",\"to\":" << q(post->GetPhysicalVolume()?post->GetPhysicalVolume()->GetName():"OUTSIDE_WORLD")
        << ",\"ke_MeV\":" << post->GetKineticEnergy() << "}\n";
    }
  }
};
class AuditCommands {
  G4GenericMessenger messenger;
  Day4Stepping* installed=nullptr;
 public:
  AuditCommands():messenger(this,"/day4/","Research observation hooks") {
    messenger.DeclareMethod("installStepping", &AuditCommands::Install);
    messenger.DeclareMethod("flush", &AuditCommands::Flush);
    messenger.DeclareMethod("useClassicHPCapture", &AuditCommands::ClassicCapture);
    messenger.DeclareMethod("useClassicHPCapturePE", &AuditCommands::ClassicCapturePE);
    messenger.DeclareMethod("fixStacking", &AuditCommands::FixStacking);
    messenger.DeclareMethod("recomputeCaptureIsotopes", &AuditCommands::RecomputeIsotopes);
    messenger.DeclareMethod("recomputeCaptureIsotopesStatic", &AuditCommands::StaticIsotopes);
  }
  void Install() { installed=new Day4Stepping; G4RunManager::GetRunManager()->SetUserAction(installed); }
  void Flush() {
    if(installed) installed->Flush();
    std::ofstream o("stacking_audit.json");
    o << "{\"fPostponeToNextEvent\":" << int(fPostponeToNextEvent)
      << ",\"killed_replaced_secondaries\":" << killed_replaced_secondaries << "}\n";
  }
  void FixStacking() { named_stacking=true;G4RunManager::GetRunManager()->SetUserAction(new NamedEnumStacking); }
  void StaticIsotopes() { static_capture_xs=true;RecomputeIsotopes(); }
  void RecomputeIsotopes() {
    auto n=G4Neutron::Definition();auto list=n->GetProcessManager()->GetProcessList();
    for(size_t i=0;i<list->size();++i) {
      auto h=dynamic_cast<G4HadronicProcess*>((*list)[i]);
      if(h && h->GetProcessName()=="nCapture") {
        h->AddDataSet(new RecomputedCaptureXS);h->PreparePhysicsTable(*n);h->BuildPhysicsTable(*n);
      }
    }
  }
  void ClassicCapturePE() {
    G4ParticleHPManager::GetInstance()->SetUseOnlyPhotoEvaporation(true);
    ClassicCapture();
  }
  void ClassicCapture() {
    auto neutron=G4Neutron::Definition();
    auto list=neutron->GetProcessManager()->GetProcessList();
    for(size_t i=0;i<list->size();++i) {
      auto h=dynamic_cast<G4HadronicProcess*>((*list)[i]);
      if(!h || h->GetProcessName()!="nCapture") continue;
      // Explicit alternative final-state + isotope selection; original libraries untouched.
      for(auto m:h->GetHadronicInteractionList()) {
        if(m->GetMinEnergy()<19.9*CLHEP::MeV) m->SetMinEnergy(20*CLHEP::MeV);
      }
      auto model=new G4NeutronHPCapture; model->SetMaxEnergy(20*CLHEP::MeV);
      h->RegisterMe(model); h->AddDataSet(new G4NeutronHPCaptureData);
      h->PreparePhysicsTable(*neutron); h->BuildPhysicsTable(*neutron);
    }
  }
};
class Day4Truth : public RAT::Processor {
  std::ofstream events, captures, tracks;
  bool initialized = false;
  void initialize() {
    events.open("events.jsonl"); captures.open("captures.jsonl"); tracks.open("tracks.jsonl");
    events << std::setprecision(17); captures << std::setprecision(17); tracks << std::setprecision(17);
    std::ofstream o("runtime.json"); o << std::setprecision(17);
    std::ofstream db("loaded_db.json"); RAT::DB::Get()->DumpContentsToJson(db);
    o << "{\"capture_xs_stationary_target\":" << (static_capture_xs?"true":"false")
      << ",\"named_enum_stacking\":" << (named_stacking?"true":"false")
      << ",\"global_HP_neglect_Doppler\":" << (G4ParticleHPManager::GetInstance()->GetNeglectDoppler()?"true":"false")
      << ",\"HP_use_only_photon_evaporation\":" << (G4ParticleHPManager::GetInstance()->GetUseOnlyPhotoEvaporation()?"true":"false")
      << ",\"event_window_ns\":" << GLG4PrimaryGeneratorAction::GetTheGLG4PrimaryGeneratorAction()->GetEventWindow()
      << ",\"max_global_time_ns\":" << GLG4SteppingAction::max_global_time << ",\"volumes\":[";
    bool first = true;
    for (auto pv : *G4PhysicalVolumeStore::GetInstance()) {
      if (!first) o << ','; first = false;
      auto lv = pv->GetLogicalVolume(); auto m = lv->GetMaterial(); auto v = pv->GetTranslation();
      o << "{\"name\":" << q(pv->GetName()) << ",\"mother\":" << q(pv->GetMotherLogical() ? pv->GetMotherLogical()->GetName() : "")
        << ",\"material\":" << q(m->GetName()) << ",\"solid_type\":" << q(lv->GetSolid()->GetEntityType())
        << ",\"solid_volume_mm3\":" << lv->GetSolid()->GetCubicVolume()
        << ",\"density_kg_L\":" << m->GetDensity()/(CLHEP::g/CLHEP::cm3)
        << ",\"local_position_mm\":[" << v.x() << ',' << v.y() << ',' << v.z() << ']';
      if (auto box = dynamic_cast<G4Box*>(lv->GetSolid()))
        o << ",\"half_lengths_mm\":[" << box->GetXHalfLength() << ',' << box->GetYHalfLength() << ',' << box->GetZHalfLength() << ']';
      o << ",\"elements\":[";
      for (size_t i=0; i<m->GetNumberOfElements(); ++i) {
        if(i) o << ','; auto e=(*m->GetElementVector())[i];
        o << "{\"name\":" << q(e->GetName()) << ",\"Z\":" << e->GetZ() << ",\"mass_fraction\":" << m->GetFractionVector()[i] << ",\"isotopes\":[";
        for (size_t j=0;j<e->GetNumberOfIsotopes();++j) {
          if(j) o << ','; auto iso=(*e->GetIsotopeVector())[j];
          o << "{\"A\":" << iso->GetN() << ",\"abundance\":" << e->GetRelativeAbundanceVector()[j] << '}';
        }
        o << "]}";
      }
      o << "]}";
    }
    o << "],\"neutron_processes\":["; first=true;
    auto processes=G4Neutron::Definition()->GetProcessManager()->GetProcessList();
    for (size_t i=0;i<processes->size();++i) {
      if(!first) o << ','; first=false; auto proc=(*processes)[i];
      o << "{\"name\":" << q(proc->GetProcessName()) << ",\"models\":[";
      if(auto h=dynamic_cast<G4HadronicProcess*>(proc)) {
        bool fm=true;
        for(auto model:h->GetHadronicInteractionList()) {
          if(!fm) o << ','; fm=false;
          o << "{\"name\":" << q(model->GetModelName()) << ",\"min_MeV\":" << model->GetMinEnergy() << ",\"max_MeV\":" << model->GetMaxEnergy() << '}';
        }
      }
      o << "]}";
    }
    o << "]}\n"; initialized=true;
  }
 public:
  Day4Truth(): Processor("day4truth") {}
  Result DSEvent(RAT::DS::Root* ds) override {
    if(!initialized) initialize();
    auto mc=ds->GetMC(); int eid=mc->GetID();
    std::map<int,RAT::DS::MCTrack*> byid;
    std::map<int,double> captime;
    int positron=-1, neutron=-1;
    for(int i=0;i<mc->GetMCTrackCount();++i) {
      auto tr=mc->GetMCTrack(i); byid[tr->GetID()]=tr;
      if(tr->GetParentID()==0 && tr->GetPDGCode()==-11) positron=tr->GetID();
      if(tr->GetParentID()==0 && tr->GetPDGCode()==2112) neutron=tr->GetID();
      for(int j=1;j<tr->GetMCTrackStepCount();++j) {
        auto s=tr->GetMCTrackStep(j);
        if(tr->GetPDGCode()==2112 && s->GetProcess()=="nCapture") captime[tr->GetID()]=s->GetGlobalTime();
      }
    }
    // Root ancestry is resolved by IDs, never by storage order or energy/time labels.
    auto ancestor=[&](int id, int wanted) {
      std::set<int> seen;
      while(id>0 && byid.count(id) && seen.insert(id).second) {
        if(id==wanted) return true;
        id=byid.at(id)->GetParentID();
      }
      return false;
    };
    double ep=0, en=0, etotal=0, max_time=0;
    int missing=0, optical=0;
    for(auto [id,tr]:byid) {
      if(tr->GetParentID()>0 && !byid.count(tr->GetParentID())) ++missing;
      if(tr->GetParticleName()=="opticalphoton") ++optical;
      double tin=0,tout=0; int target_exits=0, target_entries=0;
      for(int j=1;j<tr->GetMCTrackStepCount();++j) {
        auto s=tr->GetMCTrackStep(j); auto prev=tr->GetMCTrackStep(j-1);
        double ed=s->GetDepositedEnergy(); max_time=std::max(max_time,s->GetGlobalTime());
        if(target(s->GetVolume())) tin+=ed; else tout+=ed;
        if(target(prev->GetVolume()) && !target(s->GetVolume())) ++target_exits;
        if(!target(prev->GetVolume()) && target(s->GetVolume())) ++target_entries;
      }
      etotal+=tin;
      if(ancestor(id,positron)) ep+=tin;
      if(ancestor(id,neutron)) en+=tin;
      auto a=tr->GetMCTrackStep(0); auto b=tr->GetLastMCTrackStep();
      tracks << "{\"event_id\":" << eid << ",\"track_id\":" << id << ",\"parent_id\":" << tr->GetParentID()
        << ",\"pdg\":" << tr->GetPDGCode() << ",\"particle\":" << q(tr->GetParticleName())
        << ",\"steps\":" << tr->GetMCTrackStepCount() << ",\"start_process\":" << q(a->GetProcess())
        << ",\"end_process\":" << q(b->GetProcess()) << ",\"start_volume\":" << q(a->GetVolume())
        << ",\"end_volume\":" << q(b->GetVolume()) << ",\"start_ns\":" << a->GetGlobalTime()
        << ",\"end_ns\":" << b->GetGlobalTime() << ",\"start_ke_MeV\":" << a->GetKE() << ",\"end_ke_MeV\":" << b->GetKE()
        << ",\"target_edep_MeV\":" << tin << ",\"outside_edep_MeV\":" << tout
        << ",\"target_exits\":" << target_exits << ",\"target_entries\":" << target_entries << "}\n";
    }
    events << "{\"event_id\":" << eid << ",\"weight\":1,\"primary_count\":" << mc->GetMCParticleCount()
      << ",\"positron_track_id\":" << positron << ",\"neutron_track_id\":" << neutron
      << ",\"track_count\":" << byid.size() << ",\"missing_parents\":" << missing
      << ",\"optical_tracks\":" << optical << ",\"prompt_target_edep_MeV\":" << ep
      << ",\"neutron_family_target_edep_MeV\":" << en << ",\"total_target_edep_MeV\":" << etotal
      << ",\"max_track_time_ns\":" << max_time << ",\"capture_count\":" << captime.size() << ",\"primaries\":[";
    for(int i=0;i<mc->GetMCParticleCount();++i) {
      if(i) events << ','; auto p=mc->GetMCParticle(i); auto v=p->GetPosition();
      events << "{\"pdg\":" << p->GetPDGCode() << ",\"ke_MeV\":" << p->GetKE() << ",\"time_ns\":" << p->GetTime()
        << ",\"position_mm\":[" << v.X() << ',' << v.Y() << ',' << v.Z() << "]}";
    }
    events << "]}\n";
    for(auto [cid,t]:captime) {
      auto last=byid.at(cid)->GetLastMCTrackStep(); auto v=last->GetEndpoint();
      double din=0,dout=0, gammaE=0, emE=0, din100=0,din10000=0, dinlate=0; int ng=0; std::vector<std::string> nuclei;
      for(auto [id,tr]:byid) {
        if(id==cid || !ancestor(id,cid)) continue;
        auto a=tr->GetMCTrackStep(0);
        // Only capture-born children and their descendants; exclude moderation recoils.
        int root=id;
        while(byid.at(root)->GetParentID()!=cid) root=byid.at(root)->GetParentID();
        auto birth=byid.at(root)->GetMCTrackStep(0);
        if(birth->GetProcess()!="nCapture") continue;
        if(tr->GetParentID()==cid) {
          if(tr->GetPDGCode()==22) { gammaE+=a->GetKE(); ++ng; }
          if(tr->GetPDGCode()==22 || tr->GetPDGCode()==11 || tr->GetPDGCode()==-11) emE+=a->GetKE();
          if(tr->GetPDGCode()>1000000000 || tr->GetParticleName()=="deuteron") nuclei.push_back(tr->GetParticleName());
        }
        for(int j=1;j<tr->GetMCTrackStepCount();++j) {
          auto s=tr->GetMCTrackStep(j);
          double elapsed=s->GetGlobalTime()-t, ed=s->GetDepositedEnergy();
          if(target(s->GetVolume())) {
            if(elapsed>=0 && elapsed<100) din100+=ed;
            if(elapsed>=0 && elapsed<1000) din+=ed;
            if(elapsed>=0 && elapsed<10000) din10000+=ed;
            if(elapsed>=1000) dinlate+=ed;
          } else if(elapsed>=0 && elapsed<1000) dout+=ed;
        }
      }
      captures << "{\"event_id\":" << eid << ",\"neutron_track_id\":" << cid << ",\"primary_neutron\":" << (cid==neutron?"true":"false")
        << ",\"time_ns\":" << t << ",\"volume\":" << q(last->GetVolume()) << ",\"in_target\":" << (target(last->GetVolume())?"true":"false")
        << ",\"position_mm\":[" << v.X() << ',' << v.Y() << ',' << v.Z() << "]"
        << ",\"gamma_count\":" << ng << ",\"gamma_energy_MeV\":" << gammaE
        << ",\"direct_capture_em_energy_MeV\":" << emE
        << ",\"capture_family_target_edep_MeV\":" << din << ",\"capture_family_outside_edep_MeV\":" << dout
        << ",\"capture_target_edep_100ns_MeV\":" << din100 << ",\"capture_target_edep_10000ns_MeV\":" << din10000
        << ",\"capture_target_edep_after_1000ns_MeV\":" << dinlate << ",\"residual_nuclei\":[";
      for(size_t j=0;j<nuclei.size();++j) {if(j) captures << ','; captures << q(nuclei[j]);}
      captures << "]}\n";
    }
    return OK;
  }
};
int main(int argc,char** argv) {
  auto parser=new RAT::AnyParse(argc,argv);
  RAT::Rat experiment(parser,argc,argv);
  AuditCommands audit;
  RAT::ProcBlockManager::AppendProcessor<Day4Truth>();
  experiment.Begin(); experiment.Report();
}
