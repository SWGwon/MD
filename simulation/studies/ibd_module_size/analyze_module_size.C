// IBD containment versus single-module size, from run_study.sh outputs
// {stem}_ibd_e.root (positron only) and {stem}_ibd_n.root (neutron only).
//   root -l -b -q 'analyze_module_size.C+("dir", "stem|W|L|pmt[|V_L|label];...")'
// W is the Gd-LS envelope width (for an array, N W_cell + (N - 1) t_wall);
// V_L overrides the Gd-LS volume (an array's cells only) and label the legend.
// Truth energy deposits in Gd-LS (scintEdep, optics off), no detector
// response:
//   prompt   E_p = deposit of the positron and its annihilation photons;
//            "contained" means E_p > T_e+ + 1.022 - 0.05 MeV.
//   delayed  E_d = deposit after the neutron is captured anywhere (Gd-LS,
//            steel, shield); the window [E_lo, 10] MeV selects Gd captures.
//            Gd capture is modelled with 155Gd only (gd_isotopes.ratdb), so
//            every Gd capture releases 8.54 MeV instead of ~8.05 MeV on
//            average: delayed containment is slightly optimistic.
//   IBD      eps = sum over vertex depth bins of w * eps_p * eps_d (both
//            samples fill the same volume, so the prompt-delayed correlation
//            through the vertex depth is kept); V_eff = V_GdLS * eps.
// -> module_size_ibd.{png,pdf,json}
#include <TCanvas.h>
#include <TFile.h>
#include <TGraph.h>
#include <TH1D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TPad.h>
#include <TRandom3.h>
#include <TStyle.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

struct Vtx {
  double depth;  // distance to the nearest Gd-LS face [mm] (0 in the end ports)
  double edep;   // truth deposit in Gd-LS [MeV]
  double efull;  // positron T + 1.022 MeV (prompt only)
};

struct Module {
  std::string stem, label, tag;  // tag: short point label
  int marker = 20;                // 24: array, 21: monolith (6-field spec)
  int w, length, pmt;
  double volume_l;
  std::vector<Vtx> e, n;
  TH1D *h_n = nullptr;
};

const double kPromptMin = 1.0;  // MeV
const double kDelayedLo[] = {3.0, 4.0, 6.0};
const double kDelayedHi = 10.0;
const double kBin = 5.0;  // depth bin [mm]

std::vector<Vtx> Read(const std::string &path, const Module &m, bool prompt) {
  TFile f(path.c_str());
  auto *t = dynamic_cast<TTree *>(f.Get("output"));
  if (!t) throw std::runtime_error("no output tree in " + path);
  double x, y, z, edep, ke;  // mcpdg/mcke: the single generated primary
  int pdg;
  t->SetBranchStatus("*", 0);
  for (auto b : {"mcx", "mcy", "mcz", "scintEdep", "mcpdg", "mcke"}) t->SetBranchStatus(b, 1);
  t->SetBranchAddress("mcx", &x);
  t->SetBranchAddress("mcy", &y);
  t->SetBranchAddress("mcz", &z);
  t->SetBranchAddress("scintEdep", &edep);
  t->SetBranchAddress("mcpdg", &pdg);
  t->SetBranchAddress("mcke", &ke);
  // The box is centred on the long axis; its vertical centre is taken from the
  // vertex extent (the end ports sit below the box centre).
  double zlo = 1e30, zhi = -1e30;
  for (Long64_t i = 0; i < t->GetEntries(); ++i) {
    t->GetEntry(i);
    if (std::abs(x) < m.length / 2.0) {
      zlo = std::min(zlo, z);
      zhi = std::max(zhi, z);
    }
  }
  const double zc = (zlo + zhi) / 2, h = m.w / 2.0;
  std::vector<Vtx> out;
  for (Long64_t i = 0; i < t->GetEntries(); ++i) {
    t->GetEntry(i);
    double d = std::min({m.length / 2.0 - std::abs(x), h - std::abs(y), h - std::abs(z - zc)});
    double efull = 0;
    if (prompt) {
      if (pdg != -11) throw std::runtime_error("expected a positron primary in " + path);
      efull = ke + 1.022;
    }
    out.push_back({std::max(d, 0.0), edep, efull});
  }
  return out;
}

double Frac(const std::vector<Vtx> &v, double lo, double hi = 1e9) {
  size_t k = 0;
  for (auto &a : v) k += a.edep > lo && a.edep < hi;
  return double(k) / v.size();
}

// Depth-binned product of the prompt and delayed efficiencies.  With res > 0
// each deposit E is smeared by a Gaussian of sigma = res sqrt(E / 1 MeV)
// (res = 1 MeV resolution; fixed seed, so repeated calls agree).
double IbdEff(const Module &m, double dlo, double res = 0) {
  TRandom3 rng(4357);
  auto vis = [&](double e) { return res > 0 && e > 0 ? e + rng.Gaus(0, res * std::sqrt(e)) : e; };
  const int nb = int(m.w / 2.0 / kBin) + 1;
  std::vector<double> ne(nb), pe(nb), nn(nb), pn(nb);
  for (auto &a : m.e) {
    int b = std::min(int(a.depth / kBin), nb - 1);
    ne[b] += 1;
    pe[b] += vis(a.edep) > kPromptMin;
  }
  for (auto &a : m.n) {
    int b = std::min(int(a.depth / kBin), nb - 1);
    nn[b] += 1;
    const double e = vis(a.edep);
    pn[b] += e > dlo && e < kDelayedHi;
  }
  double eps = 0, wsum = 0;
  for (int b = 0; b < nb; ++b) {
    if (nn[b] == 0 || ne[b] == 0) continue;
    eps += nn[b] * (pe[b] / ne[b]) * (pn[b] / nn[b]);
    wsum += nn[b];
  }
  return eps / wsum;
}

}  // namespace

void analyze_module_size(const char *result_dir, const char *spec) {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  const std::string dir = result_dir;

  std::vector<Module> ms;
  std::stringstream ss(spec);
  std::string item;
  while (std::getline(ss, item, ';')) {
    std::vector<std::string> f;
    std::stringstream is(item);
    std::string tok;
    while (std::getline(is, tok, '|')) f.push_back(tok);
    if (f.size() != 4 && f.size() != 6) throw std::runtime_error("bad spec: " + item);
    Module m;
    m.stem = f[0];
    m.w = std::stoi(f[1]);
    m.length = std::stoi(f[2]);
    m.pmt = std::stoi(f[3]);
    const double r_port = m.pmt == 10 ? std::min(m.w / 2.0 - 1, 125.0) : 71.5;
    m.volume_l = (double(m.w) * m.w * m.length + 2 * M_PI * r_port * r_port * 2) * 1e-6;
    m.label = Form("%d\" %d#times%d#times%d", m.pmt, m.w, m.w, m.length);
    if (f.size() == 6) {
      m.volume_l = std::stod(f[4]);
      m.label = f[5];
      m.marker = m.stem.rfind("array", 0) == 0 ? 24 : 21;
    }
    m.tag = f.size() == 6 ? f[5].substr(0, f[5].find(' ')) : Form("%d#times%d", m.w, m.length);
    m.e = Read(dir + "/" + m.stem + "_ibd_e.root", m, true);
    m.n = Read(dir + "/" + m.stem + "_ibd_n.root", m, false);
    ms.push_back(std::move(m));
  }

  printf("%-22s %7s %7s %7s %7s %7s %7s %7s %7s %7s\n", "module", "V[L]", "p>1", "p_cont", "d>3", "d>4", "d>6",
         "IBD4", "Veff4", "Veff6");
  for (auto &m : ms) {
    size_t cont = 0;
    for (auto &a : m.e) cont += a.edep > a.efull - 0.05;
    printf("%-22s %7.1f %7.3f %7.3f %7.3f %7.3f %7.3f %7.3f %7.1f %7.1f\n", m.stem.c_str(), m.volume_l,
           Frac(m.e, kPromptMin), double(cont) / m.e.size(), Frac(m.n, 3, kDelayedHi), Frac(m.n, 4, kDelayedHi),
           Frac(m.n, 6, kDelayedHi), IbdEff(m, 4), m.volume_l * IbdEff(m, 4), m.volume_l * IbdEff(m, 6));
  }

  TCanvas c("c", "", 2000, 1300);
  c.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.92, 1, 1);
  TPad body("body", "", 0, 0, 1, 0.92);
  header.Draw();
  body.Draw();
  header.cd();
  TLatex t;
  t.SetNDC();
  t.SetTextSize(0.40);
  t.SetTextFont(62);
  t.DrawLatex(0.01, 0.52, "IBD containment versus module size; arrays (open) and monoliths (squares) of equal outer size");
  t.SetTextFont(42);
  t.SetTextSize(0.24);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12,
              Form("RAT IBD[default] reactor spectrum; %zu positron-only and %zu neutron-only events per module, "
                   "uniform in Gd-LS (0.5 wt%% Gd as ^{155}Gd); truth deposits summed over all cells; prompt > %.1f MeV.",
                   ms.front().e.size(), ms.front().n.size(), kPromptMin));
  body.cd();
  body.Divide(3, 2, 0.006, 0.01);

  const int colors[] = {kGray + 2,   kAzure + 2, kTeal + 3,   kGreen + 2, kOrange + 7,  kRed + 1,   kMagenta + 2,
                        kViolet + 1, kGray + 2,  kGray + 2,   kBlue + 1,  kBlue + 1,    kOrange + 3, kOrange + 3};
  const int ncol = sizeof(colors) / sizeof(colors[0]);
  auto label = [](const char *s) {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.13, 0.93, s);
  };
  auto frame = [&](int pad, double x0, double x1, double y0, double y1, const char *xt, const char *yt) {
    body.cd(pad);
    gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
    gPad->SetGrid();
    auto *h = gPad->DrawFrame(x0, y0, x1, y1);
    h->GetXaxis()->SetTitle(xt);
    h->GetYaxis()->SetTitle(yt);
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.052);
    h->GetYaxis()->SetTitleOffset(1.1);
  };

  // (a) delayed spectra
  double ymax = 0;
  for (auto &m : ms) {
    m.h_n = new TH1D(("h_n_" + m.stem).c_str(), "", 50, 0, 10);
    for (auto &a : m.n) m.h_n->Fill(a.edep);
    m.h_n->Scale(1.0 / m.n.size());
    for (int b = 6; b <= 50; ++b) ymax = std::max(ymax, m.h_n->GetBinContent(b));  // skip the escape bins
  }
  frame(1, 0, 10, 0, 1.9 * ymax, "Delayed deposit in Gd-LS  [MeV]", "Fraction of neutrons / 0.2 MeV");
  auto *lg = new TLegend(0.16, 0.56, 0.62, 0.88);
  lg->SetBorderSize(0);
  lg->SetFillStyle(0);
  lg->SetTextSize(0.038);
  for (size_t i = 0; i < ms.size(); ++i) {
    if (ms[i].marker != 20) continue;  // single modules only
    ms[i].h_n->SetLineColor(colors[i % ncol]);
    ms[i].h_n->SetLineWidth(3);
    ms[i].h_n->Draw("hist same");
    lg->AddEntry(ms[i].h_n, ms[i].label.c_str(), "l");
  }
  lg->Draw();
  label("(a) Delayed spectrum, single modules");

  // Efficiency-versus-volume panels.
  double vmax = 0;
  for (auto &m : ms) vmax = std::max(vmax, m.volume_l);
  auto points = [&](int pad, auto fy, double y0, double y1, const char *yt, const char *title, bool diag = false) {
    frame(pad, 0, 1.08 * vmax, y0, y1, "Gd-LS volume (module, array or monolith)  [L]", yt);
    if (diag) {
      auto *d = new TGraph(2);
      d->SetPoint(0, 0, 0);
      d->SetPoint(1, vmax, vmax);
      d->SetLineStyle(2);
      d->SetLineColor(kGray + 1);
      d->Draw("L");
    }
    TLatex tl;
    tl.SetTextSize(0.034);
    for (size_t i = 0; i < ms.size(); ++i) {
      auto *g = new TGraph(1);
      g->SetPoint(0, ms[i].volume_l, fy(ms[i]));
      g->SetMarkerStyle(ms[i].marker);
      g->SetMarkerSize(1.8);
      g->SetMarkerColor(colors[i % ncol]);
      g->Draw("P");
      tl.SetTextColor(colors[i % ncol]);
      tl.DrawLatex(ms[i].volume_l + 0.015 * vmax, fy(ms[i]), ms[i].tag.c_str());
    }
    label(title);
  };
  points(2, [](const Module &m) { return 100 * Frac(m.n, 4, kDelayedHi); }, 0, 100, "Fraction in [4, 10] MeV  [%]",
         "(b) Delayed efficiency, E_{d} > 4 MeV");
  points(3, [](const Module &m) {
    size_t k = 0;
    for (auto &a : m.e) k += a.edep > a.efull - 0.05;
    return 100.0 * k / m.e.size();
  }, 0, 100, "Prompt fully contained  [%]", "(c) Prompt: both 511 keV #gamma absorbed");
  points(4, [](const Module &m) { return 100 * IbdEff(m, 4); }, 0, 100, "#varepsilon_{IBD}  [%]",
         "(d) IBD efficiency (prompt > 1, delayed > 4 MeV)");
  points(5, [](const Module &m) { return m.volume_l * IbdEff(m, 4); }, 0, 1.08 * vmax,
         "V_{eff} = V #times #varepsilon_{IBD}  [L]", "(e) Effective volume per module", true);
  points(6, [](const Module &m) { return m.volume_l * IbdEff(m, 6); }, 0, 1.08 * vmax,
         "V_{eff} = V #times #varepsilon_{IBD}  [L]", "(f) Same, delayed > 6 MeV", true);

  c.SaveAs((dir + "/module_size_ibd.png").c_str());
  c.SaveAs((dir + "/module_size_ibd.pdf").c_str());

  std::ofstream js(dir + "/module_size_ibd.json");
  js << "{\n  \"prompt_min_mev\": " << kPromptMin << ",\n  \"delayed_max_mev\": " << kDelayedHi
     << ",\n  \"modules\": [\n";
  for (size_t i = 0; i < ms.size(); ++i) {
    auto &m = ms[i];
    size_t cont = 0;
    for (auto &a : m.e) cont += a.edep > a.efull - 0.05;
    js << "    {\"stem\": \"" << m.stem << "\", \"width_mm\": " << m.w << ", \"length_mm\": " << m.length
       << ", \"pmt_inch\": " << m.pmt << ", \"gdls_volume_l\": " << m.volume_l
       << ", \"prompt_gt_1mev\": " << Frac(m.e, kPromptMin)
       << ", \"prompt_contained\": " << double(cont) / m.e.size();
    for (double lo : kDelayedLo)
      js << ", \"delayed_" << int(lo) << "_10mev\": " << Frac(m.n, lo, kDelayedHi) << ", \"ibd_eff_d" << int(lo)
         << "\": " << IbdEff(m, lo);
    js << "}" << (i + 1 < ms.size() ? ",\n" : "\n");
  }
  js << "  ]\n}\n";
}
