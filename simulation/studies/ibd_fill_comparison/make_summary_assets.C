#include <TBox.h>
#include <TCanvas.h>
#include <TColor.h>
#include <TFile.h>
#include <TH1D.h>
#include <TH2D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TROOT.h>
#include <TStyle.h>
#include <TSystem.h>
#include <TTree.h>
#include <TVirtualPad.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace md_ibd_fill_summary_assets {

constexpr int kPositronPdg = -11;
constexpr double kDisplayNpeQuantile = 0.995;
constexpr double kLiquidSurfaceZmm = 73.2352941176471;
constexpr double kVesselInnerRoofZmm = 85.0;
constexpr Color_t kFullColor = kAzure + 2;
constexpr Color_t kAirGapColor = kOrange + 7;

struct Sample {
  std::string label;
  std::string path;
  std::vector<double> energy_mev;
  std::vector<double> npe;
  std::vector<double> x_mm;
  std::vector<double> z_mm;
};

std::string JoinPath(const std::string &directory, const std::string &name) {
  if (directory.empty()) return name;
  if (directory.back() == '/') return directory + name;
  return directory + "/" + name;
}

void RequireNonemptyFile(const std::string &path) {
  Long_t id = 0;
  Long_t size = 0;
  Long_t flags = 0;
  Long_t mtime = 0;
  if (gSystem->GetPathInfo(path.c_str(), &id, &size, &flags, &mtime) != 0 ||
      size <= 0) {
    throw std::runtime_error("Output file is missing or empty: " + path);
  }
}

void EnsureDirectory(const std::string &path) {
  if (path.empty()) throw std::runtime_error("Output directory is empty");
  if (gSystem->AccessPathName(path.c_str())) {
    if (gSystem->mkdir(path.c_str(), true) != 0 ||
        gSystem->AccessPathName(path.c_str())) {
      throw std::runtime_error("Cannot create output directory: " + path);
    }
  }
}

Sample LoadSample(const std::string &path, const std::string &label) {
  TFile input(path.c_str(), "READ");
  if (input.IsZombie()) {
    throw std::runtime_error("Cannot open ROOT input: " + path);
  }
  auto *tree = dynamic_cast<TTree *>(input.Get("output"));
  if (tree == nullptr) {
    throw std::runtime_error("Missing TTree 'output' in " + path);
  }

  for (const char *branch : {"mcpdg", "mcke", "mcpecount", "mcx", "mcz"}) {
    if (tree->GetBranch(branch) == nullptr) {
      throw std::runtime_error("Missing branch '" + std::string(branch) +
                               "' in " + path);
    }
  }

  Int_t pdg = 0;
  Int_t npe = 0;
  Double_t energy = 0.0;
  Double_t x = 0.0;
  Double_t z = 0.0;
  tree->SetBranchStatus("*", 0);
  for (const char *branch : {"mcpdg", "mcke", "mcpecount", "mcx", "mcz"}) {
    tree->SetBranchStatus(branch, 1);
  }
  if (tree->SetBranchAddress("mcpdg", &pdg) < 0 ||
      tree->SetBranchAddress("mcke", &energy) < 0 ||
      tree->SetBranchAddress("mcpecount", &npe) < 0 ||
      tree->SetBranchAddress("mcx", &x) < 0 ||
      tree->SetBranchAddress("mcz", &z) < 0) {
    throw std::runtime_error("Cannot bind required branches in " + path);
  }

  Sample result;
  result.label = label;
  result.path = path;
  const Long64_t entries = tree->GetEntries();
  if (entries <= 0) throw std::runtime_error("No events in " + path);
  result.energy_mev.reserve(static_cast<std::size_t>(entries));
  result.npe.reserve(static_cast<std::size_t>(entries));
  result.x_mm.reserve(static_cast<std::size_t>(entries));
  result.z_mm.reserve(static_cast<std::size_t>(entries));

  for (Long64_t entry = 0; entry < entries; ++entry) {
    if (tree->GetEntry(entry) <= 0) {
      throw std::runtime_error("Cannot read entry " + std::to_string(entry) +
                               " from " + path);
    }
    if (pdg != kPositronPdg) {
      throw std::runtime_error("Non-positron primary at entry " +
                               std::to_string(entry) + " in " + path);
    }
    if (npe < 0 || !std::isfinite(energy) || energy < 0.0 ||
        !std::isfinite(x) || !std::isfinite(z)) {
      throw std::runtime_error("Invalid event value at entry " +
                               std::to_string(entry) + " in " + path);
    }
    result.energy_mev.push_back(energy);
    result.npe.push_back(static_cast<double>(npe));
    result.x_mm.push_back(x);
    result.z_mm.push_back(z);
  }
  input.Close();
  return result;
}

double CombinedQuantile(const std::vector<double> &first,
                        const std::vector<double> &second, double probability) {
  if (first.empty() || second.empty() || probability < 0.0 || probability > 1.0) {
    throw std::runtime_error("Invalid input to CombinedQuantile");
  }
  std::vector<double> values;
  values.reserve(first.size() + second.size());
  values.insert(values.end(), first.begin(), first.end());
  values.insert(values.end(), second.begin(), second.end());
  std::sort(values.begin(), values.end());
  const double rank = probability * static_cast<double>(values.size() - 1);
  const std::size_t low = static_cast<std::size_t>(std::floor(rank));
  const std::size_t high = static_cast<std::size_t>(std::ceil(rank));
  const double fraction = rank - static_cast<double>(low);
  return values[low] + fraction * (values[high] - values[low]);
}

void ApplyAxisStyle(TH1 &histogram) {
  histogram.SetStats(false);
  histogram.GetXaxis()->SetTitleFont(42);
  histogram.GetYaxis()->SetTitleFont(42);
  histogram.GetXaxis()->SetLabelFont(42);
  histogram.GetYaxis()->SetLabelFont(42);
  histogram.GetXaxis()->SetTitleSize(0.052);
  histogram.GetYaxis()->SetTitleSize(0.052);
  histogram.GetXaxis()->SetLabelSize(0.044);
  histogram.GetYaxis()->SetLabelSize(0.044);
  histogram.GetXaxis()->SetTitleOffset(1.03);
  histogram.GetYaxis()->SetTitleOffset(1.12);
}

void StyleOverlay(TH1D &full, TH1D &airgap) {
  ApplyAxisStyle(full);
  ApplyAxisStyle(airgap);
  full.SetLineColor(kFullColor);
  full.SetLineWidth(4);
  full.SetFillColorAlpha(kFullColor, 0.12);
  airgap.SetLineColor(kAirGapColor);
  airgap.SetLineWidth(4);
  airgap.SetFillColorAlpha(kAirGapColor, 0.08);
}

void SaveEnergyPlot(const Sample &full, const Sample &airgap,
                    const std::string &path) {
  constexpr int bins = 70;
  constexpr double low = 0.0;
  double observed_max = 0.0;
  for (double value : full.energy_mev) observed_max = std::max(observed_max, value);
  for (double value : airgap.energy_mev) observed_max = std::max(observed_max, value);
  const double high = std::max(6.5, std::ceil((observed_max + 0.05) * 10.0) / 10.0);

  TH1D h_full("hSlideEnergyFull", ";Generated positron kinetic energy [MeV];Fraction of all events / bin",
              bins, low, high);
  TH1D h_airgap("hSlideEnergyAirGap", ";Generated positron kinetic energy [MeV];Fraction of all events / bin",
                bins, low, high);
  h_full.SetDirectory(nullptr);
  h_airgap.SetDirectory(nullptr);
  for (double value : full.energy_mev) h_full.Fill(value);
  for (double value : airgap.energy_mev) h_airgap.Fill(value);
  h_full.Scale(1.0 / static_cast<double>(full.energy_mev.size()));
  h_airgap.Scale(1.0 / static_cast<double>(airgap.energy_mev.size()));
  StyleOverlay(h_full, h_airgap);
  h_full.SetMaximum(1.18 * std::max(h_full.GetMaximum(), h_airgap.GetMaximum()));
  h_full.SetMinimum(0.0);

  TCanvas canvas("cSlideEnergy", "IBD positron spectrum", 1100, 650);
  canvas.SetMargin(0.12, 0.035, 0.14, 0.045);
  canvas.SetGrid(0, 1);
  h_full.Draw("HIST");
  h_airgap.Draw("HIST SAME");
  TLegend legend(0.57, 0.72, 0.94, 0.91);
  legend.SetBorderSize(0);
  legend.SetFillStyle(0);
  legend.SetTextFont(42);
  legend.SetTextSize(0.043);
  legend.AddEntry(&h_full, "Full Gd-LS", "lf");
  legend.AddEntry(&h_airgap, "2 L underfill (11.765 mm headspace)", "lf");
  legend.Draw();
  canvas.SaveAs(path.c_str());
  RequireNonemptyFile(path);
}

void SaveNpePlot(const Sample &full, const Sample &airgap,
                 const std::string &path) {
  const double q995 = CombinedQuantile(full.npe, airgap.npe, kDisplayNpeQuantile);
  const double high = std::max(100.0, 50.0 * std::ceil(1.05 * q995 / 50.0));
  constexpr int bins = 85;
  TH1D h_full("hSlideNpeFull", ";Total MC NPE;Fraction of all events / bin",
              bins, 0.0, high);
  TH1D h_airgap("hSlideNpeAirGap", ";Total MC NPE;Fraction of all events / bin",
                bins, 0.0, high);
  h_full.SetDirectory(nullptr);
  h_airgap.SetDirectory(nullptr);
  for (double value : full.npe) h_full.Fill(value);
  for (double value : airgap.npe) h_airgap.Fill(value);
  // Deliberately normalize by all events, including the tail outside the
  // displayed range.  This keeps the two curves directly comparable.
  h_full.Scale(1.0 / static_cast<double>(full.npe.size()));
  h_airgap.Scale(1.0 / static_cast<double>(airgap.npe.size()));
  StyleOverlay(h_full, h_airgap);
  h_full.SetMaximum(1.18 * std::max(h_full.GetMaximum(), h_airgap.GetMaximum()));
  h_full.SetMinimum(0.0);

  TCanvas canvas("cSlideNpe", "Total-NPE spectrum", 1100, 650);
  canvas.SetMargin(0.12, 0.035, 0.14, 0.045);
  canvas.SetGrid(0, 1);
  h_full.Draw("HIST");
  h_airgap.Draw("HIST SAME");
  TLegend legend(0.57, 0.72, 0.94, 0.91);
  legend.SetBorderSize(0);
  legend.SetFillStyle(0);
  legend.SetTextFont(42);
  legend.SetTextSize(0.043);
  legend.AddEntry(&h_full, "Full Gd-LS", "lf");
  legend.AddEntry(&h_airgap, "2 L underfill (11.765 mm headspace)", "lf");
  legend.Draw();
  TLatex note;
  note.SetNDC(true);
  note.SetTextFont(42);
  note.SetTextSize(0.034);
  note.SetTextColor(kGray + 2);
  note.DrawLatex(0.16, 0.89, "Display range ends above pooled 99.5th percentile; tail kept in normalization");
  canvas.SaveAs(path.c_str());
  RequireNonemptyFile(path);
}

void StylePositionMap(TH2D &histogram) {
  histogram.SetStats(false);
  histogram.GetXaxis()->SetTitleFont(42);
  histogram.GetYaxis()->SetTitleFont(42);
  histogram.GetXaxis()->SetLabelFont(42);
  histogram.GetYaxis()->SetLabelFont(42);
  histogram.GetXaxis()->SetTitleSize(0.055);
  histogram.GetYaxis()->SetTitleSize(0.055);
  histogram.GetXaxis()->SetLabelSize(0.046);
  histogram.GetYaxis()->SetLabelSize(0.046);
  histogram.GetXaxis()->SetTitleOffset(0.95);
  histogram.GetYaxis()->SetTitleOffset(0.88);
  histogram.SetContour(40);
}

void DrawPositionPanel(TH2D &histogram, const char *title, bool airgap,
                       double common_maximum) {
  gPad->SetMargin(0.105, 0.025, 0.15, 0.11);
  gPad->SetGrid(0, 0);
  histogram.SetMaximum(common_maximum);
  histogram.SetMinimum(0.0);
  histogram.Draw("COL");
  if (airgap) {
    TBox headspace(-505.0, kLiquidSurfaceZmm, 505.0,
                   kVesselInnerRoofZmm);
    headspace.SetFillColorAlpha(kGray + 1, 0.52);
    headspace.SetLineColor(kGray + 2);
    headspace.SetLineStyle(2);
    headspace.DrawClone("SAME");
    TLine liquid_surface(-505.0, kLiquidSurfaceZmm, 505.0,
                         kLiquidSurfaceZmm);
    liquid_surface.SetLineColor(kAirGapColor);
    liquid_surface.SetLineWidth(3);
    liquid_surface.SetLineStyle(2);
    liquid_surface.DrawClone("SAME");
    TLatex gap_note;
    gap_note.SetTextFont(42);
    gap_note.SetTextSize(0.040);
    gap_note.SetTextColor(kGray + 3);
    gap_note.SetTextAlign(22);
    gap_note.DrawLatex(335.0,
                       0.5 * (kLiquidSurfaceZmm + kVesselInnerRoofZmm),
                       "11.765 mm air");
  }
  TLatex panel_title;
  panel_title.SetNDC(true);
  panel_title.SetTextFont(62);
  panel_title.SetTextSize(0.055);
  panel_title.SetTextColor(airgap ? kAirGapColor : kFullColor);
  panel_title.DrawLatex(0.13, 0.925, title);
}

void SavePositionPlot(const Sample &full, const Sample &airgap,
                      const std::string &path) {
  const std::size_t event_count = std::min(full.x_mm.size(), airgap.x_mm.size());
  // Keep roughly ten or more events per visible cell in a requested 10k
  // study, while retaining finer diagnostics for production-size samples.
  const int x_bins = event_count < 30000 ? 60 : 84;
  const int z_bins = event_count < 30000 ? 17 : 34;
  TH2D h_full("hSlidePositionFull", ";x [mm];z [mm]",
              x_bins, -505.0, 505.0, z_bins, -85.0, 85.0);
  TH2D h_airgap("hSlidePositionAirGap", ";x [mm];z [mm]",
                x_bins, -505.0, 505.0, z_bins, -85.0, 85.0);
  h_full.SetDirectory(nullptr);
  h_airgap.SetDirectory(nullptr);
  for (std::size_t i = 0; i < full.x_mm.size(); ++i) {
    h_full.Fill(full.x_mm[i], full.z_mm[i]);
  }
  for (std::size_t i = 0; i < airgap.x_mm.size(); ++i) {
    h_airgap.Fill(airgap.x_mm[i], airgap.z_mm[i]);
  }
  h_full.Scale(1.0 / static_cast<double>(full.x_mm.size()));
  h_airgap.Scale(1.0 / static_cast<double>(airgap.x_mm.size()));
  StylePositionMap(h_full);
  StylePositionMap(h_airgap);
  const double common_maximum =
      1.02 * std::max(h_full.GetMaximum(), h_airgap.GetMaximum());

  TCanvas canvas("cSlidePosition", "Generated vertex maps", 1500, 610);
  canvas.Divide(2, 1, 0.012, 0.0);
  canvas.cd(1);
  DrawPositionPanel(h_full, "Full Gd-LS", false, common_maximum);
  canvas.cd(2);
  DrawPositionPanel(h_airgap, "2 L underfill", true, common_maximum);
  canvas.SaveAs(path.c_str());
  RequireNonemptyFile(path);
}

void Run(const std::string &results_directory,
         const std::string &output_directory) {
  if (results_directory.empty() || output_directory.empty()) {
    throw std::runtime_error("Results and output directories are required");
  }
  EnsureDirectory(output_directory);
  const Sample full = LoadSample(
      JoinPath(results_directory, "full_fill.root"), "Full Gd-LS");
  const Sample airgap = LoadSample(
      JoinPath(results_directory, "underfill_2L.root"), "2 L underfill");
  if (full.energy_mev.size() != airgap.energy_mev.size()) {
    throw std::runtime_error(
        "Full-fill and 2 L-underfill inputs have different event counts");
  }

  gROOT->SetBatch(kTRUE);
  gStyle->SetOptStat(0);
  gStyle->SetLegendFont(42);
  gStyle->SetTextFont(42);
  gStyle->SetTitleFont(42, "XYZ");
  gStyle->SetLabelFont(42, "XYZ");
  gStyle->SetPalette(kViridis);
  gStyle->SetNumberContours(40);

  const std::string energy_path =
      JoinPath(output_directory, "slide_positron_spectrum.png");
  const std::string npe_path =
      JoinPath(output_directory, "slide_npe_spectrum.png");
  const std::string position_path =
      JoinPath(output_directory, "slide_generation_xz.png");
  SaveEnergyPlot(full, airgap, energy_path);
  SaveNpePlot(full, airgap, npe_path);
  SavePositionPlot(full, airgap, position_path);

  std::cout << "Summary plot assets:" << '\n'
            << "  " << energy_path << '\n'
            << "  " << npe_path << '\n'
            << "  " << position_path << '\n';
}

}  // namespace md_ibd_fill_summary_assets

void make_summary_assets(const char *results_directory,
                         const char *output_directory) {
  try {
    md_ibd_fill_summary_assets::Run(
        results_directory ? results_directory : "",
        output_directory ? output_directory : "");
  } catch (const std::exception &error) {
    std::cerr << "make_summary_assets: " << error.what() << std::endl;
    throw;
  }
}
