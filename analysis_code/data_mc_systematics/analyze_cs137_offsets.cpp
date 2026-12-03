#include <TCanvas.h>
#include <TFile.h>
#include <TGraph.h>
#include <TGraphErrors.h>
#include <TH1D.h>
#include <TKey.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TStyle.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kClockHz = 125.0e6;
constexpr int kChannels = 3;  // total, end/channel 0, end/channel 1

struct Options {
    fs::path dataMinus;
    fs::path dataCenter;
    fs::path dataPlus;
    fs::path background;
    fs::path mcMinus;
    fs::path mcCenter;
    fs::path mcPlus;
    fs::path mcPlus50;
    fs::path mcCalibratedMinus;
    fs::path mcCalibratedCenter;
    fs::path mcCalibratedPlus;
    fs::path mcCurrentCenter;
    fs::path output;
    double npePerCharge = 0.003047797883;
    double binWidth = 0.5;
    double xMax = 600.0;
};

struct Spectrum {
    double binWidth = 0.5;
    double xMax = 600.0;
    std::vector<double> value;
    std::vector<double> variance;
};

struct RawData {
    fs::path path;
    Long64_t entries = 0;
    int treeCycle = 0;
    ULong64_t firstTtt = 0;
    ULong64_t lastTtt = 0;
    double durationSeconds = 0.0;
    std::array<Spectrum, kChannels> spectra;
    std::array<Long64_t, kChannels> underflow{};
    std::array<Long64_t, kChannels> overflow{};
};

struct DataPoint {
    std::string label;
    double xMm = 0.0;
    RawData source;
    double backgroundScale = 0.0;
    std::array<Spectrum, kChannels> signal;
    std::array<std::array<double, 3>, kChannels> quantiles{}; // q50, q75, q90
    std::array<std::array<double, 2>, kChannels> p90Ci95{};
};

struct McPoint {
    std::string label;
    double xMm = 0.0;
    fs::path path;
    Long64_t generated = 0;
    Long64_t selected = 0;
    Long64_t malformed = 0;
    Long64_t sumMismatch = 0;
    Long64_t unknownPmt = 0;
    std::array<Spectrum, kChannels> spectra;
    std::array<std::vector<double>, kChannels> integerCounts;
    std::array<std::array<double, 3>, kChannels> quantiles{};
    std::array<std::array<double, 2>, kChannels> p90Ci95{};
};

struct MappingFit {
    int sign = 1;             // MC x = sign * filename x
    bool swapChannels = false;
    std::array<double, 2> centerScale{};
    double fittedRatioScale = 1.0;
    double channelLogRms = 0.0;
    double totalLogRms = 0.0;
    double dataLogRatioSlopePerM = 0.0;
    double mcLogRatioSlopePerM = 0.0;
};

void usage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --data-minus FILE --data-center FILE --data-plus FILE"
        << " --background FILE --mc-minus FILE --mc-center FILE --mc-plus FILE"
        << " --mc-plus50 FILE --mc-calibrated-minus FILE --mc-calibrated-center FILE"
        << " --mc-calibrated-plus FILE --mc-current-center FILE --output DIR [--npe-per-charge X]"
        << " [--bin-width X] [--xmax X]\n";
}

double parseDouble(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("Invalid value for " + name + ": " + text);
    }
    return value;
}

Options parseOptions(int argc, char **argv) {
    Options options;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help" || arg == "-h") {
            usage(argv[0]);
            std::exit(0);
        }
        if (i + 1 >= argc) throw std::runtime_error("Missing value after " + arg);
        const std::string value = argv[++i];
        if (arg == "--data-minus") options.dataMinus = value;
        else if (arg == "--data-center") options.dataCenter = value;
        else if (arg == "--data-plus") options.dataPlus = value;
        else if (arg == "--background") options.background = value;
        else if (arg == "--mc-minus") options.mcMinus = value;
        else if (arg == "--mc-center") options.mcCenter = value;
        else if (arg == "--mc-plus") options.mcPlus = value;
        else if (arg == "--mc-plus50") options.mcPlus50 = value;
        else if (arg == "--mc-calibrated-minus") options.mcCalibratedMinus = value;
        else if (arg == "--mc-calibrated-center") options.mcCalibratedCenter = value;
        else if (arg == "--mc-calibrated-plus") options.mcCalibratedPlus = value;
        else if (arg == "--mc-current-center") options.mcCurrentCenter = value;
        else if (arg == "--output") options.output = value;
        else if (arg == "--npe-per-charge") options.npePerCharge = parseDouble(value, arg);
        else if (arg == "--bin-width") options.binWidth = parseDouble(value, arg);
        else if (arg == "--xmax") options.xMax = parseDouble(value, arg);
        else throw std::runtime_error("Unknown option: " + arg);
    }
    const std::array<fs::path, 13> required{
        options.dataMinus, options.dataCenter, options.dataPlus, options.background,
        options.mcMinus, options.mcCenter, options.mcPlus, options.mcPlus50,
        options.mcCalibratedMinus, options.mcCalibratedCenter, options.mcCalibratedPlus,
        options.mcCurrentCenter,
        options.output};
    if (std::any_of(required.begin(), required.end(), [](const fs::path &p) { return p.empty(); })) {
        usage(argv[0]);
        throw std::runtime_error("All input and output paths are required");
    }
    if (!(options.npePerCharge > 0.0 && options.binWidth > 0.0 &&
          options.xMax > 20.0 * options.binWidth)) {
        throw std::runtime_error("Invalid histogram/calibration options");
    }
    return options;
}

fs::path requireFile(const fs::path &path) {
    const fs::path result = fs::weakly_canonical(path);
    if (!fs::is_regular_file(result) || fs::file_size(result) == 0) {
        throw std::runtime_error("Missing/empty input: " + result.string());
    }
    return result;
}

Spectrum emptySpectrum(double binWidth, double xMax) {
    Spectrum result;
    result.binWidth = binWidth;
    result.xMax = std::ceil(xMax / binWidth) * binWidth;
    const int bins = static_cast<int>(std::llround(result.xMax / binWidth));
    result.value.assign(bins, 0.0);
    result.variance.assign(bins, 0.0);
    return result;
}

int binFor(const Spectrum &spectrum, double x) {
    if (!(x >= 0.0 && x < spectrum.xMax)) return -1;
    return static_cast<int>(x / spectrum.binWidth);
}

void fill(Spectrum &spectrum, double x) {
    const int bin = binFor(spectrum, x);
    if (bin < 0) return;
    spectrum.value[bin] += 1.0;
    spectrum.variance[bin] += 1.0;
}

void requireBranch(TTree *tree, const char *name, const fs::path &path) {
    if (!tree->GetBranch(name)) {
        throw std::runtime_error("Missing branch '" + std::string(name) + "' in " + path.string());
    }
}

RawData readRawData(const fs::path &input, double binWidth, double xMax,
                    double npePerCharge) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    auto *key = file->GetKey("phys_tree");
    if (!tree) throw std::runtime_error("phys_tree missing in " + path.string());
    for (const char *name : {"SyncTime_TTT", "Charge_CH0", "Charge_CH1"}) {
        requireBranch(tree, name, path);
    }

    RawData result;
    result.path = path;
    result.entries = tree->GetEntries();
    result.treeCycle = key ? key->GetCycle() : 0;
    for (auto &spectrum : result.spectra) spectrum = emptySpectrum(binWidth, xMax);

    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("SyncTime_TTT", 1);
    tree->SetBranchStatus("Charge_CH0", 1);
    tree->SetBranchStatus("Charge_CH1", 1);
    tree->SetBranchAddress("SyncTime_TTT", &ttt);
    tree->SetBranchAddress("Charge_CH0", &charge0);
    tree->SetBranchAddress("Charge_CH1", &charge1);
    ULong64_t first = std::numeric_limits<ULong64_t>::max();
    ULong64_t last = 0;
    for (Long64_t entry = 0; entry < result.entries; ++entry) {
        tree->GetEntry(entry);
        first = std::min(first, ttt);
        last = std::max(last, ttt);
        const std::array<double, kChannels> npe{
            (charge0 + charge1) * npePerCharge,
            charge0 * npePerCharge,
            charge1 * npePerCharge};
        for (int channel = 0; channel < kChannels; ++channel) {
            if (npe[channel] < 0.0) ++result.underflow[channel];
            else if (npe[channel] >= xMax) ++result.overflow[channel];
            else fill(result.spectra[channel], npe[channel]);
        }
    }
    if (result.entries <= 0 || last <= first) {
        throw std::runtime_error("Invalid entries/TTT span in " + path.string());
    }
    result.firstTtt = first;
    result.lastTtt = last;
    result.durationSeconds = static_cast<double>(last - first) / kClockHz;
    return result;
}

Spectrum subtract(const Spectrum &source, const Spectrum &background, double scale) {
    if (source.value.size() != background.value.size() ||
        source.binWidth != background.binWidth) {
        throw std::runtime_error("Histogram binning mismatch");
    }
    Spectrum result = emptySpectrum(source.binWidth, source.xMax);
    for (std::size_t i = 0; i < source.value.size(); ++i) {
        result.value[i] = source.value[i] - scale * background.value[i];
        result.variance[i] = source.variance[i] + scale * scale * background.variance[i];
    }
    return result;
}

double positiveIntegral(const Spectrum &spectrum) {
    return std::accumulate(spectrum.value.begin(), spectrum.value.end(), 0.0,
                           [](double sum, double value) { return sum + std::max(0.0, value); });
}

double quantile(const Spectrum &spectrum, double probability) {
    const double total = positiveIntegral(spectrum);
    if (!(total > 0.0)) throw std::runtime_error("Empty positive-clipped spectrum");
    const double target = probability * total;
    double cumulative = 0.0;
    for (std::size_t i = 0; i < spectrum.value.size(); ++i) {
        const double weight = std::max(0.0, spectrum.value[i]);
        if (weight > 0.0 && cumulative + weight >= target) {
            const double fraction = std::clamp((target - cumulative) / weight, 0.0, 1.0);
            return (static_cast<double>(i) + fraction) * spectrum.binWidth;
        }
        cumulative += weight;
    }
    return spectrum.xMax;
}

std::uint64_t stableSeed(const std::string &text) {
    std::uint64_t hash = 1469598103934665603ULL;
    for (const unsigned char c : text) {
        hash ^= c;
        hash *= 1099511628211ULL;
    }
    return hash;
}

std::array<double, 2> percentileInterval(std::vector<double> values) {
    std::sort(values.begin(), values.end());
    const auto at = [&](double probability) {
        const double position = probability * (values.size() - 1.0);
        const std::size_t lo = static_cast<std::size_t>(std::floor(position));
        const std::size_t hi = static_cast<std::size_t>(std::ceil(position));
        const double fraction = position - lo;
        return values[lo] + fraction * (values[hi] - values[lo]);
    };
    return {at(0.025), at(0.975)};
}

std::array<double, 2> dataP90Bootstrap(const Spectrum &source, const Spectrum &background,
                                       double scale, std::uint64_t seed,
                                       int replicates = 400) {
    std::mt19937_64 random(seed);
    std::vector<double> samples;
    samples.reserve(replicates);
    Spectrum pseudo = emptySpectrum(source.binWidth, source.xMax);
    for (int replicate = 0; replicate < replicates; ++replicate) {
        for (std::size_t bin = 0; bin < source.value.size(); ++bin) {
            std::poisson_distribution<Long64_t> sourcePoisson(std::max(0.0, source.value[bin]));
            std::poisson_distribution<Long64_t> backgroundPoisson(
                std::max(0.0, background.value[bin]));
            const double value = static_cast<double>(sourcePoisson(random)) -
                                 scale * static_cast<double>(backgroundPoisson(random));
            pseudo.value[bin] = value;
            pseudo.variance[bin] = 0.0;
        }
        samples.push_back(quantile(pseudo, 0.90));
    }
    const double observed = quantile(subtract(source, background, scale), 0.90);
    const double mean = std::accumulate(samples.begin(), samples.end(), 0.0) / samples.size();
    double sumSquares = 0.0;
    for (const double value : samples) sumSquares += (value - mean) * (value - mean);
    const double sigma = std::sqrt(sumSquares / (samples.size() - 1.0));
    // Positive clipping makes the naive percentile bootstrap slightly biased.
    // Report a centered statistical interval; calibration/systematic errors are
    // deliberately not folded into this tiny counting-statistics interval.
    return {observed - 1.96 * sigma, observed + 1.96 * sigma};
}

DataPoint buildDataPoint(std::string label, double xMm, RawData source,
                         const RawData &background) {
    DataPoint result;
    result.label = std::move(label);
    result.xMm = xMm;
    result.source = std::move(source);
    result.backgroundScale = result.source.durationSeconds / background.durationSeconds;
    const std::array<double, 3> probabilities{0.50, 0.75, 0.90};
    for (int channel = 0; channel < kChannels; ++channel) {
        result.signal[channel] = subtract(result.source.spectra[channel],
                                          background.spectra[channel],
                                          result.backgroundScale);
        for (std::size_t q = 0; q < probabilities.size(); ++q) {
            result.quantiles[channel][q] = quantile(result.signal[channel], probabilities[q]);
        }
        result.p90Ci95[channel] = dataP90Bootstrap(
            result.source.spectra[channel], background.spectra[channel], result.backgroundScale,
            stableSeed(result.source.path.string() + ":" + std::to_string(channel)));
    }
    return result;
}

void addInteger(std::vector<double> &counts, int value) {
    if (value < 0) return;
    if (static_cast<std::size_t>(value) >= counts.size()) counts.resize(value + 1, 0.0);
    counts[value] += 1.0;
}

double integerQuantile(const std::vector<double> &counts, double probability) {
    const double total = std::accumulate(counts.begin(), counts.end(), 0.0);
    if (!(total > 0.0)) throw std::runtime_error("Empty integer spectrum");
    const double target = probability * total;
    double cumulative = 0.0;
    for (std::size_t i = 0; i < counts.size(); ++i) {
        cumulative += counts[i];
        if (cumulative >= target) return static_cast<double>(i);
    }
    return static_cast<double>(counts.size() - 1);
}

std::array<double, 2> mcP90Bootstrap(const std::vector<double> &counts,
                                     std::uint64_t seed, int replicates = 500) {
    std::mt19937_64 random(seed);
    std::vector<double> samples;
    samples.reserve(replicates);
    std::vector<double> pseudo(counts.size(), 0.0);
    for (int replicate = 0; replicate < replicates; ++replicate) {
        for (std::size_t bin = 0; bin < counts.size(); ++bin) {
            std::poisson_distribution<Long64_t> poisson(std::max(0.0, counts[bin]));
            pseudo[bin] = static_cast<double>(poisson(random));
        }
        samples.push_back(integerQuantile(pseudo, 0.90));
    }
    return percentileInterval(std::move(samples));
}

McPoint readMcPoint(std::string label, double xMm, const fs::path &input,
                    double binWidth, double xMax) {
    McPoint result;
    result.label = std::move(label);
    result.xMm = xMm;
    result.path = requireFile(input);
    for (auto &spectrum : result.spectra) spectrum = emptySpectrum(binWidth, xMax);
    std::unique_ptr<TFile> file(TFile::Open(result.path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + result.path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + result.path.string());
    for (const char *name : {"mcpecount", "mcPMTID", "mcPMTNPE"}) {
        requireBranch(tree, name, result.path);
    }
    result.generated = tree->GetEntries();
    int total = 0;
    std::vector<int> *ids = nullptr;
    std::vector<int> *npes = nullptr;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchStatus("mcPMTID", 1);
    tree->SetBranchStatus("mcPMTNPE", 1);
    tree->SetBranchAddress("mcpecount", &total);
    tree->SetBranchAddress("mcPMTID", &ids);
    tree->SetBranchAddress("mcPMTNPE", &npes);
    for (Long64_t entry = 0; entry < result.generated; ++entry) {
        tree->GetEntry(entry);
        if (total <= 0) continue;
        ++result.selected;
        int pmt0 = 0;
        int pmt1 = 0;
        int sum = 0;
        bool unknown = false;
        if (!ids || !npes || ids->size() != npes->size()) {
            ++result.malformed;
        } else {
            for (std::size_t i = 0; i < ids->size(); ++i) {
                sum += npes->at(i);
                if (ids->at(i) == 0) pmt0 += npes->at(i);
                else if (ids->at(i) == 1) pmt1 += npes->at(i);
                else unknown = true;
            }
        }
        if (unknown) ++result.unknownPmt;
        if (sum != total) ++result.sumMismatch;
        const std::array<int, kChannels> values{total, pmt0, pmt1};
        for (int channel = 0; channel < kChannels; ++channel) {
            addInteger(result.integerCounts[channel], values[channel]);
            fill(result.spectra[channel], static_cast<double>(values[channel]));
        }
    }
    if (result.selected == 0 || result.malformed || result.sumMismatch || result.unknownPmt) {
        throw std::runtime_error("MC PMT-vector QA failed in " + result.path.string());
    }
    const std::array<double, 3> probabilities{0.50, 0.75, 0.90};
    for (int channel = 0; channel < kChannels; ++channel) {
        for (std::size_t q = 0; q < probabilities.size(); ++q) {
            result.quantiles[channel][q] = integerQuantile(result.integerCounts[channel],
                                                           probabilities[q]);
        }
        result.p90Ci95[channel] = mcP90Bootstrap(
            result.integerCounts[channel],
            stableSeed(result.path.string() + ":" + std::to_string(channel)));
    }
    return result;
}

double p90(const DataPoint &point, int channel) { return point.quantiles[channel][2]; }
double p90(const McPoint &point, int channel) { return point.quantiles[channel][2]; }

double slopePerM(const std::array<double, 3> &xMm, const std::array<double, 3> &y) {
    const double xMean = std::accumulate(xMm.begin(), xMm.end(), 0.0) / xMm.size();
    const double yMean = std::accumulate(y.begin(), y.end(), 0.0) / y.size();
    double numerator = 0.0;
    double denominator = 0.0;
    for (std::size_t i = 0; i < xMm.size(); ++i) {
        numerator += (xMm[i] - xMean) * (y[i] - yMean);
        denominator += (xMm[i] - xMean) * (xMm[i] - xMean);
    }
    return 1000.0 * numerator / denominator;
}

MappingFit evaluateMapping(const std::array<DataPoint, 3> &data,
                           const std::array<McPoint, 3> &mc,
                           int sign, bool swapChannels) {
    MappingFit fit;
    fit.sign = sign;
    fit.swapChannels = swapChannels;
    const auto mcPosition = [&](int dataIndex) {
        return sign == 1 ? dataIndex : 2 - dataIndex;
    };
    const auto mcChannel = [&](int dataChannel) {
        return swapChannels ? 1 - dataChannel : dataChannel;
    };
    for (int channel = 0; channel < 2; ++channel) {
        fit.centerScale[channel] = p90(data[1], channel + 1) /
                                   p90(mc[1], mcChannel(channel) + 1);
    }
    double sumSquares = 0.0;
    int terms = 0;
    for (int index : {0, 2}) {
        for (int channel = 0; channel < 2; ++channel) {
            const double prediction = fit.centerScale[channel] *
                                      p90(mc[mcPosition(index)], mcChannel(channel) + 1);
            const double residual = std::log(p90(data[index], channel + 1) / prediction);
            sumSquares += residual * residual;
            ++terms;
        }
    }
    fit.channelLogRms = std::sqrt(sumSquares / terms);
    const double totalScale = p90(data[1], 0) / p90(mc[1], 0);
    sumSquares = 0.0;
    terms = 0;
    for (int index : {0, 2}) {
        const double prediction = totalScale * p90(mc[mcPosition(index)], 0);
        const double residual = std::log(p90(data[index], 0) / prediction);
        sumSquares += residual * residual;
        ++terms;
    }
    fit.totalLogRms = std::sqrt(sumSquares / terms);

    std::array<double, 3> x{-400.0, 0.0, 400.0};
    std::array<double, 3> dataLogRatio{};
    std::array<double, 3> mcLogRatio{};
    double delta = 0.0;
    for (int i = 0; i < 3; ++i) {
        dataLogRatio[i] = std::log(p90(data[i], 2) / p90(data[i], 1));
        mcLogRatio[i] = std::log(
            p90(mc[mcPosition(i)], mcChannel(1) + 1) /
            p90(mc[mcPosition(i)], mcChannel(0) + 1));
        delta += dataLogRatio[i] - mcLogRatio[i];
    }
    delta /= 3.0;
    fit.fittedRatioScale = std::exp(delta);
    fit.dataLogRatioSlopePerM = slopePerM(x, dataLogRatio);
    fit.mcLogRatioSlopePerM = slopePerM(x, mcLogRatio);
    return fit;
}

TH1D *makeHistogram(const Spectrum &spectrum, const std::string &name, bool normalize) {
    auto *hist = new TH1D(name.c_str(), "", static_cast<int>(spectrum.value.size()),
                          0.0, spectrum.xMax);
    hist->SetDirectory(nullptr);
    for (std::size_t i = 0; i < spectrum.value.size(); ++i) {
        hist->SetBinContent(static_cast<int>(i) + 1, std::max(0.0, spectrum.value[i]));
        hist->SetBinError(static_cast<int>(i) + 1,
                          std::sqrt(std::max(0.0, spectrum.variance[i])));
    }
    if (normalize && hist->Integral() > 0.0) hist->Scale(1.0 / hist->Integral());
    return hist;
}

void restrictAndNormalize(TH1D &histogram, double low, double high) {
    for (int bin = 1; bin <= histogram.GetNbinsX(); ++bin) {
        const double x = histogram.GetBinCenter(bin);
        if (x < low || x > high) {
            histogram.SetBinContent(bin, 0.0);
            histogram.SetBinError(bin, 0.0);
        }
    }
    const double integral = histogram.Integral();
    if (integral > 0.0) histogram.Scale(1.0 / integral);
}

void drawSpectra(const std::array<DataPoint, 3> &data,
                 const std::array<McPoint, 3> &mc, const fs::path &output) {
    gStyle->SetOptStat(0);
    TCanvas canvas("offset_spectra", "", 1700, 1250);
    canvas.Divide(3, 3, 0.002, 0.002);
    const std::array<std::string, 3> channelLabels{"Total", "CH0 vs PMT ID0", "CH1 vs PMT ID1"};
    int pad = 0;
    for (int channel = 0; channel < kChannels; ++channel) {
        for (int position = 0; position < 3; ++position) {
            canvas.cd(++pad);
            gPad->SetLeftMargin(0.13);
            gPad->SetBottomMargin(0.13);
            auto dataHist = std::unique_ptr<TH1D>(makeHistogram(
                data[position].signal[channel], "data_" + std::to_string(pad), false));
            auto mcHist = std::unique_ptr<TH1D>(makeHistogram(
                mc[position].spectra[channel], "mc_" + std::to_string(pad), false));
            dataHist->Rebin(4);
            mcHist->Rebin(4);
            const double low = std::max(0.0, 0.45 * std::min(
                data[position].quantiles[channel][0], mc[position].quantiles[channel][0]));
            const double high = 1.35 * std::max(p90(data[position], channel),
                                               p90(mc[position], channel));
            restrictAndNormalize(*dataHist, low, high);
            restrictAndNormalize(*mcHist, low, high);
            dataHist->SetLineColor(kBlack);
            dataHist->SetMarkerColor(kBlack);
            dataHist->SetMarkerStyle(20);
            dataHist->SetMarkerSize(0.35);
            mcHist->SetLineColor(kBlue + 1);
            mcHist->SetLineWidth(3);
            dataHist->GetXaxis()->SetRangeUser(low, std::max(low + 10.0, high));
            dataHist->SetMaximum(1.35 * std::max(dataHist->GetMaximum(), mcHist->GetMaximum()));
            dataHist->GetXaxis()->SetTitle("Nominal NPE / simulated PE");
            dataHist->GetYaxis()->SetTitle("Window-normalized events / 2 PE");
            std::ostringstream title;
            title << channelLabels[channel] << ", x=" << std::showpos << std::fixed
                  << std::setprecision(0) << data[position].xMm << " mm";
            dataHist->SetTitle(title.str().c_str());
            dataHist->DrawCopy("E1");
            mcHist->DrawCopy("HIST SAME");
            if (channel == 0 && position == 0) {
                TLegend legend(0.48, 0.70, 0.91, 0.88);
                legend.SetBorderSize(0);
                legend.AddEntry(dataHist.get(), "Data: TTT BG subtracted", "lep");
                legend.AddEntry(mcHist.get(), "MC: R=0.60 + endpoint PMT correction", "l");
                legend.DrawClone();
            }
        }
    }
    canvas.Print((output / "offset_spectra_comparison.png").c_str());
    canvas.Print((output / "offset_spectra_comparison.pdf").c_str());
}

void drawSummary(const std::array<DataPoint, 3> &data,
                 const std::array<McPoint, 3> &mc,
                 const std::array<McPoint, 3> &calibrated,
                 const McPoint &current,
                 const MappingFit &best, const fs::path &output) {
    gStyle->SetOptStat(0);
    const std::array<double, 3> x{-400.0, 0.0, 400.0};
    std::array<double, 3> dataTotal{};
    std::array<double, 3> mcTotal{};
    std::array<double, 3> dataRatio{};
    std::array<double, 3> mcRatio{};
    std::array<double, 3> calibratedTotal{};
    std::array<double, 3> calibratedRatio{};
    std::array<double, 3> dataLogChannel{};
    std::array<double, 3> mappedMcLogChannel{};
    const auto mcIndex = [&](int index) { return best.sign == 1 ? index : 2 - index; };
    const auto mcCh = [&](int dataChannel) { return best.swapChannels ? 1 - dataChannel : dataChannel; };
    const double delta = std::log(best.fittedRatioScale);
    for (int i = 0; i < 3; ++i) {
        dataTotal[i] = p90(data[i], 0);
        mcTotal[i] = p90(mc[i], 0);
        calibratedTotal[i] = p90(calibrated[i], 0);
        dataLogChannel[i] = std::log(p90(data[i], 2) / p90(data[i], 1));
        mappedMcLogChannel[i] = delta + std::log(
            p90(mc[mcIndex(i)], mcCh(1) + 1) / p90(mc[mcIndex(i)], mcCh(0) + 1));
    }
    for (int i = 0; i < 3; ++i) {
        dataRatio[i] = dataTotal[i] / dataTotal[1];
        mcRatio[i] = mcTotal[i] / mcTotal[1];
        calibratedRatio[i] = calibratedTotal[i] / calibratedTotal[1];
    }

    TCanvas canvas("offset_summary", "", 1550, 1100);
    canvas.Divide(2, 2, 0.005, 0.005);

    canvas.cd(1);
    gPad->SetLeftMargin(0.14);
    gPad->SetBottomMargin(0.13);
    TGraph dataGraph(3, x.data(), dataTotal.data());
    TGraph mcGraph(3, x.data(), mcTotal.data());
    TGraph calibratedGraph(3, x.data(), calibratedTotal.data());
    dataGraph.SetTitle("Absolute Cs-137 response;nominal source x [mm];P90 [nominal NPE or PE]");
    dataGraph.SetMarkerStyle(20);
    dataGraph.SetMarkerSize(1.3);
    dataGraph.SetLineColor(kBlack);
    dataGraph.SetMinimum(0.0);
    dataGraph.SetMaximum(1.20 * std::max(p90(current, 0),
                                        *std::max_element(dataTotal.begin(), dataTotal.end())));
    dataGraph.Draw("APL");
    mcGraph.SetMarkerStyle(21);
    mcGraph.SetMarkerColor(kBlue + 1);
    mcGraph.SetLineColor(kBlue + 1);
    mcGraph.SetLineWidth(2);
    mcGraph.Draw("PL SAME");
    calibratedGraph.SetMarkerStyle(22);
    calibratedGraph.SetMarkerColor(kGreen + 2);
    calibratedGraph.SetLineColor(kGreen + 2);
    calibratedGraph.SetLineWidth(3);
    calibratedGraph.Draw("PL SAME");
    double centerX = 0.0;
    double currentY = p90(current, 0);
    TGraph currentGraph(1, &centerX, &currentY);
    currentGraph.SetMarkerStyle(29);
    currentGraph.SetMarkerSize(2.0);
    currentGraph.SetMarkerColor(kRed + 1);
    currentGraph.Draw("P SAME");
    TLegend absoluteLegend(0.60, 0.64, 0.94, 0.90);
    absoluteLegend.SetBorderSize(0);
    absoluteLegend.AddEntry(&dataGraph, "Data", "lp");
    absoluteLegend.AddEntry(&mcGraph, "R=0.60 base", "lp");
    absoluteLegend.AddEntry(&calibratedGraph, "R=0.60 + PMT corr.", "lp");
    absoluteLegend.AddEntry(&currentGraph, "Provisional center", "p");
    absoluteLegend.DrawClone();

    canvas.cd(2);
    gPad->SetLeftMargin(0.14);
    gPad->SetBottomMargin(0.13);
    TGraph dataNorm(3, x.data(), dataRatio.data());
    TGraph mcNorm(3, x.data(), mcRatio.data());
    TGraph calibratedNorm(3, x.data(), calibratedRatio.data());
    const double normalizedMaximum = 1.25 * std::max(
        *std::max_element(dataRatio.begin(), dataRatio.end()),
        std::max(*std::max_element(mcRatio.begin(), mcRatio.end()),
                 *std::max_element(calibratedRatio.begin(), calibratedRatio.end())));
    auto *normFrame = gPad->DrawFrame(-450.0, 0.70, 450.0, normalizedMaximum,
        "Position dependence (global response cancels);nominal source x [mm];P90 / center P90");
    normFrame->GetYaxis()->SetTitleOffset(1.35);
    dataNorm.SetMarkerStyle(20);
    dataNorm.SetMarkerSize(1.3);
    dataNorm.Draw("PL SAME");
    mcNorm.SetMarkerStyle(21);
    mcNorm.SetMarkerColor(kBlue + 1);
    mcNorm.SetLineColor(kBlue + 1);
    mcNorm.SetLineWidth(2);
    mcNorm.Draw("PL SAME");
    calibratedNorm.SetMarkerStyle(22);
    calibratedNorm.SetMarkerColor(kGreen + 2);
    calibratedNorm.SetLineColor(kGreen + 2);
    calibratedNorm.SetLineWidth(3);
    calibratedNorm.Draw("PL SAME");
    TLegend normLegend(0.18, 0.65, 0.65, 0.88);
    normLegend.SetBorderSize(0);
    normLegend.AddEntry(&dataNorm, "Data", "lp");
    normLegend.AddEntry(&mcNorm, "R=0.60 MC", "lp");
    normLegend.AddEntry(&calibratedNorm, "R=0.60 + PMT correction", "lp");
    normLegend.DrawClone();

    canvas.cd(3);
    gPad->SetLeftMargin(0.14);
    gPad->SetBottomMargin(0.13);
    TGraph dataChannel(3, x.data(), dataLogChannel.data());
    TGraph mcChannel(3, x.data(), mappedMcLogChannel.data());
    std::array<double, 3> calibratedLogChannel{};
    for (int i = 0; i < 3; ++i) {
        calibratedLogChannel[i] = std::log(p90(calibrated[i], 2) / p90(calibrated[i], 1));
    }
    TGraph calibratedChannel(3, x.data(), calibratedLogChannel.data());
    dataChannel.SetTitle("End-to-end gradient;filename source x [mm];log(CH1/CH0) or mapped MC");
    dataChannel.SetMarkerStyle(20);
    dataChannel.SetMarkerSize(1.3);
    dataChannel.Draw("APL");
    mcChannel.SetMarkerStyle(21);
    mcChannel.SetMarkerColor(kBlue + 1);
    mcChannel.SetLineColor(kBlue + 1);
    mcChannel.SetLineWidth(2);
    mcChannel.Draw("PL SAME");
    calibratedChannel.SetMarkerStyle(22);
    calibratedChannel.SetMarkerColor(kGreen + 2);
    calibratedChannel.SetLineColor(kGreen + 2);
    calibratedChannel.SetLineWidth(3);
    calibratedChannel.Draw("PL SAME");
    TLegend channelLegend(0.18, 0.63, 0.73, 0.88);
    channelLegend.SetBorderSize(0);
    channelLegend.AddEntry(&dataChannel, "Data CH1/CH0", "lp");
    channelLegend.AddEntry(&mcChannel, "Best mapped MC + one fixed ratio scale", "lp");
    channelLegend.AddEntry(&calibratedChannel, "Fresh PMT-corrected MC", "lp");
    channelLegend.DrawClone();

    canvas.cd(4);
    gPad->SetLeftMargin(0.14);
    gPad->SetBottomMargin(0.13);
    std::array<double, 3> dataOverMc{};
    for (int i = 0; i < 3; ++i) dataOverMc[i] = dataTotal[i] / calibratedTotal[i];
    TGraph ratioGraph(3, x.data(), dataOverMc.data());
    ratioGraph.SetTitle("Fresh calibrated validation;nominal source x [mm];Data P90 / calibrated-MC P90");
    ratioGraph.SetMarkerStyle(20);
    ratioGraph.SetMarkerSize(1.3);
    ratioGraph.SetMinimum(0.0);
    ratioGraph.SetMaximum(1.35);
    ratioGraph.Draw("APL");
    TLine unity(-430.0, 1.0, 430.0, 1.0);
    unity.SetLineStyle(2);
    unity.SetLineColor(kGray + 2);
    unity.DrawClone();
    TLatex annotation;
    annotation.SetNDC();
    annotation.SetTextSize(0.037);
    std::ostringstream text;
    text << "Original center MC/data = " << std::fixed << std::setprecision(2)
         << p90(current, 0) / p90(data[1], 0) << "x";
    annotation.DrawLatex(0.18, 0.84, text.str().c_str());
    annotation.DrawLatex(0.18, 0.77, "15 mV trigger effect from prior audit: #leq1% on P90");

    canvas.Print((output / "offset_response_summary.png").c_str());
    canvas.Print((output / "offset_response_summary.pdf").c_str());
}

std::string boolJson(bool value) { return value ? "true" : "false"; }

void writePointJson(std::ostream &out, const DataPoint &point, bool trailing) {
    out << "      {\n"
        << "        \"label\": \"" << point.label << "\",\n"
        << "        \"filename_nominal_x_mm\": " << point.xMm << ",\n"
        << "        \"path\": \"" << point.source.path.string() << "\",\n"
        << "        \"tree_cycle\": " << point.source.treeCycle << ",\n"
        << "        \"entries\": " << point.source.entries << ",\n"
        << "        \"first_ttt\": " << point.source.firstTtt << ",\n"
        << "        \"last_ttt\": " << point.source.lastTtt << ",\n"
        << "        \"duration_seconds\": " << point.source.durationSeconds << ",\n"
        << "        \"background_scale\": " << point.backgroundScale << ",\n"
        << "        \"channels\": [\n";
    const std::array<const char *, 3> labels{"total", "CH0", "CH1"};
    for (int channel = 0; channel < kChannels; ++channel) {
        out << "          {\"label\": \"" << labels[channel]
            << "\", \"q50\": " << point.quantiles[channel][0]
            << ", \"q75\": " << point.quantiles[channel][1]
            << ", \"q90\": " << point.quantiles[channel][2]
            << ", \"q90_ci95\": [" << point.p90Ci95[channel][0] << ", "
            << point.p90Ci95[channel][1] << "]"
            << ", \"underflow_entries\": " << point.source.underflow[channel]
            << ", \"overflow_entries\": " << point.source.overflow[channel] << "}"
            << (channel + 1 == kChannels ? "\n" : ",\n");
    }
    out << "        ],\n"
        << "        \"q90_ch1_over_ch0\": " << p90(point, 2) / p90(point, 1) << "\n"
        << "      }" << (trailing ? ",\n" : "\n");
}

void writePointJson(std::ostream &out, const McPoint &point, bool trailing) {
    out << "      {\n"
        << "        \"label\": \"" << point.label << "\",\n"
        << "        \"source_x_mm\": " << point.xMm << ",\n"
        << "        \"path\": \"" << point.path.string() << "\",\n"
        << "        \"generated\": " << point.generated << ",\n"
        << "        \"mcpecount_gt_zero\": " << point.selected << ",\n"
        << "        \"qa_malformed_sum_mismatch_unknown\": [" << point.malformed << ", "
        << point.sumMismatch << ", " << point.unknownPmt << "],\n"
        << "        \"channels\": [\n";
    const std::array<const char *, 3> labels{"total", "PMT_ID0", "PMT_ID1"};
    for (int channel = 0; channel < kChannels; ++channel) {
        out << "          {\"label\": \"" << labels[channel]
            << "\", \"q50\": " << point.quantiles[channel][0]
            << ", \"q75\": " << point.quantiles[channel][1]
            << ", \"q90\": " << point.quantiles[channel][2]
            << ", \"q90_ci95\": [" << point.p90Ci95[channel][0] << ", "
            << point.p90Ci95[channel][1] << "]}"
            << (channel + 1 == kChannels ? "\n" : ",\n");
    }
    out << "        ],\n"
        << "        \"q90_pmt1_over_pmt0\": " << p90(point, 2) / p90(point, 1) << "\n"
        << "      }" << (trailing ? ",\n" : "\n");
}

void writeOutputs(const Options &options, const RawData &background,
                  const std::array<DataPoint, 3> &data,
                  const std::array<McPoint, 3> &mc,
                  const std::array<McPoint, 3> &calibrated,
                  const McPoint &plus50,
                  const McPoint &current,
                  std::vector<MappingFit> fits) {
    std::sort(fits.begin(), fits.end(), [](const MappingFit &a, const MappingFit &b) {
        if (a.channelLogRms != b.channelLogRms) return a.channelLogRms < b.channelLogRms;
        return a.totalLogRms < b.totalLogRms;
    });
    const auto displayIt = std::find_if(fits.begin(), fits.end(), [](const MappingFit &fit) {
        return fit.sign == 1 && !fit.swapChannels;
    });
    if (displayIt == fits.end()) throw std::runtime_error("Direct display mapping missing");
    const MappingFit display = *displayIt;
    const double endpointChannelScale = std::sqrt(
        (p90(data[0], 2) / p90(data[0], 1)) *
        (p90(data[2], 2) / p90(data[2], 1)));
    const double centerChannelRatio = p90(data[1], 2) / p90(data[1], 1);
    const double endpointDataShape = std::sqrt(p90(data[0], 0) * p90(data[2], 0)) /
                                     p90(data[1], 0);
    const double endpointMcShape = std::sqrt(p90(mc[0], 0) * p90(mc[2], 0)) /
                                   p90(mc[1], 0);
    const double centerResidualMm = 1000.0 * std::log(centerChannelRatio /
                                                     endpointChannelScale) /
                                    display.mcLogRatioSlopePerM;
    const double plus50TransportRatio = p90(plus50, 2) / p90(plus50, 1);
    const double plus50PredictionAfterEndpointScale = endpointChannelScale *
                                                      plus50TransportRatio;
    const double currentFactor = p90(current, 0) / p90(data[1], 0);
    const fs::path jsonPath = options.output / "metrics.json";
    std::ofstream out(jsonPath);
    if (!out) throw std::runtime_error("Cannot write " + jsonPath.string());
    out << std::setprecision(15)
        << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"definitions\": {\n"
        << "    \"data_npe\": \"(Charge_CH0+Charge_CH1)*npe_per_charge; nominal because no run-specific SPE calibration is embedded\",\n"
        << "    \"background_subtraction\": \"source - (source TTT span/background TTT span)*background, then positive clipping only for quantiles\",\n"
        << "    \"mc_selection\": \"mcpecount > 0\",\n"
        << "    \"mapping_warning\": \"filename +/- sign to detector x and DAQ CH0/CH1 to MC PMT ID0/1 are not embedded in ROOT; all four discrete hypotheses are reported\"\n"
        << "  },\n"
        << "  \"settings\": {\"npe_per_charge\": " << options.npePerCharge
        << ", \"bin_width\": " << options.binWidth << ", \"xmax\": "
        << options.xMax << "},\n"
        << "  \"background\": {\"path\": \"" << background.path.string()
        << "\", \"tree_cycle\": " << background.treeCycle
        << ", \"entries\": " << background.entries
        << ", \"first_ttt\": " << background.firstTtt
        << ", \"last_ttt\": " << background.lastTtt
        << ", \"duration_seconds\": " << background.durationSeconds << "},\n"
        << "  \"data\": {\n    \"points\": [\n";
    for (int i = 0; i < 3; ++i) writePointJson(out, data[i], i != 2);
    out << "    ]\n  },\n"
        << "  \"effective_mc_r060_l1\": {\n"
        << "    \"surface_model\": \"wet=dry flat effective reflectivity 0.60; current GdLS attenuation curve (Lx1)\",\n"
        << "    \"points\": [\n";
    for (int i = 0; i < 3; ++i) writePointJson(out, mc[i], i != 2);
    out << "    ]\n  },\n"
        << "  \"calibrated_mc_r060_l1_pmt_efficiency\": {\n"
        << "    \"pmt_efficiency_corr_id0_id1\": [1.261, 0.946],\n"
        << "    \"points\": [\n";
    for (int i = 0; i < 3; ++i) writePointJson(out, calibrated[i], i != 2);
    out << "    ]\n  },\n"
        << "  \"original_provisional_mc_center\": ";
    writePointJson(out, current, false);
    out << "  ,\n  \"prior_xplus50_candidate_mc\": ";
    writePointJson(out, plus50, false);
    out << "  ,\n  \"absolute_response\": {\n"
        << "    \"original_center_mc_over_data_q90\": " << currentFactor << ",\n"
        << "    \"original_center_data_over_mc_q90\": " << 1.0 / currentFactor << ",\n"
        << "    \"effective_r060_data_over_mc_q90_by_x\": ["
        << p90(data[0], 0) / p90(mc[0], 0) << ", "
        << p90(data[1], 0) / p90(mc[1], 0) << ", "
        << p90(data[2], 0) / p90(mc[2], 0) << "],\n"
        << "    \"data_position_ratio_minus_center_plus\": ["
        << p90(data[0], 0) / p90(data[1], 0) << ", 1, "
        << p90(data[2], 0) / p90(data[1], 0) << "],\n"
        << "    \"effective_mc_position_ratio_minus_center_plus\": ["
        << p90(mc[0], 0) / p90(mc[1], 0) << ", 1, "
        << p90(mc[2], 0) / p90(mc[1], 0) << "]\n"
        << "  },\n"
        << "  \"fresh_calibrated_validation\": {\n"
        << "    \"mc_minus_center_plus_q90\": [" << p90(calibrated[0], 0) << ", "
        << p90(calibrated[1], 0) << ", " << p90(calibrated[2], 0) << "],\n"
        << "    \"fractional_mc_minus_data_by_x\": ["
        << p90(calibrated[0], 0) / p90(data[0], 0) - 1.0 << ", "
        << p90(calibrated[1], 0) / p90(data[1], 0) - 1.0 << ", "
        << p90(calibrated[2], 0) / p90(data[2], 0) - 1.0 << "],\n"
        << "    \"max_abs_total_q90_fractional_residual\": "
        << std::max({std::abs(p90(calibrated[0], 0) / p90(data[0], 0) - 1.0),
                     std::abs(p90(calibrated[1], 0) / p90(data[1], 0) - 1.0),
                     std::abs(p90(calibrated[2], 0) / p90(data[2], 0) - 1.0)}) << "\n"
        << "  },\n"
        << "  \"endpoint_symmetry_diagnostics\": {\n"
        << "    \"data_sqrt_endpoint_product_over_center_total_q90\": "
        << endpointDataShape << ",\n"
        << "    \"effective_mc_sqrt_endpoint_product_over_center_total_q90\": "
        << endpointMcShape << ",\n"
        << "    \"data_over_mc_spatial_shape_ratio\": " << endpointDataShape / endpointMcShape
        << ",\n"
        << "    \"spatial_shape_fractional_difference\": "
        << endpointDataShape / endpointMcShape - 1.0 << ",\n"
        << "    \"endpoint_derived_ch1_over_ch0_fixed_relative_response\": "
        << endpointChannelScale << ",\n"
        << "    \"measured_center_ch1_over_ch0_q90\": " << centerChannelRatio << ",\n"
        << "    \"symmetry_inferred_center_residual_x_mm_direct_mapping\": "
        << centerResidualMm << ",\n"
        << "    \"xplus50_mc_pmt1_over_pmt0_q90\": " << plus50TransportRatio << ",\n"
        << "    \"xplus50_predicted_ch1_over_ch0_after_endpoint_relative_response\": "
        << plus50PredictionAfterEndpointScale << ",\n"
        << "    \"xplus50_fractional_residual_vs_measured_center\": "
        << plus50PredictionAfterEndpointScale / centerChannelRatio - 1.0 << ",\n"
        << "    \"max_total_loss_from_one_end_relative_response_assuming_other_end_unity\": "
        << 1.0 - 0.5 * (1.0 + endpointChannelScale) << ",\n"
        << "    \"original_overprediction_remaining_after_that_one_end_correction\": "
        << currentFactor * 0.5 * (1.0 + endpointChannelScale) << "\n"
        << "  },\n"
        << "  \"mapping_hypotheses\": [\n";
    for (std::size_t i = 0; i < fits.size(); ++i) {
        const auto &fit = fits[i];
        out << "    {\"rank\": " << i + 1
            << ", \"mc_x_equals_sign_times_filename_x\": " << fit.sign
            << ", \"swap_daq_channels_to_mc_ids\": " << boolJson(fit.swapChannels)
            << ", \"center_channel_scales_data_over_mc\": [" << fit.centerScale[0]
            << ", " << fit.centerScale[1] << "]"
            << ", \"fitted_ch1_over_ch0_relative_scale\": " << fit.fittedRatioScale
            << ", \"endpoint_channel_log_residual_rms\": " << fit.channelLogRms
            << ", \"endpoint_total_log_residual_rms\": " << fit.totalLogRms
            << ", \"data_log_ch1_ch0_slope_per_m\": " << fit.dataLogRatioSlopePerM
            << ", \"mapped_mc_log_end1_end0_slope_per_m\": " << fit.mcLogRatioSlopePerM
            << "}" << (i + 1 == fits.size() ? "\n" : ",\n");
    }
    out << "  ],\n"
        << "  \"preferred_display_mapping\": {\n"
        << "    \"mc_x_equals_sign_times_filename_x\": " << display.sign << ",\n"
        << "    \"swap_daq_channels_to_mc_ids\": " << boolJson(display.swapChannels) << ",\n"
        << "    \"not_a_hardware_mapping_claim\": true\n"
        << "  }\n"
        << "}\n";
    out.close();

    const fs::path tsvPath = options.output / "metrics.tsv";
    std::ofstream tsv(tsvPath);
    if (!tsv) throw std::runtime_error("Cannot write " + tsvPath.string());
    tsv << std::setprecision(12)
        << "family\tlabel\tx_mm\tchannel\tq50\tq75\tq90\tq90_ci95_low\tq90_ci95_high"
        << "\tentries_generated\tentries_selected_or_source\tduration_seconds\tbackground_scale\n";
    const std::array<const char *, 3> dataLabels{"total", "CH0", "CH1"};
    const std::array<const char *, 3> mcLabels{"total", "PMT_ID0", "PMT_ID1"};
    for (const auto &point : data) {
        for (int channel = 0; channel < kChannels; ++channel) {
            tsv << "data\t" << point.label << '\t' << point.xMm << '\t' << dataLabels[channel]
                << '\t' << point.quantiles[channel][0] << '\t' << point.quantiles[channel][1]
                << '\t' << point.quantiles[channel][2] << '\t' << point.p90Ci95[channel][0]
                << '\t' << point.p90Ci95[channel][1] << "\t\t" << point.source.entries
                << '\t' << point.source.durationSeconds << '\t' << point.backgroundScale << '\n';
        }
    }
    for (const auto &point : mc) {
        for (int channel = 0; channel < kChannels; ++channel) {
            tsv << "effective_mc_r060_l1\t" << point.label << '\t' << point.xMm << '\t'
                << mcLabels[channel] << '\t' << point.quantiles[channel][0] << '\t'
                << point.quantiles[channel][1] << '\t' << point.quantiles[channel][2] << '\t'
                << point.p90Ci95[channel][0] << '\t' << point.p90Ci95[channel][1] << '\t'
                << point.generated << '\t' << point.selected << "\t\t\n";
        }
    }
    for (const auto &point : calibrated) {
        for (int channel = 0; channel < kChannels; ++channel) {
            tsv << "calibrated_mc_r060_l1_pmt_efficiency\t" << point.label << '\t'
                << point.xMm << '\t' << mcLabels[channel] << '\t'
                << point.quantiles[channel][0] << '\t' << point.quantiles[channel][1] << '\t'
                << point.quantiles[channel][2] << '\t' << point.p90Ci95[channel][0] << '\t'
                << point.p90Ci95[channel][1] << '\t' << point.generated << '\t'
                << point.selected << "\t\t\n";
        }
    }
    for (int channel = 0; channel < kChannels; ++channel) {
        tsv << "original_provisional_mc\t" << current.label << "\t0\t" << mcLabels[channel]
            << '\t' << current.quantiles[channel][0] << '\t' << current.quantiles[channel][1]
            << '\t' << current.quantiles[channel][2] << '\t' << current.p90Ci95[channel][0]
            << '\t' << current.p90Ci95[channel][1] << '\t' << current.generated << '\t'
            << current.selected << "\t\t\n";
    }
    for (int channel = 0; channel < kChannels; ++channel) {
        tsv << "prior_xplus50_mc\t" << plus50.label << "\t50\t" << mcLabels[channel]
            << '\t' << plus50.quantiles[channel][0] << '\t' << plus50.quantiles[channel][1]
            << '\t' << plus50.quantiles[channel][2] << '\t' << plus50.p90Ci95[channel][0]
            << '\t' << plus50.p90Ci95[channel][1] << '\t' << plus50.generated << '\t'
            << plus50.selected << "\t\t\n";
    }
    tsv.close();

    drawSpectra(data, calibrated, options.output);
    drawSummary(data, mc, calibrated, current, display, options.output);
}

} // namespace

int main(int argc, char **argv) {
    try {
        Options options = parseOptions(argc, argv);
        options.output = fs::absolute(options.output);
        fs::create_directories(options.output);
        const RawData background = readRawData(options.background, options.binWidth,
                                               options.xMax, options.npePerCharge);
        std::array<DataPoint, 3> data{
            buildDataPoint("filename_minus_40cm", -400.0,
                           readRawData(options.dataMinus, options.binWidth, options.xMax,
                                       options.npePerCharge), background),
            buildDataPoint("filename_center", 0.0,
                           readRawData(options.dataCenter, options.binWidth, options.xMax,
                                       options.npePerCharge), background),
            buildDataPoint("filename_plus_40cm", 400.0,
                           readRawData(options.dataPlus, options.binWidth, options.xMax,
                                       options.npePerCharge), background)};
        std::array<McPoint, 3> mc{
            readMcPoint("source_x_minus_400_r060_l1", -400.0, options.mcMinus,
                        options.binWidth, options.xMax),
            readMcPoint("source_x_0_r060_l1", 0.0, options.mcCenter,
                        options.binWidth, options.xMax),
            readMcPoint("source_x_plus_400_r060_l1", 400.0, options.mcPlus,
                        options.binWidth, options.xMax)};
        std::array<McPoint, 3> calibrated{
            readMcPoint("calibrated_source_x_minus_400_r060_l1", -400.0,
                        options.mcCalibratedMinus, options.binWidth, options.xMax),
            readMcPoint("calibrated_source_x_0_r060_l1", 0.0,
                        options.mcCalibratedCenter, options.binWidth, options.xMax),
            readMcPoint("calibrated_source_x_plus_400_r060_l1", 400.0,
                        options.mcCalibratedPlus, options.binWidth, options.xMax)};
        McPoint current = readMcPoint("original_provisional_current_geometry_center", 0.0,
                                      options.mcCurrentCenter, options.binWidth, options.xMax);
        McPoint plus50 = readMcPoint("prior_source_x_plus_50_r060_l1", 50.0,
                                     options.mcPlus50, options.binWidth, options.xMax);
        std::vector<MappingFit> fits;
        for (const int sign : {1, -1}) {
            for (const bool swap : {false, true}) {
                fits.push_back(evaluateMapping(data, mc, sign, swap));
            }
        }
        writeOutputs(options, background, data, mc, calibrated, plus50, current,
                     std::move(fits));
        std::cout << "Wrote Cs-137 offset analysis to " << options.output << '\n';
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
