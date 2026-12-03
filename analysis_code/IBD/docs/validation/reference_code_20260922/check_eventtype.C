#include <TFile.h>
#include <TTree.h>
#include <cstdio>
#include <stdexcept>
void check_eventtype() {
    const char* path="/home/sgwon/MD/analysis_code/IBD/cache/reference_review_20260922/eventtype_fixture.root";
    {
        TFile file(path, "RECREATE");
        TTree tree("Event", "synthetic branch activation check");
        int original = 2;
        tree.Branch("EventType", &original, "EventType/I");
        tree.Fill(); tree.Write();
    }
    for (int enabled = 0; enabled <= 1; ++enabled) {
        TFile file(path, "READ");
        auto tree = file.Get<TTree>("Event");
        tree->SetBranchStatus("*", 0);
        if (enabled) tree->SetBranchStatus("EventType", 1);
        int loaded = 0;
        tree->SetBranchAddress("EventType", &loaded);
        tree->GetEntry(0);
        printf("enabled=%d EventType=%d isMuon=%d\n", enabled, loaded, loaded == 2 || loaded == 3);
        if (loaded != (enabled ? 2 : 0)) throw std::runtime_error("unexpected branch read");
    }
}
