// Transverse-width scan of the MD box (W x W x 1000 mm Gd-LS).
// Inputs box{W}{suffix}_{e1mev,cs137_top}.root -> {out_stem}.{png,pdf,json}
//   suffix ""   full fill
//   suffix "_2L" exactly 2 L less Gd-LS (air headspace 2e6 / (W * 1000) mm)
//
// Per-size metrics come from Analyze() of ../cylinder_shape_comparison (all
// generated 1 MeV e- events).  In addition, a position-corrected energy
// resolution is computed: x is reconstructed from the PMT charge asymmetry,
// the mean NPE versus reconstructed x is calibrated on even events, and odd
// events are divided by it.  That is the whole-volume resolution a two-PMT
// module reaches after its own position correction.
#include "../cylinder_shape_comparison/compare_shapes.C"

namespace {

struct ScanPoint {
  int w;
  Shape s;
  double volume_l = 0;  // Gd-LS volume including both 2 mm ports [L]
  double res_corr = 0;  // sigma68/median of NPE / M(x_rec), whole volume
  double res_geo = 0;   // sigma68/median of sqrt(N0*N1), whole volume
};

// Linear interpolation of y(x) over increasing bin centres, clamped at the ends.
double Interp(const std::vector<double> &xs, const std::vector<double> &ys, double x) {
  if (x <= xs.front()) return ys.front();
  for (size_t i = 1; i < xs.size(); ++i)
    if (x <= xs[i]) return ys[i - 1] + (x - xs[i - 1]) * (ys[i] - ys[i - 1]) / (xs[i] - xs[i - 1]);
  return ys.back();
}

// `corrected` (optional) receives NPE / M(x_rec) of the odd events.
void CorrectedResolution(ScanPoint &p, std::vector<double> *corrected = nullptr) {
  std::vector<Event> ev;
  for (auto &e : p.s.e1)
    if (SelectedE1(e.edep) && e.n0 > 0 && e.n1 > 0) ev.push_back(e);
  auto asym = [](const Event &e) { return double(e.n0 - e.n1) / (e.n0 + e.n1); };

  // A(x) table on even events over its monotonic range (as in Analyze()).
  std::vector<std::vector<double>> cal(kNx);
  for (auto &e : ev)
    if (e.evid % 2 == 0) cal[XBin(e.x)].push_back(asym(e));
  int lo = kNx / 2, hi = kNx / 2;
  while (lo > 0 && Mean(cal[lo - 1]) < Mean(cal[lo])) --lo;
  while (hi < kNx - 1 && Mean(cal[hi + 1]) > Mean(cal[hi])) ++hi;
  std::vector<double> ax, xx;
  for (int i = lo; i <= hi; ++i) {
    ax.push_back(Mean(cal[i]));
    xx.push_back(XCenter(i));
  }
  auto reco = [&](double a) { return std::clamp(Interp(ax, xx, a), -kXmax, kXmax); };

  // Mean NPE versus reconstructed x, calibrated on even events.
  std::vector<std::vector<double>> m(kNx);
  for (auto &e : ev)
    if (e.evid % 2 == 0) m[XBin(reco(asym(e)))].push_back(e.n);
  std::vector<double> mx, my;
  for (int i = 0; i < kNx; ++i)
    if (m[i].size() > 20) {
      mx.push_back(XCenter(i));
      my.push_back(Mean(m[i]));
    }

  std::vector<double> q, g;
  for (auto &e : ev)
    if (e.evid % 2 == 1) {
      q.push_back(e.n / Interp(mx, my, reco(asym(e))));
      g.push_back(std::sqrt(double(e.n0) * e.n1));
    }
  p.res_corr = Sigma68(q) / Quantile(q, 0.5);
  p.res_geo = Sigma68(g) / Quantile(g, 0.5);
  if (corrected) *corrected = q;
}

TGraph *Curve(const std::vector<ScanPoint> &pts, double (*f)(const ScanPoint &), int color, int marker) {
  auto *g = new TGraph();
  for (auto &p : pts) g->SetPoint(g->GetN(), p.w, f(p));
  g->SetLineColor(color);
  g->SetMarkerColor(color);
  g->SetMarkerStyle(marker);
  g->SetMarkerSize(1.3);
  g->SetLineWidth(3);
  return g;
}

void Frame(const char *ytitle, double ylo, double yhi, int wlo, int whi) {
  auto *h = gPad->DrawFrame(wlo - 6, ylo, whi + 6, yhi);
  h->GetXaxis()->SetTitle("Gd-LS transverse width W  [mm]   (W #times W #times 1000 mm)");
  h->GetYaxis()->SetTitle(ytitle);
  h->GetXaxis()->SetTitleSize(0.048);
  h->GetYaxis()->SetTitleSize(0.052);
  h->GetYaxis()->SetTitleOffset(1.05);
  gPad->SetGrid();
}

void Range(const std::vector<TGraph *> &gs, double &lo, double &hi, double pad = 0.12) {
  lo = 1e30;
  hi = -1e30;
  for (auto *g : gs)
    for (int i = 0; i < g->GetN(); ++i) {
      lo = std::min(lo, g->GetPointY(i));
      hi = std::max(hi, g->GetPointY(i));
    }
  double d = std::max(hi - lo, 1e-6 + 0.05 * std::abs(hi));
  lo -= pad * d;
  hi += pad * d;
}

}  // namespace

// Gd-LS volume [L] of a W x W x L box with air headspace hs [mm] plus the two
// 2 mm ports of radius r_port.
double GdlsVolume(double w, double length, double hs, double r_port = 71.5) {
  return (w * (w - hs) * length + 2 * M_PI * r_port * r_port * 2) * 1e-6;
}

// End-plate aperture of the 10-inch design (make_macros.py aperture10).
double Aperture10(double w, double hs) {
  double r = std::min(w / 2 - 1, 125.0);
  return hs > 0 ? std::min(r, w / 2 - hs - 1.7) : r;
}

void scan_box_widths(const char *result_dir, int wlo = 170, int whi = 300, int step = 10, const char *suffix = "",
                     const char *fill_note = "full fill", const char *out_stem = "width_scan") {
  const bool underfill = std::string(suffix) == "_2L";
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  gE1AllEvents = true;
  const std::string dir = result_dir;

  std::vector<ScanPoint> pts;
  for (int w = wlo; w <= whi; w += step) {
    ScanPoint p{w, Shape{Form("box%d%s", w, suffix), Form("%d", w), kAzure + 2, 20, 0.0, w / 2.0}};
    p.volume_l = GdlsVolume(w, 1000, underfill ? 2.0e6 / (w * 1000.0) : 0.0);
    p.s.e1 = Read(dir + "/" + p.s.name + "_e1mev.root", 0.0);
    p.s.cs = Read(dir + "/" + p.s.name + "_cs137_top.root", 0.0);
    std::vector<double> e1n, csn;
    for (auto &e : p.s.e1) e1n.push_back(e.n);
    for (auto &e : p.s.cs)
      if (e.n > 0) csn.push_back(e.n);
    gE1Max = 1.15 * Quantile(e1n, 0.98);
    gCsMax = 1.3 * Quantile(csn, 0.995);
    gRmax = 10.0 * std::ceil(w / 2.0 * std::sqrt(2.0) / 10.0);
    Analyze(p.s);
    CorrectedResolution(p);
    printf("W=%3d  mean %6.1f PE  centre %5.1f PE  res raw %5.1f%% centre %5.1f%% corr %5.1f%% geo %5.1f%%  "
           "sx %5.1f mm  end/c %4.2f  Cs %5.1f PE\n",
           w, p.s.e1_mean, p.s.muc, 100 * p.s.sig / p.s.mu, 100 * p.s.sigc / p.s.muc, 100 * p.res_corr,
           100 * p.res_geo, p.s.sx_mean, p.s.end_center, p.s.cs_edge);
    pts.push_back(std::move(p));
  }

  auto best = [&](double (*f)(const ScanPoint &), bool maximise) {
    const ScanPoint *b = &pts.front();
    for (auto &p : pts)
      if (maximise ? f(p) > f(*b) : f(p) < f(*b)) b = &p;
    return b->w;
  };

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
  t.DrawLatex(0.01, 0.52, Form("MD box transverse-width scan (length fixed at 1000 mm, %s)", fill_note));
  t.SetTextSize(0.27);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12,
              Form("Paper-tuned optics (R = 0.50, 10000 ph/MeV, PMT corr. 1.155/0.866); 143 mm apertures and "
                   "one H6527 per end unchanged; %zu e^{-} (1 MeV, uniform, all events) + Cs-137 top source per "
                   "size.",
                   pts.front().s.e1.size()));
  body.cd();
  body.Divide(3, 2, 0.006, 0.01);

  auto label = [&](const char *s) {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.13, 0.93, s);
  };
  auto legend = [&](double x1, double y1, double x2, double y2) {
    auto *lg = new TLegend(x1, y1, x2, y2);
    lg->SetBorderSize(0);
    lg->SetFillStyle(0);
    lg->SetTextSize(0.045);
    return lg;
  };
  auto mark170 = [&](double lo, double hi) {
    auto *l = new TLine(170, lo, 170, hi);
    l->SetLineStyle(2);
    l->SetLineColor(kGray + 1);
    l->Draw();
  };
  double lo, hi;

  // (a) light yield
  body.cd(1);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *ga = Curve(pts, [](const ScanPoint &p) { return p.s.e1_mean; }, kAzure + 2, 20);
  auto *gac = Curve(pts, [](const ScanPoint &p) { return p.s.muc; }, kOrange + 7, 21);
  Range({ga, gac}, lo, hi);
  Frame("1 MeV e^{-} NPE  [PE]", 0, hi, wlo, whi);
  mark170(0, hi);
  ga->Draw("LP");
  gac->Draw("LP");
  {
    auto *lg = legend(0.38, 0.68, 0.95, 0.86);
    lg->AddEntry(ga, "mean, whole volume", "lp");
    lg->AddEntry(gac, "median, |x|<40 mm", "lp");
    lg->Draw();
  }
  label("(a) Light yield");

  // (b) energy resolution
  body.cd(2);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *gr = Curve(pts, [](const ScanPoint &p) { return 100 * p.s.sig / p.s.mu; }, kGray + 2, 24);
  auto *grc = Curve(pts, [](const ScanPoint &p) { return 100 * p.s.sigc / p.s.muc; }, kOrange + 7, 21);
  auto *grx = Curve(pts, [](const ScanPoint &p) { return 100 * p.res_corr; }, kAzure + 2, 20);
  Range({grc, grx}, lo, hi, 0.25);
  Frame("#sigma_{68} / median  [%]", lo, hi, wlo, whi);
  mark170(lo, hi);
  grc->Draw("LP");
  grx->Draw("LP");
  {
    auto *lg = legend(0.30, 0.70, 0.95, 0.86);
    lg->AddEntry(grx, "whole volume, x-corrected", "lp");
    lg->AddEntry(grc, "centre |x|<40 mm", "lp");
    lg->Draw();
  }
  label("(b) Energy resolution, 1 MeV e^{-}");

  // (c) x resolution
  body.cd(3);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *gx = Curve(pts, [](const ScanPoint &p) { return p.s.sx_mean; }, kAzure + 2, 20);
  Range({gx}, lo, hi, 0.25);
  Frame("#sigma_{x}, |x|<400 mm  [mm]", lo, hi, wlo, whi);
  mark170(lo, hi);
  gx->Draw("LP");
  label("(c) Long-axis position resolution");

  // (d) long-axis uniformity
  body.cd(4);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *gu = Curve(pts, [](const ScanPoint &p) { return p.s.end_center; }, kAzure + 2, 20);
  Range({gu}, lo, hi, 0.2);
  Frame("NPE(ends) / NPE(centre)", std::max(0.0, lo), hi, wlo, whi);
  mark170(std::max(0.0, lo), hi);
  gu->Draw("LP");
  label("(d) Long-axis non-uniformity (1 = flat)");

  // (e) Cs-137 edge
  body.cd(5);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *gcs = Curve(pts, [](const ScanPoint &p) { return p.s.cs_edge; }, kAzure + 2, 20);
  Range({gcs}, lo, hi, 0.25);
  Frame("Cs-137 Compton edge_{1/2}  [PE]", lo, hi, wlo, whi);
  mark170(lo, hi);
  gcs->Draw("LP");
  label("(e) Cs-137 top source, Compton edge");

  // (f) target size and containment
  body.cd(6);
  gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
  auto *gv = Curve(pts, [](const ScanPoint &p) { return p.volume_l; }, kGreen + 2, 20);
  Range({gv}, lo, hi);
  Frame("Gd-LS volume  [L]", 0, hi, wlo, whi);
  mark170(0, hi);
  gv->Draw("LP");
  {
    TLatex l;
    l.SetTextSize(0.042);
    l.SetTextColor(kGray + 2);
    l.SetTextAlign(21);
    // Every second point from the 170 mm baseline, skipping the axis edge.
    for (auto &p : pts)
      if (p.w >= 170 && p.w > wlo && (p.w - 170) % (2 * step) == 0)
        l.DrawLatex(p.w - 3, p.volume_l + 0.05 * hi, Form("%.1f%%", 100 * p.s.contained));
    l.SetTextAlign(11);
    l.SetNDC();
    l.DrawLatex(0.18, 0.80, "labels: 1 MeV e^{-} fully contained");
  }
  label("(f) Target volume");

  c.SaveAs((dir + "/" + out_stem + ".png").c_str());
  c.SaveAs((dir + "/" + out_stem + ".pdf").c_str());

  std::ofstream js(dir + "/" + out_stem + ".json");
  js << "{\n  \"selection\": \"all_events\",\n  \"fill\": \"" << fill_note << "\",\n  \"best_width_mm\": {"
     << "\"max_light_yield\": " << best([](const ScanPoint &p) { return p.s.e1_mean; }, true)
     << ", \"min_res_corrected\": " << best([](const ScanPoint &p) { return p.res_corr; }, false)
     << ", \"min_res_centre\": " << best([](const ScanPoint &p) { return p.s.sigc / p.s.muc; }, false)
     << ", \"min_x_resolution\": " << best([](const ScanPoint &p) { return p.s.sx_mean; }, false)
     << ", \"flattest_long_axis\": " << best([](const ScanPoint &p) { return p.s.end_center; }, false)
     << ", \"max_cs137_edge\": " << best([](const ScanPoint &p) { return p.s.cs_edge; }, true) << "},\n";
  js << "  \"points\": [\n";
  for (size_t i = 0; i < pts.size(); ++i) {
    auto &p = pts[i];
    js << "    {\"width_mm\": " << p.w << ", \"gdls_volume_l\": " << p.volume_l << ", \"e1mev_events\": " << p.s.e1.size()
       << ", \"contained_fraction\": " << p.s.contained << ", \"npe_mean\": " << p.s.e1_mean
       << ", \"npe_median\": " << p.s.mu << ", \"npe_median_center\": " << p.s.muc
       << ", \"res_raw\": " << p.s.sig / p.s.mu << ", \"res_center\": " << p.s.sigc / p.s.muc
       << ", \"res_x_corrected\": " << p.res_corr << ", \"res_geometric_mean\": " << p.res_geo
       << ", \"x_resolution_abs_x_lt_400_mm\": " << p.s.sx_mean << ", \"x_resolution_center_mm\": " << p.s.sx_center
       << ", \"asymmetry_table_monotonic_x_mm\": [" << p.s.mono_xlo << ", " << p.s.mono_xhi << "]"
       << ", \"end_over_center\": " << p.s.end_center << ", \"long_axis_nonuniformity_rms\": " << p.s.nonunif_x
       << ", \"transverse_nonuniformity_rms\": " << p.s.nonunif_r << ", \"cs137_edge_half_npe\": " << p.s.cs_edge
       << "}" << (i + 1 < pts.size() ? ",\n" : "\n");
  }
  js << "  ]\n}\n";
}
