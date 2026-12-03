// Length x width grid of the MD box (W x W x L mm Gd-LS).
// Inputs box{W}[_L{L}]{suffix}_{e1mev,cs137_top}.root (no _L tag for L=1000)
//   -> {out_stem}.{png,pdf,json}
// suffix "_hs12": constant 11.7647 mm air headspace (= 2 L at 170 x 1000 mm);
// suffix containing "_p10": 10-inch R7081 end caps (make_macros.py --pmt 10).
// Same per-point metrics as scan_box_widths.C; the x slices scale with L
// (kXmax = L/2: transverse |x| < 0.6 L/2, sigma_x over |x| < 0.8 L/2).
#include "scan_box_widths.C"

#include <sstream>

namespace {

std::vector<int> ParseList(const char *s) {
  std::vector<int> v;
  std::stringstream ss(s);
  std::string tok;
  while (std::getline(ss, tok, ',')) v.push_back(std::stoi(tok));
  return v;
}

struct GridPoint {
  int length;
  ScanPoint p;
};

}  // namespace

void scan_box_grid(const char *result_dir, const char *widths = "170,200,230,260,290",
                   const char *lengths = "600,800,1000,1200,1400", const char *suffix = "_hs12",
                   const char *fill_note = "11.8 mm air headspace (= 2 L underfill of the 170 x 1000 box)",
                   const char *out_stem = "grid_scan",
                   const char *pmt_note = "143 mm apertures and one H6527 per end",
                   const char *optics_note = "paper-tuned optics (R = 0.50, 10000 ph/MeV, PMT corr. 1.155/0.866)") {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  gE1AllEvents = true;
  const std::string dir = result_dir;
  const auto ws = ParseList(widths), ls = ParseList(lengths);
  const std::string sfx = suffix;
  const double hs = sfx.find("_hs12") != std::string::npos ? 2.0e6 / (170.0 * 1000.0) : 0.0;
  const bool p10 = sfx.find("_p10") != std::string::npos;

  std::vector<GridPoint> pts;
  for (int length : ls)
    for (int w : ws) {
      std::string name = Form("box%d", w);
      if (length != 1000) name += Form("_L%d", length);
      name += suffix;
      GridPoint gp{length, ScanPoint{w, Shape{name, Form("%d", w), 1, 20, 0.0, w / 2.0}}};
      auto &p = gp.p;
      p.volume_l = GdlsVolume(w, length, hs, p10 ? Aperture10(w, hs) : 71.5);
      kXmax = length / 2.0;
      p.s.e1 = Read(dir + "/" + name + "_e1mev.root", 0.0);
      p.s.cs = Read(dir + "/" + name + "_cs137_top.root", 0.0);
      std::vector<double> e1n, csn;
      for (auto &e : p.s.e1) e1n.push_back(e.n);
      for (auto &e : p.s.cs)
        if (e.n > 0) csn.push_back(e.n);
      gE1Max = 1.15 * Quantile(e1n, 0.98);
      gCsMax = 1.3 * Quantile(csn, 0.995);
      gRmax = 10.0 * std::ceil(w / 2.0 * std::sqrt(2.0) / 10.0);
      Analyze(p.s);
      CorrectedResolution(p);
      printf("L=%4d W=%3d  V %5.1f L  mean %6.1f PE  centre %5.1f PE  res corr %5.1f%% centre %5.1f%%  "
             "sx %5.1f mm  end/c %4.2f  Cs %5.1f PE\n",
             length, w, p.volume_l, p.s.e1_mean, p.s.muc, 100 * p.res_corr, 100 * p.s.sigc / p.s.muc, p.s.sx_mean,
             p.s.end_center, p.s.cs_edge);
      pts.push_back(std::move(gp));
    }

  const int colors[] = {kViolet + 1, kAzure + 2, kTeal + 3, kOrange + 7, kRed + 1, kGray + 2};
  const int markers[] = {20, 21, 22, 23, 33, 34};
  // One curve per length; x from fx, y from fy.
  auto curves = [&](double (*fx)(const ScanPoint &), double (*fy)(const ScanPoint &)) {
    std::vector<TGraph *> out;
    for (size_t k = 0; k < ls.size(); ++k) {
      auto *g = new TGraph();
      for (auto &gp : pts)
        if (gp.length == ls[k]) g->SetPoint(g->GetN(), fx(gp.p), fy(gp.p));
      g->SetLineColor(colors[k % 6]);
      g->SetMarkerColor(colors[k % 6]);
      g->SetMarkerStyle(markers[k % 6]);
      g->SetMarkerSize(1.4);
      g->SetLineWidth(3);
      out.push_back(g);
    }
    return out;
  };
  auto byW = [](const ScanPoint &p) { return double(p.w); };

  TCanvas c("c", "", 2100, 1300);
  c.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.93, 1, 1);
  TPad body("body", "", 0, 0, 1, 0.93);
  header.Draw();
  body.Draw();
  header.cd();
  TLatex t;
  t.SetNDC();
  t.SetTextSize(0.42);
  t.DrawLatex(0.01, 0.52, Form("MD box length #times width scan (%s)", fill_note));
  t.SetTextSize(0.27);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12,
              Form("W #times W #times L Gd-LS; %s; %s; %zu e^{-} (1 MeV, uniform, all events) + Cs-137 top source "
                   "per point.",
                   optics_note, pmt_note, pts.front().p.s.e1.size()));
  body.cd();
  body.Divide(3, 2, 0.006, 0.01);

  auto label = [&](const char *s) {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.13, 0.93, s);
  };
  auto draw = [&](int pad, const char *title, const char *ytitle, std::vector<TGraph *> gs, bool zero,
                  bool legend, const char *xtitle = nullptr) {
    body.cd(pad);
    gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
    double lo, hi;
    Range(gs, lo, hi, 0.15);
    if (zero) lo = 0;
    double xlo = 1e30, xhi = -1e30;
    for (auto *g : gs)
      for (int i = 0; i < g->GetN(); ++i) {
        xlo = std::min(xlo, g->GetPointX(i));
        xhi = std::max(xhi, g->GetPointX(i));
      }
    double dx = 0.05 * (xhi - xlo);
    auto *h = gPad->DrawFrame(xlo - dx, lo, xhi + dx, hi + (legend ? 0.35 * (hi - lo) : 0));
    h->GetXaxis()->SetTitle(xtitle ? xtitle : "Gd-LS width W  [mm]");
    h->GetYaxis()->SetTitle(ytitle);
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.052);
    h->GetYaxis()->SetTitleOffset(1.05);
    gPad->SetGrid();
    for (auto *g : gs) g->Draw("LP");
    if (legend) {
      auto *lg = new TLegend(0.17, 0.70, 0.95, 0.88);
      lg->SetNColumns(3);
      lg->SetBorderSize(0);
      lg->SetFillStyle(0);
      lg->SetTextSize(0.045);
      for (size_t k = 0; k < ls.size(); ++k) lg->AddEntry(gs[k], Form("L = %d", ls[k]), "lp");
      lg->Draw();
    }
    label(title);
  };

  draw(1, "(a) Light yield, 1 MeV e^{-}", "mean NPE, whole volume  [PE]",
       curves(byW, [](const ScanPoint &p) { return p.s.e1_mean; }), true, true);
  draw(2, "(b) Energy resolution, whole volume", "#sigma_{68}/median after x correction  [%]",
       curves(byW, [](const ScanPoint &p) { return 100 * p.res_corr; }), false, true);
  draw(3, "(c) Energy resolution, centre |x|<40 mm", "#sigma_{68} / median  [%]",
       curves(byW, [](const ScanPoint &p) { return 100 * p.s.sigc / p.s.muc; }), false, true);
  draw(4, "(d) Position resolution", "#sigma_{x}, |x| < 0.4 L  [mm]",
       curves(byW, [](const ScanPoint &p) { return p.s.sx_mean; }), false, true);
  draw(5, "(e) Long-axis non-uniformity (1 = flat)", "NPE(ends) / NPE(centre)",
       curves(byW, [](const ScanPoint &p) { return p.s.end_center; }), false, true);
  draw(6, "(f) Resolution vs target volume", "#sigma_{68}/median after x correction  [%]",
       curves([](const ScanPoint &p) { return p.volume_l; }, [](const ScanPoint &p) { return 100 * p.res_corr; }),
       false, true, Form("Gd-LS volume  [L]   (points: W = %d ... %d mm)", ws.front(), ws.back()));

  c.SaveAs((dir + "/" + out_stem + ".png").c_str());
  c.SaveAs((dir + "/" + out_stem + ".pdf").c_str());

  std::ofstream js(dir + "/" + out_stem + ".json");
  js << "{\n  \"selection\": \"all_events\",\n  \"fill\": \"" << fill_note << "\",\n  \"headspace_mm\": " << hs
     << ",\n  \"points\": [\n";
  for (size_t i = 0; i < pts.size(); ++i) {
    auto &gp = pts[i];
    auto &p = gp.p;
    js << "    {\"length_mm\": " << gp.length << ", \"width_mm\": " << p.w << ", \"gdls_volume_l\": " << p.volume_l
       << ", \"contained_fraction\": " << p.s.contained << ", \"npe_mean\": " << p.s.e1_mean
       << ", \"npe_median_center\": " << p.s.muc << ", \"res_x_corrected\": " << p.res_corr
       << ", \"res_center\": " << p.s.sigc / p.s.muc << ", \"res_raw\": " << p.s.sig / p.s.mu
       << ", \"x_resolution_abs_x_lt_0p4L_mm\": " << p.s.sx_mean << ", \"end_over_center\": " << p.s.end_center
       << ", \"transverse_nonuniformity_rms\": " << p.s.nonunif_r << ", \"cs137_edge_half_npe\": " << p.s.cs_edge
       << "}" << (i + 1 < pts.size() ? ",\n" : "\n");
  }
  js << "  ]\n}\n";
}
