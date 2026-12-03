// Side-by-side response of two or three MD box designs.
//
// compare_designs(spec, out_dir, out_stem, title, optics_note): spec is a ';'-separated
//   list of "root_prefix|W|L|headspace_mm|pmt_inch|label"; root_prefix is the
//   path without _{e1mev,cs137_top}.root.  The first entry is the reference
//   for every ratio.
// compare_optimum(dir, ...): the 5-inch current 1000 x 170 box vs the best
//   equal-volume box of the length x width grid (11.8 mm air layer).
//
// Each geometry is analysed with its own half length (kXmax = L/2), so the
// x-dependent panels are drawn in physical x with the PMT faces marked.
#include "scan_box_widths.C"

#include <TBox.h>
#include <TPolyLine.h>

#include <functional>
#include <sstream>

namespace {

struct Candidate {
  ScanPoint p;
  int length;
  double hs;
  int pmt;  // 5 or 10 inch
  std::string prefix, tag;
  std::vector<double> corrected;  // NPE / M(x_rec), odd events
  TGraphErrors *g_res = nullptr;  // sigma68/median of NPE in true-x slices
  TH1D *h_corr = nullptr;
};

void Analyse(Candidate &c) {
  auto &p = c.p;
  kXmax = c.length / 2.0;
  p.volume_l = GdlsVolume(p.w, c.length, c.hs, c.pmt == 10 ? Aperture10(p.w, c.hs) : 71.5);
  gRmax = 10.0 * std::ceil(p.w / 2.0 * std::sqrt(2.0) / 10.0);
  Analyze(p.s);
  CorrectedResolution(p, &c.corrected);

  std::vector<std::vector<double>> nx(kNx);
  for (auto &e : p.s.e1) nx[XBin(e.x)].push_back(e.n);
  c.g_res = new TGraphErrors();
  for (int i = 0; i < kNx; ++i) {
    double r = Sigma68(nx[i]) / Quantile(nx[i], 0.5);
    c.g_res->SetPoint(i, XCenter(i), 100 * r);
    c.g_res->SetPointError(i, 0, 100 * r / std::sqrt(2.0 * nx[i].size()));
  }
  c.h_corr = new TH1D(("h_corr_" + p.s.name).c_str(), "", 100, 0, 2.5);
  const double med = Quantile(c.corrected, 0.5);
  for (double q : c.corrected) c.h_corr->Fill(q / med);
  c.h_corr->Scale(1.0 / c.h_corr->Integral(0, c.h_corr->GetNbinsX() + 1));
}

// Outer radius of the RAT r7081 glass at local z (equator at 0, apex +96.7).
double R7081Rho(double z) {
  const double ze[] = {96.7, 40.0, 0.0, -40.0, -90.0, -142.0};
  const double re[] = {0.0, 111.0, 130.0, 111.0, 42.25, 42.25};
  const double zo[] = {-40.0, 0.0, 0.0, 40.0, -142.0};
  for (int i = 0; i < 5; ++i) {
    if (z > ze[i] || z < ze[i + 1]) continue;
    if (re[i] == re[i + 1]) return re[i];
    double a = ((ze[i + 1] - ze[i]) * (ze[i + 1] + ze[i] - 2 * zo[i]) / (re[i + 1] - re[i]) + re[i + 1] + re[i]) / 2;
    double b2 = std::pow(ze[i] - zo[i], 2) + std::pow(re[i] - a, 2);
    return a + std::sqrt(std::max(b2 - std::pow(z - zo[i], 2), 0.0));
  }
  return 0.0;
}

double BackReach(const Candidate &c) { return c.length / 2.0 + (c.pmt == 10 ? 262.0 : 365.0); }
double SlotHalf(const Candidate &c) { return std::max(c.p.w / 2.0 + 2, c.pmt == 10 ? 140.0 : 66.5); }

// Side view (x, z) of a box with its end caps, to scale in mm.
void DrawSideView(const Candidate &c, double z0) {
  const double hl = c.length / 2.0, h = c.p.w / 2.0;
  auto box = [](double x1, double y1, double x2, double y2, int fill) {
    auto *b = new TBox(x1, y1, x2, y2);
    b->SetFillColor(fill);
    b->SetLineColor(fill);
    b->Draw("l");
  };
  box(-hl - 2, z0 - h - 2, hl + 2, z0 + h + 2, kGray + 1);
  box(-hl, z0 - h, hl, z0 + h - c.hs, c.p.s.color);
  if (c.hs > 0) box(-hl, z0 + h - c.hs, hl, z0 + h, kCyan - 9);
  for (int sgn : {-1, 1}) {
    if (c.pmt == 10) {
      const double xg = hl + 2, xe = hl + 116.7;  // guide face, PMT equator
      box(std::min(sgn * xg, sgn * xe), z0 - 140, std::max(sgn * xg, sgn * xe), z0 + 140, kCyan - 10);
      auto *pl = new TPolyLine();
      int k = 0;
      for (double z = 96.7; z >= -142.0; z -= 2.0) pl->SetPoint(k++, sgn * (xe - z), z0 + R7081Rho(z));
      for (double z = -142.0; z <= 96.7; z += 2.0) pl->SetPoint(k++, sgn * (xe - z), z0 - R7081Rho(z));
      pl->SetFillColor(kGray + 2);
      pl->Draw("f");
    } else {
      double a = sgn * (hl + 9), b = sgn * (hl + 145);
      box(std::min(a, b), z0 - 66.5, std::max(a, b), z0 + 66.5, kGray + 2);
      a = sgn * (hl + 145), b = sgn * (hl + 365);
      box(std::min(a, b), z0 - 29.5, std::max(a, b), z0 + 29.5, kGray + 2);
    }
  }
  TLatex l;
  l.SetTextAlign(22);
  l.SetTextSize(0.066);
  l.SetTextColor(kWhite);
  l.SetTextFont(62);
  l.DrawLatex(0, z0 - c.hs / 2, Form("%d #times %d #times %d mm, %.1f L", c.p.w, c.p.w, c.length, c.p.volume_l));
}

void CompareDesigns(std::vector<Candidate> &cs, const std::string &out_dir, const std::string &out_stem,
                    const std::string &title,
                    const std::string &optics_note = "R = 0.50, 10000 ph/MeV, PMT corr. 1.155/0.866") {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  gStyle->SetTitleSize(0.05, "XY");
  gE1AllEvents = true;
  const int colors[] = {kAzure + 2, kRed + 1, kGreen + 3};
  const int markers[] = {20, 21, 22};

  std::vector<double> e1n, csn;
  for (size_t i = 0; i < cs.size(); ++i) {
    auto &c = cs[i];
    c.p.s.color = colors[i];
    c.p.s.marker = markers[i];
    c.p.s.e1 = Read(c.prefix + "_e1mev.root", 0.0);
    c.p.s.cs = Read(c.prefix + "_cs137_top.root", 0.0);
    for (auto &e : c.p.s.e1) e1n.push_back(e.n);
    for (auto &e : c.p.s.cs)
      if (e.n > 0) csn.push_back(e.n);
  }
  // Common histogram ranges, so the spectra share binning.  The Cs-137 edge
  // finder depends on the binning, so it keeps each design's own range (as in
  // the scans); otherwise a 10-inch design coarsens the 5-inch edge.
  for (auto &c : cs) {
    std::vector<double> own;
    for (auto &e : c.p.s.cs)
      if (e.n > 0) own.push_back(e.n);
    gE1Max = 1.15 * Quantile(e1n, 0.98);
    gCsMax = 1.3 * Quantile(own, 0.995);
    Analyse(c);
    const double cs_edge = c.p.s.cs_edge;
    gCsMax = 1.3 * Quantile(csn, 0.995);
    Analyse(c);
    c.p.s.cs_edge = cs_edge;
  }
  double xmax = 0;
  for (auto &c : cs) xmax = std::max(xmax, c.length / 2.0 + 60);
  auto ny = [&](size_t i) { return 0.80 - 0.06 * i; };  // NDC y of the i-th label
  const double note_y = ny(cs.size());

  TCanvas cv("c", "", 2100, 1450);
  cv.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.925, 1, 1);
  TPad body("body", "", 0, 0.235, 1, 0.925);
  TPad sketch("sketch", "", 0, 0, 0.36, 0.235);
  TPad table("table", "", 0.36, 0, 1, 0.235);
  for (auto *p : {&header, &body, &sketch, &table}) p->Draw();

  header.cd();
  TLatex t;
  t.SetNDC();
  t.SetTextFont(62);
  t.SetTextSize(0.42);
  t.DrawLatex(0.01, 0.52, title.c_str());
  t.SetTextFont(42);
  t.SetTextSize(0.215);
  t.SetTextColor(kGray + 2);
  std::string fills;
  for (auto &c : cs) fills += Form("%s%s: %s", fills.empty() ? "" : ", ", c.p.s.label.c_str(),
                                   c.hs > 0 ? Form("%.1f mm air layer", c.hs) : "full");
  t.DrawLatex(0.01, 0.13,
              Form("Fill: %s; %s; %zu uniform 1 MeV e^{-} (all events) + %zu Cs-137 each.", fills.c_str(),
                   optics_note.c_str(), cs[0].p.s.e1.size(), cs[0].p.s.cs.size()));

  body.cd();
  body.Divide(3, 2, 0.004, 0.006);
  auto setup = [&body](int pad) {
    auto *p = body.cd(pad);
    p->SetMargin(0.14, 0.04, 0.14, 0.10);
    p->SetGrid();
    return p;
  };
  auto style = [](TGraphErrors *g, const Candidate &c) {
    g->SetLineColor(c.p.s.color);
    g->SetMarkerColor(c.p.s.color);
    g->SetMarkerStyle(c.p.s.marker);
    g->SetMarkerSize(1.0);
    g->SetLineWidth(2);
  };
  auto note = [](double x, double y, int color, const char *s, double size = 0.042) {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(size);
    l.SetTextColor(color);
    l.DrawLatex(x, y, s);
  };
  auto pmt_lines = [&](double ylo, double yhi) {
    for (auto &c : cs)
      for (int sgn : {-1, 1}) {
        auto *ln = new TLine(sgn * c.length / 2.0, ylo, sgn * c.length / 2.0, yhi);
        ln->SetLineColor(c.p.s.color);
        ln->SetLineStyle(2);
        ln->Draw();
      }
  };
  auto spectra = [&](std::vector<TH1D *> hs, const char *axes) {
    double ymax = 0;
    for (size_t i = 0; i < hs.size(); ++i) {
      hs[i]->SetLineColor(cs[i].p.s.color);
      hs[i]->SetLineWidth(3);
      ymax = std::max(ymax, hs[i]->GetMaximum());
    }
    hs[0]->SetMaximum((1.15 + 0.08 * cs.size()) * ymax);
    hs[0]->SetTitle(axes);
    hs[0]->Draw("hist");
    for (size_t i = 1; i < hs.size(); ++i) hs[i]->Draw("hist same");
  };
  auto ymax_of = [&](auto get) {
    double y = 0;
    for (auto &c : cs) {
      TGraph *g = get(c);
      for (int i = 0; i < g->GetN(); ++i) y = std::max(y, g->GetPointY(i));
    }
    return y;
  };

  // (a) raw 1 MeV spectra
  setup(1)->SetGridy(0);
  std::vector<TH1D *> h;
  for (auto &c : cs) {
    c.p.s.h_e1->Scale(1.0 / c.p.s.h_e1->Integral(0, c.p.s.h_e1->GetNbinsX() + 1));
    h.push_back(c.p.s.h_e1);
  }
  spectra(h, Form(";Total NPE (both PMTs);Fraction of events / %.2g PE", cs[0].p.s.h_e1->GetBinWidth(1)));
  PanelTitle("(a) 1 MeV e^{-}, uniform: raw NPE");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.40, ny(i), cs[i].p.s.color, Form("%s: mean %.1f PE", cs[i].tag.c_str(), cs[i].p.s.e1_mean));

  // (b) position-corrected spectra
  setup(2)->SetGridy(0);
  h.clear();
  for (auto &c : cs) h.push_back(c.h_corr);
  spectra(h, ";NPE / M(x_{rec})  (median = 1);Fraction of events / 0.025");
  PanelTitle("(b) After x correction from the PMT asymmetry");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.53, ny(i), cs[i].p.s.color,
         Form("%s: #sigma_{68}/med = %.1f%%", cs[i].p.s.label.c_str(), 100 * cs[i].p.res_corr));
  note(0.53, note_y - 0.01, kGray + 2, "M(x) = mean NPE vs x_{rec}", 0.036);
  note(0.53, note_y - 0.06, kGray + 2, "(even events, applied to odd)", 0.036);

  // (c) light yield along x
  setup(3);
  {
    double y = 1.3 * ymax_of([](Candidate &c) -> TGraph * { return c.p.s.g_x; });
    gPad->DrawFrame(-xmax, 0, xmax, y)->SetTitle(";Vertex x along long axis [mm];Mean total NPE");
    pmt_lines(0, y);
  }
  for (auto &c : cs) {
    style(c.p.s.g_x, c);
    c.p.s.g_x->Draw("PL");
  }
  PanelTitle("(c) Light yield along the long axis");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.30, ny(i), cs[i].p.s.color, Form("%s: end/centre = %.2f", cs[i].tag.c_str(), cs[i].p.s.end_center));
  note(0.30, note_y, kGray + 2, "dashed: Gd-LS end faces (PMT windows)", 0.036);

  // (d) resolution at fixed true x
  setup(4);
  {
    // The outermost 40 mm slices (ports and PMT faces) reach ~100% and are left off scale.
    const double y = 4.0 * cs[0].g_res->GetPointY(kNx / 2);
    gPad->DrawFrame(-xmax, 0, xmax, y)
        ->SetTitle(";Vertex x along long axis [mm];#sigma_{68} / median of NPE in x slice  [%]");
    pmt_lines(0, y);
  }
  for (auto &c : cs) {
    style(c.g_res, c);
    c.g_res->Draw("PL");
  }
  PanelTitle("(d) Energy resolution at fixed position");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.18, ny(i), cs[i].p.s.color,
         Form("%s: centre |x|<40 mm = %.1f%%", cs[i].tag.c_str(), 100 * cs[i].p.s.sigc / cs[i].p.s.muc));
  note(0.18, note_y, kGray + 2, "end slices (~100%) off scale", 0.036);

  // (e) position resolution
  setup(5);
  std::vector<TGraphErrors *> sx;
  double symax = 0;
  for (auto &c : cs) {
    auto *g = new TGraphErrors();
    for (int i = 0; i < c.p.s.g_sx->GetN(); ++i)
      if (std::abs(c.p.s.g_sx->GetPointX(i)) < 0.4 * c.length) {
        int k = g->GetN();
        g->SetPoint(k, c.p.s.g_sx->GetPointX(i), c.p.s.g_sx->GetPointY(i));
        g->SetPointError(k, 0, c.p.s.g_sx->GetErrorY(i));
        symax = std::max(symax, c.p.s.g_sx->GetPointY(i));
      }
    style(g, c);
    sx.push_back(g);
  }
  gPad->DrawFrame(-xmax, 0, xmax, (1.6 + 0.15 * cs.size()) * symax)
      ->SetTitle(";True vertex x [mm];#sigma_{x} (68% half-width)  [mm]");
  pmt_lines(0, (1.6 + 0.15 * cs.size()) * symax);
  for (auto *g : sx) g->Draw("PL");
  PanelTitle("(e) Long-axis position resolution");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.18, ny(i), cs[i].p.s.color,
         Form("%s: #sigma_{x}(|x|<0.4 L) = %.1f mm", cs[i].tag.c_str(), cs[i].p.s.sx_mean));

  // (f) Cs-137
  setup(6)->SetGridy(0);
  h.clear();
  for (auto &c : cs) {
    c.p.s.h_cs->Scale(1.0 / c.p.s.h_cs->Integral());
    h.push_back(c.p.s.h_cs);
  }
  spectra(h, Form(";Total NPE (both PMTs);Fraction of NPE>0 events / %.2g PE", cs[0].p.s.h_cs->GetBinWidth(1)));
  for (auto &c : cs) {
    auto *ln = new TLine(c.p.s.cs_edge, 0, c.p.s.cs_edge, 0.8 * cs[0].p.s.h_cs->GetMaximum());
    ln->SetLineColor(c.p.s.color);
    ln->SetLineStyle(2);
    ln->SetLineWidth(2);
    ln->Draw();
  }
  PanelTitle("(f) Cs-137 662 keV #gamma on top surface (x=0)");
  for (size_t i = 0; i < cs.size(); ++i)
    note(0.45, ny(i), cs[i].p.s.color, Form("%s: edge_{1/2} = %.1f PE", cs[i].tag.c_str(), cs[i].p.s.cs_edge));

  // Side views to scale
  sketch.cd();
  {
    double xr = 0, total = 0;
    for (auto &c : cs) {
      xr = std::max(xr, BackReach(c) + 20);
      total += 2 * SlotHalf(c) + 40;
    }
    const double aspect = (0.235 * 1450) / (0.36 * 2100);
    const double yr = std::max(xr * aspect, total / 2 + 60);
    xr = yr / aspect;
    sketch.Range(-xr, -yr, xr, yr);
    double z = yr - 70;
    for (auto &c : cs) {
      z -= SlotHalf(c) + 10;
      DrawSideView(c, z);
      z -= SlotHalf(c) + 30;
    }
    TLatex l;
    l.SetTextSize(0.07);
    l.SetTextColor(kGray + 2);
    l.DrawLatex(-xr + 20, yr - 50, "Side view to scale (cyan: air layer / acrylic guide)");
  }

  // Summary table
  table.cd();
  struct Row {
    const char *name, *fmt;
    std::function<double(const Candidate &)> f;
    bool lower_better;
  };
  std::vector<Row> rows = {
      {"Gd-LS volume [L]", "%.1f", [](const Candidate &c) { return c.p.volume_l; }, false},
      {"1 MeV e^{-} mean NPE [PE]", "%.1f", [](const Candidate &c) { return c.p.s.e1_mean; }, false},
      {"Resolution, x-corr. [%]", "%.1f", [](const Candidate &c) { return 100 * c.p.res_corr; }, true},
      {"Resolution, |x|<40 mm [%]", "%.1f", [](const Candidate &c) { return 100 * c.p.s.sigc / c.p.s.muc; },
       true},
      {"#sigma_{x}, |x| < 0.4 L [mm]", "%.1f", [](const Candidate &c) { return c.p.s.sx_mean; }, true},
      {"NPE end / centre", "%.2f", [](const Candidate &c) { return c.p.s.end_center; }, true},
      {"Cs-137 edge_{1/2} [PE]", "%.1f", [](const Candidate &c) { return c.p.s.cs_edge; }, false},
      {"e^{-} fully contained [%]", "%.1f", [](const Candidate &c) { return 100 * c.p.s.contained; }, false},
  };
  TLatex tt;
  tt.SetNDC();
  const size_t n = cs.size();
  tt.SetTextSize(n > 2 ? 0.072 : 0.08);
  const double cols[2] = {0.01, 0.505};
  const double c0 = n > 2 ? 0.205 : 0.24, dc = n > 2 ? 0.068 : 0.08;
  for (int blk = 0; blk < 2; ++blk) {
    double x = cols[blk];
    tt.SetTextFont(62);
    for (size_t i = 0; i < n; ++i) {
      tt.SetTextColor(cs[i].p.s.color);
      tt.DrawLatex(x + c0 + dc * i, 0.86, cs[i].p.s.label.c_str());
    }
    tt.SetTextColor(kGray + 2);
    tt.DrawLatex(x + c0 + dc * n + 0.02, 0.86, n > 2 ? "last/1st" : "ratio");
  }
  for (size_t r = 0; r < rows.size(); ++r) {
    double x = cols[r / 4];
    double y = 0.67 - (r % 4) * 0.19;
    tt.SetTextFont(42);
    tt.SetTextColor(kBlack);
    tt.DrawLatex(x, y, rows[r].name);
    for (size_t i = 0; i < n; ++i) {
      tt.SetTextColor(cs[i].p.s.color);
      tt.DrawLatex(x + c0 + dc * i, y, Form(rows[r].fmt, rows[r].f(cs[i])));
    }
    const double a = rows[r].f(cs[0]), b = rows[r].f(cs[n - 1]);
    tt.SetTextColor((rows[r].lower_better ? b < a : b > a) ? kGreen + 3 : kRed + 1);
    tt.DrawLatex(x + c0 + dc * n + 0.02, y, Form("#times%.2f", b / a));
  }

  cv.SaveAs((out_dir + "/" + out_stem + ".png").c_str());
  cv.SaveAs((out_dir + "/" + out_stem + ".pdf").c_str());

  std::ofstream js(out_dir + "/" + out_stem + ".json");
  js << "{\n  \"selection\": \"all_events\",\n  \"designs\": [\n";
  for (size_t i = 0; i < n; ++i) {
    auto &c = cs[i];
    auto &p = c.p;
    js << "    {\"label\": \"" << p.s.label << "\", \"input\": \"" << c.prefix << "\", \"pmt_inch\": " << c.pmt
       << ", \"length_mm\": " << c.length << ", \"width_mm\": " << p.w << ", \"headspace_mm\": " << c.hs
       << ", \"gdls_volume_l\": " << p.volume_l << ", \"contained_fraction\": " << p.s.contained
       << ", \"npe_mean\": " << p.s.e1_mean << ", \"res_x_corrected\": " << p.res_corr
       << ", \"res_center\": " << p.s.sigc / p.s.muc << ", \"x_resolution_abs_x_lt_0p4L_mm\": " << p.s.sx_mean
       << ", \"end_over_center\": " << p.s.end_center << ", \"cs137_edge_half_npe\": " << p.s.cs_edge << "}"
       << (i + 1 < n ? ",\n" : "\n");
  }
  js << "  ]\n}\n";
  for (auto &r : rows) {
    printf("%-34s", r.name);
    for (auto &c : cs) printf(" %8.2f", r.f(c));
    printf("\n");
  }
}

}  // namespace

void compare_designs(const char *spec, const char *out_dir, const char *out_stem, const char *title,
                     const char *optics_note = "R = 0.50, 10000 ph/MeV, PMT corr. 1.155/0.866") {
  std::vector<Candidate> cs;
  std::stringstream ss(spec);
  std::string item;
  while (std::getline(ss, item, ';')) {
    std::vector<std::string> f;
    std::stringstream is(item);
    std::string tok;
    while (std::getline(is, tok, '|')) f.push_back(tok);
    if (f.size() != 6) throw std::runtime_error("bad design spec: " + item);
    const int w = std::stoi(f[1]), length = std::stoi(f[2]), pmt = std::stoi(f[4]);
    const std::string name = f[0].substr(f[0].find_last_of('/') + 1);
    Candidate c{ScanPoint{w, Shape{name, f[5], 1, 20, 0.0, w / 2.0}}, length, std::stod(f[3]), pmt, f[0],
                Form("%s %d #times %d", f[5].c_str(), length, w)};
    cs.push_back(std::move(c));
  }
  CompareDesigns(cs, out_dir, out_stem, title, optics_note);
}

void compare_optimum(const char *result_dir, const char *cur_name = "box170_hs12", int cur_w = 170,
                     int cur_l = 1000, const char *opt_name = "box200_L800_hs12", int opt_w = 200, int opt_l = 800,
                     const char *out_stem = "optimum_vs_current") {
  const std::string dir = result_dir;
  const double hs = 2.0e6 / (170.0 * 1000.0);
  compare_designs(Form("%s/%s|%d|%d|%.10g|5|Current;%s/%s|%d|%d|%.10g|5|Optimum", result_dir, cur_name, cur_w, cur_l,
                       hs, result_dir, opt_name, opt_w, opt_l, hs),
                  result_dir, out_stem,
                  Form("MD box: current %d #times %d mm vs best of the length #times width grid (%d #times %d mm)",
                       cur_l, cur_w, opt_l, opt_w));
}
