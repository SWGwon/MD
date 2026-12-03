// Two-geometry MD detector-response comparison.
//
// compare_shapes(dir): box vs equal-volume cylinder.
//   Inputs {box,cylinder}_{e1mev,cs137_top}.root -> shape_comparison.{png,pdf,json}
// CompareTwo(): generic core, also used by ../box_size_comparison.
//
// Coordinates are taken relative to each detector's own axis: the box axis is
// at global z=0, the cylinder axis at global z=+10.912229 mm (it rests on the
// same HDPE floor).  PMT id 0 is at +x and id 1 at -x.

#include <TCanvas.h>
#include <TFile.h>
#include <TGraph.h>
#include <TGraphErrors.h>
#include <TH1D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TPad.h>
#include <TStyle.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <string>
#include <vector>

namespace {

const double kCylAxisZ = 10.91222920311857;
const double kRin = 95.91222920311857;
const double kContainedEdep = 0.995;  // MeV, 1 MeV e- fully contained in Gd-LS
const int kNx = 25;                   // 40 mm bins over the 1000 mm length
// Gd-LS half length [mm].  Length scans override it; the transverse (|x| <
// 0.6 kXmax) and position-resolution (|x| < 0.8 kXmax) slices scale with it.
double kXmax = 500.0;
// Histogram upper edges, set from the 99.5% quantile of both shapes so the
// plots follow the light-yield scale of the active optics.
double gE1Max = 600.0;
// true: every generated 1 MeV e- enters panels (a)-(e) and the table,
// including electrons that leave energy in the steel or acrylic.
bool gE1AllEvents = false;

bool SelectedE1(double edep) { return gE1AllEvents || edep > kContainedEdep; }
double gCsMax = 300.0;

struct Event {
  double x, r, edep;
  int n, n0, n1;
  int evid;
};

std::vector<Event> Read(const std::string &path, double axis_z) {
  std::vector<Event> out;
  TFile f(path.c_str());
  auto *t = dynamic_cast<TTree *>(f.Get("output"));
  if (!t) throw std::runtime_error("no output tree in " + path);
  double mcx, mcy, mcz, edep;
  int npe, evid;
  std::vector<int> *ids = nullptr, *npes = nullptr;
  t->SetBranchStatus("*", 0);
  for (auto b : {"mcx", "mcy", "mcz", "scintEdep", "mcpecount", "evid", "mcPMTID", "mcPMTNPE"})
    t->SetBranchStatus(b, 1);
  t->SetBranchAddress("mcx", &mcx);
  t->SetBranchAddress("mcy", &mcy);
  t->SetBranchAddress("mcz", &mcz);
  t->SetBranchAddress("scintEdep", &edep);
  t->SetBranchAddress("mcpecount", &npe);
  t->SetBranchAddress("evid", &evid);
  t->SetBranchAddress("mcPMTID", &ids);
  t->SetBranchAddress("mcPMTNPE", &npes);
  for (Long64_t i = 0; i < t->GetEntries(); ++i) {
    t->GetEntry(i);
    Event e{mcx, std::hypot(mcy, mcz - axis_z), edep, npe, 0, 0, int(i)};
    for (size_t k = 0; k < ids->size(); ++k) ((*ids)[k] == 0 ? e.n0 : e.n1) += (*npes)[k];
    out.push_back(e);
  }
  return out;
}

double Mean(const std::vector<double> &v) {
  double s = 0;
  for (double a : v) s += a;
  return v.empty() ? 0 : s / v.size();
}
double Rms(const std::vector<double> &v) {
  double m = Mean(v), s = 0;
  for (double a : v) s += (a - m) * (a - m);
  return v.size() < 2 ? 0 : std::sqrt(s / (v.size() - 1));
}
// Half-width of the central 68.27% interval: robust against reconstruction tails.
double Sigma68(std::vector<double> v) {
  if (v.size() < 10) return 0;
  std::sort(v.begin(), v.end());
  auto q = [&](double p) { return v[std::min(v.size() - 1, size_t(p * v.size()))]; };
  return 0.5 * (q(0.841345) - q(0.158655));
}

// Number of bins of integer width (>=1 PE) closest to `target` bins over
// [0, max]; `max` is first rounded up to a multiple of that width.
int IntBins(double &max, int target) {
  double width = std::max(1.0, std::round(max / target));
  max = width * std::ceil(max / width);
  return int(max / width + 0.5);
}

double Quantile(std::vector<double> v, double q) {
  if (v.empty()) return 0;
  std::sort(v.begin(), v.end());
  return v[std::min(v.size() - 1, size_t(q * v.size()))];
}

struct Shape {
  std::string name;   // input file prefix
  std::string label;  // short label used in the plots
  int color;
  int marker;
  double axis_z;      // global z of the detector axis [mm]
  double edge_r;      // transverse half-width or radius [mm], dashed in (c)
  std::vector<Event> e1, cs;
  // results
  // Unbinned: median NPE and 68% half-width (the distributions are skewed).
  double mu = 0, sig = 0;    // all selected events
  double muc = 0, sigc = 0;  // |x|<40 mm slice
  double contained = 0, nonunif_x = 0, end_center = 0, nonunif_r = 0;
  double sx_center = 0, sx_mean = 0, cs_edge = 0, cs_mean = 0, e1_mean = 0;
  double mono_xlo = 0, mono_xhi = 0;  // x range of the invertible A(x) table
  TH1D *h_e1 = nullptr, *h_cs = nullptr;
  TGraphErrors *g_x = nullptr, *g_r = nullptr, *g_asym = nullptr, *g_sx = nullptr;
};

double XCenter(int i) { return -kXmax + (i + 0.5) * 2 * kXmax / kNx; }
int XBin(double x) { return std::clamp(int((x + kXmax) / (2 * kXmax / kNx)), 0, kNx - 1); }

// Upper end of the transverse-distance axis in panel (c) [mm].
double gRmax = 120.0;

void Analyze(Shape &s) {
  // ---------- 1 MeV electrons (selection: SelectedE1) ----------
  std::vector<Event> ev;
  for (auto &e : s.e1)
    if (SelectedE1(e.edep)) ev.push_back(e);
  s.contained = double(std::count_if(s.e1.begin(), s.e1.end(),
                                     [](const Event &e) { return e.edep > kContainedEdep; })) / s.e1.size();

  s.h_e1 = new TH1D(("h_e1_" + s.name).c_str(), "", IntBins(gE1Max, 100), 0, gE1Max);
  TH1D hc(("h_e1c_" + s.name).c_str(), "", IntBins(gE1Max, 100), 0, gE1Max);
  for (auto &e : ev) {
    s.h_e1->Fill(e.n);
    if (std::abs(e.x) < 40) hc.Fill(e.n);
  }
  {
    std::vector<double> n;
    for (auto &e : ev) n.push_back(e.n);
    s.e1_mean = Mean(n);
  }
  {
    std::vector<double> all, centre;
    for (auto &e : ev) {
      all.push_back(e.n);
      if (std::abs(e.x) < 40) centre.push_back(e.n);
    }
    s.mu = Quantile(all, 0.5);
    s.sig = Sigma68(all);
    s.muc = Quantile(centre, 0.5);
    s.sigc = Sigma68(centre);
  }

  // NPE vs x and A=(N0-N1)/(N0+N1) vs x
  std::vector<std::vector<double>> npe_x(kNx), asym_x(kNx);
  for (auto &e : ev) {
    int b = XBin(e.x);
    npe_x[b].push_back(e.n);
    if (e.n0 + e.n1 > 0) asym_x[b].push_back(double(e.n0 - e.n1) / (e.n0 + e.n1));
  }
  s.g_x = new TGraphErrors();
  s.g_asym = new TGraphErrors();
  double center = 0, ends = 0;  // kNx is odd: centre bin is kNx/2
  std::vector<double> prof;
  for (int i = 0; i < kNx; ++i) {
    double m = Mean(npe_x[i]);
    s.g_x->SetPoint(i, XCenter(i), m);
    s.g_x->SetPointError(i, 0, Rms(npe_x[i]) / std::sqrt(npe_x[i].size()));
    s.g_asym->SetPoint(i, XCenter(i), Mean(asym_x[i]));
    s.g_asym->SetPointError(i, 0, Rms(asym_x[i]));
    prof.push_back(m);
  }
  center = prof[kNx / 2];
  ends = 0.5 * (prof.front() + prof.back());
  s.nonunif_x = Rms(prof) / Mean(prof);
  s.end_center = ends / center;

  // NPE vs transverse distance from the axis, restricted to |x|<300 mm (L=1000).
  const double rmax = gRmax;
  const int nr = int(std::round(rmax / 10.0));
  std::vector<std::vector<double>> npe_r(nr);
  for (auto &e : ev)
    if (std::abs(e.x) < 0.6 * kXmax && e.r < rmax) npe_r[int(e.r / (rmax / nr))].push_back(e.n);
  s.g_r = new TGraphErrors();
  std::vector<double> rprof;
  for (int i = 0; i < nr; ++i) {
    if (npe_r[i].size() < 30) continue;
    int k = s.g_r->GetN();
    s.g_r->SetPoint(k, (i + 0.5) * rmax / nr, Mean(npe_r[i]));
    s.g_r->SetPointError(k, 0, Rms(npe_r[i]) / std::sqrt(npe_r[i].size()));
    rprof.push_back(Mean(npe_r[i]));
  }
  s.nonunif_r = Rms(rprof) / Mean(rprof);

  // Position reconstruction from the charge asymmetry: even events calibrate
  // a monotonic A(x) table, odd events are reconstructed by inverting it.
  std::vector<std::vector<double>> cal(kNx);
  for (auto &e : ev)
    if (e.evid % 2 == 0 && e.n0 + e.n1 > 0) cal[XBin(e.x)].push_back(double(e.n0 - e.n1) / (e.n0 + e.n1));
  // Only the bins where the mean A(x) rises monotonically outward from the
  // centre are invertible.  In wide detectors A turns back at the end caps
  // (off-axis end events do not favour the nearer PMT); beyond that range the
  // table is extrapolated linearly, so those events count as residuals.
  int lo = kNx / 2, hi = kNx / 2;
  while (lo > 0 && Mean(cal[lo - 1]) < Mean(cal[lo])) --lo;
  while (hi < kNx - 1 && Mean(cal[hi + 1]) > Mean(cal[hi])) ++hi;
  s.mono_xlo = XCenter(lo);
  s.mono_xhi = XCenter(hi);
  std::vector<double> ax, xx;
  for (int i = lo; i <= hi; ++i) {
    ax.push_back(Mean(cal[i]));
    xx.push_back(XCenter(i));
  }
  const int nt = ax.size();
  auto reco = [&](double a) {
    if (a <= ax.front()) return xx.front() + (a - ax.front()) * (xx[1] - xx[0]) / (ax[1] - ax[0]);
    for (int i = 1; i < nt; ++i)
      if (a <= ax[i]) return xx[i - 1] + (a - ax[i - 1]) * (xx[i] - xx[i - 1]) / (ax[i] - ax[i - 1]);
    return xx.back() + (a - ax.back()) * (xx[nt - 1] - xx[nt - 2]) / (ax[nt - 1] - ax[nt - 2]);
  };
  std::vector<std::vector<double>> res(kNx);
  std::vector<double> res_all;
  for (auto &e : ev)
    if (e.evid % 2 == 1 && e.n0 + e.n1 > 0) {
      double d = reco(double(e.n0 - e.n1) / (e.n0 + e.n1)) - e.x;
      res[XBin(e.x)].push_back(d);
      if (std::abs(e.x) < 0.8 * kXmax) res_all.push_back(d);
    }
  s.g_sx = new TGraphErrors();
  for (int i = 0; i < kNx; ++i) {
    double sx = Sigma68(res[i]);
    s.g_sx->SetPoint(i, XCenter(i), sx);
    s.g_sx->SetPointError(i, 0, sx / std::sqrt(2.0 * std::max<size_t>(res[i].size(), 1)));
  }
  s.sx_center = s.g_sx->GetPointY(kNx / 2);
  s.sx_mean = Sigma68(res_all);

  // ---------- Cs-137 top-surface source ----------
  s.h_cs = new TH1D(("h_cs_" + s.name).c_str(), "", IntBins(gCsMax, 80), 0, gCsMax);
  std::vector<double> csn;
  for (auto &e : s.cs)
    if (e.n > 0) {
      s.h_cs->Fill(e.n);
      csn.push_back(e.n);
    }
  s.cs_mean = Mean(csn);
  // Compton-edge marker: high-side NPE where the smoothed spectrum falls to
  // half of its edge-region maximum, searched above 1/3 of the 99.5% quantile
  // so the low-energy multiple-scatter pile-up is excluded.
  TH1D *sm = (TH1D *)s.h_cs->Clone(("sm_" + s.name).c_str());
  sm->Smooth(2);
  int first = sm->FindBin(gCsMax / 1.3 / 3.0);
  int imax = first;
  for (int i = first; i <= sm->GetNbinsX(); ++i)
    if (sm->GetBinContent(i) > sm->GetBinContent(imax)) imax = i;
  double half = 0.5 * sm->GetBinContent(imax);
  for (int i = imax; i < sm->GetNbinsX(); ++i)
    if (sm->GetBinContent(i + 1) < half) {
      double y0 = sm->GetBinContent(i), y1 = sm->GetBinContent(i + 1);
      s.cs_edge = sm->GetBinCenter(i) + (y0 - half) / (y0 - y1) * sm->GetBinWidth(i);
      break;
    }
}

void Style(TGraphErrors *g, const Shape &s) {
  g->SetLineColor(s.color);
  g->SetMarkerColor(s.color);
  g->SetMarkerStyle(s.marker);
  g->SetMarkerSize(1.0);
  g->SetLineWidth(2);
}

void PanelTitle(const char *t) {
  TLatex l;
  l.SetNDC();
  l.SetTextFont(62);
  l.SetTextSize(0.055);
  l.DrawLatex(0.14, 0.93, t);
}

}  // namespace

struct CompareSpec {
  std::string title, subtitle, out_stem, r_note;
  // 1 MeV analysis on all generated events (escapes included) instead of
  // fully contained events only; sets gE1AllEvents.
  bool e1_all_events = false;
};

// `ref` is the reference geometry (drawn first, denominator of every ratio).
void CompareTwo(const std::string &dir, Shape &ref, Shape &alt, const CompareSpec &spec) {
  gStyle->SetOptStat(0);
  gStyle->SetOptFit(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  gStyle->SetTitleSize(0.05, "XY");
  gStyle->SetTitleOffset(1.15, "Y");

  gE1AllEvents = spec.e1_all_events;
  for (auto *s : {&ref, &alt}) {
    s->e1 = Read(dir + "/" + s->name + "_e1mev.root", s->axis_z);
    s->cs = Read(dir + "/" + s->name + "_cs137_top.root", s->axis_z);
  }
  std::vector<double> e1n, csn;
  for (auto *s : {&ref, &alt}) {
    for (auto &e : s->e1)
      if (SelectedE1(e.edep)) e1n.push_back(e.n);
    for (auto &e : s->cs)
      if (e.n > 0) csn.push_back(e.n);
  }
  gE1Max = 1.15 * Quantile(e1n, 0.98);
  gCsMax = 1.3 * Quantile(csn, 0.995);
  Analyze(ref);
  Analyze(alt);

  TCanvas c("c", "", 2100, 1300);
  c.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.92, 1, 1);
  TPad body("body", "", 0, 0.17, 1, 0.92);
  TPad footer("footer", "", 0, 0, 1, 0.17);
  header.Draw();
  body.Draw();
  footer.Draw();

  header.cd();
  TLatex tl;
  tl.SetNDC();
  tl.SetTextFont(62);
  tl.SetTextSize(0.42);
  tl.DrawLatex(0.01, 0.52, spec.title.c_str());
  tl.SetTextFont(42);
  tl.SetTextSize(0.235);
  tl.DrawLatex(0.01, 0.14, Form("%s  %zu e- + %zu Cs-137 per geometry.", spec.subtitle.c_str(), ref.e1.size(),
                                ref.cs.size()));
  {
    TLegend *lg = new TLegend(0.80, 0.08, 0.995, 0.92);
    lg->SetNColumns(2);
    lg->SetBorderSize(0);
    lg->SetFillStyle(0);
    lg->SetTextSize(0.30);
    auto *gb = new TGraph();
    auto *gc = new TGraph();
    gb->SetMarkerStyle(ref.marker);
    gb->SetMarkerColor(ref.color);
    gb->SetLineColor(ref.color);
    gb->SetLineWidth(3);
    gc->SetMarkerStyle(alt.marker);
    gc->SetMarkerColor(alt.color);
    gc->SetLineColor(alt.color);
    gc->SetLineWidth(3);
    lg->AddEntry(gb, ref.label.c_str(), "lp");
    lg->AddEntry(gc, alt.label.c_str(), "lp");
    lg->Draw();
  }

  body.cd();
  body.Divide(3, 2, 0.004, 0.006);
  auto setup = [](TVirtualPad *p) {
    p->SetLeftMargin(0.14);
    p->SetRightMargin(0.04);
    p->SetTopMargin(0.10);
    p->SetBottomMargin(0.14);
    p->SetGridy();
  };

  // (a) 1 MeV NPE spectra
  auto *p = body.cd(1);
  setup(p);
  p->SetGridy(0);
  for (auto *s : {&ref, &alt}) {
    s->h_e1->Scale(1.0 / s->h_e1->Integral(0, s->h_e1->GetNbinsX() + 1));
    s->h_e1->SetLineColor(s->color);
    s->h_e1->SetLineWidth(3);
  }
  ref.h_e1->SetMaximum(1.25 * std::max(ref.h_e1->GetMaximum(), alt.h_e1->GetMaximum()));
  ref.h_e1->SetTitle(Form(";Total NPE (both PMTs);Fraction of events / %.2g PE", ref.h_e1->GetBinWidth(1)));
  ref.h_e1->Draw("hist");
  alt.h_e1->Draw("hist same");
  PanelTitle(gE1AllEvents ? "(a) 1 MeV e^{-}, uniform, all events" : "(a) 1 MeV e^{-}, uniform, fully contained");
  {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.042);
    l.SetTextColor(ref.color);
    l.DrawLatex(0.40, 0.82, Form("%s: median = %.0f PE, mean = %.1f PE", ref.label.c_str(), ref.mu, ref.e1_mean));
    l.SetTextColor(alt.color);
    l.DrawLatex(0.40, 0.76, Form("%s: median = %.0f PE, mean = %.1f PE", alt.label.c_str(), alt.mu, alt.e1_mean));
    l.SetTextColor(kGray + 2);
    l.DrawLatex(0.40, 0.70, Form("%s/%s mean NPE = %.3f", alt.label.c_str(), ref.label.c_str(), alt.e1_mean / ref.e1_mean));
    if (gE1AllEvents) {
      l.DrawLatex(0.40, 0.64, Form("(a)-(e) incl. escaped e^{-}: %s %.1f%%, %s %.1f%%", ref.label.c_str(),
                                   100 * (1 - ref.contained), alt.label.c_str(), 100 * (1 - alt.contained)));
    } else {
      l.DrawLatex(0.40, 0.64, "(long tail = events near the PMT ends)");
      l.DrawLatex(0.40, 0.58, Form("contained: %s %.1f%%, %s %.1f%%", ref.label.c_str(), 100 * ref.contained,
                                   alt.label.c_str(), 100 * alt.contained));
    }
  }

  // (b) NPE vs x
  p = body.cd(2);
  setup(p);
  Style(ref.g_x, ref);
  Style(alt.g_x, alt);
  {
    double ymax = 1.0;
    for (int i = 0; i < kNx; ++i) ymax = std::max({ymax, ref.g_x->GetPointY(i), alt.g_x->GetPointY(i)});
    auto *fr = p->DrawFrame(-kXmax, 0.0, kXmax, 1.25 * ymax);
    fr->SetTitle(";Vertex x along long axis [mm];Mean total NPE");
  }
  ref.g_x->Draw("PL");
  alt.g_x->Draw("PL");
  PanelTitle("(b) Light yield along the long axis");
  {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.042);
    l.SetTextColor(ref.color);
    l.DrawLatex(0.30, 0.82, Form("%s: RMS/mean = %.1f%%, end/centre = %.2f", ref.label.c_str(), 100 * ref.nonunif_x, ref.end_center));
    l.SetTextColor(alt.color);
    l.DrawLatex(0.30, 0.76, Form("%s: RMS/mean = %.1f%%, end/centre = %.2f", alt.label.c_str(), 100 * alt.nonunif_x, alt.end_center));
  }

  // (c) NPE vs transverse distance
  p = body.cd(3);
  setup(p);
  Style(ref.g_r, ref);
  Style(alt.g_r, alt);
  {
    double ymax = 1.0, ymin = 1e9;
    for (auto *g : {ref.g_r, alt.g_r})
      for (int i = 0; i < g->GetN(); ++i) {
        ymax = std::max(ymax, g->GetPointY(i));
        ymin = std::min(ymin, g->GetPointY(i));
      }
    auto *fr = p->DrawFrame(0, ymin - 0.25 * (ymax - ymin) - 5, gRmax, ymax + 0.35 * (ymax - ymin) + 5);
    fr->SetTitle(";Distance from detector axis [mm];Mean total NPE (|x| < 300 mm)");
  }
  ref.g_r->Draw("PL");
  alt.g_r->Draw("PL");
  for (auto *s : {&ref, &alt}) {
    TLine *ln = new TLine(s->edge_r, p->GetUymin(), s->edge_r, p->GetUymax());
    ln->SetLineStyle(2);
    ln->SetLineColor(s->color);
    ln->Draw();
  }
  PanelTitle("(c) Transverse uniformity");
  {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.040);
    l.SetTextColor(kGray + 2);
    l.DrawLatex(0.17, 0.82, Form("dashed: %s %.1f mm / %s %.1f mm (wall)", ref.label.c_str(), ref.edge_r,
                                 alt.label.c_str(), alt.edge_r));
    l.DrawLatex(0.17, 0.76, spec.r_note.c_str());
  }

  // (d) charge asymmetry vs x
  p = body.cd(4);
  setup(p);
  Style(ref.g_asym, ref);
  Style(alt.g_asym, alt);
  {
    auto *fr = p->DrawFrame(-kXmax, -1.0, kXmax, 1.0);
    fr->SetTitle(";Vertex x along long axis [mm];A = (N_{+x} - N_{-x}) / (N_{+x} + N_{-x})");
  }
  ref.g_asym->SetFillColorAlpha(ref.color, 0.25);
  alt.g_asym->SetFillColorAlpha(alt.color, 0.25);
  ref.g_asym->Draw("3");
  alt.g_asym->Draw("3");
  ref.g_asym->Draw("LX");
  alt.g_asym->Draw("LX");
  PanelTitle("(d) PMT charge asymmetry (band = event RMS)");

  // (e) x resolution
  p = body.cd(5);
  setup(p);
  // Only |x| < 400 mm is drawn, the range of the summary value: nearer the
  // PMTs A(x) flattens and the inversion is dominated by table-edge effects.
  auto clip_sx = [](const TGraphErrors *g) {
    auto *out = new TGraphErrors();
    for (int i = 0; i < g->GetN(); ++i)
      if (std::abs(g->GetPointX(i)) < 400) {
        int k = out->GetN();
        out->SetPoint(k, g->GetPointX(i), g->GetPointY(i));
        out->SetPointError(k, 0, g->GetErrorY(i));
      }
    return out;
  };
  TGraphErrors *ref_sx = clip_sx(ref.g_sx), *alt_sx = clip_sx(alt.g_sx);
  Style(ref_sx, ref);
  Style(alt_sx, alt);
  {
    double ymax = 0;
    for (auto *g : {ref_sx, alt_sx})
      for (int i = 0; i < g->GetN(); ++i) ymax = std::max(ymax, g->GetPointY(i));
    auto *fr = p->DrawFrame(-kXmax, 0, kXmax, 2.0 * ymax);
    fr->SetTitle(";True vertex x [mm];#sigma_{x} (68% half-width) [mm]");
  }
  ref_sx->Draw("PL");
  alt_sx->Draw("PL");
  PanelTitle("(e) Long-axis position resolution (from A)");
  {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.042);
    l.SetTextColor(ref.color);
    l.DrawLatex(0.18, 0.80, Form("%s: #sigma_{x}(|x|<400) = %.1f mm", ref.label.c_str(), ref.sx_mean));
    l.SetTextColor(alt.color);
    l.DrawLatex(0.18, 0.74, Form("%s: #sigma_{x}(|x|<400) = %.1f mm", alt.label.c_str(), alt.sx_mean));
    l.SetTextColor(kGray + 2);
    l.SetTextSize(0.036);
    l.DrawLatex(0.18, 0.68, "shown for |x| < 400 mm (A saturates near the PMTs)");
  }

  // (f) Cs-137 top surface
  p = body.cd(6);
  setup(p);
  p->SetGridy(0);
  for (auto *s : {&ref, &alt}) {
    s->h_cs->Scale(1.0 / s->h_cs->Integral());
    s->h_cs->SetLineColor(s->color);
    s->h_cs->SetLineWidth(3);
  }
  ref.h_cs->SetMaximum(1.25 * std::max(ref.h_cs->GetMaximum(), alt.h_cs->GetMaximum()));
  ref.h_cs->SetTitle(Form(";Total NPE (both PMTs);Fraction of NPE>0 events / %.2g PE", ref.h_cs->GetBinWidth(1)));
  ref.h_cs->Draw("hist");
  alt.h_cs->Draw("hist same");
  for (auto *s : {&ref, &alt}) {
    TLine *ln = new TLine(s->cs_edge, 0, s->cs_edge, 0.8 * ref.h_cs->GetMaximum());
    ln->SetLineColor(s->color);
    ln->SetLineStyle(2);
    ln->SetLineWidth(2);
    ln->Draw();
  }
  PanelTitle("(f) Cs-137 662 keV #gamma on top surface (x=0)");
  {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.042);
    l.SetTextColor(ref.color);
    l.DrawLatex(0.50, 0.82, Form("%s: edge_{1/2} = %.1f PE", ref.label.c_str(), ref.cs_edge));
    l.SetTextColor(alt.color);
    l.DrawLatex(0.50, 0.76, Form("%s: edge_{1/2} = %.1f PE", alt.label.c_str(), alt.cs_edge));
    l.SetTextColor(kGray + 2);
    l.DrawLatex(0.50, 0.70, Form("ratio = %.3f", alt.cs_edge / ref.cs_edge));
  }

  // Summary table
  footer.cd();
  struct Row {
    const char *name;
    double b, cval;
    const char *fmt;
    bool ratio;
  };
  std::vector<Row> rows = {
            {gE1AllEvents ? "1 MeV e^{-} mean NPE, all events [PE]" : "1 MeV e^{-} mean NPE, all contained [PE]",
             ref.e1_mean, alt.e1_mean, "%.1f", true},
      {"#sigma_{68}/median, whole volume [%]", 100 * ref.sig / ref.mu, 100 * alt.sig / alt.mu, "%.1f", true},
      {"#sigma_{68}/median, centre |x|<40 mm [%]", 100 * ref.sigc / ref.muc, 100 * alt.sigc / alt.muc, "%.1f", true},
      {"Long-axis non-uniformity RMS [%]", 100 * ref.nonunif_x, 100 * alt.nonunif_x, "%.1f", true},
      {"Transverse non-uniformity RMS [%]", 100 * ref.nonunif_r, 100 * alt.nonunif_r, "%.2f", true},
      {"x resolution |x|<400 mm [mm]", ref.sx_mean, alt.sx_mean, "%.1f", true},
      {"Cs-137 Compton edge_{1/2} [PE]", ref.cs_edge, alt.cs_edge, "%.1f", true},
  };
  TLatex t;
  t.SetNDC();
  t.SetTextSize(0.105);
  const double y0 = 0.82, dy = 0.0;
  const int ncol = 4;
  const double colw = 1.0 / ncol;
  // 2 lines of 4 cells: header col + values
  for (size_t i = 0; i < rows.size(); ++i) {
    int col = i % ncol;
    int line = i / ncol;
    double x = 0.01 + col * colw;
    double y = 0.62 - line * 0.46;
    t.SetTextFont(62);
    t.SetTextColor(kBlack);
    t.DrawLatex(x, y + 0.17, rows[i].name);
    t.SetTextFont(42);
    t.SetTextColor(ref.color);
    t.DrawLatex(x, y, Form((ref.label + " " + rows[i].fmt).c_str(), rows[i].b));
    t.SetTextColor(alt.color);
    t.DrawLatex(x + 0.075, y, Form((alt.label + " " + rows[i].fmt).c_str(), rows[i].cval));
    t.SetTextColor(kGray + 2);
    t.DrawLatex(x + 0.150, y, Form("(#times%.3f)", rows[i].cval / rows[i].b));
  }
  (void)y0;
  (void)dy;

  c.SaveAs((dir + "/" + spec.out_stem + ".png").c_str());
  c.SaveAs((dir + "/" + spec.out_stem + ".pdf").c_str());

  std::ofstream js(dir + "/" + spec.out_stem + ".json");
  js << "{\n";
  auto dump = [&](const Shape &s, bool last) {
    js << "  \"" << s.name << "\": {\n"
       << "    \"e1mev_events\": " << s.e1.size() << ", \"cs137_events\": " << s.cs.size() << ",\n"
       << "    \"contained_fraction\": " << s.contained << ",\n"
       << "    \"e1mev_selection\": \"" << (gE1AllEvents ? "all_events" : "fully_contained") << "\",\n"
       << "    \"" << (gE1AllEvents ? "npe_mean_all_events" : "npe_mean_all_contained") << "\": " << s.e1_mean << ",\n"
       << "    \"npe_median\": " << s.mu << ", \"sigma68_over_median\": " << s.sig / s.mu << ",\n"
       << "    \"npe_median_center\": " << s.muc << ", \"sigma68_over_median_center\": " << s.sigc / s.muc << ",\n"
       << "    \"long_axis_nonuniformity_rms\": " << s.nonunif_x << ", \"end_over_center\": " << s.end_center
       << ",\n"
       << "    \"transverse_nonuniformity_rms\": " << s.nonunif_r << ",\n"
       << "    \"asymmetry_table_monotonic_x_mm\": [" << s.mono_xlo << ", " << s.mono_xhi << "],\n"
       << "    \"x_resolution_center_mm\": " << s.sx_center << ", \"x_resolution_abs_x_lt_400_mm\": " << s.sx_mean
       << ",\n"
       << "    \"cs137_edge_half_npe\": " << s.cs_edge << ", \"cs137_mean_npe\": " << s.cs_mean << "\n"
       << "  }" << (last ? "\n" : ",\n");
  };
  dump(ref, false);
  dump(alt, true);
  js << "}\n";
  for (auto &r : rows)
    printf("%-42s %s %10.3f  %s %10.3f  ratio %.4f\n", r.name, ref.label.c_str(), r.b, alt.label.c_str(), r.cval,
           r.cval / r.b);
}

void compare_shapes(const char *result_dir) {
  Shape box{"box", "Box", kAzure + 2, 20, 0.0, 85.0};
  Shape cyl{"cylinder", "Cyl", kOrange + 7, 21, kCylAxisZ, kRin};
  gRmax = 120.0;
  CompareTwo(result_dir, box, cyl,
             {"MD detector response: rectangular box vs equal-volume cylinder",
              Form("Same 28.9 L Gd-LS and 1000 mm length; paper-tuned optics (R = 0.50, 10000 ph/MeV, "
                   "PMT corr. 1.155/0.866).  Box 170 x 170 mm vs cylinder D = %.1f mm.",
                   2 * kRin),
              "shape_comparison", "(box corners reach 120 mm)", true});
}
