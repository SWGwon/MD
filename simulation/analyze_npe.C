#include <TCanvas.h>
#include <TFile.h>
#include <TH1D.h>
#include <TParameter.h>
#include <TStyle.h>
#include <TSystem.h>
#include <TTree.h>

#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

void analyze_npe() {
  const char *input_path = gSystem->Getenv("MD_RATPAC_OUTPUT");
  const char *summary_path = gSystem->Getenv("MD_NPE_SUMMARY");
  const char *plot_path = gSystem->Getenv("MD_NPE_PLOT");
  if (!input_path || !summary_path || !plot_path) {
    std::cerr << "MD_RATPAC_OUTPUT, MD_NPE_SUMMARY, and MD_NPE_PLOT are required"
              << std::endl;
    gSystem->Exit(1);
    return;
  }

  TFile input(input_path, "READ");
  TTree *tree = dynamic_cast<TTree *>(input.Get("output"));
  if (input.IsZombie() || !tree) {
    std::cerr << "Cannot open RAT-PAC output tree" << std::endl;
    gSystem->Exit(1);
    return;
  }

  Int_t mcpecount = 0;
  std::vector<int> *pmt_ids = nullptr;
  std::vector<int> *pmt_npe = nullptr;
  if (tree->SetBranchAddress("mcpecount", &mcpecount) < 0 ||
      tree->SetBranchAddress("mcPMTID", &pmt_ids) < 0 ||
      tree->SetBranchAddress("mcPMTNPE", &pmt_npe) < 0) {
    std::cerr << "NPE branch schema is incompatible" << std::endl;
    gSystem->Exit(1);
    return;
  }

  int max_total = 0;
  int max_pmt[2] = {0, 0};
  const Long64_t entries = tree->GetEntries();
  for (Long64_t i = 0; i < entries; ++i) {
    tree->GetEntry(i);
    max_total = std::max(max_total, static_cast<int>(mcpecount));
    if (!pmt_ids || !pmt_npe) continue;
    for (std::size_t j = 0; j < pmt_ids->size() && j < pmt_npe->size(); ++j) {
      const int id = pmt_ids->at(j);
      if (id == 0 || id == 1) max_pmt[id] = std::max(max_pmt[id], pmt_npe->at(j));
    }
  }

  const double total_max = std::max(10.0, max_total * 1.10);
  const double pmt0_max = std::max(10.0, max_pmt[0] * 1.10);
  const double pmt1_max = std::max(10.0, max_pmt[1] * 1.10);
  TH1D h_total("hNPETotal", "Total MC photoelectrons;MC NPE;Events", 120, 0, total_max);
  TH1D h_pmt0("hNPE_PMT0", "PMT 0 MC photoelectrons;MC NPE;Events", 120, 0, pmt0_max);
  TH1D h_pmt1("hNPE_PMT1", "PMT 1 MC photoelectrons;MC NPE;Events", 120, 0, pmt1_max);

  for (Long64_t i = 0; i < entries; ++i) {
    tree->GetEntry(i);
    h_total.Fill(mcpecount);
    int event_npe[2] = {0, 0};
    if (pmt_ids && pmt_npe) {
      for (std::size_t j = 0; j < pmt_ids->size() && j < pmt_npe->size(); ++j) {
        const int id = pmt_ids->at(j);
        if (id == 0 || id == 1) event_npe[id] += pmt_npe->at(j);
      }
    }
    h_pmt0.Fill(event_npe[0]);
    h_pmt1.Fill(event_npe[1]);
  }

  TFile summary(summary_path, "RECREATE");
  if (summary.IsZombie() || h_total.Write() <= 0 || h_pmt0.Write() <= 0 ||
      h_pmt1.Write() <= 0 || TParameter<Long64_t>("entries", entries).Write() <= 0 ||
      TParameter<double>("mean_npe_total", h_total.GetMean()).Write() <= 0 ||
      TParameter<double>("mean_npe_pmt0", h_pmt0.GetMean()).Write() <= 0 ||
      TParameter<double>("mean_npe_pmt1", h_pmt1.GetMean()).Write() <= 0) {
    std::cerr << "Failed to write NPE summary objects" << std::endl;
    summary.Close();
    gSystem->Exit(1);
    return;
  }
  summary.Close();

  gStyle->SetOptStat(1110);
  TCanvas canvas("cNPE", "MD RAT-PAC NPE", 1500, 480);
  canvas.Divide(3, 1);
  canvas.cd(1);
  h_total.Draw();
  canvas.cd(2);
  h_pmt0.Draw();
  canvas.cd(3);
  h_pmt1.Draw();
  canvas.SaveAs(plot_path);

  Long_t file_id = 0;
  Long_t file_size = 0;
  Long_t file_flags = 0;
  Long_t file_mtime = 0;
  if (gSystem->GetPathInfo(summary_path, &file_id, &file_size, &file_flags,
                           &file_mtime) != 0 ||
      file_size <= 0 ||
      gSystem->GetPathInfo(plot_path, &file_id, &file_size, &file_flags,
                           &file_mtime) != 0 ||
      file_size <= 0) {
    std::cerr << "NPE summary or plot was not written correctly" << std::endl;
    gSystem->Exit(1);
    return;
  }

  std::cout << "Wrote NPE summary: " << summary_path << std::endl;
  std::cout << "Wrote NPE plot: " << plot_path << std::endl;
  gSystem->Exit(0);
}
