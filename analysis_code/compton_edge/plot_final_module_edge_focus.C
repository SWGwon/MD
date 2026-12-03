#include <TCanvas.h>
#include <TFile.h>
#include <TF1.h>
#include <TH1D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TStyle.h>

#include <algorithm>
#include <iostream>

void plot_final_module_edge_focus(
    const char *histFile,
    const char *fitFile,
    const char *sourceLabel,
    double xMax,
    double edge,
    double edgeRangeRms,
    const char *outPng) {
    TFile histInput(histFile);
    TFile fitInput(fitFile);
    if (histInput.IsZombie() || fitInput.IsZombie()) {
        std::cerr << "Error opening input ROOT file." << std::endl;
        return;
    }
    TH1D *input = static_cast<TH1D*>(histInput.Get("hTotalSub"));
    TF1 *inputFit = static_cast<TF1*>(fitInput.Get("fComptonEdgeErfc"));
    if (!input || !inputFit) {
        std::cerr << "Error: missing hTotalSub or fComptonEdgeErfc." << std::endl;
        return;
    }

    TH1D *hist = static_cast<TH1D*>(input->Clone("hSlideEdgeFocus"));
    hist->SetDirectory(nullptr);
    TF1 *fit = static_cast<TF1*>(inputFit->Clone("fSlideEdgeFocus"));

    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");
    TCanvas canvas("cFinalModuleEdgeFocus", "", 960, 600);
    canvas.SetLeftMargin(0.12);
    canvas.SetRightMargin(0.035);
    canvas.SetTopMargin(0.12);
    canvas.SetBottomMargin(0.14);
    canvas.SetTicks(1, 1);
    canvas.SetGridx(false);
    canvas.SetGridy(true);

    hist->GetXaxis()->SetRangeUser(0.0, xMax);
    hist->SetMinimum(std::min(0.0, 1.08 * hist->GetMinimum()));
    hist->SetMaximum(1.18 * hist->GetMaximum());
    hist->SetTitle(Form("%s;Total NPE;BG-subtracted counts", sourceLabel));
    hist->SetMarkerStyle(20);
    hist->SetMarkerSize(0.52);
    hist->SetMarkerColor(kBlack);
    hist->SetLineColor(kBlack);
    hist->SetLineWidth(1);
    hist->GetXaxis()->SetTitleSize(0.050);
    hist->GetYaxis()->SetTitleSize(0.050);
    hist->GetXaxis()->SetLabelSize(0.040);
    hist->GetYaxis()->SetLabelSize(0.040);
    hist->GetXaxis()->SetTitleOffset(1.05);
    hist->GetYaxis()->SetTitleOffset(1.10);
    hist->Draw("E1");

    fit->SetLineColor(kRed + 1);
    fit->SetLineWidth(4);
    fit->Draw("SAME");

    TLine edgeLine(edge, 0.0, edge, hist->GetMaximum() * 0.84);
    edgeLine.SetLineColor(kBlue + 1);
    edgeLine.SetLineWidth(4);
    edgeLine.SetLineStyle(7);
    edgeLine.Draw();

    TLegend legend(0.58, 0.68, 0.94, 0.88);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.SetTextFont(42);
    legend.SetTextSize(0.038);
    legend.AddEntry(hist, "Source - elapsed-time scaled BG", "lep");
    legend.AddEntry(fit, "Local linear + erfc", "l");
    legend.AddEntry(&edgeLine, Form("Central fit edge %.1f NPE", edge), "l");
    legend.Draw();

    TLatex note;
    note.SetNDC(true);
    note.SetTextFont(42);
    note.SetTextSize(0.032);
    note.SetTextColor(kGray + 2);
    note.DrawLatex(0.13, 0.925, Form("Fit-range sensitivity %.1f NPE (not total uncertainty)", edgeRangeRms));

    canvas.SaveAs(outPng);
    delete hist;
    delete fit;
}
