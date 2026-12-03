#include <TFile.h>
#include <TSystem.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <vector>

void compare_equivalence(const char *canonical_path = "",
                         const char *scan_path = "",
                         const char *output_path = "",
                         bool require_optical_match = true) {
  TFile canonical_file(canonical_path, "READ");
  TFile scan_file(scan_path, "READ");
  TTree *canonical = dynamic_cast<TTree *>(canonical_file.Get("output"));
  TTree *scan = dynamic_cast<TTree *>(scan_file.Get("output"));
  if (!canonical || !scan || canonical_file.IsZombie() || scan_file.IsZombie()) {
    std::cerr << "Cannot open one of the equivalence input trees" << std::endl;
    gSystem->Exit(1);
    return;
  }

  Int_t canonical_npe = 0;
  Int_t scan_npe = 0;
  Double_t canonical_edep = 0.0;
  Double_t scan_edep = 0.0;
  Double_t canonical_edep_quenched = 0.0;
  Double_t scan_edep_quenched = 0.0;
  Double_t canonical_photons = 0.0;
  Double_t scan_photons = 0.0;
  std::vector<int> *canonical_pmt_id = nullptr;
  std::vector<int> *scan_pmt_id = nullptr;
  std::vector<int> *canonical_pmt_npe = nullptr;
  std::vector<int> *scan_pmt_npe = nullptr;

  canonical->SetBranchAddress("mcpecount", &canonical_npe);
  scan->SetBranchAddress("mcpecount", &scan_npe);
  canonical->SetBranchAddress("scintEdep", &canonical_edep);
  scan->SetBranchAddress("scintEdep", &scan_edep);
  canonical->SetBranchAddress("scintEdepQuenched", &canonical_edep_quenched);
  scan->SetBranchAddress("scintEdepQuenched", &scan_edep_quenched);
  canonical->SetBranchAddress("scintPhotons", &canonical_photons);
  scan->SetBranchAddress("scintPhotons", &scan_photons);
  canonical->SetBranchAddress("mcPMTID", &canonical_pmt_id);
  scan->SetBranchAddress("mcPMTID", &scan_pmt_id);
  canonical->SetBranchAddress("mcPMTNPE", &canonical_pmt_npe);
  scan->SetBranchAddress("mcPMTNPE", &scan_pmt_npe);

  const Long64_t canonical_entries = canonical->GetEntries();
  const Long64_t scan_entries = scan->GetEntries();
  const Long64_t entries = std::min(canonical_entries, scan_entries);
  Long64_t npe_mismatches = 0;
  Long64_t edep_mismatches = 0;
  Long64_t edep_quenched_mismatches = 0;
  Long64_t photon_mismatches = 0;
  Long64_t pmt_vector_mismatches = 0;
  double max_edep_difference = 0.0;
  double max_edep_quenched_difference = 0.0;
  double max_photon_difference = 0.0;
  for (Long64_t entry = 0; entry < entries; ++entry) {
    canonical->GetEntry(entry);
    scan->GetEntry(entry);
    if (canonical_npe != scan_npe) ++npe_mismatches;
    const double edep_difference = std::abs(canonical_edep - scan_edep);
    const double quenched_difference =
        std::abs(canonical_edep_quenched - scan_edep_quenched);
    const double photon_difference = std::abs(canonical_photons - scan_photons);
    max_edep_difference = std::max(max_edep_difference, edep_difference);
    max_edep_quenched_difference =
        std::max(max_edep_quenched_difference, quenched_difference);
    max_photon_difference = std::max(max_photon_difference, photon_difference);
    if (edep_difference != 0.0) ++edep_mismatches;
    if (quenched_difference != 0.0) ++edep_quenched_mismatches;
    if (photon_difference != 0.0) ++photon_mismatches;
    if (!canonical_pmt_id || !scan_pmt_id || !canonical_pmt_npe || !scan_pmt_npe ||
        *canonical_pmt_id != *scan_pmt_id || *canonical_pmt_npe != *scan_pmt_npe) {
      ++pmt_vector_mismatches;
    }
  }
  const bool transport_inputs_match =
      canonical_entries == scan_entries && edep_mismatches == 0 &&
      edep_quenched_mismatches == 0 && photon_mismatches == 0;
  const bool optical_outputs_match =
      npe_mismatches == 0 && pmt_vector_mismatches == 0;
  const bool passed = transport_inputs_match &&
      (!require_optical_match || optical_outputs_match);

  std::ofstream output(output_path);
  output << std::setprecision(17)
         << "{\n"
         << "  \"schema_version\": 1,\n"
         << "  \"passed\": " << (passed ? "true" : "false") << ",\n"
         << "  \"require_optical_match\": "
         << (require_optical_match ? "true" : "false") << ",\n"
         << "  \"transport_inputs_match\": "
         << (transport_inputs_match ? "true" : "false") << ",\n"
         << "  \"optical_outputs_match\": "
         << (optical_outputs_match ? "true" : "false") << ",\n"
         << "  \"canonical_entries\": " << canonical_entries << ",\n"
         << "  \"scan_entries\": " << scan_entries << ",\n"
         << "  \"mcpecount_mismatch_entries\": " << npe_mismatches << ",\n"
         << "  \"scintEdep_mismatch_entries\": " << edep_mismatches << ",\n"
         << "  \"scintEdepQuenched_mismatch_entries\": "
         << edep_quenched_mismatches << ",\n"
         << "  \"scintPhotons_mismatch_entries\": " << photon_mismatches << ",\n"
         << "  \"pmt_vector_mismatch_entries\": " << pmt_vector_mismatches << ",\n"
         << "  \"max_abs_scintEdep_difference\": " << max_edep_difference << ",\n"
         << "  \"max_abs_scintEdepQuenched_difference\": "
         << max_edep_quenched_difference << ",\n"
         << "  \"max_abs_scintPhotons_difference\": " << max_photon_difference << "\n"
         << "}\n";
  output.close();
  std::cout << (passed ? "PASS" : "FAIL")
            << ": same-seed canonical/scan equivalence over " << entries
            << " entries" << std::endl;
  gSystem->Exit(passed ? 0 : 1);
}
