#include <TCanvas.h>
#include <TDirectory.h>
#include <TFile.h>
#include <TH1D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TStyle.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kTttClockHz = 125.0e6;
constexpr double kCo60LowerComptonEdgeMeV = 0.963419;
constexpr double kCo60UpperComptonEdgeMeV = 1.118101;
constexpr double kShoulderTruthHalfWidthMeV = 0.005;

struct Options {
    fs::path data;
    fs::path background;
    fs::path mc;
    fs::path output;
    double reflectivity = std::numeric_limits<double>::quiet_NaN();
    double resolution = std::numeric_limits<double>::quiet_NaN();
    double npePerCharge = 0.003047797883;
    double binWidth = 1.0;
    double xMax = 300.0;
    double backgroundAlphaScale = 1.0;
    double fitLow = 65.0;
    double fitHigh = 150.0;
    int bootstrapReplicates = 0;
    std::uint64_t bootstrapSeed = 2026082101ULL;
    int gofToys = 0;
    std::uint64_t gofSeed = 2026082102ULL;
};

struct Spectrum {
    double binWidth = 1.0;
    double xMin = -0.5;
    double xMax = 0.0;
    std::vector<double> value;
    std::vector<double> variance;

    int bins() const { return static_cast<int>(value.size()); }
    double center(int bin) const { return xMin + (bin + 0.5) * binWidth; }
};

struct DataSample {
    fs::path path;
    Long64_t entries = 0;
    double durationSeconds = 0.0;
    Spectrum total;
};

struct McSample {
    fs::path path;
    Long64_t generated = 0;
    Long64_t nonzero = 0;
    std::vector<double> integerCounts;
    double lowerShoulderMeanNpe = 0.0;
    double upperShoulderMeanNpe = 0.0;
    Long64_t lowerShoulderEvents = 0;
    Long64_t upperShoulderEvents = 0;
};

struct FitResult {
    double area = 0.0;
    double deviance = 0.0;
    int binsUsed = 0;
    Spectrum probability;
    Spectrum sourcePrediction;
    Spectrum backgroundPrediction;
    Spectrum totalPrediction;
};

struct ShapeMetrics {
    double finiteMcPearson = 0.0;
    int pearsonBins = 0;
    double js = 0.0;
    double ks = 0.0;
    std::vector<double> pulls;
};

struct BootstrapRow {
    int replicate = 0;
    double area = 0.0;
    double wstat = 0.0;
    double pearson = 0.0;
    double js = 0.0;
    double ks = 0.0;
};

struct GainRow {
    double gain = 1.0;
    double area = 0.0;
    double deviance = 0.0;
};

struct GainScan {
    double bestGain = 1.0;
    FitResult bestFit;
    std::vector<GainRow> rows;
};

void usage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --data Co60.root --background background.root --mc Co60.root"
        << " --output DIR --R-eff X --a-extra X [--fit-low X --fit-high X]"
        << " [--npe-per-charge X --bin-width X --xmax X]"
        << " [--background-alpha-scale X]"
        << " [--bootstrap-replicates N --bootstrap-seed N]"
        << " [--gof-toys N --gof-seed N]\n";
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
    for (int index = 1; index < argc; ++index) {
        const std::string arg = argv[index];
        if (arg == "--help" || arg == "-h") {
            usage(argv[0]);
            std::exit(0);
        }
        if (index + 1 >= argc) throw std::runtime_error("Missing value after " + arg);
        const std::string value = argv[++index];
        if (arg == "--data") options.data = value;
        else if (arg == "--background") options.background = value;
        else if (arg == "--mc") options.mc = value;
        else if (arg == "--output") options.output = value;
        else if (arg == "--R-eff") options.reflectivity = parseDouble(value, arg);
        else if (arg == "--a-extra") options.resolution = parseDouble(value, arg);
        else if (arg == "--npe-per-charge") options.npePerCharge = parseDouble(value, arg);
        else if (arg == "--bin-width") options.binWidth = parseDouble(value, arg);
        else if (arg == "--xmax") options.xMax = parseDouble(value, arg);
        else if (arg == "--background-alpha-scale") {
            options.backgroundAlphaScale = parseDouble(value, arg);
        }
        else if (arg == "--fit-low") options.fitLow = parseDouble(value, arg);
        else if (arg == "--fit-high") options.fitHigh = parseDouble(value, arg);
        else if (arg == "--bootstrap-replicates") {
            options.bootstrapReplicates = static_cast<int>(parseDouble(value, arg));
        } else if (arg == "--bootstrap-seed") {
            options.bootstrapSeed = static_cast<std::uint64_t>(parseDouble(value, arg));
        } else if (arg == "--gof-toys") {
            options.gofToys = static_cast<int>(parseDouble(value, arg));
        } else if (arg == "--gof-seed") {
            options.gofSeed = static_cast<std::uint64_t>(parseDouble(value, arg));
        } else {
            throw std::runtime_error("Unknown option: " + arg);
        }
    }
    if (options.data.empty() || options.background.empty() || options.mc.empty() ||
        options.output.empty() || !std::isfinite(options.reflectivity) ||
        !std::isfinite(options.resolution)) {
        usage(argv[0]);
        throw std::runtime_error("All required inputs and frozen parameters are required");
    }
    if (!(options.reflectivity >= 0.0 && options.reflectivity <= 1.0 &&
          options.resolution >= 0.0 && options.resolution <= 3.0 &&
          options.npePerCharge > 0.0 && options.binWidth > 0.0 &&
          options.backgroundAlphaScale > 0.0 &&
          options.fitHigh > options.fitLow + 5.0 * options.binWidth &&
          options.fitLow >= 0.0 && options.fitHigh <= options.xMax &&
          options.bootstrapReplicates >= 0 && options.gofToys >= 0)) {
        throw std::runtime_error("Invalid holdout configuration");
    }
    return options;
}

fs::path requireFile(const fs::path &input) {
    const fs::path path = fs::weakly_canonical(input);
    if (!fs::is_regular_file(path) || fs::file_size(path) == 0) {
        throw std::runtime_error("Missing or empty input: " + path.string());
    }
    return path;
}

Spectrum emptySpectrum(double binWidth, double xMax) {
    Spectrum result;
    result.binWidth = binWidth;
    result.xMin = -0.5 * binWidth;
    const int bins = static_cast<int>(std::floor(xMax / binWidth + 1e-12)) + 1;
    result.xMax = result.xMin + bins * binWidth;
    result.value.assign(bins, 0.0);
    result.variance.assign(bins, 0.0);
    return result;
}

void fill(Spectrum &spectrum, double x, double weight = 1.0) {
    if (!(x >= spectrum.xMin && x < spectrum.xMax)) return;
    const int bin = static_cast<int>(std::floor((x - spectrum.xMin) /
                                                spectrum.binWidth));
    spectrum.value[bin] += weight;
    spectrum.variance[bin] += weight * weight;
}

void requireBranch(TTree *tree, const char *branch, const fs::path &path) {
    if (!tree->GetBranch(branch)) {
        throw std::runtime_error("Missing branch '" + std::string(branch) + "' in " +
                                 path.string());
    }
}

DataSample readData(const fs::path &input, double binWidth, double xMax,
                    double npePerCharge) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    if (!tree) throw std::runtime_error("phys_tree missing in " + path.string());
    for (const char *branch : {"SyncTime_TTT", "Charge_CH0", "Charge_CH1"}) {
        requireBranch(tree, branch, path);
    }
    DataSample result;
    result.path = path;
    result.entries = tree->GetEntries();
    result.total = emptySpectrum(binWidth, xMax);
    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    ULong64_t minimum = std::numeric_limits<ULong64_t>::max();
    ULong64_t maximum = 0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("SyncTime_TTT", 1);
    tree->SetBranchStatus("Charge_CH0", 1);
    tree->SetBranchStatus("Charge_CH1", 1);
    tree->SetBranchAddress("SyncTime_TTT", &ttt);
    tree->SetBranchAddress("Charge_CH0", &charge0);
    tree->SetBranchAddress("Charge_CH1", &charge1);
    for (Long64_t entry = 0; entry < result.entries; ++entry) {
        tree->GetEntry(entry);
        minimum = std::min(minimum, ttt);
        maximum = std::max(maximum, ttt);
        fill(result.total, (charge0 + charge1) * npePerCharge);
    }
    if (result.entries > 0) {
        result.durationSeconds = static_cast<double>(maximum - minimum) / kTttClockHz;
    }
    if (!(result.durationSeconds > 0.0)) {
        throw std::runtime_error("Non-positive TTT duration in " + path.string());
    }
    return result;
}

McSample readMc(const fs::path &input) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + path.string());
    requireBranch(tree, "mcpecount", path);
    requireBranch(tree, "scintEdep", path);
    McSample result;
    result.path = path;
    result.generated = tree->GetEntries();
    int npe = 0;
    double scintEdep = 0.0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchStatus("scintEdep", 1);
    tree->SetBranchAddress("mcpecount", &npe);
    tree->SetBranchAddress("scintEdep", &scintEdep);
    for (Long64_t entry = 0; entry < result.generated; ++entry) {
        tree->GetEntry(entry);
        if (npe >= 0 && std::abs(scintEdep - kCo60LowerComptonEdgeMeV) <
                            kShoulderTruthHalfWidthMeV) {
            result.lowerShoulderMeanNpe += static_cast<double>(npe);
            ++result.lowerShoulderEvents;
        }
        if (npe >= 0 && std::abs(scintEdep - kCo60UpperComptonEdgeMeV) <
                            kShoulderTruthHalfWidthMeV) {
            result.upperShoulderMeanNpe += static_cast<double>(npe);
            ++result.upperShoulderEvents;
        }
        if (npe <= 0) continue;
        ++result.nonzero;
        if (static_cast<std::size_t>(npe) >= result.integerCounts.size()) {
            result.integerCounts.resize(static_cast<std::size_t>(npe) + 1, 0.0);
        }
        result.integerCounts[npe] += 1.0;
    }
    if (result.nonzero == 0) throw std::runtime_error("No nonzero MC PE events");
    if (result.lowerShoulderEvents < 100 || result.upperShoulderEvents < 100) {
        throw std::runtime_error(
            "Too few truth-conditioned Co shoulder events to predefine split");
    }
    result.lowerShoulderMeanNpe /= result.lowerShoulderEvents;
    result.upperShoulderMeanNpe /= result.upperShoulderEvents;
    if (!(result.upperShoulderMeanNpe > result.lowerShoulderMeanNpe)) {
        throw std::runtime_error("Non-monotonic Co MC truth-conditioned shoulder response");
    }
    return result;
}

double normalCdf(double x) {
    return 0.5 * std::erfc(-x / std::sqrt(2.0));
}

Spectrum smear(const std::vector<double> &integerCounts, double resolution,
               double gain, double binWidth, double xMax) {
    Spectrum result = emptySpectrum(binWidth, xMax);
    auto deposit = [&](int bin, double events, double probability) {
        if (bin < 0 || bin >= result.bins() || !(probability > 0.0)) return;
        result.value[bin] += events * probability;
        result.variance[bin] += events * probability * probability;
    };
    for (std::size_t n = 1; n < integerCounts.size(); ++n) {
        const double events = integerCounts[n];
        if (!(events > 0.0)) continue;
        const double coordinate = gain * static_cast<double>(n);
        const double sigma = gain * resolution * std::sqrt(static_cast<double>(n));
        if (sigma < 1e-10) {
            const double edgeCoordinate = (coordinate - result.xMin) / binWidth;
            const double nearestEdge = std::round(edgeCoordinate);
            if (std::abs(edgeCoordinate - nearestEdge) < 1e-12) {
                const int upperBin = static_cast<int>(nearestEdge);
                deposit(upperBin - 1, events, 0.5);
                deposit(upperBin, events, 0.5);
            } else {
                deposit(static_cast<int>(std::floor(edgeCoordinate)), events, 1.0);
            }
            continue;
        }
        const int first = std::max(0, static_cast<int>(std::floor(
            (coordinate - 7.0 * sigma - result.xMin) / binWidth)));
        const int last = std::min(result.bins() - 1, static_cast<int>(std::floor(
            (coordinate + 7.0 * sigma - result.xMin) / binWidth)));
        for (int bin = first; bin <= last; ++bin) {
            const double low = result.xMin + bin * binWidth;
            const double high = low + binWidth;
            const double probability = normalCdf((high - coordinate) / sigma) -
                                       normalCdf((low - coordinate) / sigma);
            if (!(probability > 0.0)) continue;
            deposit(bin, events, probability);
        }
    }
    return result;
}

void verifySmearingConvention(const std::vector<double> &integerCounts,
                              double xMax, double requestedBinWidth) {
    std::vector<double> interior = integerCounts;
    for (std::size_t n = 0; n < interior.size(); ++n) {
        if (static_cast<double>(n) < 4.0 || static_cast<double>(n) > xMax - 4.0) {
            interior[n] = 0.0;
        }
    }
    double latentEvents = 0.0;
    double latentMoment = 0.0;
    for (std::size_t n = 0; n < interior.size(); ++n) {
        latentEvents += interior[n];
        latentMoment += interior[n] * static_cast<double>(n);
    }
    if (!(latentEvents > 0.0)) throw std::runtime_error("Empty kernel self-test sample");
    const double latentMean = latentMoment / latentEvents;
    std::vector<double> widths{0.5, 1.0, 2.0, requestedBinWidth};
    std::sort(widths.begin(), widths.end());
    widths.erase(std::unique(widths.begin(), widths.end()), widths.end());
    for (const double width : widths) {
        const Spectrum zero = smear(interior, 0.0, 1.0, width, xMax);
        const Spectrum tiny = smear(interior, 1e-6, 1.0, width, xMax);
        double normalization = 0.0;
        double difference = 0.0;
        double zeroMoment = 0.0;
        double tinyMoment = 0.0;
        for (int bin = 0; bin < zero.bins(); ++bin) {
            normalization += zero.value[bin];
            difference += std::abs(zero.value[bin] - tiny.value[bin]);
            zeroMoment += zero.value[bin] * zero.center(bin);
            tinyMoment += tiny.value[bin] * tiny.center(bin);
        }
        if (std::abs(normalization - latentEvents) > 1e-9 * latentEvents ||
            difference > 1e-10 * latentEvents ||
            std::abs(zeroMoment / normalization - latentMean) > 1e-10 ||
            std::abs(tinyMoment / normalization - latentMean) > 1e-10) {
            throw std::runtime_error("Co kernel coordinate/continuity self-test failed");
        }
    }
}

double poissonDeviance(double observed, double expected) {
    if (!(expected > 0.0)) return std::numeric_limits<double>::infinity();
    if (!(observed > 0.0)) return 2.0 * expected;
    return 2.0 * (expected - observed + observed * std::log(observed / expected));
}

double profileOff(double observedOn, double observedOff, double signal,
                  double alpha) {
    const double quadratic = alpha * (alpha + 1.0);
    const double linear = (alpha + 1.0) * signal -
                          alpha * (observedOn + observedOff);
    const double discriminant = std::max(0.0, linear * linear +
                                              4.0 * quadratic * observedOff * signal);
    return std::max(1e-15, (-linear + std::sqrt(discriminant)) /
                               (2.0 * quadratic));
}

FitResult fitArea(const Spectrum &on, const Spectrum &off, double alpha,
                  const Spectrum &templateSpectrum, double fitLow, double fitHigh) {
    double integral = 0.0;
    for (int bin = 0; bin < templateSpectrum.bins(); ++bin) {
        const double x = templateSpectrum.center(bin);
        if (x >= fitLow && x < fitHigh) integral += templateSpectrum.value[bin];
    }
    if (!(integral > 0.0)) throw std::runtime_error("Empty MC holdout window");
    Spectrum probability = emptySpectrum(templateSpectrum.binWidth, templateSpectrum.xMax);
    for (int bin = 0; bin < templateSpectrum.bins(); ++bin) {
        probability.value[bin] = templateSpectrum.value[bin] / integral;
        probability.variance[bin] = templateSpectrum.variance[bin] / (integral * integral);
    }

    auto objective = [&](double area) {
        double value = 0.0;
        for (int bin = 0; bin < on.bins(); ++bin) {
            const double x = on.center(bin);
            if (!(x >= fitLow && x < fitHigh)) continue;
            const double signal = area * probability.value[bin];
            const double backgroundMean = profileOff(on.value[bin], off.value[bin],
                                                     signal, alpha);
            value += poissonDeviance(on.value[bin], signal + alpha * backgroundMean);
            value += poissonDeviance(off.value[bin], backgroundMean);
        }
        return value;
    };
    auto derivative = [&](double area) {
        double value = 0.0;
        for (int bin = 0; bin < on.bins(); ++bin) {
            const double x = on.center(bin);
            if (!(x >= fitLow && x < fitHigh)) continue;
            const double signal = area * probability.value[bin];
            const double backgroundMean = profileOff(on.value[bin], off.value[bin],
                                                     signal, alpha);
            const double expected = std::max(1e-15, signal + alpha * backgroundMean);
            value += 2.0 * probability.value[bin] * (1.0 - on.value[bin] / expected);
        }
        return value;
    };

    double area = 0.0;
    if (derivative(0.0) < 0.0) {
        double high = 1.0;
        while (derivative(high) < 0.0 && high < 1e12) high *= 2.0;
        double low = 0.0;
        for (int iteration = 0; iteration < 100; ++iteration) {
            const double middle = 0.5 * (low + high);
            if (derivative(middle) < 0.0) low = middle;
            else high = middle;
        }
        area = 0.5 * (low + high);
    }

    FitResult result;
    result.area = area;
    result.deviance = objective(area);
    result.probability = probability;
    result.sourcePrediction = emptySpectrum(on.binWidth, on.xMax);
    result.backgroundPrediction = emptySpectrum(on.binWidth, on.xMax);
    result.totalPrediction = emptySpectrum(on.binWidth, on.xMax);
    for (int bin = 0; bin < on.bins(); ++bin) {
        const double x = on.center(bin);
        if (!(x >= fitLow && x < fitHigh)) continue;
        ++result.binsUsed;
        const double signal = area * probability.value[bin];
        const double backgroundMean = profileOff(on.value[bin], off.value[bin],
                                                 signal, alpha);
        result.sourcePrediction.value[bin] = signal;
        result.sourcePrediction.variance[bin] = area * area *
                                                probability.variance[bin];
        result.backgroundPrediction.value[bin] = alpha * backgroundMean;
        result.totalPrediction.value[bin] = signal + alpha * backgroundMean;
    }
    return result;
}

GainScan profileGain(const Spectrum &on, const Spectrum &off, double alpha,
                     const std::vector<double> &integerCounts, double resolution,
                     double binWidth, double xMax, double fitLow, double fitHigh) {
    GainScan result;
    const Spectrum unitTemplate = smear(integerCounts, resolution, 1.0, binWidth, xMax);
    result.bestFit = fitArea(on, off, alpha, unitTemplate, fitLow, fitHigh);
    auto consider = [&](double gain) {
        const Spectrum candidateTemplate = smear(integerCounts, resolution, gain,
                                                 binWidth, xMax);
        const FitResult candidate = fitArea(on, off, alpha, candidateTemplate,
                                            fitLow, fitHigh);
        result.rows.push_back({gain, candidate.area, candidate.deviance});
        if (candidate.deviance < result.bestFit.deviance) {
            result.bestGain = gain;
            result.bestFit = candidate;
        }
    };
    for (double gain = 0.70; gain <= 1.30 + 1e-12; gain += 0.01) consider(gain);
    const double coarseBest = result.bestGain;
    for (double gain = std::max(0.50, coarseBest - 0.025);
         gain <= std::min(1.50, coarseBest + 0.025) + 1e-12; gain += 0.001) {
        consider(gain);
    }
    return result;
}

ShapeMetrics metrics(const Spectrum &on, const Spectrum &off, double alpha,
                     const FitResult &fit, double fitLow, double fitHigh) {
    ShapeMetrics result;
    double dataIntegral = 0.0;
    double modelIntegral = 0.0;
    for (int bin = 0; bin < on.bins(); ++bin) {
        const double x = on.center(bin);
        if (!(x >= fitLow && x < fitHigh)) continue;
        dataIntegral += std::max(0.0, on.value[bin] - alpha * off.value[bin]);
        modelIntegral += fit.sourcePrediction.value[bin];
    }
    double dataCdf = 0.0;
    double modelCdf = 0.0;
    for (int bin = 0; bin < on.bins(); ++bin) {
        const double x = on.center(bin);
        if (!(x >= fitLow && x < fitHigh)) continue;
        const double observedSignal = on.value[bin] - alpha * off.value[bin];
        const double model = fit.sourcePrediction.value[bin];
        const double variance = on.variance[bin] + alpha * alpha * off.variance[bin] +
                                fit.sourcePrediction.variance[bin];
        const double pull = variance > 0.0 ? (observedSignal - model) /
                                             std::sqrt(variance) : 0.0;
        result.pulls.push_back(pull);
        if (variance > 0.0) {
            result.finiteMcPearson += pull * pull;
            ++result.pearsonBins;
        }
        const double dataProbability = dataIntegral > 0.0 ?
            std::max(0.0, observedSignal) / dataIntegral : 0.0;
        const double modelProbability = modelIntegral > 0.0 ? model / modelIntegral : 0.0;
        const double middle = 0.5 * (dataProbability + modelProbability);
        if (dataProbability > 0.0 && middle > 0.0) {
            result.js += 0.5 * dataProbability * std::log(dataProbability / middle);
        }
        if (modelProbability > 0.0 && middle > 0.0) {
            result.js += 0.5 * modelProbability * std::log(modelProbability / middle);
        }
        dataCdf += dataProbability;
        modelCdf += modelProbability;
        result.ks = std::max(result.ks, std::abs(dataCdf - modelCdf));
    }
    return result;
}

double samplePoisson(double mean, std::mt19937_64 &random) {
    if (!(mean > 0.0)) return 0.0;
    return static_cast<double>(std::poisson_distribution<long long>(mean)(random));
}

std::vector<BootstrapRow> bootstrap(const Options &options, const Spectrum &on,
                                    const Spectrum &off, double alpha,
                                    const std::vector<double> &integerCounts) {
    std::vector<BootstrapRow> rows;
    rows.reserve(options.bootstrapReplicates);
    std::mt19937_64 random(options.bootstrapSeed);
    for (int replicate = 0; replicate < options.bootstrapReplicates; ++replicate) {
        Spectrum sampledOn = on;
        Spectrum sampledOff = off;
        for (int bin = 0; bin < on.bins(); ++bin) {
            sampledOn.value[bin] = samplePoisson(on.value[bin], random);
            sampledOn.variance[bin] = sampledOn.value[bin];
            sampledOff.value[bin] = samplePoisson(off.value[bin], random);
            sampledOff.variance[bin] = sampledOff.value[bin];
        }
        std::vector<double> sampledCounts = integerCounts;
        for (double &count : sampledCounts) count = samplePoisson(count, random);
        const Spectrum prediction = smear(sampledCounts, options.resolution, 1.0,
                                          options.binWidth, options.xMax);
        const FitResult fit = fitArea(sampledOn, sampledOff, alpha, prediction,
                                      options.fitLow, options.fitHigh);
        const ShapeMetrics shape = metrics(sampledOn, sampledOff, alpha, fit,
                                           options.fitLow, options.fitHigh);
        rows.push_back({replicate, fit.area, fit.deviance, shape.finiteMcPearson,
                        shape.js, shape.ks});
        if ((replicate + 1) % 25 == 0 || replicate + 1 == options.bootstrapReplicates) {
            std::cout << "Bootstrap " << replicate + 1 << "/"
                      << options.bootstrapReplicates << std::endl;
        }
    }
    return rows;
}

std::vector<BootstrapRow> parametricGofToys(
    const Options &options, const Spectrum &on, const Spectrum &off, double alpha,
    const std::vector<double> &integerCounts, const FitResult &nominal) {
    std::vector<BootstrapRow> rows;
    rows.reserve(options.gofToys);
    std::mt19937_64 random(options.gofSeed);
    for (int replicate = 0; replicate < options.gofToys; ++replicate) {
        Spectrum sampledOn = emptySpectrum(on.binWidth, on.xMax);
        Spectrum sampledOff = emptySpectrum(off.binWidth, off.xMax);
        for (int bin = 0; bin < on.bins(); ++bin) {
            const double x = on.center(bin);
            if (!(x >= options.fitLow && x < options.fitHigh)) continue;
            const double offMean = nominal.backgroundPrediction.value[bin] / alpha;
            sampledOff.value[bin] = samplePoisson(offMean, random);
            sampledOff.variance[bin] = sampledOff.value[bin];
            sampledOn.value[bin] = samplePoisson(nominal.totalPrediction.value[bin], random);
            sampledOn.variance[bin] = sampledOn.value[bin];
        }
        // The observed finite MC template is independently event-Poisson resampled
        // before fitting each generated on/off toy. This propagates template-count
        // noise into the calibrated discrepancy distribution.
        std::vector<double> sampledCounts = integerCounts;
        for (double &count : sampledCounts) count = samplePoisson(count, random);
        const Spectrum prediction = smear(sampledCounts, options.resolution, 1.0,
                                          options.binWidth, options.xMax);
        const FitResult fit = fitArea(sampledOn, sampledOff, alpha, prediction,
                                      options.fitLow, options.fitHigh);
        const ShapeMetrics shape = metrics(sampledOn, sampledOff, alpha, fit,
                                           options.fitLow, options.fitHigh);
        rows.push_back({replicate, fit.area, fit.deviance, shape.finiteMcPearson,
                        shape.js, shape.ks});
        if ((replicate + 1) % 50 == 0 || replicate + 1 == options.gofToys) {
            std::cout << "Parametric GOF toy " << replicate + 1 << "/"
                      << options.gofToys << std::endl;
        }
    }
    return rows;
}

double percentile(std::vector<double> values, double probability) {
    if (values.empty()) return std::numeric_limits<double>::quiet_NaN();
    std::sort(values.begin(), values.end());
    const double coordinate = probability * (values.size() - 1.0);
    const std::size_t low = static_cast<std::size_t>(std::floor(coordinate));
    const std::size_t high = static_cast<std::size_t>(std::ceil(coordinate));
    const double fraction = coordinate - low;
    return values[low] + fraction * (values[high] - values[low]);
}

void writeSpectrum(TDirectory *directory, const Spectrum &spectrum,
                   const std::string &name) {
    directory->cd();
    TH1D histogram(name.c_str(), "", spectrum.bins(), spectrum.xMin, spectrum.xMax);
    for (int bin = 0; bin < spectrum.bins(); ++bin) {
        histogram.SetBinContent(bin + 1, spectrum.value[bin]);
        histogram.SetBinError(bin + 1, std::sqrt(std::max(0.0, spectrum.variance[bin])));
    }
    histogram.Write();
}

void writeDiagnostics(const fs::path &path, const Spectrum &on, const Spectrum &off,
                      const FitResult &fit) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "RECREATE"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot create " + path.string());
    TDirectory *directory = file->mkdir("co60_center_holdout");
    writeSpectrum(directory, on, "on_data_raw");
    writeSpectrum(directory, off, "off_data_raw");
    writeSpectrum(directory, fit.sourcePrediction, "frozen_source_prediction");
    writeSpectrum(directory, fit.backgroundPrediction, "profiled_background");
    writeSpectrum(directory, fit.totalPrediction, "frozen_total_prediction");
    file->Write();
}

void drawOverlay(const fs::path &output, const Spectrum &on, const FitResult &fit,
                 double fitLow, double fitHigh, double reflectivity,
                 double resolution) {
    gStyle->SetOptStat(0);
    TCanvas canvas("co60_holdout", "", 900, 650);
    canvas.SetLeftMargin(0.13);
    canvas.SetRightMargin(0.04);
    canvas.SetBottomMargin(0.12);
    auto make = [&](const Spectrum &spectrum, const std::string &name) {
        auto histogram = std::make_unique<TH1D>(name.c_str(), "", spectrum.bins(),
                                                spectrum.xMin, spectrum.xMax);
        histogram->SetDirectory(nullptr);
        for (int bin = 0; bin < spectrum.bins(); ++bin) {
            histogram->SetBinContent(bin + 1, spectrum.value[bin]);
        }
        return histogram;
    };
    auto data = make(on, "holdout_data");
    auto total = make(fit.totalPrediction, "holdout_total");
    auto source = make(fit.sourcePrediction, "holdout_source");
    auto background = make(fit.backgroundPrediction, "holdout_background");
    data->SetMarkerStyle(20);
    data->SetMarkerSize(0.65);
    data->SetLineColor(kBlack);
    data->SetTitle("");
    data->GetXaxis()->SetTitle("Total nominal NPE");
    data->GetYaxis()->SetTitle("Events / bin");
    data->GetXaxis()->SetRangeUser(fitLow, fitHigh);
    data->SetMinimum(0.0);
    total->SetLineColor(kRed + 1);
    total->SetLineWidth(3);
    source->SetLineColor(kBlue + 1);
    source->SetLineWidth(2);
    background->SetLineColor(kGreen + 2);
    background->SetLineStyle(2);
    background->SetLineWidth(2);
    data->Draw("E");
    total->Draw("HIST SAME");
    source->Draw("HIST SAME");
    background->Draw("HIST SAME");
    data->Draw("E SAME");
    TLegend legend(0.53, 0.66, 0.94, 0.88);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.AddEntry(data.get(), "Co-60 center on data", "lep");
    legend.AddEntry(total.get(), "Frozen prediction + BG", "l");
    legend.AddEntry(source.get(), "Frozen Co-60 MC", "l");
    legend.AddEntry(background.get(), "Profiled on/off BG", "l");
    legend.DrawClone();
    TLatex text;
    text.SetNDC();
    text.SetTextSize(0.038);
    text.DrawLatex(0.14, 0.94, "Co-60 blind holdout: gain fixed to 1");
    text.SetTextSize(0.030);
    text.DrawLatex(0.15, 0.87,
                   Form("R_{eff}=%.3f, a=%.3f, A=%.0f", reflectivity,
                        resolution, fit.area));
    canvas.SaveAs((output / "co60_holdout_overlay.png").c_str());
    canvas.SaveAs((output / "co60_holdout_overlay.pdf").c_str());
}

void writeBootstrap(const fs::path &output, const std::vector<BootstrapRow> &rows) {
    std::ofstream table(output / "bootstrap.tsv");
    table << "replicate\tarea\twstat\tfinite_mc_pearson\tjs\tks\n"
          << std::setprecision(12);
    std::vector<double> area, wstat, pearson, js, ks;
    for (const auto &row : rows) {
        table << row.replicate << '\t' << row.area << '\t' << row.wstat << '\t'
              << row.pearson << '\t' << row.js << '\t' << row.ks << '\n';
        area.push_back(row.area);
        wstat.push_back(row.wstat);
        pearson.push_back(row.pearson);
        js.push_back(row.js);
        ks.push_back(row.ks);
    }
    std::ofstream summary(output / "bootstrap_summary.json");
    summary << std::setprecision(12)
            << "{\n  \"schema_version\": 1,\n"
            << "  \"replicates\": " << rows.size() << ",\n"
            << "  \"resampling\": \"independent Poisson on/off bins and independent Pois(1) MC-event weights aggregated by integer NPE before fixed smearing\",\n"
            << "  \"interpretation\": \"Poisson-around-observed propagation, not coverage calibration\",\n";
    auto writeFive = [&](const char *name, const std::vector<double> &values, bool comma) {
        summary << "  \"" << name << "\": ["
                << percentile(values, 0.025) << ", " << percentile(values, 0.16) << ", "
                << percentile(values, 0.50) << ", " << percentile(values, 0.84) << ", "
                << percentile(values, 0.975) << "]" << (comma ? "," : "") << "\n";
    };
    writeFive("area_percentiles_2p5_16_50_84_97p5", area, true);
    writeFive("wstat_percentiles_2p5_16_50_84_97p5", wstat, true);
    writeFive("finite_mc_pearson_percentiles_2p5_16_50_84_97p5", pearson, true);
    writeFive("js_percentiles_2p5_16_50_84_97p5", js, true);
    writeFive("ks_percentiles_2p5_16_50_84_97p5", ks, false);
    summary << "}\n";
}

double empiricalUpperTail(const std::vector<BootstrapRow> &rows, double observed,
                          double BootstrapRow::*member) {
    std::size_t atLeastObserved = 0;
    for (const auto &row : rows) {
        if (row.*member >= observed - 1e-12) ++atLeastObserved;
    }
    return static_cast<double>(atLeastObserved + 1) /
           static_cast<double>(rows.size() + 1);
}

void writeParametricGof(const fs::path &output, const std::vector<BootstrapRow> &rows,
                        const FitResult &observedFit,
                        const ShapeMetrics &observedMetrics) {
    std::ofstream table(output / "parametric_gof_toys.tsv");
    table << "toy\tarea\twstat\tfinite_mc_pearson\tjs\tks\n"
          << std::setprecision(12);
    for (const auto &row : rows) {
        table << row.replicate << '\t' << row.area << '\t' << row.wstat << '\t'
              << row.pearson << '\t' << row.js << '\t' << row.ks << '\n';
    }
    std::ofstream summary(output / "parametric_gof_summary.json");
    summary << std::setprecision(12)
            << "{\n  \"schema_version\": 1,\n"
            << "  \"toys\": " << rows.size() << ",\n"
            << "  \"generation\": \"plug-in frozen-model toys: independent off~Pois(profiled b_i), on~Pois(A*p_i+alpha*b_i); each fit uses an independent Pois(1)-event-resampled MC template\",\n"
            << "  \"fit_per_toy\": \"R_eff, a, and gain frozen; source area and exact W-stat binwise off means reprofiled\",\n"
            << "  \"observed\": {\"wstat\": " << observedFit.deviance
            << ", \"finite_mc_pearson\": " << observedMetrics.finiteMcPearson
            << ", \"js\": " << observedMetrics.js << ", \"ks\": "
            << observedMetrics.ks << "},\n"
            << "  \"empirical_upper_tail_p\": {\"wstat\": "
            << empiricalUpperTail(rows, observedFit.deviance, &BootstrapRow::wstat)
            << ", \"finite_mc_pearson\": "
            << empiricalUpperTail(rows, observedMetrics.finiteMcPearson,
                                  &BootstrapRow::pearson)
            << ", \"js\": "
            << empiricalUpperTail(rows, observedMetrics.js, &BootstrapRow::js)
            << ", \"ks\": "
            << empiricalUpperTail(rows, observedMetrics.ks, &BootstrapRow::ks)
            << "},\n"
            << "  \"interpretation\": \"empirical plug-in GOF calibration under the frozen transferred model; finite toy count and fitted-nuisance plug-in approximation apply\"\n}\n";
}

void writeGainProfile(const fs::path &output, const std::string &filename,
                      std::vector<GainRow> rows, double minimumDeviance) {
    std::sort(rows.begin(), rows.end(), [](const GainRow &left, const GainRow &right) {
        return left.gain < right.gain;
    });
    rows.erase(std::unique(rows.begin(), rows.end(), [](const GainRow &left,
                                                        const GainRow &right) {
        return std::abs(left.gain - right.gain) < 5e-10;
    }), rows.end());
    std::ofstream table(output / filename);
    table << "gain\tsource_area\twstat\tdelta_wstat\n" << std::setprecision(12);
    for (const auto &row : rows) {
        table << row.gain << '\t' << row.area << '\t' << row.deviance << '\t'
              << row.deviance - minimumDeviance << '\n';
    }
}

int run(const Options &inputOptions) {
    Options options = inputOptions;
    options.data = requireFile(options.data);
    options.background = requireFile(options.background);
    options.mc = requireFile(options.mc);
    options.output = fs::absolute(options.output);
    fs::create_directories(options.output);

    const DataSample onData = readData(options.data, options.binWidth, options.xMax,
                                       options.npePerCharge);
    const DataSample offData = readData(options.background, options.binWidth, options.xMax,
                                        options.npePerCharge);
    const McSample mc = readMc(options.mc);
    verifySmearingConvention(mc.integerCounts, options.xMax, options.binWidth);
    const double durationAlpha = onData.durationSeconds / offData.durationSeconds;
    const double alpha = durationAlpha * options.backgroundAlphaScale;
    const Spectrum frozenTemplate = smear(mc.integerCounts, options.resolution, 1.0,
                                          options.binWidth, options.xMax);
    const FitResult primary = fitArea(onData.total, offData.total, alpha, frozenTemplate,
                                      options.fitLow, options.fitHigh);
    const ShapeMetrics primaryMetrics = metrics(onData.total, offData.total, alpha, primary,
                                                options.fitLow, options.fitHigh);
    const std::vector<BootstrapRow> gofRows = options.gofToys > 0 ?
        parametricGofToys(options, onData.total, offData.total, alpha,
                          mc.integerCounts, primary) : std::vector<BootstrapRow>{};

    const GainScan gainScan = profileGain(onData.total, offData.total, alpha,
                                          mc.integerCounts, options.resolution,
                                          options.binWidth, options.xMax,
                                          options.fitLow, options.fitHigh);
    const double bestGain = gainScan.bestGain;
    const FitResult &gainFit = gainScan.bestFit;
    const double shoulderSplit = 0.5 * (mc.lowerShoulderMeanNpe +
                                        mc.upperShoulderMeanNpe);
    constexpr double shoulderGainTolerance = 0.03;
    const GainScan lowGainScan = profileGain(
        onData.total, offData.total, alpha, mc.integerCounts, options.resolution,
        options.binWidth, options.xMax, options.fitLow,
        std::min(shoulderSplit, options.fitHigh));
    const GainScan highGainScan = profileGain(
        onData.total, offData.total, alpha, mc.integerCounts, options.resolution,
        options.binWidth, options.xMax, std::max(shoulderSplit, options.fitLow),
        options.fitHigh);
    double observedLow = 0.0;
    double observedHigh = 0.0;
    double predictedLow = 0.0;
    double predictedHigh = 0.0;
    for (int bin = 0; bin < onData.total.bins(); ++bin) {
        const double x = onData.total.center(bin);
        if (!(x >= options.fitLow && x < options.fitHigh)) continue;
        const double observed = onData.total.value[bin] - alpha * offData.total.value[bin];
        if (x < shoulderSplit) {
            observedLow += observed;
            predictedLow += primary.sourcePrediction.value[bin];
        } else {
            observedHigh += observed;
            predictedHigh += primary.sourcePrediction.value[bin];
        }
    }
    const double observedYieldRatio = observedHigh > 0.0 ? observedLow / observedHigh :
        std::numeric_limits<double>::quiet_NaN();
    const double predictedYieldRatio = predictedHigh > 0.0 ? predictedLow / predictedHigh :
        std::numeric_limits<double>::quiet_NaN();
    const double shoulderGainDifference = std::abs(lowGainScan.bestGain -
                                                   highGainScan.bestGain);
    if (!(observedLow > 0.0 && observedHigh > 0.0 && predictedLow > 0.0 &&
          predictedHigh > 0.0)) {
        throw std::runtime_error(
            "Non-positive background-subtracted or predicted shoulder yield");
    }

    std::ofstream pulls(options.output / "pulls.tsv");
    pulls << "bin_center_npe\tpull\n" << std::setprecision(12);
    int pullIndex = 0;
    for (int bin = 0; bin < onData.total.bins(); ++bin) {
        const double x = onData.total.center(bin);
        if (!(x >= options.fitLow && x < options.fitHigh)) continue;
        pulls << x << '\t' << primaryMetrics.pulls[pullIndex++] << '\n';
    }

    const int wstatNdf = std::max(0, primary.binsUsed - 1);
    const int pearsonNdf = std::max(0, primaryMetrics.pearsonBins - 1);
    std::ofstream json(options.output / "holdout_result.json");
    json << std::setprecision(12)
         << "{\n  \"schema_version\": 1,\n"
         << "  \"contract\": {\n"
         << "    \"status\": \"blind holdout; no fitted Co parameter is transferred to prediction\",\n"
         << "    \"R_eff_fixed\": " << options.reflectivity << ",\n"
         << "    \"a_extra_fixed\": " << options.resolution << ",\n"
         << "    \"gain_fixed_primary\": 1.0,\n"
         << "    \"charge_kernel\": \"Q|n ~ Normal(mean=g*n PE, sigma=g*a*sqrt(n)); physical mean independent of analysis bin width\",\n"
         << "    \"histogram_axis\": \"origin=-bin_width/2; r=0 edge deltas split symmetrically to match r->0+\",\n"
         << "    \"fit_window_npe\": [" << options.fitLow << ", "
         << options.fitHigh << "],\n"
         << "    \"statistic\": \"raw on/off W-stat; source area and binwise off means profiled\"\n"
         << "  },\n  \"inputs\": {\n"
         << "    \"data\": \"" << onData.path.string() << "\",\n"
         << "    \"background\": \"" << offData.path.string() << "\",\n"
         << "    \"mc\": \"" << mc.path.string() << "\",\n"
         << "    \"on_off_livetime_ratio\": " << durationAlpha << ",\n"
         << "    \"background_alpha_scale\": "
         << options.backgroundAlphaScale << ",\n"
         << "    \"on_off_livetime_ratio_alpha\": " << alpha << ",\n"
         << "    \"mc_generated_nonzero\": [" << mc.generated << ", "
         << mc.nonzero << "]\n  },\n"
         << "  \"primary_frozen_prediction\": {\n"
         << "    \"source_area_nuisance\": " << primary.area << ",\n"
         << "    \"wstat_deviance\": " << primary.deviance << ",\n"
         << "    \"wstat_ndf_nominal\": " << wstatNdf << ",\n"
         << "    \"wstat_deviance_over_ndf\": "
         << (wstatNdf > 0 ? primary.deviance / wstatNdf : 0.0) << ",\n"
         << "    \"finite_mc_pearson\": " << primaryMetrics.finiteMcPearson << ",\n"
         << "    \"finite_mc_pearson_ndf_nominal\": " << pearsonNdf << ",\n"
         << "    \"finite_mc_pearson_over_ndf\": "
         << (pearsonNdf > 0 ? primaryMetrics.finiteMcPearson / pearsonNdf : 0.0)
         << ",\n    \"jensen_shannon_nats\": " << primaryMetrics.js
         << ",\n    \"maximum_cdf_distance\": " << primaryMetrics.ks << "\n  },\n"
         << "  \"parametric_gof_calibration\": {\"toys_requested\": "
         << options.gofToys << ", \"summary_file\": "
         << (options.gofToys > 0 ? "\"parametric_gof_summary.json\"" : "null")
         << "},\n"
         << "  \"diagnostic_gain_profile_not_applied\": {\n"
         << "    \"best_gain\": " << bestGain << ",\n"
         << "    \"wstat_deviance\": " << gainFit.deviance << ",\n"
         << "    \"delta_deviance_fixed_g1_minus_profiled\": "
         << primary.deviance - gainFit.deviance << ",\n"
         << "    \"applied_to_primary_prediction\": false\n  },\n"
         << "  \"diagnostic_two_shoulder_transfer_not_applied\": {\n"
         << "    \"split_npe\": " << shoulderSplit << ",\n"
         << "    \"split_definition\": \"midpoint of frozen-MC truth-conditioned mean responses at the 963.419- and 1118.101-keV Compton edges; Data not used\",\n"
         << "    \"truth_half_width_mev\": " << kShoulderTruthHalfWidthMeV << ",\n"
         << "    \"lower_edge_mean_npe_events\": ["
         << mc.lowerShoulderMeanNpe << ", " << mc.lowerShoulderEvents << "],\n"
         << "    \"upper_edge_mean_npe_events\": ["
         << mc.upperShoulderMeanNpe << ", " << mc.upperShoulderEvents << "],\n"
         << "    \"observed_low_over_high_yield\": " << observedYieldRatio << ",\n"
         << "    \"frozen_prediction_low_over_high_yield\": "
         << predictedYieldRatio << ",\n"
         << "    \"gain_low\": " << lowGainScan.bestGain << ",\n"
         << "    \"gain_high\": " << highGainScan.bestGain << ",\n"
         << "    \"absolute_gain_difference\": " << shoulderGainDifference << ",\n"
         << "    \"predeclared_gain_difference_tolerance\": "
         << shoulderGainTolerance << ",\n"
         << "    \"consistency_gate_pass\": "
         << (shoulderGainDifference <= shoulderGainTolerance ? "true" : "false")
         << ",\n    \"applied_to_primary_prediction\": false\n  },\n"
         << "  \"cautions\": [\n"
         << "    \"Finite-MC Pearson and pulls omit normalized-template and deterministic-smearing bin covariance; do not assign a calibrated p-value.\",\n"
         << "    \"JS and maximum CDF distance use clipped non-negative on-minus-scaled-off bin contents and are shape diagnostics without calibrated p-values.\",\n"
         << "    \"Bootstrap percentiles are Poisson-around-observed propagation, not coverage-calibrated intervals.\",\n"
         << "    \"A non-unity diagnostic gain is evidence against blind transfer, not permission to correct the holdout.\"\n"
         << "  ]\n}\n";

    std::ofstream markdown(options.output / "RESULTS.md");
    markdown << "# Center Co-60 blind holdout\n\n"
             << "The primary prediction freezes `R_eff=" << options.reflectivity
             << "`, `a=" << options.resolution << "`, and `g=1`. Only source area and"
             << " on/off background means are profiled.\n\n"
             << "- Window: " << options.fitLow << "--" << options.fitHigh << " NPE\n"
             << "- W-stat/ndf: " << primary.deviance << "/" << wstatNdf << "\n"
             << "- finite-MC Pearson/ndf diagnostic: " << primaryMetrics.finiteMcPearson
             << "/" << pearsonNdf << "\n"
             << "- JS / maximum CDF distance: " << primaryMetrics.js << " / "
             << primaryMetrics.ks << "\n"
             << "- Diagnostic-only gain: " << bestGain << " (Delta W-stat "
             << primary.deviance - gainFit.deviance << "); not applied.\n"
             << "- Frozen-MC shoulder split " << shoulderSplit
             << " NPE (Data not used): low/high yield ratio data/MC = "
             << observedYieldRatio << "/" << predictedYieldRatio
             << ", g_low/g_high = " << lowGainScan.bestGain << "/"
             << highGainScan.bestGain << " (|Delta g| <= "
             << shoulderGainTolerance << " gate: "
             << (shoulderGainDifference <= shoulderGainTolerance ? "pass" : "fail")
             << "); not applied.\n";
    if (!gofRows.empty()) {
        markdown << "- Plug-in empirical GOF p(W-stat/JS/KS): "
                 << empiricalUpperTail(gofRows, primary.deviance,
                                       &BootstrapRow::wstat) << "/"
                 << empiricalUpperTail(gofRows, primaryMetrics.js,
                                       &BootstrapRow::js) << "/"
                 << empiricalUpperTail(gofRows, primaryMetrics.ks,
                                       &BootstrapRow::ks) << ".\n";
    }

    writeGainProfile(options.output, "diagnostic_gain_profile.tsv",
                     gainScan.rows, gainFit.deviance);
    writeGainProfile(options.output, "diagnostic_gain_profile_low_shoulder.tsv",
                     lowGainScan.rows, lowGainScan.bestFit.deviance);
    writeGainProfile(options.output, "diagnostic_gain_profile_high_shoulder.tsv",
                     highGainScan.rows, highGainScan.bestFit.deviance);
    if (!gofRows.empty()) {
        writeParametricGof(options.output, gofRows, primary, primaryMetrics);
    }
    writeDiagnostics(options.output / "diagnostics.root", onData.total, offData.total,
                     primary);
    drawOverlay(options.output, onData.total, primary, options.fitLow, options.fitHigh,
                options.reflectivity, options.resolution);
    if (options.bootstrapReplicates > 0) {
        writeBootstrap(options.output, bootstrap(options, onData.total, offData.total,
                                                 alpha, mc.integerCounts));
    }
    std::cout << std::setprecision(8)
              << "Frozen Co holdout: W-stat/ndf=" << primary.deviance << "/"
              << wstatNdf << ", JS=" << primaryMetrics.js << ", KS="
              << primaryMetrics.ks << ", diagnostic g=" << bestGain << std::endl;
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        return run(parseOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
