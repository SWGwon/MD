// Cell size of an N x N array of separate stainless-steel modules, one PMT at
// each module end (default 4 x 4 with 10-inch R7081, 32 PMTs; n and pmt_inch
// select e.g. 8 x 8 with 5-inch H6527).
//   root -l -b -q 'optimize_4x4.C+("ibd_dir", "optics_json1,optics_json2,...", "out_dir")'
// Neighbouring cells are separated by two module walls (t_wall = 2 x 2 mm by
// default, make_array.py stems array{N}x{N}_{W}_L{L}).  For every cell width W
// and length L:
//   optics (single cell of the same PMT size, box_width_scan grid JSON):
//     1 MeV resolution after x correction, mean NPE, sigma_x;
//   IBD (run_study.sh): truth deposits smeared with
//     sigma = res sqrt(E), prompt > 1 MeV, delayed [4, 10] MeV;
//   V_eff = V_GdLS x eps_IBD (rate figure of merit);
//   mass: Gd-LS, N^2 steel modules (t_wall / 2 walls, 15 mm end flanges),
//     2 N^2 PMT assemblies (6 kg 10-inch, 2 kg 5-inch), 1 t frame/electronics;
//     no shielding (HDPE, lead).
// -> {out_name}.{png,pdf,json} (default optimize_4x4)
#include "analyze_module_size.C"

#include <map>
#include <regex>
#include <utility>

namespace {

struct Optics {
  double res, npe, sx;
};

std::map<std::pair<int, int>, Optics> ReadOptics(const std::string &files) {
  std::map<std::pair<int, int>, Optics> out;
  std::stringstream ss(files);
  std::string path;
  const std::regex re("\"length_mm\": (\\d+), \"width_mm\": (\\d+).*\"npe_mean\": ([0-9.e+-]+).*"
                      "\"res_x_corrected\": ([0-9.e+-]+).*\"x_resolution_abs_x_lt_0p4L_mm\": ([0-9.e+-]+)");
  while (std::getline(ss, path, ',')) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read " + path);
    std::string line;
    std::smatch mt;
    while (std::getline(in, line))
      if (std::regex_search(line, mt, re))
        out[{std::stoi(mt[2]), std::stoi(mt[1])}] = {std::stod(mt[4]), std::stod(mt[3]), std::stod(mt[5])};
  }
  return out;
}

struct Point {
  int w, length;
  Optics o;
  double volume_l, eps_truth, eps, veff, mass_t;
};

double MassTonnes(int w, int length, double wall_mm, int n, int pmt_inch) {
  const double cell = w * 1e-3, len = length * 1e-3, t = wall_mm / 2 * 1e-3, flange = 0.015;
  const double m_ls = n * n * cell * cell * len * 0.86;
  const double m_ss = n * n * (4 * (cell + t) * t * len + 2 * (cell + 2 * t) * (cell + 2 * t) * flange) * 7.9;
  const double m_pmt = 2 * n * n * (pmt_inch == 10 ? 0.006 : 0.002);
  return m_ls + m_ss + m_pmt + 1.0;
}

}  // namespace

void optimize_4x4(const char *ibd_dir, const char *optics_jsons, const char *out_dir,
                  const char *widths = "260,290,320,360,400,450", const char *lengths = "600,1000,1400,2000",
                  double wall_mm = 4, const char *suffix = "", const char *out_name = "optimize_4x4",
                  double reflectivity = 0.50, int n = 4, int pmt_inch = 10) {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  auto parse = [](const char *s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
  };
  const auto ws = parse(widths), ls = parse(lengths);
  const auto optics = ReadOptics(optics_jsons);

  std::vector<Point> pts;
  for (int w : ws)
    for (int length : ls) {
      auto it = optics.find({w, length});
      if (it == optics.end()) throw std::runtime_error(Form("no optics for W=%d L=%d", w, length));
      Module m;
      m.stem = Form("array%dx%d_%d_L%d%s", n, n, w, length, suffix);
      m.w = int(n * w + (n - 1) * wall_mm);
      m.length = length;
      m.pmt = pmt_inch;
      m.e = Read(std::string(ibd_dir) + "/" + m.stem + "_ibd_e.root", m, true);
      m.n = Read(std::string(ibd_dir) + "/" + m.stem + "_ibd_n.root", m, false);
      Point p{w, length, it->second, double(n) * n * w * w * length * 1e-6, IbdEff(m, 4), IbdEff(m, 4, it->second.res), 0,
              MassTonnes(w, length, wall_mm, n, pmt_inch)};
      p.veff = p.volume_l * p.eps;
      pts.push_back(p);
    }

  printf("%5s %5s %7s %7s %7s %7s %8s %7s %7s %6s\n", "W", "L", "V[L]", "res1", "NPE", "sx", "eps_tru", "eps",
         "Veff", "mass");
  for (auto &p : pts)
    printf("%5d %5d %7.0f %6.1f%% %7.0f %7.1f %7.1f%% %6.1f%% %7.0f %5.1ft\n", p.w, p.length, p.volume_l,
           100 * p.o.res, p.o.npe, p.o.sx, 100 * p.eps_truth, 100 * p.eps, p.veff, p.mass_t);
  for (double cap : {0.12, 0.13, 0.14, 0.15, 0.17}) {
    const Point *best = nullptr;
    for (auto &p : pts)
      if (p.o.res <= cap && (!best || p.veff > best->veff)) best = &p;
    if (best)
      printf("res <= %2.0f%%: best W=%d L=%d  V_eff %.0f L (V %.0f L, eps %.1f%%, res %.1f%%, sx %.0f mm)\n",
             100 * cap, best->w, best->length, best->veff, best->volume_l, 100 * best->eps, 100 * best->o.res,
             best->o.sx);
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
  t.DrawLatex(0.01, 0.52,
              Form("%d #times %d stainless modules, one %d-inch PMT per module end (%d PMTs): cell size for IBD", n, n,
                   pmt_inch, 2 * n * n));
  t.SetTextFont(42);
  t.SetTextSize(0.24);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(0.01, 0.12,
              Form("%.0f mm steel between cells (two module walls); optics from a single %d\" module (PTFE R = %.2f); IBD "
                   "truth deposits smeared by the 1 MeV resolution #times #sqrt{E}; prompt > 1, delayed 4-10 MeV.",
                   wall_mm, pmt_inch, reflectivity));
  body.cd();
  body.Divide(3, 2, 0.006, 0.01);

  const int colors[] = {kAzure + 2, kTeal + 3, kOrange + 7, kRed + 1, kMagenta + 2, kViolet + 1};
  const int markers[] = {20, 21, 22, 23, 33, 34};
  auto label = [](const char *s) {
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.13, 0.93, s);
  };
  // One curve per width; x = L [m] unless fx is given.
  auto panel = [&](int pad, const char *title, const char *xt, const char *yt, auto fx, auto fy, bool zero,
                   bool legend) {
    body.cd(pad);
    gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
    gPad->SetGrid();
    double x0 = 1e30, x1 = -1e30, y0 = 1e30, y1 = -1e30;
    for (auto &p : pts) {
      x0 = std::min(x0, fx(p));
      x1 = std::max(x1, fx(p));
      y0 = std::min(y0, fy(p));
      y1 = std::max(y1, fy(p));
    }
    if (zero) y0 = 0;
    const double dx = 0.06 * (x1 - x0), dy = y1 - y0;
    auto *h = gPad->DrawFrame(x0 - dx, y0 - (zero ? 0 : 0.08 * dy), x1 + dx, y1 + (legend ? 0.45 : 0.1) * dy);
    h->GetXaxis()->SetTitle(xt);
    h->GetYaxis()->SetTitle(yt);
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.052);
    h->GetYaxis()->SetTitleOffset(1.15);
    TLegend *lg = nullptr;
    if (legend) {
      lg = new TLegend(0.17, 0.70, 0.95, 0.88);
      lg->SetNColumns(3);
      lg->SetBorderSize(0);
      lg->SetFillStyle(0);
      lg->SetTextSize(0.042);
    }
    for (size_t k = 0; k < ws.size(); ++k) {
      auto *g = new TGraph();
      for (auto &p : pts)
        if (p.w == ws[k]) g->SetPoint(g->GetN(), fx(p), fy(p));
      g->SetLineColor(colors[k % 6]);
      g->SetMarkerColor(colors[k % 6]);
      g->SetMarkerStyle(markers[k % 6]);
      g->SetMarkerSize(1.5);
      g->SetLineWidth(3);
      g->Draw("LP");
      if (lg) lg->AddEntry(g, Form("W = %d", ws[k]), "lp");
    }
    if (lg) lg->Draw();
    label(title);
  };
  auto byL = [](const Point &p) { return p.length * 1e-3; };
  panel(1, "(a) Effective IBD volume", "Cell length L  [m]", "V_{eff} = V #times #varepsilon_{IBD}  [L]", byL,
        [](const Point &p) { return p.veff; }, true, true);
  panel(2, "(b) Energy resolution, 1 MeV e^{-}", "Cell length L  [m]", "#sigma_{68}/median after x corr.  [%]",
        byL, [](const Point &p) { return 100 * p.o.res; }, false, true);
  panel(3, "(c) Rate vs resolution (W curves, L along)", "Resolution at 1 MeV  [%]", "V_{eff}  [L]",
        [](const Point &p) { return 100 * p.o.res; }, [](const Point &p) { return p.veff; }, true, true);
  panel(4, "(d) IBD efficiency (smeared)", "Cell length L  [m]", "#varepsilon_{IBD}  [%]", byL,
        [](const Point &p) { return 100 * p.eps; }, false, true);
  panel(5, "(e) Position resolution along the cell", "Cell length L  [m]", "#sigma_{x}, |x| < 0.4 L  [mm]", byL,
        [](const Point &p) { return p.o.sx; }, true, true);
  panel(6, "(f) Light yield, 1 MeV e^{-} (single cell)", "Cell length L  [m]", "mean NPE  [PE]", byL,
        [](const Point &p) { return p.o.npe; }, true, true);

  const std::string out = out_dir;
  c.SaveAs((out + "/" + out_name + ".png").c_str());
  c.SaveAs((out + "/" + out_name + ".pdf").c_str());
  std::ofstream js(out + "/" + out_name + ".json");
  js << "{\n  \"n\": " << n << ",\n  \"pmt_inch\": " << pmt_inch << ",\n  \"pmts\": " << 2 * n * n
     << ",\n  \"steel_between_cells_mm\": " << wall_mm << ",\n  \"ptfe_reflectivity\": "
     << reflectivity << ",\n  \"prompt_min_mev\": 1,\n"
     << "  \"delayed_window_mev\": [4, 10],\n  \"points\": [\n";
  for (size_t i = 0; i < pts.size(); ++i) {
    auto &p = pts[i];
    js << "    {\"cell_width_mm\": " << p.w << ", \"cell_length_mm\": " << p.length << ", \"gdls_volume_l\": "
       << p.volume_l << ", \"res_1mev_x_corrected\": " << p.o.res << ", \"npe_mean_1mev\": " << p.o.npe
       << ", \"sigma_x_mm\": " << p.o.sx << ", \"eps_ibd_truth\": " << p.eps_truth << ", \"eps_ibd_smeared\": "
       << p.eps << ", \"v_eff_l\": " << p.veff << ", \"mass_t\": " << p.mass_t << "}"
       << (i + 1 < pts.size() ? ",\n" : "\n");
  }
  js << "  ]\n}\n";
}
