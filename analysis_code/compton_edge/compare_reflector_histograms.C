#include <TCanvas.h>
#include <TFile.h>
#include <TH1D.h>
#include <TLegend.h>
#include <TLine.h>
#include <TPaveText.h>
#include <TString.h>
#include <TStyle.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

struct ReflectorMetrics {
    TString label;
    double signedExcess = 0.0;
    double signedExcessErr = 0.0;
    double positiveExcess = 0.0;
    double positiveExcessErr = 0.0;
    double sourceCounts = 0.0;
    double bgCounts = 0.0;
    double meanNPE = 0.0;
    double meanNPEErr = 0.0;
    double rmsNPE = 0.0;
    double peakNPE = 0.0;
    double medianNPE = 0.0;
    double q90NPE = 0.0;
};

struct RoiMetrics {
    TString label;
    double roiMin = 0.0;
    double roiMax = 0.0;
    double counts = 0.0;
    double meanNPE = 0.0;
    double p90NPE = 0.0;
    double p95NPE = 0.0;
    double xHalf = 0.0;
    double peakNPE = 0.0;
    double peakHeight = 0.0;
};

TH1D *load_hist(TFile *file, const char *name, const char *label) {
    if (!file || file->IsZombie()) return nullptr;
    TH1D *hist = static_cast<TH1D*>(file->Get(name));
    if (!hist) {
        std::cerr << "Missing histogram '" << name << "' in " << file->GetName() << std::endl;
        return nullptr;
    }
    TH1D *clone = static_cast<TH1D*>(hist->Clone(Form("%s_%s", name, label)));
    clone->SetDirectory(nullptr);
    return clone;
}

double positive_integral(const TH1D *hist, double &err) {
    double sum = 0.0;
    double err2 = 0.0;
    if (!hist) {
        err = 0.0;
        return 0.0;
    }
    for (int bin = 1; bin <= hist->GetNbinsX(); ++bin) {
        const double content = hist->GetBinContent(bin);
        if (content <= 0.0) continue;
        sum += content;
        const double binErr = hist->GetBinError(bin);
        err2 += binErr * binErr;
    }
    err = std::sqrt(err2);
    return sum;
}

TH1D *make_positive_hist(const TH1D *hist, const char *name) {
    if (!hist) return nullptr;
    TH1D *positive = static_cast<TH1D*>(hist->Clone(name));
    positive->SetDirectory(nullptr);
    for (int bin = 1; bin <= positive->GetNbinsX(); ++bin) {
        if (positive->GetBinContent(bin) < 0.0) {
            positive->SetBinContent(bin, 0.0);
            positive->SetBinError(bin, 0.0);
        }
    }
    return positive;
}

double hist_quantile(const TH1D *hist, double probability) {
    TH1D *positive = make_positive_hist(hist, "h_quantile_positive");
    if (!positive || positive->Integral() <= 0.0) {
        delete positive;
        return 0.0;
    }
    double x = 0.0;
    double p = probability;
    positive->GetQuantiles(1, &x, &p);
    delete positive;
    return x;
}

double safe_ratio(double numerator, double denominator) {
    return denominator != 0.0 ? numerator / denominator : 0.0;
}

TH1D *make_positive_roi_hist(const TH1D *hist, double roiMin, double roiMax, const char *name) {
    if (!hist || roiMax <= roiMin) return nullptr;
    TH1D *roi = static_cast<TH1D*>(hist->Clone(name));
    roi->SetDirectory(nullptr);
    for (int bin = 1; bin <= roi->GetNbinsX(); ++bin) {
        const double x = roi->GetBinCenter(bin);
        if (x <= roiMin || x >= roiMax || roi->GetBinContent(bin) < 0.0) {
            roi->SetBinContent(bin, 0.0);
            roi->SetBinError(bin, 0.0);
        }
    }
    return roi;
}

double roi_quantile(const TH1D *hist, double roiMin, double roiMax, double probability) {
    TH1D *roi = make_positive_roi_hist(hist, roiMin, roiMax, "h_roi_quantile");
    if (!roi || roi->Integral() <= 0.0) {
        delete roi;
        return 0.0;
    }
    double x = 0.0;
    double p = probability;
    roi->GetQuantiles(1, &x, &p);
    delete roi;
    return x;
}

double falling_edge_half_x(const TH1D *hist, double roiMin, double roiMax, double &peakNPE, double &peakHeight) {
    peakNPE = 0.0;
    peakHeight = 0.0;
    if (!hist || roiMax <= roiMin) return 0.0;

    const int firstBin = hist->FindFixBin(roiMin);
    const int lastBin = hist->FindFixBin(roiMax);
    int peakBin = -1;
    for (int bin = firstBin; bin <= lastBin; ++bin) {
        const double x = hist->GetBinCenter(bin);
        if (x <= roiMin || x >= roiMax) continue;
        const double y = hist->GetBinContent(bin);
        if (y > peakHeight) {
            peakHeight = y;
            peakNPE = x;
            peakBin = bin;
        }
    }
    if (peakBin < 0 || peakHeight <= 0.0) return 0.0;

    const double halfHeight = 0.5 * peakHeight;
    double prevX = hist->GetBinCenter(peakBin);
    double prevY = hist->GetBinContent(peakBin);
    for (int bin = peakBin + 1; bin <= lastBin; ++bin) {
        const double x = hist->GetBinCenter(bin);
        if (x >= roiMax) break;
        const double y = hist->GetBinContent(bin);
        if (y <= halfHeight) {
            if (prevY == y) return x;
            return prevX + (halfHeight - prevY) * (x - prevX) / (y - prevY);
        }
        prevX = x;
        prevY = y;
    }
    return roiMax;
}

RoiMetrics compute_roi_metrics(const TString &label, const TH1D *hist, double roiMin, double roiMax) {
    RoiMetrics m;
    m.label = label;
    m.roiMin = roiMin;
    m.roiMax = roiMax;
    TH1D *roi = make_positive_roi_hist(hist, roiMin, roiMax, Form("h_roi_%s", label.Data()));
    if (!roi) return m;

    m.counts = roi->Integral();
    m.meanNPE = roi->GetMean();
    m.p90NPE = roi_quantile(hist, roiMin, roiMax, 0.90);
    m.p95NPE = roi_quantile(hist, roiMin, roiMax, 0.95);
    m.xHalf = falling_edge_half_x(roi, roiMin, roiMax, m.peakNPE, m.peakHeight);
    delete roi;
    return m;
}

ReflectorMetrics compute_metrics(const TString &label, TH1D *hSub, TH1D *hSrc, TH1D *hBG) {
    ReflectorMetrics m;
    m.label = label;

    if (hSub) {
        m.signedExcess = hSub->IntegralAndError(1, hSub->GetNbinsX(), m.signedExcessErr);
        m.positiveExcess = positive_integral(hSub, m.positiveExcessErr);
        TH1D *positive = make_positive_hist(hSub, Form("hPositive_%s", label.Data()));
        if (positive && positive->Integral() > 0.0) {
            m.meanNPE = positive->GetMean();
            m.rmsNPE = positive->GetRMS();
            m.meanNPEErr = m.rmsNPE / std::sqrt(m.positiveExcess);
            m.peakNPE = positive->GetBinCenter(positive->GetMaximumBin());
            m.medianNPE = hist_quantile(positive, 0.5);
            m.q90NPE = hist_quantile(positive, 0.9);
        }
        delete positive;
    }
    if (hSrc) m.sourceCounts = hSrc->Integral();
    if (hBG) m.bgCounts = hBG->Integral();
    return m;
}

void write_metric_row(std::ostream &out, const ReflectorMetrics &m) {
    out << std::left << std::setw(14) << m.label
        << std::right
        << std::setw(16) << m.signedExcess
        << std::setw(16) << m.signedExcessErr
        << std::setw(16) << m.positiveExcess
        << std::setw(16) << m.meanNPE
        << std::setw(16) << m.meanNPEErr
        << std::setw(16) << m.peakNPE
        << std::setw(16) << m.medianNPE
        << std::setw(16) << m.q90NPE
        << std::setw(16) << m.sourceCounts
        << std::setw(16) << m.bgCounts
        << "\n";
}

void write_roi_row(std::ostream &out, const RoiMetrics &m) {
    out << std::left << std::setw(14) << m.label
        << std::right
        << std::setw(16) << m.counts
        << std::setw(16) << m.meanNPE
        << std::setw(16) << m.p90NPE
        << std::setw(16) << m.p95NPE
        << std::setw(16) << m.xHalf
        << std::setw(16) << m.peakNPE
        << std::setw(16) << m.peakHeight
        << "\n";
}

void write_roi_ratio_row(std::ostream &out, const RoiMetrics &df, const RoiMetrics &teflon) {
    out << std::left << std::setw(14) << "DF/Teflon"
        << std::right
        << std::setw(16) << safe_ratio(df.counts, teflon.counts)
        << std::setw(16) << safe_ratio(df.meanNPE, teflon.meanNPE)
        << std::setw(16) << safe_ratio(df.p90NPE, teflon.p90NPE)
        << std::setw(16) << safe_ratio(df.p95NPE, teflon.p95NPE)
        << std::setw(16) << safe_ratio(df.xHalf, teflon.xHalf)
        << std::setw(16) << safe_ratio(df.peakNPE, teflon.peakNPE)
        << std::setw(16) << safe_ratio(df.peakHeight, teflon.peakHeight)
        << "\n";
}

void save_total_overlay(TH1D *hA, TH1D *hB, const TString &labelA, const TString &labelB, const TString &outPrefix) {
    TCanvas *canvas = new TCanvas("c_reflector_total_overlay", "Reflector Total NPE Comparison", 900, 650);
    hA->SetLineColor(kBlue + 1);
    hA->SetLineWidth(2);
    hB->SetLineColor(kRed + 1);
    hB->SetLineWidth(2);
    hB->SetLineStyle(2);
    const double ymax = std::max(hA->GetMaximum(), hB->GetMaximum()) * 1.15;
    hA->SetMaximum(ymax);
    hA->SetTitle("Total background-subtracted NPE;NPE;Counts");
    hA->Draw("HIST");
    hB->Draw("SAME HIST");
    TLegend *legend = new TLegend(0.58, 0.74, 0.88, 0.88);
    legend->AddEntry(hA, labelA, "l");
    legend->AddEntry(hB, labelB, "l");
    legend->Draw();
    canvas->SaveAs(Form("%s_total_overlay.png", outPrefix.Data()));
    delete canvas;
}

void save_ratio_plot(TH1D *hA, TH1D *hB, const TString &labelA, const TString &labelB, const TString &outPrefix) {
    TH1D *ratio = static_cast<TH1D*>(hB->Clone("hRatio_B_over_A"));
    ratio->SetDirectory(nullptr);
    ratio->Divide(hA);
    ratio->SetTitle(Form("Bin-by-bin ratio: %s / %s;NPE;Ratio", labelB.Data(), labelA.Data()));
    ratio->SetLineColor(kBlack);
    ratio->SetLineWidth(2);
    ratio->SetMinimum(0.0);

    TCanvas *canvas = new TCanvas("c_reflector_ratio", "Reflector Ratio", 900, 600);
    ratio->Draw("E1");
    TLine *one = new TLine(ratio->GetXaxis()->GetXmin(), 1.0, ratio->GetXaxis()->GetXmax(), 1.0);
    one->SetLineStyle(2);
    one->Draw("SAME");
    canvas->SaveAs(Form("%s_ratio_total.png", outPrefix.Data()));
    delete canvas;
}

void save_channel_overlay(TFile *fileA, TFile *fileB, const TString &labelA, const TString &labelB, const TString &outPrefix) {
    std::vector<int> channels;
    for (int ch = 0; ch < 8; ++ch) {
        if (fileA->Get(Form("hSub_ch%d", ch)) && fileB->Get(Form("hSub_ch%d", ch))) channels.push_back(ch);
    }
    if (channels.empty()) return;

    TCanvas *canvas = new TCanvas("c_reflector_channels", "Reflector Channel Comparison", 1200, 500);
    canvas->Divide(static_cast<int>(channels.size()), 1);
    for (size_t idx = 0; idx < channels.size(); ++idx) {
        const int ch = channels[idx];
        TH1D *hA = load_hist(fileA, Form("hSub_ch%d", ch), Form("A_ch%d", ch));
        TH1D *hB = load_hist(fileB, Form("hSub_ch%d", ch), Form("B_ch%d", ch));
        if (!hA || !hB) continue;
        canvas->cd(static_cast<int>(idx) + 1);
        hA->SetLineColor(kBlue + 1);
        hA->SetLineWidth(2);
        hB->SetLineColor(kRed + 1);
        hB->SetLineWidth(2);
        hB->SetLineStyle(2);
        hA->SetTitle(Form("CH%d background-subtracted NPE;NPE;Counts", ch));
        hA->SetMaximum(std::max(hA->GetMaximum(), hB->GetMaximum()) * 1.15);
        hA->Draw("HIST");
        hB->Draw("SAME HIST");
        TLegend *legend = new TLegend(0.55, 0.75, 0.88, 0.88);
        legend->AddEntry(hA, labelA, "l");
        legend->AddEntry(hB, labelB, "l");
        legend->Draw();
    }
    canvas->SaveAs(Form("%s_channels_overlay.png", outPrefix.Data()));
    delete canvas;
}

void compare_reflector_histograms(const char *fileAName = "results/compton_edge/by_sample/Co60/Co60_range_0_600_histograms.root",
                                  const char *fileBName = "results/compton_edge/by_sample/Co60_teflon/Co60_teflon_range_0_600_histograms.root",
                                  const char *labelA = "DF",
                                  const char *labelB = "Teflon",
                                  const char *outPrefix = "results/compton_edge/by_sample/Co60_reflector_compare/Co60_reflector_compare",
                                  double roiMin = 50.0,
                                  double roiMax = 400.0) {
    gStyle->SetOptStat(0);

    TFile *fileA = TFile::Open(fileAName);
    TFile *fileB = TFile::Open(fileBName);
    if (!fileA || fileA->IsZombie() || !fileB || fileB->IsZombie()) {
        std::cerr << "Error opening input histogram files." << std::endl;
        return;
    }

    TH1D *hSubA = load_hist(fileA, "hTotalSub", "A");
    TH1D *hSubB = load_hist(fileB, "hTotalSub", "B");
    TH1D *hSrcA = load_hist(fileA, "hTotalSrc", "A");
    TH1D *hSrcB = load_hist(fileB, "hTotalSrc", "B");
    TH1D *hBGA = load_hist(fileA, "hTotalBG", "A");
    TH1D *hBGB = load_hist(fileB, "hTotalBG", "B");
    if (!hSubA || !hSubB || !hSrcA || !hSrcB || !hBGA || !hBGB) return;

    if (hSubA->GetNbinsX() != hSubB->GetNbinsX() ||
        hSubA->GetXaxis()->GetXmin() != hSubB->GetXaxis()->GetXmin() ||
        hSubA->GetXaxis()->GetXmax() != hSubB->GetXaxis()->GetXmax()) {
        std::cerr << "Input histograms have different binning. Rebin or regenerate with the same range first." << std::endl;
        return;
    }

    ReflectorMetrics mA = compute_metrics(labelA, hSubA, hSrcA, hBGA);
    ReflectorMetrics mB = compute_metrics(labelB, hSubB, hSrcB, hBGB);
    RoiMetrics roiA = compute_roi_metrics(labelA, hSubA, roiMin, roiMax);
    RoiMetrics roiB = compute_roi_metrics(labelB, hSubB, roiMin, roiMax);
    const double deltaMean = mB.meanNPE - mA.meanNPE;
    const double deltaMeanErr = std::sqrt(mA.meanNPEErr * mA.meanNPEErr + mB.meanNPEErr * mB.meanNPEErr);
    const double deltaExcess = mB.signedExcess - mA.signedExcess;
    const double deltaExcessErr = std::sqrt(mA.signedExcessErr * mA.signedExcessErr + mB.signedExcessErr * mB.signedExcessErr);
    const double meanRatio = mA.meanNPE != 0.0 ? mB.meanNPE / mA.meanNPE : 0.0;
    const double excessRatio = mA.signedExcess != 0.0 ? mB.signedExcess / mA.signedExcess : 0.0;

    const bool bHigherLightYield = deltaMean > 0.0;
    const bool bComparableEfficiency = excessRatio > 0.98;
    TString recommendation;
    if (bHigherLightYield && bComparableEfficiency) {
        recommendation = Form("%s is preferred: higher mean NPE with comparable total excess.", labelB);
    } else if (!bHigherLightYield && excessRatio <= 1.02) {
        recommendation = Form("%s is preferred: no light-yield advantage from %s.", labelA, labelB);
    } else {
        recommendation = "Decision is mixed: inspect mean NPE, total excess, and ratio plot together.";
    }

    save_total_overlay(hSubA, hSubB, labelA, labelB, outPrefix);
    save_ratio_plot(hSubA, hSubB, labelA, labelB, outPrefix);
    save_channel_overlay(fileA, fileB, labelA, labelB, outPrefix);

    TH1D *hDiff = static_cast<TH1D*>(hSubB->Clone("hDiff_B_minus_A"));
    hDiff->SetDirectory(nullptr);
    hDiff->Add(hSubA, -1.0);
    hDiff->SetTitle(Form("Difference: %s - %s;NPE;Counts", labelB, labelA));
    TH1D *hRatio = static_cast<TH1D*>(hSubB->Clone("hRatio_B_over_A"));
    hRatio->SetDirectory(nullptr);
    hRatio->Divide(hSubA);

    TFile *outFile = TFile::Open(Form("%s.root", outPrefix), "RECREATE");
    if (outFile && !outFile->IsZombie()) {
        hSubA->Write("hTotalSub_A");
        hSubB->Write("hTotalSub_B");
        hSrcA->Write("hTotalSrc_A");
        hSrcB->Write("hTotalSrc_B");
        hBGA->Write("hTotalBG_A");
        hBGB->Write("hTotalBG_B");
        hDiff->Write();
        hRatio->Write();
        outFile->Close();
    }

    std::ofstream report(Form("%s_summary.txt", outPrefix));
    std::ostream &out = report.is_open() ? report : std::cout;
    out << std::setprecision(6) << std::fixed;
    out << "Reflector comparison\n";
    out << "A: " << labelA << " (" << fileAName << ")\n";
    out << "B: " << labelB << " (" << fileBName << ")\n\n";
    out << std::left << std::setw(14) << "label"
        << std::right
        << std::setw(16) << "signed"
        << std::setw(16) << "signed_err"
        << std::setw(16) << "positive"
        << std::setw(16) << "mean_npe"
        << std::setw(16) << "mean_err"
        << std::setw(16) << "peak_npe"
        << std::setw(16) << "median_npe"
        << std::setw(16) << "q90_npe"
        << std::setw(16) << "source"
        << std::setw(16) << "scaled_bg"
        << "\n";
    write_metric_row(out, mA);
    write_metric_row(out, mB);
    out << "\nROI metrics for " << roiMin << " < NPE < " << roiMax << "\n";
    out << std::left << std::setw(14) << "label"
        << std::right
        << std::setw(16) << "counts"
        << std::setw(16) << "<NPE>"
        << std::setw(16) << "P90"
        << std::setw(16) << "P95"
        << std::setw(16) << "x_half"
        << std::setw(16) << "peak_npe"
        << std::setw(16) << "peak_height"
        << "\n";
    write_roi_row(out, roiA);
    write_roi_row(out, roiB);
    write_roi_ratio_row(out, roiA, roiB);
    out << "\nDelta mean NPE (B-A): " << deltaMean << " +/- " << deltaMeanErr
        << " (" << (deltaMeanErr > 0.0 ? deltaMean / deltaMeanErr : 0.0) << " sigma)\n";
    out << "Mean NPE ratio (B/A): " << meanRatio << "\n";
    out << "Delta signed excess (B-A): " << deltaExcess << " +/- " << deltaExcessErr
        << " (" << (deltaExcessErr > 0.0 ? deltaExcess / deltaExcessErr : 0.0) << " sigma)\n";
    out << "Signed excess ratio (B/A): " << excessRatio << "\n";
    out << "Recommendation: " << recommendation << "\n";
    if (report.is_open()) report.close();

    std::cout << "\n--- Reflector Comparison ---\n";
    std::cout << "Mean NPE: " << labelA << "=" << mA.meanNPE << ", "
              << labelB << "=" << mB.meanNPE << ", ratio=" << meanRatio << "\n";
    std::cout << "Signed excess: " << labelA << "=" << mA.signedExcess << ", "
              << labelB << "=" << mB.signedExcess << ", ratio=" << excessRatio << "\n";
    std::cout << "ROI " << roiMin << " < NPE < " << roiMax << ":\n";
    std::cout << "  <NPE>: " << labelA << "=" << roiA.meanNPE << ", "
              << labelB << "=" << roiB.meanNPE
              << ", DF/Teflon=" << safe_ratio(roiA.meanNPE, roiB.meanNPE) << "\n";
    std::cout << "  P90: " << labelA << "=" << roiA.p90NPE << ", "
              << labelB << "=" << roiB.p90NPE
              << ", DF/Teflon=" << safe_ratio(roiA.p90NPE, roiB.p90NPE) << "\n";
    std::cout << "  P95: " << labelA << "=" << roiA.p95NPE << ", "
              << labelB << "=" << roiB.p95NPE
              << ", DF/Teflon=" << safe_ratio(roiA.p95NPE, roiB.p95NPE) << "\n";
    std::cout << "  x_half: " << labelA << "=" << roiA.xHalf << ", "
              << labelB << "=" << roiB.xHalf
              << ", DF/Teflon=" << safe_ratio(roiA.xHalf, roiB.xHalf) << "\n";
    std::cout << "Recommendation: " << recommendation << "\n";
    std::cout << "Saved: " << outPrefix << ".root, "
              << outPrefix << "_summary.txt, "
              << outPrefix << "_total_overlay.png, "
              << outPrefix << "_ratio_total.png, "
              << outPrefix << "_channels_overlay.png\n";

    fileA->Close();
    fileB->Close();
}
