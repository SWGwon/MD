// Proposed transport-proof 10-inch end cap of the MD box: axial section of
// the +x end, to scale in mm (x outward from the Gd-LS end face, y radial).
// The optical stack (aperture, 15 mm acrylic at the apex, 3 mm cast gel,
// R7081 outline) is the one simulated by make_macros.py --pmt 10; the
// mechanical parts (flange, seals, clamp ring, retention, housing) are the
// design proposal and are not in the simulation.
//   root -l -b -q 'draw_endcap10.C(260, "out_dir")'
#include <TArrow.h>
#include <TBox.h>
#include <TCanvas.h>
#include <TEllipse.h>
#include <TLatex.h>
#include <TLine.h>
#include <TPolyLine.h>
#include <TStyle.h>

#include <cmath>
#include <string>
#include <vector>

namespace {

// RAT r7081 outer glass radius at local z (equator 0, apex +96.7 mm).
double Rho(double z) {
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

void Box(double x1, double y1, double x2, double y2, int fill, int line = -1, int style = 1001) {
  auto *b = new TBox(x1, y1, x2, y2);
  b->SetFillColor(fill);
  b->SetFillStyle(style);
  b->SetLineColor(line < 0 ? fill : line);
  b->Draw("l");
}

// Mirror-symmetric box about the axis.
void Box2(double x1, double r1, double x2, double r2, int fill, int line = -1, int style = 1001) {
  Box(x1, r1, x2, r2, fill, line, style);
  Box(x1, -r2, x2, -r1, fill, line, style);
}

void Poly(const std::vector<double> &x, const std::vector<double> &y, int fill, int line) {
  auto *p = new TPolyLine(int(x.size()), const_cast<double *>(x.data()), const_cast<double *>(y.data()));
  p->SetFillColor(fill);
  p->SetLineColor(line);
  p->Draw("f");
  auto *q = (TPolyLine *)p->Clone();
  q->SetFillStyle(0);
  q->Draw();
}

// Label at (tx, ty), left-aligned; the arrow leaves from the end of the text
// when the target lies to its right, otherwise from its start.
void Callout(double x, double y, double tx, double ty, const char *text) {
  TLatex l;
  l.SetTextSize(0.016);
  l.SetTextAlign(12);
  auto *lt = l.DrawLatex(tx, ty, text);
  const double x0 = x > tx ? tx + lt->GetXsize() + 3 : tx - 3;
  auto *a = new TArrow(x0, ty, x, y, 0.008, "|>");
  a->SetLineColor(kGray + 3);
  a->SetFillColor(kGray + 3);
  a->SetLineWidth(1);
  a->Draw();
}

}  // namespace

void draw_endcap10(double w = 260, const char *out_dir = ".") {
  gStyle->SetOptStat(0);
  const double h = w / 2;
  const double t_fl = 15;       // end flange
  const double r_ap = std::min(h - 1, 125.0);
  const double x_face = t_fl;   // acrylic face on the flange
  const double x_apex = x_face + 15, x_gl = x_apex + 3;  // cup apex, glass apex
  const double x_eq = x_gl + 96.7;                       // PMT equator
  const double r_g = 140, r_lip = 172, t_lip = 22;
  const double x_lip = x_face + t_lip;

  TCanvas c("c", "", 2000, 1700);
  c.SetFillColor(kWhite);
  c.Range(-150, -330, 560, 273.5);

  const int c_ls = TColor::GetColor("#9cc3f0"), c_ss = TColor::GetColor("#8a929c"),
            c_acr = TColor::GetColor("#d9f2f7"), c_gel = TColor::GetColor("#f6b26b"),
            c_pmt = TColor::GetColor("#4a4f57"), c_mu = TColor::GetColor("#6aa84f"),
            c_hs = TColor::GetColor("#c9b28f"), c_pe = TColor::GetColor("#f3e9a6"),
            c_ptfe = TColor::GetColor("#ffffff");

  // Gd-LS and vessel walls (3 mm SUS316L; the simulation uses 2 mm)
  Box(-140, -h, 0, h, c_ls);
  Box2(-140, h, 0, h + 3, c_ss);
  // End flange: welded SUS316L plate with the aperture bore (Gd-LS filled, PTFE lined)
  Box2(0, r_ap, t_fl, std::max(h + 3, 215.0), c_ss);
  Box(0, -r_ap, t_fl, r_ap, c_ls);
  Box2(0, r_ap - 0.8, t_fl, r_ap, c_ptfe, kGray + 2);
  // Acrylic light guide: lip + body with the concave cup
  std::vector<double> gx, gy;
  gx = {x_face, x_face, x_lip, x_lip, x_eq, x_eq};
  gy = {0, r_lip, r_lip, r_g, r_g, 0};
  std::vector<double> ux, uy;  // cup = glass + 3 mm
  for (double z = 0; z < 99.7; z += 1) {
    double r = 0;
    for (int k = -6; k <= 6; ++k) {
      double dz = 3.0 * k / 6;
      if (z + dz <= 96.7 && z + dz >= 0) r = std::max(r, Rho(z + dz) + std::sqrt(9 - dz * dz));
    }
    ux.push_back(x_eq - z);
    uy.push_back(r);
  }
  ux.push_back(x_apex);
  uy.push_back(0);
  for (int s : {1, -1}) {
    std::vector<double> px, py;
    for (size_t i = 0; i < gx.size(); ++i) {
      px.push_back(gx[i]);
      py.push_back(s * gy[i]);
    }
    std::vector<double> cx = px, cy = py;
    // Close along the cup surface from the equator back to the apex.
    for (size_t i = 0; i < ux.size(); ++i) {
      cx.push_back(ux[i]);
      cy.push_back(s * uy[i]);
    }
    cx.push_back(x_face);
    cy.push_back(0);
    Poly(cx, cy, c_acr, kAzure + 2);
  }
  // Cast gel (3 mm) and the PMT glass
  {
    std::vector<double> px, py;
    for (size_t i = 0; i < ux.size(); ++i) {
      px.push_back(ux[i]);
      py.push_back(uy[i]);
    }
    for (int i = ux.size() - 1; i >= 0; --i) {
      px.push_back(ux[i]);
      py.push_back(-uy[i]);
    }
    Poly(px, py, c_gel, c_gel);
    std::vector<double> bx, by;
    for (double z = 96.7; z >= -142; z -= 1) {
      bx.push_back(x_eq - z);
      by.push_back(Rho(z));
    }
    for (double z = -142; z <= 96.7; z += 1) {
      bx.push_back(x_eq - z);
      by.push_back(-Rho(z));
    }
    Poly(bx, by, c_pmt, kBlack);
    Box(x_eq + 142, -40, x_eq + 200, 40, kGray + 3);  // base / divider
  }
  // Double O-ring face seal with an interspace leak-check port
  for (double r : {138.0, 152.0})
    for (int s : {1, -1}) {
      auto *e = new TEllipse(x_face - 1.6, s * r, 2.6, 2.6);
      e->SetFillColor(kBlack);
      e->Draw();
    }
  for (int s : {1, -1}) {
    auto *ln = new TLine(x_face - 1.5, s * 145, x_face - 1.5, s * 214);
    ln->SetLineColor(kRed + 1);
    ln->SetLineStyle(2);
    ln->SetLineWidth(2);
    ln->Draw();
  }
  // Clamp ring with metal compression stops, bolts outside the acrylic
  Box2(x_lip, r_g + 2, x_lip + 20, 215, c_ss, kGray + 3);
  Box2(x_face, r_lip + 2, x_lip, 215, c_ss, kGray + 3, 3004);  // stop spacer
  for (int s : {1, -1}) Box(-0, s * 190 - 4, x_lip + 28, s * 190 + 4, kGray + 3);
  // Mu-metal shield and light-tight housing
  Box2(x_lip + 20, r_g + 6, x_eq + 120, r_g + 8, c_mu);
  Box2(x_lip + 20, 196, x_eq + 230, 199, kGray + 1);
  Box(x_eq + 227, -199, x_eq + 230, 199, kGray + 1);
  // Spring retention: contoured shoulder ring, springs, rear plate, tie rods
  {
    const double xs = x_eq + 48, xr = x_eq + 175;
    for (int s : {1, -1}) {
      std::vector<double> px = {xs - 10, xs + 12, xs + 12, xs - 10}, py;
      py = {s * (Rho(-38) + 0.5), s * (Rho(-60) + 0.5), s * 124.0, s * 124.0};
      Poly(px, py, c_pe, kOrange + 3);
      Box(xs + 12, s * 96, xr, s * 110, kWhite, kGray + 3, 0);
      auto *sp = new TPolyLine();
      int k = 0;
      for (double x = xs + 12; x <= xr; x += 6, ++k) sp->SetPoint(k, x, s * (103 + (k % 2 ? 7 : -7)));
      sp->SetLineColor(kRed + 2);
      sp->SetLineWidth(2);
      sp->Draw();
      Box(x_lip + 20, s * 168 - 3, xr + 6, s * 168 + 3, kGray + 2);  // tie rod
    }
    Box(xr, -172, xr + 8, 172, kGray + 2);
    Box(xr + 8, -50, xr + 60, 50, kGray + 2, kGray + 3, 3005);  // cable strain relief
  }

  // Axis, labels and dimensions
  auto *ax = new TLine(-140, 0, 400, 0);
  ax->SetLineStyle(4);
  ax->SetLineColor(kGray + 1);
  ax->Draw();
  TLatex t;
  t.SetTextFont(62);
  t.SetTextSize(0.024);
  t.DrawLatex(-142, 258, "Proposed 10-inch end cap (axial section, +x end, scale 1:1 in mm)");
  t.SetTextFont(42);
  t.SetTextSize(0.016);
  t.SetTextColor(kGray + 2);
  t.DrawLatex(-142, 243,
              Form("Box W = %.0f mm. Simulated optics: aperture r = %.0f mm, 15 mm acrylic at the apex, 3 mm gel, "
                   "R7081 bulb. Mechanical parts are the design proposal.",
                   w, r_ap));
  t.SetTextColor(kBlack);
  t.SetTextSize(0.02);
  t.DrawLatex(-130, h - 22, "Gd-LS");

  Callout(-60, h + 1.5, -140, 152, "SUS316L vessel, 3 mm");
  Callout(13.4, 152, -140, 180, "double O-ring (FKM / PTFE-encap.)");
  Callout(x_face - 1.5, 200, -140, 208, "interspace leak-check port");
  Callout(7, 214, -140, 230, "welded end flange 15 mm, PTFE-lined bore");
  Callout(x_face + 8, -60, -140, -158, "acrylic face 15 mm");
  Callout(4, -190, -140, -190, "M8 bolts outside acrylic");
  Callout(x_lip + 10, -208, -140, -222, "clamp ring + metal compression stop");
  Callout(x_eq - 60, -Rho(60) - 1.5, -140, -262, "cast optical gel 3 mm (dry coupling, bonded with primer)");
  Callout(x_eq - 10, -r_g + 5, -140, -295, "machined acrylic light guide: cup = bulb + 3 mm");
  Callout(x_eq + 229, 196, 375, 222, "light-tight can, N_{2} purge");
  Callout(x_eq + 80, r_g + 7, 375, 205, "mu-metal shield");
  Callout(x_eq + 55, 118, 375, 170, "contoured PE shoulder ring");
  Callout(x_eq + 120, 110, 375, 135, "3 preload springs (~150 N)");
  Callout(x_eq + 30, 40, 375, 60, "Hamamatsu R7081 (10 inch)");
  Callout(x_eq + 225, 0, 375, 20, "cable gland + strain relief");
  Callout(x_eq + 179, -150, 375, -150, "rear plate on tie rods");

  t.SetTextSize(0.016);
  t.SetTextColor(kGray + 3);
  t.DrawLatex(215, -238, "Not shown: vessel-top fill port with an expansion");
  t.DrawLatex(215, -256, "bellows or FEP bladder (>= 1.5 L), so no free liquid");
  t.DrawLatex(215, -274, "surface sloshes during transport; wire-rope isolators");
  t.DrawLatex(215, -292, "under the shield; PMT pre-load set before the gel cures.");

  c.SaveAs(Form("%s/endcap10_design.png", out_dir));
  c.SaveAs(Form("%s/endcap10_design.pdf", out_dir));
}
