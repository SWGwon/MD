#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

#include <TCanvas.h>
#include <TFile.h>
#include <TF1.h>
#include <TFitResultPtr.h>
#include <TGraphErrors.h>
#include <TH1D.h>
#include <TH1F.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TROOT.h>
#include <TString.h>
#include <TStyle.h>
#include <TSystem.h>
#include <TTree.h>

#include "spe_fit_common.h"

namespace {

constexpr double kElectronChargeC = 1.602176634e-19;

struct DarkGainPoint {
    int channel = -1;
    int voltage = 0;
    Long64_t totalEntries = 0;
    Long64_t selectedEntries = 0;
    Long64_t pedestalEntries = 0;
    double pedestalPC = 0.0;
    double pedestalErrPC = 0.0;
    double modePC = 0.0;
    double peakPC = 0.0;
    double peakStatErrPC = 0.0;
    double peakWindowErrPC = 0.0;
    double peakErrPC = 0.0;
    double sigmaPC = 0.0;
    double gain = 0.0;
    double gainErr = 0.0;
    double fitMinPC = 0.0;
    double fitMaxPC = 0.0;
    double chi2 = 0.0;
    int ndf = 0;
    int fitStatus = -1;
    std::string quality = "invalid";
    TH1D *hist = nullptr;
    TF1 *fit = nullptr;
};

TString join_path(const char *dir, const char *name) {
    TString path(dir ? dir : ".");
    if (!path.EndsWith("/")) path += "/";
    path += name;
    return path;
}

double find_mode(TH1D *hist, double xmin, double xmax) {
    if (!hist || hist->GetEntries() <= 0) return 0.0;

    TH1D *smoothed = static_cast<TH1D *>(hist->Clone(
        TString::Format("%s_smoothed", hist->GetName())));
    smoothed->SetDirectory(nullptr);
    // Fine-bin smoothing can lock onto a broad statistical fluctuation in the
    // sparse 1500/1600 V samples. Coarsen those histograms; smooth only the
    // higher-statistics spectra.
    if (hist->GetEntries() < 1000) {
        smoothed->Rebin(5);
    } else {
        smoothed->Smooth(2);
    }

    const int first = std::max(1, smoothed->FindBin(xmin));
    const int last = std::min(smoothed->GetNbinsX(), smoothed->FindBin(xmax));
    int peakBin = first;
    double peakHeight = -1.0;
    for (int bin = first; bin <= last; ++bin) {
        if (smoothed->GetBinContent(bin) > peakHeight) {
            peakHeight = smoothed->GetBinContent(bin);
            peakBin = bin;
        }
    }

    const double mode = smoothed->GetBinCenter(peakBin);
    delete smoothed;
    return mode;
}

bool fit_gaussian_window(TH1D *hist,
                         double mode,
                         double halfWindowFraction,
                         const TString &name,
                         double &mean,
                         double &meanErr,
                         double &sigma,
                         double &chi2,
                         int &ndf,
                         int &status,
                         TF1 **savedFit = nullptr,
                         double *savedMin = nullptr,
                         double *savedMax = nullptr) {
    if (!hist || mode <= 0.0) return false;

    const double xmin = std::max(hist->GetXaxis()->GetXmin(), mode * (1.0 - halfWindowFraction));
    const double xmax = std::min(hist->GetXaxis()->GetXmax(), mode * (1.0 + halfWindowFraction));
    if (xmax <= xmin || xmax - xmin < 0.5) return false;

    TF1 *fit = new TF1(name, "gaus", xmin, xmax);
    const double amplitude = std::max(1.0, hist->GetBinContent(hist->FindBin(mode)));
    fit->SetParameters(amplitude, mode, std::max(0.35, 0.08 * mode));
    fit->SetParLimits(0, 0.0, std::max(10.0, 20.0 * amplitude));
    fit->SetParLimits(1, xmin, xmax);
    fit->SetParLimits(2, 0.10, std::max(0.5, 0.75 * mode));

    TFitResultPtr result = hist->Fit(fit, "RQSN0");
    status = static_cast<int>(result);
    mean = fit->GetParameter(1);
    meanErr = fit->GetParError(1);
    sigma = std::abs(fit->GetParameter(2));
    chi2 = fit->GetChisquare();
    ndf = fit->GetNDF();

    const bool valid = status == 0 && std::isfinite(mean) && std::isfinite(meanErr) &&
                       std::isfinite(sigma) && mean >= xmin && mean <= xmax && sigma > 0.0;
    if (savedMin) *savedMin = xmin;
    if (savedMax) *savedMax = xmax;
    if (savedFit && valid) {
        *savedFit = fit;
    } else {
        delete fit;
    }
    return valid;
}

void style_histogram(TH1D *hist, int channel) {
    if (!hist) return;
    const Color_t color = (channel == 0) ? kRed + 1 : kBlue + 1;
    hist->SetLineColor(color);
    hist->SetMarkerColor(color);
    hist->SetLineWidth(2);
    hist->SetStats(kFALSE);
}

void draw_fit_montage(const std::vector<DarkGainPoint> &points,
                      int channel,
                      const char *outDir,
                      double displayMaxPC,
                      double pulseHeightMinADC) {
    TCanvas canvas(TString::Format("c_dark_fit_montage_ch%d", channel), "", 1100, 2800);
    canvas.Divide(1, 8, 0.0, 0.002);

    int pad = 0;
    for (const auto &point : points) {
        if (point.channel != channel || !point.hist) continue;
        ++pad;
        canvas.cd(pad);
        gPad->SetLogy();
        gPad->SetGridx();
        gPad->SetLeftMargin(0.09);
        gPad->SetBottomMargin(0.12);

        TH1D *hist = point.hist;
        hist->GetXaxis()->SetRangeUser(0.0, displayMaxPC);
        hist->SetMinimum(0.7);
        hist->SetTitle(TString::Format("Ch%d, %d V;Charge [pC];Counts / %.2f pC",
                                       channel, point.voltage, hist->GetBinWidth(1)));
        hist->Draw("hist");
        if (point.fit) {
            point.fit->SetLineColor(kBlack);
            point.fit->SetLineWidth(2);
            point.fit->Draw("same");
        }

        TLatex text;
        text.SetNDC(kTRUE);
        text.SetTextSize(0.034);
        text.DrawLatex(0.58, 0.84, TString::Format("N_{sel} = %lld", point.selectedEntries));
        text.DrawLatex(0.58, 0.78, TString::Format("Q_{ped} = %.2f pC", point.pedestalPC));
        text.DrawLatex(0.58, 0.72, TString::Format("mode = %.2f pC", point.modePC));
        text.DrawLatex(0.58, 0.66, TString::Format("Q_{peak} = %.2f #pm %.2f pC",
                                                   point.peakPC, point.peakErrPC));
        text.DrawLatex(0.58, 0.60, TString::Format("G_{app} = %.3g", point.gain));
        if (point.ndf > 0) {
            text.DrawLatex(0.58, 0.54, TString::Format("#chi^{2}/NDF = %.1f", point.chi2 / point.ndf));
        }
        text.DrawLatex(0.58, 0.48, TString::Format("quality: %s", point.quality.c_str()));
        if (pad == 1) {
            text.SetTextSize(0.032);
            text.DrawLatex(0.13, 0.92, TString::Format("Pulse height > %.0f ADC; black: local Gaussian core fit",
                                                       pulseHeightMinADC));
        }
    }

    canvas.SaveAs(join_path(outDir, TString::Format("dark_charge_fits_ch%d.png", channel)));
}

}  // namespace

// Dark-trigger data do not contain an unbiased LED SPE spectrum. This macro
// therefore reports an apparent gain from the local positive-charge peak after
// rejecting no-pulse and saturated waveforms. The per-voltage spectra should be
// inspected together with the gain curve before assigning a PMT gain law.
void fit_dark_gain_curve_battery_set2(
    const char *dataDir = "/home/sgwon/MD/data/SPE/gain_measurement/battery_set2",
    const char *outDir = "battery_set2_gain_results",
    int vStart = 1500,
    int vStop = 2200,
    int vStep = 100,
    double pulseHeightMinADC = 100.0,
    double saturationMarginADC = 0.5,
    double minPeakChargePC = 8.0,
    double maxPeakChargePC = 60.0,
    double histogramMaxPC = 200.0,
    double dynamicRangeV = 2.0,
    double samplingTimeNs = 2.0,
    double resistanceOhm = 50.0,
    int adcBits = 14) {
    gROOT->SetBatch(kTRUE);
    gStyle->SetOptStat(0);
    gStyle->SetOptFit(0);
    gSystem->mkdir(outDir, kTRUE);

    const double adcIntegralToPC = spe_adc_integral_to_pC(
        dynamicRangeV, samplingTimeNs, resistanceOhm, adcBits);
    const double pcToGain = 1.0e-12 / kElectronChargeC;
    const int channels[] = {0, 1};
    std::vector<DarkGainPoint> points;

    std::ofstream csv(join_path(outDir, "gain_results.csv").Data());
    csv << "channel,voltage,total_entries,selected_entries,pedestal_entries,"
           "pedestal_pC,pedestal_err_pC,mode_pC,peak_pC,"
           "peak_stat_err_pC,peak_window_err_pC,peak_total_err_pC,sigma_pC,"
           "gain,gain_err,fit_min_pC,fit_max_pC,chi2,ndf,chi2_ndf,fit_status,quality\n";
    csv << std::setprecision(10);

    for (int channel : channels) {
        std::cout << "\n>>> Channel " << channel << std::endl;
        for (int voltage = vStart; voltage <= vStop; voltage += vStep) {
            DarkGainPoint point;
            point.channel = channel;
            point.voltage = voltage;

            const TString fileName = join_path(dataDir, TString::Format("%dV_prod.root", voltage));
            TFile file(fileName, "READ");
            if (file.IsZombie()) {
                std::cerr << "Cannot open " << fileName << std::endl;
                points.push_back(point);
                continue;
            }
            TTree *tree = spe_find_charge_tree(&file);
            if (!tree) {
                std::cerr << "Cannot find phys_tree or T_Charge in " << fileName << std::endl;
                points.push_back(point);
                continue;
            }
            point.totalEntries = tree->GetEntries();

            const TString pedestalHistName = TString::Format("h_dark_pedestal_ch%d_%d", channel, voltage);
            TH1D pedestalHist(pedestalHistName,
                              TString::Format("Ch%d, %d V no-pulse pedestal;Charge [pC];Counts",
                                              channel, voltage),
                              500, 0.0, 5.0);
            const TString rawChargeExpression = TString::Format(
                "Charge_CH%d*%.17g", channel, adcIntegralToPC);
            const TString pedestalSelection = TString::Format("PulseStart_T0_CH%d<0", channel);
            point.pedestalEntries = tree->Project(
                pedestalHistName, rawChargeExpression, pedestalSelection, "goff");

            const double pedestalMode = find_mode(&pedestalHist, 0.5, 2.5);
            double pedestalSigma = 0.0;
            double pedestalChi2 = 0.0;
            int pedestalNdf = 0;
            int pedestalStatus = -1;
            const bool pedestalOK = fit_gaussian_window(
                &pedestalHist, pedestalMode, 0.30,
                TString::Format("f_dark_pedestal_ch%d_%d", channel, voltage),
                point.pedestalPC, point.pedestalErrPC, pedestalSigma,
                pedestalChi2, pedestalNdf, pedestalStatus);
            if (!pedestalOK) {
                point.pedestalPC = pedestalMode;
                point.pedestalErrPC = pedestalHist.GetBinWidth(1) / std::sqrt(12.0);
            }

            const TString histName = TString::Format("h_dark_charge_ch%d_%d", channel, voltage);
            const int bins = std::max(400, static_cast<int>(std::ceil(histogramMaxPC / 0.10)));
            TH1D *hist = new TH1D(histName,
                                  TString::Format("Ch%d, %d V;Charge [pC];Counts", channel, voltage),
                                  bins, 0.0, histogramMaxPC);
            const TString expression = TString::Format(
                "Charge_CH%d*%.17g-%.17g", channel, adcIntegralToPC, point.pedestalPC);
            const TString selection = TString::Format(
                "PulseHeight_CH%d>%.17g && (Baseline_CH%d-PulseHeight_CH%d)>=%.17g",
                channel, pulseHeightMinADC, channel, channel, saturationMarginADC);
            point.selectedEntries = tree->Project(histName, expression, selection, "goff");
            hist->SetDirectory(nullptr);
            point.hist = hist;
            style_histogram(hist, channel);

            point.modePC = find_mode(hist, minPeakChargePC, maxPeakChargePC);
            if (point.selectedEntries <= 0 || point.modePC <= 0.0) {
                point.quality = "no_peak";
                points.push_back(point);
                continue;
            }

            double centralMean = 0.0;
            double centralMeanErr = 0.0;
            double centralSigma = 0.0;
            const bool centralOK = fit_gaussian_window(
                hist, point.modePC, 0.20,
                TString::Format("f_dark_peak_ch%d_%d", channel, voltage),
                centralMean, centralMeanErr, centralSigma,
                point.chi2, point.ndf, point.fitStatus, &point.fit,
                &point.fitMinPC, &point.fitMaxPC);

            if (centralOK) {
                point.peakPC = centralMean;
                point.peakStatErrPC = centralMeanErr;
                point.sigmaPC = centralSigma;
            } else {
                point.peakPC = point.modePC;
                point.peakStatErrPC = hist->GetBinWidth(1) / std::sqrt(12.0);
                point.sigmaPC = 0.0;
                point.fitStatus = -2;
            }

            std::vector<double> alternativeMeans;
            for (double fraction : {0.15, 0.25}) {
                double mean = 0.0;
                double meanErr = 0.0;
                double sigma = 0.0;
                double chi2 = 0.0;
                int ndf = 0;
                int status = -1;
                if (fit_gaussian_window(
                        hist, point.modePC, fraction,
                        TString::Format("f_dark_peak_variant_ch%d_%d_%d",
                                        channel, voltage, static_cast<int>(fraction * 100.0)),
                        mean, meanErr, sigma, chi2, ndf, status)) {
                    alternativeMeans.push_back(mean);
                }
            }
            point.peakWindowErrPC = hist->GetBinWidth(1) / 2.0;
            for (double mean : alternativeMeans) {
                point.peakWindowErrPC = std::max(point.peakWindowErrPC,
                                                  std::abs(mean - point.peakPC));
            }
            point.peakErrPC = std::hypot(std::hypot(point.peakStatErrPC,
                                                    point.peakWindowErrPC),
                                         point.pedestalErrPC);
            point.gain = point.peakPC * pcToGain;
            point.gainErr = point.peakErrPC * pcToGain;

            const double chi2Ndf = (point.ndf > 0) ? point.chi2 / point.ndf
                                                   : std::numeric_limits<double>::infinity();
            if (!centralOK) {
                point.quality = "fit_failed";
            } else if (point.selectedEntries < 1000) {
                point.quality = "low_stats";
            } else if (chi2Ndf > 10.0) {
                point.quality = "non_gaussian";
            } else {
                point.quality = "ok";
            }

            std::cout << "  " << voltage << " V: selected " << point.selectedEntries
                      << "/" << point.totalEntries
                      << ", pedestal=" << point.pedestalPC << " pC"
                      << ", mode=" << point.modePC << " pC"
                      << ", peak=" << point.peakPC << " +/- " << point.peakErrPC << " pC"
                      << ", apparent gain=" << point.gain
                      << ", quality=" << point.quality << std::endl;
            points.push_back(point);
        }
    }

    for (const auto &point : points) {
        const double chi2Ndf = (point.ndf > 0) ? point.chi2 / point.ndf : 0.0;
        csv << point.channel << ',' << point.voltage << ',' << point.totalEntries << ','
            << point.selectedEntries << ',' << point.pedestalEntries << ','
            << point.pedestalPC << ',' << point.pedestalErrPC << ','
            << point.modePC << ',' << point.peakPC << ','
            << point.peakStatErrPC << ',' << point.peakWindowErrPC << ',' << point.peakErrPC << ','
            << point.sigmaPC << ',' << point.gain << ',' << point.gainErr << ','
            << point.fitMinPC << ',' << point.fitMaxPC << ',' << point.chi2 << ','
            << point.ndf << ',' << chi2Ndf << ',' << point.fitStatus << ',' << point.quality << '\n';
    }
    csv.close();

    draw_fit_montage(points, 0, outDir, std::min(100.0, histogramMaxPC), pulseHeightMinADC);
    draw_fit_montage(points, 1, outDir, std::min(100.0, histogramMaxPC), pulseHeightMinADC);

    TGraphErrors graphs[2];
    TGraphErrors goodGraphs[2];
    TGraphErrors flaggedGraphs[2];
    graphs[0].SetName("gr_apparent_gain_ch0");
    graphs[1].SetName("gr_apparent_gain_ch1");
    goodGraphs[0].SetName("gr_apparent_gain_good_ch0");
    goodGraphs[1].SetName("gr_apparent_gain_good_ch1");
    flaggedGraphs[0].SetName("gr_apparent_gain_flagged_ch0");
    flaggedGraphs[1].SetName("gr_apparent_gain_flagged_ch1");
    for (const auto &point : points) {
        if (point.channel < 0 || point.channel > 1 || point.gain <= 0.0 ||
            !std::isfinite(point.gain) || !std::isfinite(point.gainErr)) {
            continue;
        }
        TGraphErrors &graph = graphs[point.channel];
        const int n = graph.GetN();
        graph.SetPoint(n, point.voltage, point.gain);
        graph.SetPointError(n, 0.0, point.gainErr);

        TGraphErrors &qualityGraph = (point.quality == "ok")
            ? goodGraphs[point.channel]
            : flaggedGraphs[point.channel];
        const int nq = qualityGraph.GetN();
        qualityGraph.SetPoint(nq, point.voltage, point.gain);
        qualityGraph.SetPointError(nq, 0.0, point.gainErr);
    }

    const Color_t colors[] = {kRed + 1, kBlue + 1};
    const Style_t markers[] = {20, 21};
    for (int channel = 0; channel < 2; ++channel) {
        graphs[channel].SetLineColor(colors[channel]);
        graphs[channel].SetMarkerColor(colors[channel]);
        graphs[channel].SetMarkerStyle(markers[channel]);
        graphs[channel].SetMarkerSize(1.25);
        graphs[channel].SetLineWidth(2);

        goodGraphs[channel].SetLineColor(colors[channel]);
        goodGraphs[channel].SetMarkerColor(colors[channel]);
        goodGraphs[channel].SetMarkerStyle(markers[channel]);
        goodGraphs[channel].SetMarkerSize(1.25);

        flaggedGraphs[channel].SetLineColor(colors[channel]);
        flaggedGraphs[channel].SetMarkerColor(colors[channel]);
        flaggedGraphs[channel].SetMarkerStyle(24 + channel);
        flaggedGraphs[channel].SetMarkerSize(1.35);
    }

    double yMin = std::numeric_limits<double>::infinity();
    double yMax = 0.0;
    for (const auto &point : points) {
        if (point.gain <= 0.0) continue;
        yMin = std::min(yMin, point.gain - point.gainErr);
        yMax = std::max(yMax, point.gain + point.gainErr);
    }
    if (!std::isfinite(yMin) || yMin <= 0.0) yMin = 5.0e7;
    if (yMax <= yMin) yMax = 2.0e8;

    TCanvas gainCanvas("c_battery_set2_apparent_gain", "", 1100, 760);
    gainCanvas.SetLogy();
    gainCanvas.SetGrid();
    gainCanvas.SetLeftMargin(0.13);
    gainCanvas.SetBottomMargin(0.12);
    TH1F *frame = gainCanvas.DrawFrame(vStart - 50.0, yMin * 0.78,
                                       vStop + 50.0, yMax * 1.35);
    frame->SetTitle("Battery set2 dark-pulse apparent gain;High voltage [V];Apparent gain");
    frame->GetXaxis()->SetTitleSize(0.045);
    frame->GetYaxis()->SetTitleSize(0.045);
    frame->GetYaxis()->SetTitleOffset(1.25);

    graphs[0].Draw("L same");
    graphs[1].Draw("L same");
    goodGraphs[0].Draw("P same");
    goodGraphs[1].Draw("P same");
    flaggedGraphs[0].Draw("P same");
    flaggedGraphs[1].Draw("P same");

    TLegend legend(0.15, 0.74, 0.38, 0.87);
    legend.SetBorderSize(1);
    legend.AddEntry(&goodGraphs[0], "ch0", "LP");
    legend.AddEntry(&goodGraphs[1], "ch1", "LP");
    legend.Draw();

    TLatex note;
    note.SetNDC(kTRUE);
    note.SetTextSize(0.026);
    note.DrawLatex(0.43, 0.86, "Local dark-pulse peak; no global gain-law fit");
    note.DrawLatex(0.43, 0.81, TString::Format("PH > %.0f ADC; unsaturated; pedestal-subtracted", pulseHeightMinADC));
    note.DrawLatex(0.43, 0.76, "Open markers: low statistics or non-Gaussian core");
    note.DrawLatex(0.43, 0.71, "Uncertainty: statistics #oplus fit-window #oplus pedestal");

    gainCanvas.SaveAs(join_path(outDir, "gain_curve_ch0_ch1.png"));
    gainCanvas.SaveAs(join_path(outDir, "gain_curve_ch0_ch1.pdf"));

    TFile rootOutput(join_path(outDir, "gain_results.root"), "RECREATE");
    graphs[0].Write();
    graphs[1].Write();
    goodGraphs[0].Write();
    goodGraphs[1].Write();
    flaggedGraphs[0].Write();
    flaggedGraphs[1].Write();
    rootOutput.Close();

    std::cout << "\nWrote " << join_path(outDir, "gain_curve_ch0_ch1.png") << std::endl;
    std::cout << "Wrote " << join_path(outDir, "gain_results.csv") << std::endl;

    for (auto &point : points) {
        delete point.fit;
        delete point.hist;
        point.fit = nullptr;
        point.hist = nullptr;
    }
}
