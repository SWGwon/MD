// Optical performance versus PTFE border reflectivity for a few designs.
//   root -l -b -q 'plot_reflectivity.C+("spec", "out_stem", "R_list")'
// spec: "label|W|L|R=0.50 prefix|reflectivity-scan prefix;..."; files are
//   {prefix}_e1mev.root / _cs137_top.root, the scan prefix gets "_rXXX"
//   appended for every R in R_list except 0.50 (e.g. ".../box170_hs12" ->
//   ".../box170_hs12_r095").
// Same per-point metrics as scan_box_grid.C (all 1 MeV events, x slices
// scaling with L).
// -> out_stem.{png,pdf,json}
#include "scan_box_widths.C"

#include <sstream>

void plot_reflectivity(const char *spec, const char *out_stem, const char *r_list = "0.50,0.70,0.90,0.95,0.98") {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  gE1AllEvents = true;
  auto split = [](const std::string &s, char c) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, c)) v.push_back(t);
    return v;
  };
  std::vector<double> rs;
  for (auto &t : split(r_list, ',')) rs.push_back(std::stod(t));

  struct Design {
    std::string label;
    std::vector<ScanPoint> pts;  // one per R
  };
  std::vector<Design> ds;
  for (auto &item : split(spec, ';')) {
    auto f = split(item, '|');
    if (f.size() != 5) throw std::runtime_error("bad spec: " + item);
    Design d{f[0], {}};
    const int w = std::stoi(f[1]), length = std::stoi(f[2]);
    for (double r : rs) {
      const std::string prefix =
          std::abs(r - 0.5) < 1e-6 ? f[3] : f[4] + Form("_r%03d", int(std::lround(100 * r)));
      ScanPoint p{w, Shape{prefix.substr(prefix.rfind('/') + 1), f[0], 1, 20, 0.0, w / 2.0}};
      kXmax = length / 2.0;
      p.s.e1 = Read(prefix + "_e1mev.root", 0.0);
      p.s.cs = Read(prefix + "_cs137_top.root", 0.0);
      std::vector<double> e1n, csn;
      for (auto &e : p.s.e1) e1n.push_back(e.n);
      for (auto &e : p.s.cs)
        if (e.n > 0) csn.push_back(e.n);
      gE1Max = 1.15 * Quantile(e1n, 0.98);
      gCsMax = 1.3 * Quantile(csn, 0.995);
      gRmax = 10.0 * std::ceil(w / 2.0 * std::sqrt(2.0) / 10.0);
      Analyze(p.s);
      CorrectedResolution(p);
      printf("%-28s R=%.2f  mean %6.1f PE  res corr %5.1f%%  centre %5.1f%%  sx %5.1f mm  end/c %4.2f  Cs %5.1f PE\n",
             d.label.c_str(), r, p.s.e1_mean, 100 * p.res_corr, 100 * p.s.sigc / p.s.muc, p.s.sx_mean,
             p.s.end_center, p.s.cs_edge);
      d.pts.push_back(std::move(p));
    }
    ds.push_back(std::move(d));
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
  t.DrawLatex(0.01, 0.52, "Optical performance versus PTFE reflectivity at the optimum sizes");
  t.SetTextFont(42);
  t.SetTextSize(0.24);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12,
              Form("Flat R on every Gd-LS/vessel border (ground GLISUR, as the paper-tuned R = 0.50); 10000 ph/MeV, "
                   "PMT corr. 1.155/0.866; %zu uniform 1 MeV e^{-} + Cs-137 per point.",
                   ds.front().pts.front().s.e1.size()));
  body.cd();
  body.Divide(3, 2, 0.006, 0.01);

  const int colors[] = {kAzure + 2, kRed + 1, kGreen + 3, kOrange + 7};
  const int markers[] = {20, 21, 22, 23};
  auto panel = [&](int pad, const char *title, const char *yt, double (*fy)(const ScanPoint &), bool zero) {
    body.cd(pad);
    gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
    gPad->SetGrid();
    double lo = 1e30, hi = -1e30;
    for (auto &d : ds)
      for (auto &p : d.pts) {
        lo = std::min(lo, fy(p));
        hi = std::max(hi, fy(p));
      }
    if (zero) lo = 0;
    const double dy = hi - lo;
    auto *h = gPad->DrawFrame(0.45, lo - (zero ? 0 : 0.1 * dy), 1.0, hi + 0.42 * dy);
    h->GetXaxis()->SetTitle("PTFE reflectivity R");
    h->GetYaxis()->SetTitle(yt);
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.052);
    h->GetYaxis()->SetTitleOffset(1.1);
    auto *lg = new TLegend(0.16, 0.70, 0.95, 0.88);
    lg->SetBorderSize(0);
    lg->SetFillStyle(0);
    lg->SetTextSize(0.040);
    for (size_t k = 0; k < ds.size(); ++k) {
      auto *g = new TGraph();
      for (size_t i = 0; i < rs.size(); ++i) g->SetPoint(i, rs[i], fy(ds[k].pts[i]));
      g->SetLineColor(colors[k % 4]);
      g->SetMarkerColor(colors[k % 4]);
      g->SetMarkerStyle(markers[k % 4]);
      g->SetMarkerSize(1.5);
      g->SetLineWidth(3);
      g->Draw("LP");
      lg->AddEntry(g, ds[k].label.c_str(), "lp");
    }
    lg->Draw();
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.13, 0.93, title);
  };
  panel(1, "(a) Light yield, 1 MeV e^{-}", "mean NPE  [PE]", [](const ScanPoint &p) { return p.s.e1_mean; }, true);
  panel(2, "(b) Resolution, whole volume", "#sigma_{68}/median after x corr.  [%]",
        [](const ScanPoint &p) { return 100 * p.res_corr; }, false);
  panel(3, "(c) Resolution, centre |x| < 40 mm", "#sigma_{68}/median  [%]",
        [](const ScanPoint &p) { return 100 * p.s.sigc / p.s.muc; }, false);
  panel(4, "(d) Position resolution", "#sigma_{x}, |x| < 0.4 L  [mm]", [](const ScanPoint &p) { return p.s.sx_mean; },
        false);
  panel(5, "(e) Long-axis non-uniformity (1 = flat)", "NPE(ends) / NPE(centre)",
        [](const ScanPoint &p) { return p.s.end_center; }, false);
  panel(6, "(f) Cs-137 Compton edge", "edge_{1/2}  [PE]", [](const ScanPoint &p) { return p.s.cs_edge; }, true);

  c.SaveAs(Form("%s.png", out_stem));
  c.SaveAs(Form("%s.pdf", out_stem));
  std::ofstream js(Form("%s.json", out_stem));
  js << "{\n  \"points\": [\n";
  bool first = true;
  for (auto &d : ds)
    for (size_t i = 0; i < rs.size(); ++i) {
      auto &p = d.pts[i];
      js << (first ? "" : ",\n") << "    {\"design\": \"" << d.label << "\", \"reflectivity\": " << rs[i]
         << ", \"npe_mean\": " << p.s.e1_mean << ", \"res_x_corrected\": " << p.res_corr
         << ", \"res_center\": " << p.s.sigc / p.s.muc << ", \"x_resolution_mm\": " << p.s.sx_mean
         << ", \"end_over_center\": " << p.s.end_center << ", \"cs137_edge_half_npe\": " << p.s.cs_edge << "}";
      first = false;
    }
  js << "\n  ]\n}\n";
}
