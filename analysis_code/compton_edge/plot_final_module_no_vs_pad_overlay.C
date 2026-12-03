#include <TCanvas.h>
#include <TColor.h>
#include <TFile.h>
#include <TH1D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TString.h>
#include <TStyle.h>

#include <algorithm>
#include <iostream>

namespace {

TH1D *positive_unit_area(const TH1D *input, const char *name, double xMin, double xMax) {
    if (!input) return nullptr;
    TH1D *output = static_cast<TH1D *>(input->Clone(name));
    output->SetDirectory(nullptr);
    for (int bin = 1; bin <= output->GetNbinsX(); ++bin) {
        output->SetBinContent(bin, std::max(0.0, output->GetBinContent(bin)));
    }
    const int first = output->GetXaxis()->FindFixBin(xMin + 1.0e-9);
    const int last = output->GetXaxis()->FindFixBin(xMax - 1.0e-9);
    const double integral = output->Integral(first, last);
    if (integral > 0.0) output->Scale(1.0 / integral);
    return output;
}

}  // namespace

void plot_final_module_no_vs_pad_overlay(
    const char *noCouplingFile,
    const char *opticalPadFile,
    const char *sourceLabel,
    double xMin,
    double xMax,
    double noCouplingEdge,
    double opticalPadEdge,
    const char *outPng,
    const char *coupledLabel = "Optical pad",
    const char *coupledColorHex = "#E56A2F") {
    TFile noInput(noCouplingFile);
    TFile padInput(opticalPadFile);
    if (noInput.IsZombie() || padInput.IsZombie()) {
        std::cerr << "Error opening comparison histogram input." << std::endl;
        return;
    }

    TH1D *noHist = positive_unit_area(
        static_cast<TH1D *>(noInput.Get("hTotalSub")), "hNoCouplingUnitArea", xMin, xMax);
    TH1D *padHist = positive_unit_area(
        static_cast<TH1D *>(padInput.Get("hTotalSub")), "hOpticalPadUnitArea", xMin, xMax);
    if (!noHist || !padHist) {
        std::cerr << "Error: hTotalSub is missing." << std::endl;
        delete noHist;
        delete padHist;
        return;
    }

    const int noColor = TColor::GetColor("#667085");
    const int padColor = TColor::GetColor(coupledColorHex);
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");

    TCanvas canvas("cFinalModuleNoVsPad", "", 960, 620);
    canvas.SetLeftMargin(0.125);
    canvas.SetRightMargin(0.035);
    canvas.SetTopMargin(0.115);
    canvas.SetBottomMargin(0.14);
    canvas.SetTicks(1, 1);
    canvas.SetGridy(true);

    noHist->SetTitle(Form("%s;Total nominal NPE;Unit-area counts", sourceLabel));
    noHist->GetXaxis()->SetRangeUser(xMin, xMax);
    noHist->SetMinimum(0.0);
    const double ymax = 1.22 * std::max(noHist->GetMaximum(), padHist->GetMaximum());
    noHist->SetMaximum(ymax);
    noHist->SetLineColor(noColor);
    noHist->SetLineWidth(4);
    noHist->SetFillStyle(0);
    noHist->GetXaxis()->SetTitleSize(0.050);
    noHist->GetYaxis()->SetTitleSize(0.050);
    noHist->GetXaxis()->SetLabelSize(0.040);
    noHist->GetYaxis()->SetLabelSize(0.040);
    noHist->GetXaxis()->SetTitleOffset(1.05);
    noHist->GetYaxis()->SetTitleOffset(1.12);
    noHist->Draw("HIST");

    padHist->SetLineColor(padColor);
    padHist->SetLineWidth(4);
    padHist->SetFillStyle(0);
    padHist->Draw("HIST SAME");

    TLine noEdgeLine(noCouplingEdge, 0.0, noCouplingEdge, 0.83 * ymax);
    noEdgeLine.SetLineColor(noColor);
    noEdgeLine.SetLineWidth(3);
    noEdgeLine.SetLineStyle(7);
    noEdgeLine.Draw();

    TLine padEdgeLine(opticalPadEdge, 0.0, opticalPadEdge, 0.92 * ymax);
    padEdgeLine.SetLineColor(padColor);
    padEdgeLine.SetLineWidth(4);
    padEdgeLine.SetLineStyle(7);
    padEdgeLine.Draw();

    TLegend legend(0.56, 0.68, 0.94, 0.89);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.SetTextFont(42);
    legend.SetTextSize(0.037);
    legend.AddEntry(noHist, "No coupling", "l");
    legend.AddEntry(padHist, coupledLabel, "l");
    legend.AddEntry(&noEdgeLine, Form("Edge %.1f #rightarrow %.1f NPE", noCouplingEdge, opticalPadEdge), "l");
    legend.Draw();

    TLatex note;
    note.SetNDC(true);
    note.SetTextFont(42);
    note.SetTextSize(0.030);
    note.SetTextColor(TColor::GetColor("#667085"));
    note.DrawLatex(0.13, 0.925, "Each condition: source - TTT-elapsed-time scaled BG");

    canvas.SaveAs(outPng);
    TString pdfPath(outPng);
    if (pdfPath.EndsWith(".png")) pdfPath.ReplaceAll(".png", ".pdf");
    canvas.SaveAs(pdfPath.Data());

    delete noHist;
    delete padHist;
}
