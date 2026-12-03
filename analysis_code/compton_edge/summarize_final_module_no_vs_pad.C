#include <TFile.h>
#include <TH1D.h>

#include <algorithm>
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
    TH1D *positive = static_cast<TH1D *>(input->Clone("hPositiveComparisonMetrics"));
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

void write_metric(
    std::ostream &out,
    const char *condition,
    const char *source,
    const char *scope,
    const Metrics &value) {
    out << "metric " << condition << " " << source << " " << scope
        << " p90=" << value.p90
        << " mean=" << value.mean
        << " peak=" << value.peak
        << " positive_integral=" << value.positiveIntegral << "\n";
}

void summarize_source(
    std::ostream &out,
    const char *source,
    TFile &noFile,
    TFile &padFile,
    const char *coupledCondition) {
    const char *scopes[] = {"total", "ch0", "ch1"};
    const char *histNames[] = {"hTotalSub", "hSub_ch0", "hSub_ch1"};
    Metrics noValues[3];
    Metrics padValues[3];
    for (int index = 0; index < 3; ++index) {
        noValues[index] = metrics(static_cast<TH1D *>(noFile.Get(histNames[index])));
        padValues[index] = metrics(static_cast<TH1D *>(padFile.Get(histNames[index])));
        write_metric(out, "no_coupling", source, scopes[index], noValues[index]);
        write_metric(out, coupledCondition, source, scopes[index], padValues[index]);
        out << "change " << source << " " << scopes[index]
            << " coupled_over_no=" << (noValues[index].p90 > 0.0 ? padValues[index].p90 / noValues[index].p90 : 0.0)
            << " percent=" << (noValues[index].p90 > 0.0 ? 100.0 * (padValues[index].p90 / noValues[index].p90 - 1.0) : 0.0)
            << "\n";
    }
    out << "channel_ratio no_coupling " << source
        << " ch1_over_ch0_p90=" << (noValues[1].p90 > 0.0 ? noValues[2].p90 / noValues[1].p90 : 0.0)
        << "\n";
    out << "channel_ratio " << coupledCondition << " " << source
        << " ch1_over_ch0_p90=" << (padValues[1].p90 > 0.0 ? padValues[2].p90 / padValues[1].p90 : 0.0)
        << "\n";
}

}  // namespace

void summarize_final_module_no_vs_pad(
    const char *noCoFile,
    const char *padCoFile,
    const char *noCsFile,
    const char *padCsFile,
    const char *outFile,
    const char *coupledCondition = "optical_pad") {
    TFile noCo(noCoFile);
    TFile padCo(padCoFile);
    TFile noCs(noCsFile);
    TFile padCs(padCsFile);
    if (noCo.IsZombie() || padCo.IsZombie() || noCs.IsZombie() || padCs.IsZombie()) {
        std::cerr << "Error opening comparison histogram files." << std::endl;
        return;
    }
    std::ofstream report(outFile);
    if (!report) {
        std::cerr << "Error opening metrics output: " << outFile << std::endl;
        return;
    }
    report << std::fixed << std::setprecision(6);
    report << "method ttt_elapsed_time_scaled_background_subtraction\n";
    report << "channels CH0,CH1\n";
    report << "gain_assumption 1.0e7\n";
    report << "quantile_rule negative_subtracted_bins_clipped_to_zero\n";
    report << "p90_window Co60=0:1500_npe bins=750\n";
    report << "p90_window Cs137=0:800_npe bins=800\n";
    summarize_source(report, "Co60", noCo, padCo, coupledCondition);
    summarize_source(report, "Cs137", noCs, padCs, coupledCondition);
    std::cout << "Comparison metrics written to: " << outFile << std::endl;
}
