// Effective IBD volume of several module arrays against what limits them:
// outer width of the cell block, 1 MeV resolution, long-axis sigma_x, mass.
//   root -l -b -q 'compare_arrays.C+("spec", "out_stem", "title", "subtitle")'
// spec: "optimize json|label;..." (JSONs written by optimize_4x4.C); every
//   grid point is one marker, one colour per array.
// -> out_stem.{png,pdf}
#include <TCanvas.h>
#include <TGraph.h>
#include <TH1F.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TPad.h>
#include <TStyle.h>

#include <fstream>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

struct Pt {
  double width_m, res, sx, mass, veff;
};

double Num(const std::string &s, const std::string &key) {
  std::smatch m;
  if (!std::regex_search(s, m, std::regex("\"" + key + "\": ([-0-9.eE+]+)")))
    throw std::runtime_error("no " + key);
  return std::stod(m[1]);
}

}  // namespace

void compare_arrays(const char *spec, const char *out_stem, const char *title, const char *subtitle) {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");

  struct Set {
    std::string label;
    std::vector<Pt> pts;
  };
  std::vector<Set> sets;
  std::stringstream ss(spec);
  std::string item;
  while (std::getline(ss, item, ';')) {
    const auto bar = item.find('|');
    if (bar == std::string::npos) throw std::runtime_error("bad spec: " + item);
    Set s{item.substr(bar + 1), {}};
    std::ifstream in(item.substr(0, bar));
    if (!in) throw std::runtime_error("cannot read " + item.substr(0, bar));
    std::string line;
    int n = 0;
    double wall = 0;
    while (std::getline(in, line)) {
      if (line.find("\"n\":") != std::string::npos) n = int(Num(line, "n"));
      if (line.find("steel_between_cells_mm") != std::string::npos) wall = Num(line, "steel_between_cells_mm");
      if (line.find("v_eff_l") == std::string::npos) continue;
      const double w = Num(line, "cell_width_mm");
      s.pts.push_back({(n * w + (n - 1) * wall) * 1e-3, 100 * Num(line, "res_1mev_x_corrected"),
                       Num(line, "sigma_x_mm"), Num(line, "mass_t"), Num(line, "v_eff_l") * 1e-3});
    }
    if (n == 0) throw std::runtime_error("no array size in " + item);
    sets.push_back(std::move(s));
  }

  TCanvas c("c", "", 2100, 1300);
  c.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.92, 1, 1);
  TPad body("body", "", 0, 0, 1, 0.92);
  header.Draw();
  body.Draw();
  header.cd();
  TLatex t;
  t.SetNDC();
  t.SetTextFont(62);
  t.SetTextSize(0.40);
  t.DrawLatex(0.01, 0.52, title);
  t.SetTextFont(42);
  t.SetTextSize(0.24);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12, subtitle);
  body.cd();
  body.Divide(2, 2, 0.006, 0.01);

  const int colors[] = {kBlack, kAzure + 2, kOrange + 7, kRed + 1, kGreen + 3};
  const int markers[] = {29, 20, 21, 22, 23};
  auto panel = [&](int pad, const char *ptitle, const char *xt, double (*fx)(const Pt &)) {
    body.cd(pad);
    gPad->SetMargin(0.10, 0.03, 0.12, 0.09);
    gPad->SetGrid();
    double x0 = 1e30, x1 = -1e30, y1 = 0;
    for (auto &s : sets)
      for (auto &p : s.pts) {
        x0 = std::min(x0, fx(p));
        x1 = std::max(x1, fx(p));
        y1 = std::max(y1, p.veff);
      }
    const double dx = 0.05 * (x1 - x0);
    auto *h = gPad->DrawFrame(x0 - dx, 0, x1 + dx, 1.3 * y1);
    h->GetXaxis()->SetTitle(xt);
    h->GetYaxis()->SetTitle("V_{eff} = V #times #varepsilon_{IBD}  [m^{3}]");
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleOffset(0.95);
    auto *lg = new TLegend(0.12, 0.76, 0.97, 0.89);
    lg->SetNColumns(sets.size() > 2 ? 2 : 1);
    lg->SetBorderSize(0);
    lg->SetFillStyle(0);
    lg->SetTextSize(0.042);
    for (size_t k = 0; k < sets.size(); ++k) {
      auto *g = new TGraph();
      for (auto &p : sets[k].pts) g->SetPoint(g->GetN(), fx(p), p.veff);
      g->SetMarkerColor(colors[k % 5]);
      g->SetMarkerStyle(markers[k % 5]);
      g->SetMarkerSize(k == 0 ? 2.2 : 1.5);
      g->Draw("P");
      lg->AddEntry(g, sets[k].label.c_str(), "p");
    }
    lg->Draw();
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.052);
    l.SetTextFont(62);
    l.DrawLatex(0.10, 0.925, ptitle);
  };
  panel(1, "(a) Outer width of the cell block (container 2.4 m incl. frame)", "N W + (N-1) t_{wall}  [m]",
        [](const Pt &p) { return p.width_m; });
  panel(2, "(b) Energy resolution at 1 MeV (lower is better)", "#sigma_{68}/median after x corr.  [%]",
        [](const Pt &p) { return p.res; });
  panel(3, "(c) Long-axis position resolution (lower is better)", "#sigma_{x}, |x| < 0.4 L  [mm]",
        [](const Pt &p) { return p.sx; });
  panel(4, "(d) Mass without shielding (Gd-LS, steel, PMTs, 1 t frame)", "mass  [t]",
        [](const Pt &p) { return p.mass; });
  c.SaveAs(Form("%s.png", out_stem));
  c.SaveAs(Form("%s.pdf", out_stem));
}
