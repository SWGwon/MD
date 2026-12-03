// PTFE liner thickness rescan of the 10" 4 x 4 module (run_thickness_rescan.sh).
//   root -l -b -q 'rescan_thickness.C+("OUT_DIR")'
// OUT_DIR/ibd     IBD truth samples of every array stem
// OUT_DIR/optics  grid_t{0,5,10}_r{090,092,095}.json (scan_box_grid.C)
// For steel inner S x S x L, liner variant and flat reflectivity R:
//   active Gd-LS  W_a = S - 2 (B + T), L_a = L - 2 T   (B: dead Gd-LS behind)
//   optics        the active box of the matching set (t0: S, L; t5: S-20, L-10;
//                 t10: S-30, L-20); ptfe5_b0 (W_a = S - 10) is the mean of t0
//                 and t5, ptfe10_b0 (S - 20, L - 20) uses t5
//   IBD           eps = depth-binned prompt x delayed efficiency, deposits
//                 smeared by res sqrt(E) (analyze_module_size.C IbdEff),
//                 prompt > 1 MeV, delayed 4-10 MeV; V_eff = 16 W_a^2 L_a eps
//   mass          optimize_4x4.C MassTonnes (Gd-LS filling the steel, steel,
//                 PMTs, 1 t frame) + 16 V_PTFE (2.2 - 0.86); posts not included
// -> OUT_DIR/thickness_rescan.{png,pdf,json}, thickness_rescan_ratio.{png,pdf}
#include "../ibd_module_size/optimize_4x4.C"

#include <functional>

namespace {

struct Variant {
  const char *name, *label;
  double t, b;
  int set;  // optics set: 0 -> t0, 5 -> t5, 10 -> t10, -5 -> mean(t0, t5)
};

const Variant kVariants[] = {
    {"ref", "no liner (reference)", 0, 0, 0},
    {"ptfe5", "5 mm PTFE + 4.75 mm dead LS (design A)", 5, 4.75, 5},
    {"ptfe10", "10 mm PTFE + 4.75 mm dead LS (design A)", 10, 4.75, 10},
    {"ptfe5_b0", "5 mm PTFE on steel", 5, 0, -5},
    {"ptfe10_b0", "10 mm PTFE on steel", 10, 0, 5},
};
const int kS[] = {320, 360, 400};
const int kL[] = {2000, 2500, 3000};
const double kR[] = {0.90, 0.92, 0.95};

struct Row {
  int s, l;
  const Variant *v;
  double r, wa, la, v_l, res, npe, sx, eps, veff, mass;
};

}  // namespace

void rescan_thickness(const char *out_dir) {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(1);
  gStyle->SetPadTickY(1);
  gStyle->SetLabelSize(0.045, "XY");
  const std::string dir = out_dir;

  // optics[set][R index][(W, L)]
  std::map<int, std::vector<std::map<std::pair<int, int>, Optics>>> optics;
  for (int set : {0, 5, 10})
    for (double r : kR)
      optics[set].push_back(ReadOptics(dir + Form("/optics/grid_t%d_r%03d.json", set, int(std::lround(100 * r)))));
  auto opt = [&](int set, int ir, int s, int l) {
    const int dw = set == 0 ? 0 : set == 5 ? 20 : 30, dl = set == 0 ? 0 : set == 5 ? 10 : 20;
    auto &m = optics.at(set)[ir];
    auto it = m.find({s - dw, l - dl});
    if (it == m.end()) throw std::runtime_error(Form("no optics t%d R%.2f W=%d L=%d", set, kR[ir], s - dw, l - dl));
    return it->second;
  };

  std::vector<Row> rows;
  for (int s : kS)
    for (int l : kL)
      for (auto &v : kVariants) {
        Module m;
        m.stem = Form("array4x4_%d_L%d", s, l);
        if (v.t > 0) m.stem += Form("_ptfe%g", v.t) + std::string(v.b == 4.75 ? "" : Form("_b%g", v.b));
        m.w = 4 * s + 12;
        m.length = l;
        m.pmt = 10;
        m.e = Read(dir + "/ibd/" + m.stem + "_ibd_e.root", m, true);
        m.n = Read(dir + "/ibd/" + m.stem + "_ibd_n.root", m, false);
        const double wa = s - 2 * (v.b + v.t), la = l - 2 * v.t;
        const double vptfe = (std::pow(s - 2 * v.b, 2) * l - wa * wa * la) * 1e-6;  // L per module
        for (int ir = 0; ir < 3; ++ir) {
          Optics o;
          if (v.set >= 0) {
            o = opt(v.set, ir, s, l);
          } else {
            auto a = opt(0, ir, s, l), b = opt(5, ir, s, l);
            o = {(a.res + b.res) / 2, (a.npe + b.npe) / 2, (a.sx + b.sx) / 2};
          }
          Row row{s, l, &v, kR[ir], wa, la, 16 * wa * wa * la * 1e-6, o.res, o.npe, o.sx, 0, 0, 0};
          row.eps = IbdEff(m, 4, o.res);
          row.veff = row.v_l * row.eps;
          row.mass = MassTonnes(s, l, 4, 4, 10) + 16 * vptfe * (2.2 - 0.86) * 1e-3;
          rows.push_back(row);
        }
      }

  printf("%4s %5s %-10s %5s %6s %6s %7s %6s %5s %5s %6s %7s %6s\n", "S", "L", "variant", "R", "W_a", "L_a",
         "V[L]", "res", "NPE", "sx", "eps", "Veff", "mass");
  for (auto &r : rows)
    printf("%4d %5d %-10s %5.2f %6.1f %6.0f %7.0f %5.1f%% %5.0f %5.0f %5.1f%% %7.0f %5.2ft\n", r.s, r.l, r.v->name,
           r.r, r.wa, r.la, r.v_l, 100 * r.res, r.npe, r.sx, 100 * r.eps, r.veff, r.mass);

  std::ofstream js(dir + "/thickness_rescan.json");
  js << "{\n  \"array\": \"4x4, 10-inch R7081, 4 mm steel between cells\",\n"
     << "  \"prompt_min_mev\": 1,\n  \"delayed_window_mev\": [4, 10],\n  \"rows\": [\n";
  for (size_t i = 0; i < rows.size(); ++i) {
    auto &r = rows[i];
    js << Form("    {\"steel_inner_mm\": %d, \"steel_length_mm\": %d, \"variant\": \"%s\", \"ptfe_mm\": %g, "
               "\"dead_ls_mm\": %g, \"reflectivity\": %.2f, \"active_width_mm\": %.1f, \"active_length_mm\": %.0f, "
               "\"active_gdls_l\": %.1f, \"res_1mev_x_corrected\": %.5f, \"npe_mean_1mev\": %.1f, "
               "\"sigma_x_mm\": %.1f, \"eps_ibd_smeared\": %.5f, \"v_eff_l\": %.1f, \"mass_t\": %.3f}",
               r.s, r.l, r.v->name, r.v->t, r.v->b, r.r, r.wa, r.la, r.v_l, r.res, r.npe, r.sx, r.eps, r.veff,
               r.mass)
       << (i + 1 < rows.size() ? ",\n" : "\n");
  }
  js << "  ]\n}\n";

  // ---- figures --------------------------------------------------------------
  const int colors[] = {kGray + 2, kAzure + 2, kRed + 1, kTeal + 3, kOrange + 7};
  const int markers[] = {20, 21, 22, 25, 26};
  const int rstyle[] = {2, 9, 1};  // R = 0.90 dashed, 0.92 dash-dot, 0.95 solid
  auto frame = [](double x0, double x1, double y0, double y1, const char *xt, const char *yt, const char *title) {
    gPad->SetMargin(0.14, 0.04, 0.13, 0.09);
    gPad->SetGrid();
    auto *h = gPad->DrawFrame(x0, y0, x1, y1);
    h->GetXaxis()->SetTitle(xt);
    h->GetYaxis()->SetTitle(yt);
    h->GetXaxis()->SetTitleSize(0.05);
    h->GetYaxis()->SetTitleSize(0.052);
    h->GetYaxis()->SetTitleOffset(1.2);
    TLatex l;
    l.SetNDC();
    l.SetTextSize(0.055);
    l.SetTextFont(62);
    l.DrawLatex(0.14, 0.93, title);
  };
  auto get = [&](int s, int l, const char *vn, double r) -> const Row & {
    for (auto &x : rows)
      if (x.s == s && x.l == l && std::string(x.v->name) == vn && std::abs(x.r - r) < 1e-6) return x;
    throw std::runtime_error("missing row");
  };
  auto curve = [&](int s, const Variant &v, double r, auto fy, int color, int marker, int style) {
    auto *g = new TGraph();
    for (int l : kL) g->SetPoint(g->GetN(), l * 1e-3, fy(get(s, l, v.name, r)));
    g->SetLineColor(color);
    g->SetMarkerColor(color);
    g->SetMarkerStyle(marker);
    g->SetMarkerSize(1.4);
    g->SetLineWidth(3);
    g->SetLineStyle(style);
    g->Draw("LP");
    return g;
  };
  auto yrange = [&](auto fy, int s_only) {
    double lo = 1e30, hi = -1e30;
    for (auto &x : rows)
      if (s_only == 0 || x.s == s_only) lo = std::min(lo, fy(x)), hi = std::max(hi, fy(x));
    return std::make_pair(lo, hi);
  };

  {
    TCanvas c("c", "", 2100, 1300);
    TPad header("header", "", 0, 0.92, 1, 1), body("body", "", 0, 0, 1, 0.92);
    header.Draw();
    body.Draw();
    header.cd();
    TLatex t;
    t.SetNDC();
    t.SetTextFont(62);
    t.SetTextSize(0.40);
    t.DrawLatex(0.01, 0.52, "4 #times 4 steel modules (10\" R7081 each end): PTFE liner thickness, steel inner 360 mm");
    t.SetTextFont(42);
    t.SetTextSize(0.24);
    t.SetTextColor(kGray + 2);
    t.DrawLatex(0.01, 0.12,
                "Liner taken out of the Gd-LS (dead Gd-LS behind the plates does not scintillate); flat R on every "
                "border; lines: R = 0.95 solid, 0.92 dash-dot, 0.90 dashed. IBD: prompt > 1, delayed 4-10 MeV.");
    body.cd();
    body.Divide(3, 2, 0.006, 0.01);
    const int s = 360;
    struct P {
      const char *title, *yt;
      std::function<double(const Row &)> f;
    };
    std::vector<P> panels = {
        {"(a) Effective IBD volume", "V_{eff} = V_{active} #times #varepsilon_{IBD}  [L]",
         [](const Row &r) { return r.veff; }},
        {"(b) Active Gd-LS volume (16 cells)", "V_{active}  [L]", [](const Row &r) { return r.v_l; }},
        {"(c) IBD efficiency (smeared)", "#varepsilon_{IBD}  [%]", [](const Row &r) { return 100 * r.eps; }},
        {"(d) Energy resolution, 1 MeV e^{-}", "#sigma/E after x corr.  [%]",
         [](const Row &r) { return 100 * r.res; }},
        {"(e) Position resolution along the cell", "#sigma_{x}, |x| < 0.4 L  [mm]",
         [](const Row &r) { return r.sx; }},
        {"(f) Light yield, 1 MeV e^{-}", "mean NPE  [PE]", [](const Row &r) { return r.npe; }},
    };
    for (size_t k = 0; k < panels.size(); ++k) {
      body.cd(k + 1);
      auto [lo, hi] = yrange(panels[k].f, s);
      const double d = hi - lo;
      frame(1.85, 3.15, k < 2 ? 0 : lo - 0.08 * d, hi + 0.45 * d, "Steel inner length L  [m]", panels[k].yt,
            panels[k].title);
      TLegend *lg = k == 0 || k == 3 ? new TLegend(0.17, 0.66, 0.95, 0.89) : nullptr;
      if (lg) {
        lg->SetBorderSize(0);
        lg->SetFillStyle(0);
        lg->SetTextSize(0.037);
      }
      for (int iv = 0; iv < 5; ++iv)
        for (int ir = 0; ir < 3; ++ir) {
          auto *g = curve(s, kVariants[iv], kR[ir], panels[k].f, colors[iv], markers[iv], rstyle[ir]);
          if (lg && ir == 2) lg->AddEntry(g, kVariants[iv].label, "lp");
        }
      if (lg) lg->Draw();
    }
    c.SaveAs((dir + "/thickness_rescan.png").c_str());
    c.SaveAs((dir + "/thickness_rescan.pdf").c_str());
  }

  {  // liner cost relative to no liner, all S, mean over R
    TCanvas c("c2", "", 2100, 700);
    c.Divide(3, 1, 0.006, 0.01);
    for (int is = 0; is < 3; ++is) {
      c.cd(is + 1);
      frame(1.85, 3.15, 0.70, 1.02, "Steel inner length L  [m]", "V_{eff} / V_{eff}(no liner)",
            Form("(%c) steel inner %d mm (cell pitch %d)", 'a' + is, kS[is], kS[is] + 4));
      TLegend *lg = is == 0 ? new TLegend(0.17, 0.15, 0.95, 0.40) : nullptr;
      if (lg) {
        lg->SetBorderSize(0);
        lg->SetFillStyle(0);
        lg->SetTextSize(0.040);
      }
      for (int iv = 1; iv < 5; ++iv) {
        auto *g = new TGraph();
        for (int l : kL) {
          double q = 0;
          for (double r : kR) q += get(kS[is], l, kVariants[iv].name, r).veff / get(kS[is], l, "ref", r).veff;
          g->SetPoint(g->GetN(), l * 1e-3, q / 3);
        }
        g->SetLineColor(colors[iv]);
        g->SetMarkerColor(colors[iv]);
        g->SetMarkerStyle(markers[iv]);
        g->SetMarkerSize(1.5);
        g->SetLineWidth(3);
        g->Draw("LP");
        if (lg) lg->AddEntry(g, kVariants[iv].label, "lp");
      }
      if (lg) lg->Draw();
    }
    c.SaveAs((dir + "/thickness_rescan_ratio.png").c_str());
    c.SaveAs((dir + "/thickness_rescan_ratio.pdf").c_str());
  }
}
