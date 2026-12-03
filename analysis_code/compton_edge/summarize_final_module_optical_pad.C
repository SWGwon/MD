#include <TFile.h>
#include <TH1D.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>

namespace {

struct Metrics {
    double p90 = 0.0;
    double mean = 0.0;
    double peak = 0.0;
    double positiveIntegral = 0.0;
};

Metrics metrics(const TH1D *input) {
    Metrics result;
    if (!input) return result;
    TH1D *positive = static_cast<TH1D*>(input->Clone("hPositiveMetrics"));
    positive->SetDirectory(nullptr);
    for (int bin = 1; bin <= positive->GetNbinsX(); ++bin) {
        positive->SetBinContent(bin, std::max(0.0, positive->GetBinContent(bin)));
    }
    result.positiveIntegral = positive->Integral();
    if (result.positiveIntegral > 0.0) {
        double probability = 0.90;
        positive->GetQuantiles(1, &result.p90, &probability);
        result.mean = positive->GetMean();
        result.peak = positive->GetBinCenter(positive->GetMaximumBin());
    }
    delete positive;
    return result;
}

void write_metrics(std::ostream &out, const char *source, const char *scope, const Metrics &value) {
    out << "metric " << source << " " << scope
        << " p90=" << value.p90
        << " mean=" << value.mean
        << " peak=" << value.peak
        << " positive_integral=" << value.positiveIntegral << "\n";
}

}  // namespace

void summarize_final_module_optical_pad(
    const char *coFile = "../../results/compton_edge/final_module_optical_pad_20260813/Co60_optical_pad_histograms.root",
    const char *csFile = "../../results/compton_edge/final_module_optical_pad_20260813/Cs137_optical_pad_histograms.root",
    const char *outFile = "../../results/compton_edge/final_module_optical_pad_20260813/final_module_optical_pad_metrics.txt") {
    TFile co(coFile);
    TFile cs(csFile);
    if (co.IsZombie() || cs.IsZombie()) {
        std::cerr << "Error opening histogram input files." << std::endl;
        return;
    }

    std::ofstream report(outFile);
    if (!report) {
        std::cerr << "Error opening summary output: " << outFile << std::endl;
        return;
    }
    report << std::fixed << std::setprecision(6);
    report << "method live_time_scaled_background_subtraction\n";
    report << "channels CH0,CH1\n";
    report << "gain_assumption 1.0e7\n";
    report << "quantile_rule negative_subtracted_bins_clipped_to_zero\n";
    report << "p90_window Co60=0:1500_npe bins=750\n";
    report << "p90_window Cs137=0:800_npe bins=800\n";
    for (const auto &entry : {std::make_pair("Co60", &co), std::make_pair("Cs137", &cs)}) {
        TFile *file = entry.second;
        const Metrics total = metrics(static_cast<TH1D*>(file->Get("hTotalSub")));
        const Metrics ch0 = metrics(static_cast<TH1D*>(file->Get("hSub_ch0")));
        const Metrics ch1 = metrics(static_cast<TH1D*>(file->Get("hSub_ch1")));
        write_metrics(report, entry.first, "total", total);
        write_metrics(report, entry.first, "ch0", ch0);
        write_metrics(report, entry.first, "ch1", ch1);
        report << "channel_ratio " << entry.first
               << " ch1_over_ch0_p90=" << (ch0.p90 > 0.0 ? ch1.p90 / ch0.p90 : 0.0)
               << " ch1_over_ch0_mean=" << (ch0.mean > 0.0 ? ch1.mean / ch0.mean : 0.0)
               << "\n";
    }
    report.close();
    std::cout << "Summary written to: " << outFile << std::endl;
}
