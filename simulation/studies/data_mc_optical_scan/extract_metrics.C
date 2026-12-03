#include <TFile.h>
#include <TSystem.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

namespace {

double quantile(std::vector<double> values, double probability) {
  if (values.empty()) return 0.0;
  std::sort(values.begin(), values.end());
  const double index = probability * static_cast<double>(values.size() - 1);
  const std::size_t lo = static_cast<std::size_t>(std::floor(index));
  const std::size_t hi = static_cast<std::size_t>(std::ceil(index));
  const double fraction = index - static_cast<double>(lo);
  return values[lo] * (1.0 - fraction) + values[hi] * fraction;
}

std::string json_escape(const std::string &value) {
  std::string escaped;
  escaped.reserve(value.size());
  for (const char character : value) {
    switch (character) {
      case '\\': escaped += "\\\\"; break;
      case '"': escaped += "\\\""; break;
      case '\n': escaped += "\\n"; break;
      case '\r': escaped += "\\r"; break;
      case '\t': escaped += "\\t"; break;
      default: escaped += character; break;
    }
  }
  return escaped;
}

double mean(const std::vector<double> &values) {
  if (values.empty()) return 0.0;
  double sum = 0.0;
  for (const double value : values) sum += value;
  return sum / static_cast<double>(values.size());
}

}  // namespace

void extract_metrics(const char *input_path = "", const char *output_path = "") {
  if (!input_path || !*input_path || !output_path || !*output_path) {
    std::cerr << "extract_metrics requires input and output paths" << std::endl;
    gSystem->Exit(2);
    return;
  }

  TFile input(input_path, "READ");
  TTree *tree = dynamic_cast<TTree *>(input.Get("output"));
  if (input.IsZombie() || !tree) {
    std::cerr << "Cannot open RAT output tree: " << input_path << std::endl;
    gSystem->Exit(1);
    return;
  }

  Int_t mcpecount = 0;
  Double_t scint_edep_quenched = 0.0;
  std::vector<int> *pmt_ids = nullptr;
  std::vector<int> *pmt_npe = nullptr;
  if (tree->SetBranchAddress("mcpecount", &mcpecount) < 0 ||
      tree->SetBranchAddress("mcPMTID", &pmt_ids) < 0 ||
      tree->SetBranchAddress("mcPMTNPE", &pmt_npe) < 0 ||
      tree->SetBranchAddress("scintEdepQuenched", &scint_edep_quenched) < 0) {
    std::cerr << "Required outntuple branches are missing" << std::endl;
    gSystem->Exit(1);
    return;
  }

  std::vector<double> total_selected;
  std::vector<double> pmt0_selected;
  std::vector<double> pmt1_selected;
  double npe_sum_edep_positive = 0.0;
  double edep_quenched_sum_positive = 0.0;
  Long64_t malformed_vectors = 0;
  Long64_t unknown_pmt_ids = 0;
  Long64_t pmt_sum_mismatches = 0;

  const Long64_t entries = tree->GetEntries();
  total_selected.reserve(static_cast<std::size_t>(entries));
  pmt0_selected.reserve(static_cast<std::size_t>(entries));
  pmt1_selected.reserve(static_cast<std::size_t>(entries));
  for (Long64_t entry = 0; entry < entries; ++entry) {
    tree->GetEntry(entry);
    int pmt_total[2] = {0, 0};
    if (!pmt_ids || !pmt_npe || pmt_ids->size() != pmt_npe->size()) {
      ++malformed_vectors;
    } else {
      for (std::size_t index = 0; index < pmt_ids->size(); ++index) {
        const int pmt_id = pmt_ids->at(index);
        if (pmt_id == 0 || pmt_id == 1) {
          pmt_total[pmt_id] += pmt_npe->at(index);
        } else {
          ++unknown_pmt_ids;
        }
      }
    }
    if (pmt_total[0] + pmt_total[1] != mcpecount) ++pmt_sum_mismatches;
    if (scint_edep_quenched > 0.0) {
      npe_sum_edep_positive += static_cast<double>(mcpecount);
      edep_quenched_sum_positive += scint_edep_quenched;
    }
    // Match the existing data/MC comparison: form shape quantiles only from
    // events with at least one simulated photoelectron, while retaining a
    // zero in either individual PMT channel.
    if (mcpecount > 0) {
      total_selected.push_back(static_cast<double>(mcpecount));
      pmt0_selected.push_back(static_cast<double>(pmt_total[0]));
      pmt1_selected.push_back(static_cast<double>(pmt_total[1]));
    }
  }

  const double selected_fraction = entries > 0
      ? static_cast<double>(total_selected.size()) / static_cast<double>(entries)
      : 0.0;
  const double pmt0_mean = mean(pmt0_selected);
  const double pmt1_mean = mean(pmt1_selected);

  std::ofstream output(output_path);
  if (!output) {
    std::cerr << "Cannot write metrics JSON: " << output_path << std::endl;
    gSystem->Exit(1);
    return;
  }
  output << std::setprecision(17)
         << "{\n"
         << "  \"schema_version\": 1,\n"
         << "  \"input\": \"" << json_escape(input_path) << "\",\n"
         << "  \"generated_entries\": " << entries << ",\n"
         << "  \"selected_mcpecount_gt_zero_entries\": "
         << total_selected.size() << ",\n"
         << "  \"selected_fraction\": " << selected_fraction << ",\n"
         << "  \"total_npe\": {\n"
         << "    \"mean\": " << mean(total_selected) << ",\n"
         << "    \"p50\": " << quantile(total_selected, 0.50) << ",\n"
         << "    \"p75\": " << quantile(total_selected, 0.75) << ",\n"
         << "    \"p90\": " << quantile(total_selected, 0.90) << ",\n"
         << "    \"p95\": " << quantile(total_selected, 0.95) << "\n"
         << "  },\n"
         << "  \"pmt0_npe\": {\"mean\": " << pmt0_mean
         << ", \"p90\": " << quantile(pmt0_selected, 0.90) << "},\n"
         << "  \"pmt1_npe\": {\"mean\": " << pmt1_mean
         << ", \"p90\": " << quantile(pmt1_selected, 0.90) << "},\n"
         << "  \"pmt1_over_pmt0_mean\": "
         << (pmt0_mean > 0.0 ? pmt1_mean / pmt0_mean : 0.0) << ",\n"
         << "  \"npe_per_mev_quenched_ratio_of_sums\": "
         << (edep_quenched_sum_positive > 0.0
                 ? npe_sum_edep_positive / edep_quenched_sum_positive
                 : 0.0)
         << ",\n"
         << "  \"qa\": {\n"
         << "    \"malformed_pmt_vector_entries\": " << malformed_vectors << ",\n"
         << "    \"unknown_pmt_id_occurrences\": " << unknown_pmt_ids << ",\n"
         << "    \"pmt_sum_mismatch_entries\": " << pmt_sum_mismatches << "\n"
         << "  }\n"
         << "}\n";
  output.close();
  if (!output) {
    std::cerr << "Failed while writing metrics JSON" << std::endl;
    gSystem->Exit(1);
    return;
  }
  std::cout << "Wrote " << output_path << std::endl;
  gSystem->Exit(0);
}

