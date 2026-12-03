#include <TFile.h>
#include <TH1D.h>
#include <TParameter.h>
#include <TTree.h>

#include <iostream>
#include <memory>

// Convert a RAT ntuple into the histogram interface consumed by the existing
// Compton-edge fitter.  The edge is extracted from total detected PEs, so the
// source-only histogram intentionally uses mcpecount directly.
void make_mc_edge_histogram(const char *inputPath,
                            const char *outputPath,
                            int bins = 350,
                            double xmin = 0.0,
                            double xmax = 350.0) {
    std::unique_ptr<TFile> input(TFile::Open(inputPath, "READ"));
    if (!input || input->IsZombie()) {
        std::cerr << "Cannot open MC input: " << inputPath << std::endl;
        return;
    }
    auto *tree = dynamic_cast<TTree *>(input->Get("output"));
    if (!tree || !tree->GetBranch("mcpecount")) {
        std::cerr << "Missing output/mcpecount in: " << inputPath << std::endl;
        return;
    }

    TH1D histogram("hTotalSourceOnly", "RAT MC total PE;total PE;events",
                   bins, xmin, xmax);
    histogram.Sumw2();
    int totalPE = 0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchAddress("mcpecount", &totalPE);
    const Long64_t entries = tree->GetEntries();
    Long64_t selected = 0;
    for (Long64_t entry = 0; entry < entries; ++entry) {
        tree->GetEntry(entry);
        if (totalPE <= 0) continue;
        histogram.Fill(totalPE);
        ++selected;
    }

    std::unique_ptr<TFile> output(TFile::Open(outputPath, "RECREATE"));
    if (!output || output->IsZombie()) {
        std::cerr << "Cannot create histogram output: " << outputPath << std::endl;
        return;
    }
    double probability = 0.90;
    double p90Seed = 0.0;
    histogram.GetQuantiles(1, &p90Seed, &probability);
    TParameter<double> p90Parameter("p90_window_seed", p90Seed);
    histogram.Write();
    p90Parameter.Write();
    output->Write();
    std::cout << "entries " << entries << " selected_nonzero " << selected
              << " p90_window_seed " << p90Seed
              << " output " << outputPath << std::endl;
}
