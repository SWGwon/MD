// Length x width maps of a grid scan JSON (one point per line, as written by
// scan_box_grid.C or ibd_module_size/optimize_4x4.C).
//   root -l -b -q 'plot_grid_2d.C+("scan.json", "out_stem", "title", "subtitle",
//                  "length_key", "width_key", "metrics", "marks", hatch_below_w)'
// metrics: "key|panel title|printf format|scale;..." (up to 6 panels, 3 x 2);
//          the value shown is scale x JSON value.
// marks:   "L:W:label;..." cells outlined and named in the header.
// hatch_below_w: cells with W below this are hatched (0: none).
// Colour: one sequential hue, light = small, dark = large, per panel.
// -> out_stem.{png,pdf}
#include <TBox.h>
#include <TCanvas.h>
#include <TColor.h>
#include <TH2D.h>
#include <TLatex.h>
#include <TPad.h>
#include <TStyle.h>

#include <algorithm>
#include <fstream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

std::vector<std::string> Split(const std::string &s, char sep) {
  std::vector<std::string> out;
  std::stringstream ss(s);
  std::string t;
  while (std::getline(ss, t, sep))
    if (!t.empty()) out.push_back(t);
  return out;
}

double Field(const std::string &line, const std::string &key) {
  std::smatch m;
  if (!std::regex_search(line, m, std::regex("\"" + key + "\": ([-0-9.eE+]+)")))
    throw std::runtime_error("no " + key + " in: " + line);
  return std::stod(m[1]);
}

}  // namespace

void plot_grid_2d(const char *json, const char *out_stem, const char *title, const char *subtitle,
                  const char *length_key, const char *width_key, const char *metrics, const char *marks = "",
                  double hatch_below_w = 0) {
  gStyle->SetOptStat(0);
  gStyle->SetPadTickX(0);
  gStyle->SetPadTickY(0);

  // Single-hue sequential ramp (light to dark blue).
  double stops[] = {0.0, 0.5, 1.0};
  double r[] = {0.92, 0.44, 0.04};
  double g[] = {0.95, 0.66, 0.24};
  double b[] = {0.98, 0.86, 0.47};
  const int ncol = 100;
  const int first = TColor::CreateGradientColorTable(3, stops, r, g, b, ncol);
  std::vector<int> pal(ncol);
  for (int i = 0; i < ncol; ++i) pal[i] = first + i;
  gStyle->SetPalette(ncol, pal.data());

  // Read the points.
  std::ifstream in(json);
  if (!in) throw std::runtime_error(std::string("cannot read ") + json);
  std::vector<std::string> lines;
  std::set<int> ls, ws;
  std::string line;
  while (std::getline(in, line))
    if (line.find("\"" + std::string(length_key) + "\"") != std::string::npos) {
      lines.push_back(line);
      ls.insert(int(Field(line, length_key)));
      ws.insert(int(Field(line, width_key)));
    }
  if (lines.empty()) throw std::runtime_error("no points in " + std::string(json));
  const std::vector<int> lv(ls.begin(), ls.end()), wv(ws.begin(), ws.end());
  auto ix = [&](int v, const std::vector<int> &a) { return int(std::find(a.begin(), a.end(), v) - a.begin()) + 1; };

  struct Mark {
    int l, w;
    std::string label;
  };
  std::vector<Mark> mk;
  for (auto &m : Split(marks, ';')) {
    auto f = Split(m, ':');
    if (f.size() != 3) throw std::runtime_error("bad mark: " + m);
    mk.push_back({std::stoi(f[0]), std::stoi(f[1]), f[2]});
  }

  TCanvas c("c", "", 2100, 1300);
  c.SetFillColor(kWhite);
  TPad header("header", "", 0, 0.90, 1, 1);
  TPad body("body", "", 0, 0, 1, 0.90);
  header.Draw();
  body.Draw();
  header.cd();
  TLatex t;
  t.SetNDC();
  t.SetTextFont(62);
  t.SetTextSize(0.34);
  t.DrawLatex(0.01, 0.60, title);
  t.SetTextFont(42);
  t.SetTextSize(0.20);
  t.SetTextColor(kGray + 2);
  std::string sub = subtitle;
  if (!mk.empty()) {
    sub += "   Outlined:";
    for (auto &m : mk) sub += Form(" %s = W %d, L %d;", m.label.c_str(), m.w, m.l);
    sub.pop_back();
  }
  if (hatch_below_w > 0) sub += Form("   Hatched: W < %.0f mm.", hatch_below_w);
  t.DrawLatex(0.01, 0.18, sub.c_str());

  body.cd();
  body.Divide(3, 2, 0.006, 0.012);
  const auto ms = Split(metrics, ';');
  if (ms.size() > 6) throw std::runtime_error("at most 6 metrics");
  for (size_t k = 0; k < ms.size(); ++k) {
    auto f = Split(ms[k], '|');
    if (f.size() != 4) throw std::runtime_error("bad metric: " + ms[k]);
    const double scale = std::stod(f[3]);
    body.cd(k + 1);
    gPad->SetMargin(0.13, 0.03, 0.12, 0.10);
    auto *h = new TH2D(Form("h%zu", k), "", lv.size(), 0.5, lv.size() + 0.5, wv.size(), 0.5, wv.size() + 0.5);
    for (auto &ln : lines)
      h->SetBinContent(ix(int(Field(ln, length_key)), lv), ix(int(Field(ln, width_key)), wv),
                       scale * Field(ln, f[0]));
    for (size_t i = 0; i < lv.size(); ++i) h->GetXaxis()->SetBinLabel(i + 1, Form("%d", lv[i]));
    for (size_t i = 0; i < wv.size(); ++i) h->GetYaxis()->SetBinLabel(i + 1, Form("%d", wv[i]));
    h->GetXaxis()->SetTitle("Length L  [mm]");
    h->GetYaxis()->SetTitle("Width W  [mm]");
    h->GetXaxis()->SetLabelSize(0.060);
    h->GetYaxis()->SetLabelSize(0.060);
    h->GetXaxis()->SetTitleSize(0.050);
    h->GetYaxis()->SetTitleSize(0.050);
    h->GetXaxis()->SetTitleOffset(1.05);
    h->GetYaxis()->SetTitleOffset(1.20);
    h->GetXaxis()->SetTickLength(0);
    h->GetYaxis()->SetTickLength(0);
    const double lo = h->GetMinimum(), hi = h->GetMaximum();
    h->SetMinimum(lo - 0.02 * (hi - lo));
    h->SetMaximum(hi);
    h->Draw("COL");

    // Hatching for mechanically excluded widths.
    if (hatch_below_w > 0)
      for (size_t j = 0; j < wv.size(); ++j)
        if (wv[j] < hatch_below_w) {
          auto *bx = new TBox(0.5, j + 0.5, lv.size() + 0.5, j + 1.5);
          bx->SetFillStyle(3354);
          bx->SetFillColor(kGray + 1);
          bx->Draw();
        }
    // Cell values: dark ink on light cells, white on dark cells.
    TLatex v;
    v.SetTextAlign(22);
    v.SetTextFont(42);
    v.SetTextSize(std::min(0.075, 0.42 / lv.size()));
    for (size_t i = 0; i < lv.size(); ++i)
      for (size_t j = 0; j < wv.size(); ++j) {
        const double z = h->GetBinContent(i + 1, j + 1);
        v.SetTextColor((z - lo) / (hi - lo + 1e-12) > 0.55 ? kWhite : TColor::GetColor("#1f2933"));
        v.DrawLatex(i + 1, j + 1, Form(f[2].c_str(), z));
      }
    for (auto &m : mk) {
      const int i = ix(m.l, lv), j = ix(m.w, wv);
      if (i > int(lv.size()) || j > int(wv.size())) continue;
      auto *bx = new TBox(i - 0.47, j - 0.47, i + 0.47, j + 0.47);
      bx->SetFillStyle(0);
      bx->SetLineColor(TColor::GetColor("#d1495b"));
      bx->SetLineWidth(5);
      bx->Draw();
      TLatex n;
      n.SetTextAlign(13);
      n.SetTextSize(0.040);
      n.SetTextFont(62);
      n.SetTextColor(TColor::GetColor("#d1495b"));
      n.DrawLatex(i - 0.44, j + 0.44, m.label.c_str());
    }
    TLatex lab;
    lab.SetNDC();
    lab.SetTextFont(62);
    lab.SetTextSize(0.056);
    lab.DrawLatex(0.13, 0.925, f[1].c_str());
  }
  c.SaveAs(Form("%s.png", out_stem));
  c.SaveAs(Form("%s.pdf", out_stem));
}
