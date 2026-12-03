#include <TCanvas.h>
#include <TFile.h>
#include <TH1D.h>
#include <TLegend.h>
#include <TLine.h>
#include <TString.h>
#include <TStyle.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

namespace optical_coupling_compare {

constexpr int kConditionCount = 3;

struct Metrics {
    double signedRate = 0.0;
    double signedRateError = 0.0;
    double positiveRate = 0.0;
    double meanNPE = 0.0;
    double p90NPE = 0.0;
    double p95NPE = 0.0;
};

const std::array<const char*, kConditionCount> kKeys = {
    "no_coupling", "optical_gel", "optical_pad"
};
const std::array<const char*, kConditionCount> kLabels = {
    "No coupling", "Optical gel", "Optical pad"
};
const std::array<Color_t, kConditionCount> kColors = {
    kGray + 2, kAzure + 2, kOrange + 7
};
const std::array<Style_t, kConditionCount> kLineStyles = {1, 1, 1};

TH1D *load_hist(TFile *file, const char *name, const char *suffix) {
    if (!file || file->IsZombie()) return nullptr;
    TH1D *hist = dynamic_cast<TH1D*>(file->Get(name));
    if (!hist) {
        std::cerr << "Error: missing histogram '" << name
                  << "' in " << file->GetName() << std::endl;
        return nullptr;
    }
    TH1D *clone = dynamic_cast<TH1D*>(hist->Clone(Form("%s_%s", name, suffix)));
    if (clone) clone->SetDirectory(nullptr);
    return clone;
}

bool same_binning(const TH1D *a, const TH1D *b) {
    if (!a || !b || a->GetNbinsX() != b->GetNbinsX()) return false;
    const double scale = std::max({1.0,
                                   std::abs(a->GetXaxis()->GetXmin()),
                                   std::abs(a->GetXaxis()->GetXmax())});
    const double tolerance = 1e-12 * scale;
    return std::abs(a->GetXaxis()->GetXmin() - b->GetXaxis()->GetXmin()) <= tolerance &&
           std::abs(a->GetXaxis()->GetXmax() - b->GetXaxis()->GetXmax()) <= tolerance;
}

TH1D *positive_roi_hist(const TH1D *input,
                        const char *name,
                        double roiMin,
                        double roiMax) {
    if (!input || roiMax <= roiMin) return nullptr;
    TH1D *hist = dynamic_cast<TH1D*>(input->Clone(name));
    if (!hist) return nullptr;
    hist->SetDirectory(nullptr);
    for (int bin = 0; bin <= hist->GetNbinsX() + 1; ++bin) {
        const bool regularBin = bin >= 1 && bin <= hist->GetNbinsX();
        const double x = regularBin ? hist->GetBinCenter(bin) : 0.0;
        if (!regularBin || x <= roiMin || x >= roiMax || hist->GetBinContent(bin) < 0.0) {
            hist->SetBinContent(bin, 0.0);
            hist->SetBinError(bin, 0.0);
        }
    }
    return hist;
}

double quantile(const TH1D *positive, double probability) {
    if (!positive || positive->Integral(1, positive->GetNbinsX()) <= 0.0) return 0.0;
    double value = 0.0;
    double p = probability;
    const_cast<TH1D*>(positive)->GetQuantiles(1, &value, &p);
    return value;
}

Metrics compute_metrics(const TH1D *input,
                        double elapsedSeconds,
                        double roiMin,
                        double roiMax,
                        const char *suffix) {
    Metrics result;
    if (!input || elapsedSeconds <= 0.0 || roiMax <= roiMin) return result;

    int firstBin = std::max(1, input->FindFixBin(roiMin));
    int lastBin = std::min(input->GetNbinsX(), input->FindFixBin(roiMax));
    while (firstBin <= lastBin && input->GetBinCenter(firstBin) <= roiMin) ++firstBin;
    while (lastBin >= firstBin && input->GetBinCenter(lastBin) >= roiMax) --lastBin;
    double signedError = 0.0;
    if (firstBin <= lastBin) {
        result.signedRate = input->IntegralAndError(firstBin, lastBin, signedError) / elapsedSeconds;
        result.signedRateError = signedError / elapsedSeconds;
    }

    TH1D *positive = positive_roi_hist(input, Form("hPositive_%s", suffix), roiMin, roiMax);
    if (!positive) return result;
    const double positiveCounts = positive->Integral(1, positive->GetNbinsX());
    if (positiveCounts > 0.0) {
        result.positiveRate = positiveCounts / elapsedSeconds;
        result.meanNPE = positive->GetMean();
        result.p90NPE = quantile(positive, 0.90);
        result.p95NPE = quantile(positive, 0.95);
    }
    delete positive;
    return result;
}

double safe_ratio(double numerator, double denominator) {
    return denominator != 0.0 ? numerator / denominator : 0.0;
}

double ratio_error(double numerator,
                   double numeratorError,
                   double denominator,
                   double denominatorError) {
    if (numerator == 0.0 || denominator == 0.0) return 0.0;
    const double value = numerator / denominator;
    return std::abs(value) * std::sqrt(std::pow(numeratorError / numerator, 2) +
                                       std::pow(denominatorError / denominator, 2));
}

void style_hist(TH1D *hist, int condition) {
    if (!hist) return;
    hist->SetLineColor(kColors[condition]);
    hist->SetMarkerColor(kColors[condition]);
    hist->SetLineWidth(condition == 0 ? 3 : 4);
    hist->SetLineStyle(kLineStyles[condition]);
    hist->SetFillStyle(0);
}

TH1D *unit_area_shape(const TH1D *input,
                      const char *name,
                      double roiMin,
                      double roiMax) {
    TH1D *shape = positive_roi_hist(input, name, roiMin, roiMax);
    if (!shape) return nullptr;
    const double integral = shape->Integral(1, shape->GetNbinsX());
    if (integral > 0.0) shape->Scale(1.0 / integral, "width");
    shape->GetXaxis()->SetRangeUser(roiMin, roiMax);
    return shape;
}

void save_total_shape_overlay(
        const std::array<TH1D*, kConditionCount> &total,
        const std::array<Metrics, kConditionCount> &fullMetrics,
        double roiMin,
        double roiMax,
        const TString &sourceLabel,
        const TString &outPrefix) {
    std::array<TH1D*, kConditionCount> shape = {nullptr, nullptr, nullptr};
    double maximum = 0.0;
    for (int i = 0; i < kConditionCount; ++i) {
        shape[i] = unit_area_shape(total[i], Form("hTotalShape_%d", i), roiMin, roiMax);
        if (!shape[i]) continue;
        style_hist(shape[i], i);
        maximum = std::max(maximum, shape[i]->GetMaximum());
    }
    if (!shape[0] || !shape[1] || !shape[2]) {
        for (TH1D *hist : shape) delete hist;
        return;
    }

    shape[0]->SetTitle(Form("%s coupling comparison (unit-area shape);Nominal NPE;Unit-area density",
                            sourceLabel.Data()));
    shape[0]->SetMinimum(0.0);
    shape[0]->SetMaximum(maximum * 1.32);
    TCanvas canvas("cCouplingTotalShape", "Coupling total shape", 980, 680);
    shape[0]->Draw("HIST");
    shape[2]->Draw("SAME HIST");
    shape[1]->Draw("SAME HIST");

    std::array<TLine*, kConditionCount> p90Lines = {nullptr, nullptr, nullptr};
    for (int i = 0; i < kConditionCount; ++i) {
        p90Lines[i] = new TLine(fullMetrics[i].p90NPE, 0.0,
                                fullMetrics[i].p90NPE, maximum * 0.88);
        p90Lines[i]->SetLineColor(kColors[i]);
        p90Lines[i]->SetLineStyle(7);
        p90Lines[i]->SetLineWidth(2);
        p90Lines[i]->Draw();
    }

    TLegend legend(0.54, 0.66, 0.89, 0.89);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.AddEntry(shape[0], Form("%s (P90 %.1f)", kLabels[0], fullMetrics[0].p90NPE), "l");
    legend.AddEntry(shape[2], Form("%s (P90 %.1f)", kLabels[2], fullMetrics[2].p90NPE), "l");
    legend.AddEntry(shape[1], Form("%s (P90 %.1f)", kLabels[1], fullMetrics[1].p90NPE), "l");
    legend.Draw();
    canvas.SaveAs(Form("%s_total_shape_overlay.png", outPrefix.Data()));
    canvas.SaveAs(Form("%s_total_shape_overlay.pdf", outPrefix.Data()));

    for (TLine *line : p90Lines) delete line;
    for (TH1D *hist : shape) delete hist;
}

void save_total_rate_overlay(
        const std::array<TH1D*, kConditionCount> &total,
        const std::array<double, kConditionCount> &elapsed,
        double roiMin,
        double roiMax,
        const TString &sourceLabel,
        const TString &outPrefix) {
    std::array<TH1D*, kConditionCount> rate = {nullptr, nullptr, nullptr};
    double maximum = 0.0;
    double minimum = 0.0;
    for (int i = 0; i < kConditionCount; ++i) {
        rate[i] = dynamic_cast<TH1D*>(total[i]->Clone(Form("hTotalRate_%d", i)));
        rate[i]->SetDirectory(nullptr);
        rate[i]->Scale(1.0 / elapsed[i], "width");
        rate[i]->GetXaxis()->SetRangeUser(roiMin, roiMax);
        style_hist(rate[i], i);
        maximum = std::max(maximum, rate[i]->GetMaximum());
        minimum = std::min(minimum, rate[i]->GetMinimum());
    }
    rate[0]->SetTitle(Form("%s coupling comparison (elapsed-time rate);Nominal NPE;Rate [Hz / NPE]",
                           sourceLabel.Data()));
    rate[0]->SetMinimum(std::min(0.0, minimum * 1.08));
    rate[0]->SetMaximum(maximum * 1.18);
    TCanvas canvas("cCouplingTotalRate", "Coupling total rate", 980, 680);
    rate[0]->Draw("HIST");
    rate[2]->Draw("SAME HIST");
    rate[1]->Draw("SAME HIST");
    TLegend legend(0.63, 0.72, 0.89, 0.89);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.AddEntry(rate[0], kLabels[0], "l");
    legend.AddEntry(rate[2], kLabels[2], "l");
    legend.AddEntry(rate[1], kLabels[1], "l");
    legend.Draw();
    canvas.SaveAs(Form("%s_total_rate_overlay.png", outPrefix.Data()));
    canvas.SaveAs(Form("%s_total_rate_overlay.pdf", outPrefix.Data()));
    for (TH1D *hist : rate) delete hist;
}

void save_total_cdf(
        const std::array<TH1D*, kConditionCount> &total,
        const std::array<Metrics, kConditionCount> &fullMetrics,
        double roiMin,
        double roiMax,
        const TString &sourceLabel,
        const TString &outPrefix) {
    std::array<TH1D*, kConditionCount> cdf = {nullptr, nullptr, nullptr};
    for (int i = 0; i < kConditionCount; ++i) {
        const double fullMin = total[i]->GetXaxis()->GetXmin() - 0.5 * total[i]->GetBinWidth(1);
        const double fullMax = total[i]->GetXaxis()->GetXmax() +
                               0.5 * total[i]->GetBinWidth(total[i]->GetNbinsX());
        TH1D *positive = positive_roi_hist(total[i], Form("hCdfPositive_%d", i),
                                           fullMin, fullMax);
        if (!positive) continue;
        cdf[i] = dynamic_cast<TH1D*>(positive->GetCumulative());
        delete positive;
        if (!cdf[i]) continue;
        cdf[i]->SetDirectory(nullptr);
        const double totalWeight = cdf[i]->GetBinContent(cdf[i]->GetNbinsX());
        if (totalWeight > 0.0) cdf[i]->Scale(1.0 / totalWeight);
        cdf[i]->GetXaxis()->SetRangeUser(roiMin, roiMax);
        style_hist(cdf[i], i);
    }
    if (!cdf[0] || !cdf[1] || !cdf[2]) {
        for (TH1D *hist : cdf) delete hist;
        return;
    }
    cdf[0]->SetTitle(Form("%s coupling comparison CDF;Nominal NPE;Cumulative fraction",
                          sourceLabel.Data()));
    cdf[0]->SetMinimum(0.0);
    cdf[0]->SetMaximum(1.05);
    TCanvas canvas("cCouplingCdf", "Coupling CDF", 980, 680);
    cdf[0]->Draw("HIST");
    cdf[2]->Draw("SAME HIST");
    cdf[1]->Draw("SAME HIST");
    TLine p90Horizontal(roiMin, 0.90, roiMax, 0.90);
    p90Horizontal.SetLineStyle(3);
    p90Horizontal.SetLineColor(kGray + 1);
    p90Horizontal.Draw();
    std::array<TLine*, kConditionCount> p90Lines = {nullptr, nullptr, nullptr};
    for (int i = 0; i < kConditionCount; ++i) {
        p90Lines[i] = new TLine(fullMetrics[i].p90NPE, 0.0, fullMetrics[i].p90NPE, 0.90);
        p90Lines[i]->SetLineColor(kColors[i]);
        p90Lines[i]->SetLineStyle(7);
        p90Lines[i]->SetLineWidth(2);
        p90Lines[i]->Draw();
    }
    TLegend legend(0.63, 0.20, 0.89, 0.39);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.AddEntry(cdf[0], kLabels[0], "l");
    legend.AddEntry(cdf[2], kLabels[2], "l");
    legend.AddEntry(cdf[1], kLabels[1], "l");
    legend.Draw();
    canvas.SaveAs(Form("%s_total_cdf.png", outPrefix.Data()));
    canvas.SaveAs(Form("%s_total_cdf.pdf", outPrefix.Data()));
    for (TLine *line : p90Lines) delete line;
    for (TH1D *hist : cdf) delete hist;
}

void save_channel_shape_overlay(
        const std::array<TFile*, kConditionCount> &files,
        const std::vector<int> &channels,
        double roiMin,
        double roiMax,
        const TString &sourceLabel,
        const TString &outPrefix) {
    if (channels.empty()) return;
    TCanvas canvas("cCouplingChannelsShape", "Coupling channel shapes",
                   650 * static_cast<int>(channels.size()), 580);
    canvas.Divide(static_cast<int>(channels.size()), 1);
    std::vector<TH1D*> owned;
    std::vector<TLegend*> legends;
    for (size_t channelIndex = 0; channelIndex < channels.size(); ++channelIndex) {
        const int channel = channels[channelIndex];
        std::array<TH1D*, kConditionCount> shapes = {nullptr, nullptr, nullptr};
        double maximum = 0.0;
        for (int condition = 0; condition < kConditionCount; ++condition) {
            TH1D *raw = load_hist(files[condition], Form("hSub_ch%d", channel),
                                  Form("channel_shape_raw_%d_%d", channel, condition));
            if (!raw) continue;
            shapes[condition] = unit_area_shape(raw,
                Form("hChannelShape_%d_%d", channel, condition), roiMin, roiMax);
            delete raw;
            if (!shapes[condition]) continue;
            style_hist(shapes[condition], condition);
            maximum = std::max(maximum, shapes[condition]->GetMaximum());
            owned.push_back(shapes[condition]);
        }
        if (!shapes[0] || !shapes[1] || !shapes[2]) continue;
        canvas.cd(static_cast<int>(channelIndex) + 1);
        shapes[0]->SetTitle(Form("%s CH%d unit-area shape;Nominal NPE;Unit-area density",
                                 sourceLabel.Data(), channel));
        shapes[0]->SetMinimum(0.0);
        shapes[0]->SetMaximum(maximum * 1.25);
        shapes[0]->Draw("HIST");
        shapes[2]->Draw("SAME HIST");
        shapes[1]->Draw("SAME HIST");
        TLegend *legend = new TLegend(0.57, 0.70, 0.89, 0.89);
        legend->SetBorderSize(0);
        legend->SetFillStyle(0);
        legend->AddEntry(shapes[0], kLabels[0], "l");
        legend->AddEntry(shapes[2], kLabels[2], "l");
        legend->AddEntry(shapes[1], kLabels[1], "l");
        legend->Draw();
        legends.push_back(legend);
    }
    canvas.SaveAs(Form("%s_channels_shape_overlay.png", outPrefix.Data()));
    canvas.SaveAs(Form("%s_channels_shape_overlay.pdf", outPrefix.Data()));
    for (TLegend *legend : legends) delete legend;
    for (TH1D *hist : owned) delete hist;
}

void write_condition_metrics(std::ostream &out,
                             const char *condition,
                             const char *scope,
                             const Metrics &metrics) {
    out << "condition " << condition << ' ' << scope
        << " signed_rate=" << metrics.signedRate
        << " signed_rate_error=" << metrics.signedRateError
        << " positive_rate=" << metrics.positiveRate
        << " mean_npe=" << metrics.meanNPE
        << " p90_npe=" << metrics.p90NPE
        << " p95_npe=" << metrics.p95NPE << '\n';
}

void write_ratio_metrics(std::ostream &out,
                         const char *ratioName,
                         const char *scope,
                         const Metrics &numerator,
                         const Metrics &denominator) {
    out << "ratio " << ratioName << ' ' << scope
        << " signed_rate=" << safe_ratio(numerator.signedRate, denominator.signedRate)
        << " signed_rate_error="
        << ratio_error(numerator.signedRate, numerator.signedRateError,
                       denominator.signedRate, denominator.signedRateError)
        << " positive_rate=" << safe_ratio(numerator.positiveRate, denominator.positiveRate)
        << " mean_npe=" << safe_ratio(numerator.meanNPE, denominator.meanNPE)
        << " p90_npe=" << safe_ratio(numerator.p90NPE, denominator.p90NPE)
        << " p95_npe=" << safe_ratio(numerator.p95NPE, denominator.p95NPE) << '\n';
}

void write_metric_block(std::ostream &out,
                        const char *scope,
                        const std::array<Metrics, kConditionCount> &metrics) {
    for (int i = 0; i < kConditionCount; ++i) {
        write_condition_metrics(out, kKeys[i], scope, metrics[i]);
    }
    write_ratio_metrics(out, "gel_over_no", scope, metrics[1], metrics[0]);
    write_ratio_metrics(out, "pad_over_no", scope, metrics[2], metrics[0]);
    write_ratio_metrics(out, "pad_over_gel", scope, metrics[2], metrics[1]);
}

}  // namespace optical_coupling_compare

void compare_optical_coupling_histograms(
        const char *noFileName,
        const char *gelFileName,
        const char *padFileName,
        double noElapsedSeconds,
        double gelElapsedSeconds,
        double padElapsedSeconds,
        const char *outPrefix,
        double totalRoiMin,
        double totalRoiMax,
        double channelRoiMin,
        double channelRoiMax,
        const char *sourceLabel) {
    using namespace optical_coupling_compare;
    gStyle->SetOptStat(0);

    const std::array<const char*, kConditionCount> fileNames = {
        noFileName, gelFileName, padFileName
    };
    const std::array<double, kConditionCount> elapsed = {
        noElapsedSeconds, gelElapsedSeconds, padElapsedSeconds
    };
    if (std::any_of(elapsed.begin(), elapsed.end(), [](double value) { return value <= 0.0; })) {
        std::cerr << "Error: all elapsed spans must be positive." << std::endl;
        return;
    }

    std::array<TFile*, kConditionCount> files = {nullptr, nullptr, nullptr};
    std::array<TH1D*, kConditionCount> total = {nullptr, nullptr, nullptr};
    bool valid = true;
    for (int i = 0; i < kConditionCount; ++i) {
        files[i] = TFile::Open(fileNames[i]);
        if (!files[i] || files[i]->IsZombie()) {
            std::cerr << "Error: could not open histogram file: " << fileNames[i] << std::endl;
            valid = false;
            break;
        }
        total[i] = load_hist(files[i], "hTotalSub", Form("coupling_total_%d", i));
        if (!total[i]) {
            valid = false;
            break;
        }
    }
    if (valid && (!same_binning(total[0], total[1]) || !same_binning(total[0], total[2]))) {
        std::cerr << "Error: total histograms have different binning." << std::endl;
        valid = false;
    }
    if (!valid) {
        for (TH1D *hist : total) delete hist;
        for (TFile *file : files) {
            if (file) file->Close();
            delete file;
        }
        return;
    }

    std::vector<int> channels;
    for (int channel = 0; channel < 8; ++channel) {
        bool present = true;
        for (TFile *file : files) {
            present = present && file->Get(Form("hSub_ch%d", channel));
        }
        if (present) channels.push_back(channel);
    }

    const double fullMin = total[0]->GetXaxis()->GetXmin() - 0.5 * total[0]->GetBinWidth(1);
    const double fullMax = total[0]->GetXaxis()->GetXmax() +
                           0.5 * total[0]->GetBinWidth(total[0]->GetNbinsX());
    std::array<Metrics, kConditionCount> fullMetrics;
    std::array<Metrics, kConditionCount> totalRoiMetrics;
    for (int i = 0; i < kConditionCount; ++i) {
        fullMetrics[i] = compute_metrics(total[i], elapsed[i], fullMin, fullMax,
                                         Form("full_%d", i));
        totalRoiMetrics[i] = compute_metrics(total[i], elapsed[i], totalRoiMin, totalRoiMax,
                                             Form("total_roi_%d", i));
    }

    save_total_shape_overlay(total, fullMetrics, totalRoiMin, totalRoiMax,
                             sourceLabel, outPrefix);
    save_total_rate_overlay(total, elapsed, totalRoiMin, totalRoiMax,
                            sourceLabel, outPrefix);
    save_total_cdf(total, fullMetrics, totalRoiMin, totalRoiMax,
                   sourceLabel, outPrefix);
    save_channel_shape_overlay(files, channels, channelRoiMin, channelRoiMax,
                               sourceLabel, outPrefix);

    std::ofstream report(Form("%s_summary.txt", outPrefix));
    if (!report.is_open()) {
        std::cerr << "Error: could not create summary for prefix " << outPrefix << std::endl;
    } else {
        report << std::setprecision(10);
        report << "Optical coupling three-condition spectrum comparison\n";
        report << "source_label " << sourceLabel << '\n';
        report << "normalization elapsed_span_seconds_not_dead_time_corrected\n";
        report << "quantile_rule clip_negative_background_subtracted_bins_to_zero\n";
        for (int i = 0; i < kConditionCount; ++i) {
            report << "input " << kKeys[i]
                   << " file=" << fileNames[i]
                   << " elapsed_seconds=" << elapsed[i] << '\n';
        }
        report << "full_roi " << fullMin << ' ' << fullMax << '\n';
        write_metric_block(report, "total_full", fullMetrics);
        report << "total_roi " << totalRoiMin << ' ' << totalRoiMax << '\n';
        write_metric_block(report, "total_roi", totalRoiMetrics);

        for (int channel : channels) {
            std::array<Metrics, kConditionCount> channelMetrics;
            bool channelValid = true;
            for (int i = 0; i < kConditionCount; ++i) {
                TH1D *hist = load_hist(files[i], Form("hSub_ch%d", channel),
                                       Form("summary_channel_%d_%d", channel, i));
                if (!hist || !same_binning(total[0], hist)) {
                    channelValid = false;
                    delete hist;
                    break;
                }
                channelMetrics[i] = compute_metrics(hist, elapsed[i],
                    channelRoiMin, channelRoiMax, Form("channel_%d_%d", channel, i));
                delete hist;
            }
            if (!channelValid) continue;
            report << "channel_roi " << channel << ' '
                   << channelRoiMin << ' ' << channelRoiMax << '\n';
            write_metric_block(report, Form("channel_%d_roi", channel), channelMetrics);
        }
    }

    std::cout << "OPTICAL_COUPLING_COMPARE_RESULT"
              << " source=" << sourceLabel
              << " gel_over_no_p90=" << safe_ratio(fullMetrics[1].p90NPE, fullMetrics[0].p90NPE)
              << " pad_over_no_p90=" << safe_ratio(fullMetrics[2].p90NPE, fullMetrics[0].p90NPE)
              << " pad_over_gel_p90=" << safe_ratio(fullMetrics[2].p90NPE, fullMetrics[1].p90NPE)
              << " pad_over_no_rate=" << safe_ratio(fullMetrics[2].signedRate, fullMetrics[0].signedRate)
              << std::endl;
    std::cout << "Saved: " << outPrefix << "_summary.txt and three-condition plots" << std::endl;

    for (TH1D *hist : total) delete hist;
    for (TFile *file : files) {
        file->Close();
        delete file;
    }
}
