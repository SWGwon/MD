#include <TCanvas.h>
#include <TDirectory.h>
#include <TFile.h>
#include <TGraph.h>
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

namespace md_systematics {

constexpr double kDefaultNpePerChargeUnit = 0.003047797883;
constexpr double kTttClockHz = 125.0e6;

struct Options {
    fs::path grid;
    fs::path csData;
    fs::path coData;
    fs::path background;
    fs::path output;
    double npePerChargeUnit = kDefaultNpePerChargeUnit;
    double binWidth = 2.0;
    double fitQlo = 0.20;
    double fitQhi = 0.98;
    double csXmax = 800.0;
    double coXmax = 1500.0;
    double absoluteRatioTolerance = 0.20;
};

struct GridRow {
    std::string id;
    std::string description;
    fs::path csPath;
    fs::path coPath;
    std::map<std::string, std::string> metadata;
};

struct Spectrum {
    double binWidth = 1.0;
    double xMax = 0.0;
    std::vector<double> value;
    std::vector<double> variance;

    int bins() const { return static_cast<int>(value.size()); }
    double center(int bin) const { return (static_cast<double>(bin) + 0.5) * binWidth; }
};

struct DataSample {
    fs::path path;
    int treeCycle = 0;
    Long64_t entries = 0;
    ULong64_t minTtt = 0;
    ULong64_t maxTtt = 0;
    double durationSeconds = 0.0;
    std::array<Spectrum, 3> raw;  // total, channel 0, channel 1
};

struct DataSource {
    std::string label;
    DataSample source;
    DataSample background;
    double backgroundScale = 0.0;
    std::array<Spectrum, 3> signal;
    std::array<double, 7> totalQuantiles{};
    std::array<double, 3> p90{};
    double fitLow = 0.0;
    double fitHigh = 0.0;
};

struct McSource {
    fs::path path;
    Long64_t generated = 0;
    Long64_t nonzero = 0;
    Long64_t malformed = 0;
    Long64_t sumMismatch = 0;
    Long64_t unknownPmtId = 0;
    std::array<std::vector<double>, 3> integerCounts; // total, PMT 0, PMT 1
    std::array<double, 3> p90{};
    double totalP90BootstrapSe = 0.0;
    double totalP90BootstrapLow95 = 0.0;
    double totalP90BootstrapHigh95 = 0.0;
};

struct Comparison {
    double amplitude = 0.0;
    double chi2 = 0.0;
    int ndf = 0;
    int binsUsed = 0;
    double chi2Ndf = 0.0;
    double jsDivergence = 0.0;
    double ksDistance = 0.0;
};

struct FitResult {
    double survival = 0.0;
    double speResolution = 0.0;
    Spectrum morphed;
    Comparison comparison;
};

struct ModelResult {
    GridRow grid;
    McSource csMc;
    McSource coMc;
    FitResult csFit;
    Spectrum coPrediction;
    Comparison coComparison;
    std::array<double, 2> channelSurvival{};
    std::array<Spectrum, 2> coChannelPrediction;
    std::array<Comparison, 2> coChannelComparison;
    std::array<double, 2> coChannelPredictedP90{};
    std::array<double, 2> coChannelP90Residual{};
    double coPredictedP90 = 0.0;
    double coP90Residual = 0.0;
    std::array<double, 3> coPredictedQuantiles{}; // q50, q75, q90
    std::array<double, 3> coQuantileResiduals{};
    double coQuantileTransferRms = 0.0;
    double absoluteLogPenalty = 0.0;
    double rawCsP90ResponseRatio = 0.0;
    double rawCsP90ResponseRatioLow95 = 0.0;
    double rawCsP90ResponseRatioHigh95 = 0.0;
    bool absoluteResponsePass = false;
    int rank = 0;
};

std::vector<std::string> split(const std::string &line, char delimiter) {
    std::vector<std::string> parts;
    std::stringstream stream(line);
    std::string part;
    while (std::getline(stream, part, delimiter)) parts.push_back(part);
    if (!line.empty() && line.back() == delimiter) parts.emplace_back();
    return parts;
}

std::string trim(std::string value) {
    const auto first = value.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    const auto last = value.find_last_not_of(" \t\r\n");
    return value.substr(first, last - first + 1);
}

std::string jsonEscape(const std::string &value) {
    std::ostringstream out;
    for (const unsigned char c : value) {
        switch (c) {
            case '\"': out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default:
                if (c < 0x20) {
                    out << "\\u" << std::hex << std::setw(4) << std::setfill('0')
                        << static_cast<int>(c) << std::dec << std::setfill(' ');
                } else {
                    out << c;
                }
        }
    }
    return out.str();
}

std::string safeName(const std::string &value) {
    std::string out;
    for (const unsigned char c : value) {
        if (std::isalnum(c) || c == '_' || c == '-') out.push_back(static_cast<char>(c));
        else out.push_back('_');
    }
    return out.empty() ? "model" : out;
}

void usage(const char *program) {
    std::cerr
        << "Usage: " << program << " --grid GRID.tsv --cs-data Cs137.root"
        << " --co-data Co60.root --background background.root --output DIR\n"
        << "Options: --npe-per-charge VALUE --bin-width VALUE --fit-qlo VALUE"
        << " --fit-qhi VALUE --cs-xmax VALUE --co-xmax VALUE"
        << " --absolute-ratio-tolerance VALUE\n";
}

double parseDouble(const std::string &text, const std::string &option) {
    std::size_t used = 0;
    const double result = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(result)) {
        throw std::runtime_error("Invalid numeric value for " + option + ": " + text);
    }
    return result;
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
        if (arg == "--grid") options.grid = value;
        else if (arg == "--cs-data") options.csData = value;
        else if (arg == "--co-data") options.coData = value;
        else if (arg == "--background") options.background = value;
        else if (arg == "--output") options.output = value;
        else if (arg == "--npe-per-charge") options.npePerChargeUnit = parseDouble(value, arg);
        else if (arg == "--bin-width") options.binWidth = parseDouble(value, arg);
        else if (arg == "--fit-qlo") options.fitQlo = parseDouble(value, arg);
        else if (arg == "--fit-qhi") options.fitQhi = parseDouble(value, arg);
        else if (arg == "--cs-xmax") options.csXmax = parseDouble(value, arg);
        else if (arg == "--co-xmax") options.coXmax = parseDouble(value, arg);
        else if (arg == "--absolute-ratio-tolerance") {
            options.absoluteRatioTolerance = parseDouble(value, arg);
        }
        else throw std::runtime_error("Unknown option: " + arg);
    }
    if (options.grid.empty() || options.csData.empty() || options.coData.empty() ||
        options.background.empty() || options.output.empty()) {
        usage(argv[0]);
        throw std::runtime_error("All required path options must be supplied");
    }
    if (!(options.npePerChargeUnit > 0.0) || !(options.binWidth > 0.0) ||
        !(options.fitQlo > 0.0 && options.fitQlo < options.fitQhi && options.fitQhi < 1.0) ||
        !(options.csXmax > options.binWidth) || !(options.coXmax > options.binWidth) ||
        !(options.absoluteRatioTolerance > 0.0 && options.absoluteRatioTolerance < 1.0)) {
        throw std::runtime_error("Invalid analysis range or quantile options");
    }
    return options;
}

fs::path existingAbsolute(const fs::path &path, const fs::path &base = {}) {
    fs::path resolved = path;
    if (path.is_relative() && !base.empty()) resolved = base / path;
    resolved = fs::weakly_canonical(resolved);
    if (!fs::is_regular_file(resolved)) {
        throw std::runtime_error("Input file does not exist: " + resolved.string());
    }
    return resolved;
}

std::vector<GridRow> readGrid(const fs::path &gridPath) {
    std::ifstream input(gridPath);
    if (!input) throw std::runtime_error("Cannot open grid TSV: " + gridPath.string());
    std::string line;
    std::vector<std::string> header;
    std::vector<GridRow> rows;
    std::size_t lineNumber = 0;
    const fs::path base = fs::absolute(gridPath).parent_path();
    while (std::getline(input, line)) {
        ++lineNumber;
        if (trim(line).empty() || trim(line).front() == '#') continue;
        const auto fields = split(line, '\t');
        if (header.empty()) {
            header = fields;
            for (auto &name : header) name = trim(name);
            continue;
        }
        if (fields.size() != header.size()) {
            throw std::runtime_error("Grid TSV field count mismatch on line " +
                                     std::to_string(lineNumber));
        }
        std::map<std::string, std::string> values;
        for (std::size_t i = 0; i < header.size(); ++i) values[header[i]] = trim(fields[i]);
        for (const char *required : {"model_id", "cs137_root", "co60_root"}) {
            if (!values.count(required) || values[required].empty()) {
                throw std::runtime_error("Grid TSV missing required value '" +
                                         std::string(required) + "' on line " +
                                         std::to_string(lineNumber));
            }
        }
        GridRow row;
        row.id = values["model_id"];
        row.description = values.count("description") ? values["description"] : row.id;
        row.csPath = existingAbsolute(values["cs137_root"], base);
        row.coPath = existingAbsolute(values["co60_root"], base);
        for (const auto &[key, value] : values) {
            if (key != "model_id" && key != "description" && key != "cs137_root" &&
                key != "co60_root") row.metadata[key] = value;
        }
        rows.push_back(std::move(row));
    }
    if (header.empty()) throw std::runtime_error("Grid TSV has no header");
    if (rows.empty()) throw std::runtime_error("Grid TSV has no model rows");
    std::map<std::string, int> seen;
    for (const auto &row : rows) {
        if (++seen[row.id] != 1) throw std::runtime_error("Duplicate model_id: " + row.id);
    }
    return rows;
}

Spectrum emptySpectrum(double binWidth, double xMax) {
    Spectrum spectrum;
    spectrum.binWidth = binWidth;
    spectrum.xMax = xMax;
    const int bins = static_cast<int>(std::ceil(xMax / binWidth));
    spectrum.xMax = bins * binWidth;
    spectrum.value.assign(bins, 0.0);
    spectrum.variance.assign(bins, 0.0);
    return spectrum;
}

void fill(Spectrum &spectrum, double x, double weight = 1.0) {
    if (!(x >= 0.0 && x < spectrum.xMax)) return;
    const int bin = static_cast<int>(x / spectrum.binWidth);
    spectrum.value[bin] += weight;
    spectrum.variance[bin] += weight * weight;
}

void requireBranch(TTree *tree, const char *name, const fs::path &path) {
    if (!tree->GetBranch(name)) {
        throw std::runtime_error("Missing branch '" + std::string(name) + "' in " +
                                 path.string());
    }
}

DataSample readDataSample(const fs::path &path, double binWidth, double xMax,
                          double npePerChargeUnit) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open data ROOT: " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    auto *key = file->GetKey("phys_tree");
    if (!tree) throw std::runtime_error("phys_tree not found in " + path.string());
    requireBranch(tree, "SyncTime_TTT", path);
    requireBranch(tree, "Charge_CH0", path);
    requireBranch(tree, "Charge_CH1", path);

    DataSample result;
    result.path = path;
    result.entries = tree->GetEntries();
    result.treeCycle = key ? key->GetCycle() : 0;
    for (auto &spectrum : result.raw) spectrum = emptySpectrum(binWidth, xMax);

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

    ULong64_t minimum = std::numeric_limits<ULong64_t>::max();
    ULong64_t maximum = 0;
    for (Long64_t entry = 0; entry < result.entries; ++entry) {
        tree->GetEntry(entry);
        minimum = std::min(minimum, ttt);
        maximum = std::max(maximum, ttt);
        const double npe0 = charge0 * npePerChargeUnit;
        const double npe1 = charge1 * npePerChargeUnit;
        fill(result.raw[0], npe0 + npe1);
        fill(result.raw[1], npe0);
        fill(result.raw[2], npe1);
    }
    if (result.entries > 0) {
        result.minTtt = minimum;
        result.maxTtt = maximum;
        result.durationSeconds = static_cast<double>(maximum - minimum) / kTttClockHz;
    }
    if (!(result.durationSeconds > 0.0)) {
        throw std::runtime_error("Non-positive TTT duration in " + path.string());
    }
    return result;
}

Spectrum subtract(const Spectrum &source, const Spectrum &background, double scale) {
    if (source.bins() != background.bins() || source.binWidth != background.binWidth) {
        throw std::runtime_error("Incompatible data/background histogram binning");
    }
    Spectrum result = emptySpectrum(source.binWidth, source.xMax);
    for (int i = 0; i < source.bins(); ++i) {
        result.value[i] = source.value[i] - scale * background.value[i];
        result.variance[i] = source.variance[i] + scale * scale * background.variance[i];
    }
    return result;
}

double positiveIntegral(const Spectrum &spectrum, double low = 0.0,
                        double high = std::numeric_limits<double>::infinity()) {
    double total = 0.0;
    for (int i = 0; i < spectrum.bins(); ++i) {
        const double x = spectrum.center(i);
        if (x >= low && x < high) total += std::max(0.0, spectrum.value[i]);
    }
    return total;
}

double quantile(const Spectrum &spectrum, double probability) {
    const double total = positiveIntegral(spectrum);
    if (!(total > 0.0)) throw std::runtime_error("Cannot take quantile of empty spectrum");
    const double target = probability * total;
    double cumulative = 0.0;
    for (int i = 0; i < spectrum.bins(); ++i) {
        const double weight = std::max(0.0, spectrum.value[i]);
        if (cumulative + weight >= target && weight > 0.0) {
            const double fraction = std::clamp((target - cumulative) / weight, 0.0, 1.0);
            return (static_cast<double>(i) + fraction) * spectrum.binWidth;
        }
        cumulative += weight;
    }
    return spectrum.xMax;
}

DataSource buildDataSource(const std::string &label, const fs::path &sourcePath,
                           const fs::path &backgroundPath, double binWidth, double xMax,
                           double npePerChargeUnit, double fitQlo, double fitQhi) {
    DataSource result;
    result.label = label;
    result.source = readDataSample(sourcePath, binWidth, xMax, npePerChargeUnit);
    result.background = readDataSample(backgroundPath, binWidth, xMax, npePerChargeUnit);
    result.backgroundScale = result.source.durationSeconds / result.background.durationSeconds;
    for (int channel = 0; channel < 3; ++channel) {
        result.signal[channel] = subtract(result.source.raw[channel], result.background.raw[channel],
                                          result.backgroundScale);
        result.p90[channel] = quantile(result.signal[channel], 0.90);
    }
    const std::array<double, 7> probabilities{0.10, 0.20, 0.50, 0.75, 0.90, 0.95, 0.98};
    for (std::size_t i = 0; i < probabilities.size(); ++i) {
        result.totalQuantiles[i] = quantile(result.signal[0], probabilities[i]);
    }
    result.fitLow = quantile(result.signal[0], fitQlo);
    result.fitHigh = quantile(result.signal[0], fitQhi);
    return result;
}

void addIntegerCount(std::vector<double> &counts, int value) {
    if (value < 0) return;
    if (static_cast<std::size_t>(value) >= counts.size()) counts.resize(value + 1, 0.0);
    counts[value] += 1.0;
}

double integerQuantile(const std::vector<double> &counts, double probability) {
    const double total = std::accumulate(counts.begin(), counts.end(), 0.0);
    if (!(total > 0.0)) return 0.0;
    const double target = probability * total;
    double cumulative = 0.0;
    for (std::size_t i = 0; i < counts.size(); ++i) {
        cumulative += counts[i];
        if (cumulative >= target) return static_cast<double>(i);
    }
    return static_cast<double>(counts.size() - 1);
}

std::uint64_t stableSeed(const std::string &text) {
    std::uint64_t hash = 1469598103934665603ULL;
    for (const unsigned char character : text) {
        hash ^= character;
        hash *= 1099511628211ULL;
    }
    return hash;
}

std::array<double, 3> bootstrapP90(const std::vector<double> &counts,
                                  std::uint64_t seed, int replicates = 500) {
    std::mt19937_64 random(seed);
    std::vector<double> values;
    values.reserve(replicates);
    std::vector<double> sampled(counts.size(), 0.0);
    for (int replicate = 0; replicate < replicates; ++replicate) {
        for (std::size_t bin = 0; bin < counts.size(); ++bin) {
            if (counts[bin] <= 0.0) {
                sampled[bin] = 0.0;
                continue;
            }
            std::poisson_distribution<int> poisson(counts[bin]);
            sampled[bin] = static_cast<double>(poisson(random));
        }
        values.push_back(integerQuantile(sampled, 0.90));
    }
    const double mean = std::accumulate(values.begin(), values.end(), 0.0) / values.size();
    double sumSquare = 0.0;
    for (const double value : values) sumSquare += (value - mean) * (value - mean);
    const double standardDeviation = std::sqrt(sumSquare / (values.size() - 1.0));
    std::sort(values.begin(), values.end());
    const auto percentile = [&](double probability) {
        const double position = probability * (values.size() - 1.0);
        const std::size_t lower = static_cast<std::size_t>(std::floor(position));
        const std::size_t upper = static_cast<std::size_t>(std::ceil(position));
        const double fraction = position - lower;
        return values[lower] + fraction * (values[upper] - values[lower]);
    };
    return {standardDeviation, percentile(0.025), percentile(0.975)};
}

McSource readMcSource(const fs::path &path) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open MC ROOT: " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree not found in " + path.string());
    requireBranch(tree, "mcpecount", path);
    requireBranch(tree, "mcPMTID", path);
    requireBranch(tree, "mcPMTNPE", path);

    McSource result;
    result.path = path;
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
        ++result.nonzero;
        int pmt0 = 0;
        int pmt1 = 0;
        int pmtSum = 0;
        bool unknown = false;
        if (!ids || !npes || ids->size() != npes->size()) {
            ++result.malformed;
        } else {
            for (std::size_t i = 0; i < ids->size(); ++i) {
                pmtSum += npes->at(i);
                if (ids->at(i) == 0) pmt0 += npes->at(i);
                else if (ids->at(i) == 1) pmt1 += npes->at(i);
                else unknown = true;
            }
        }
        if (unknown) ++result.unknownPmtId;
        if (pmtSum != total) ++result.sumMismatch;
        addIntegerCount(result.integerCounts[0], total);
        addIntegerCount(result.integerCounts[1], pmt0);
        addIntegerCount(result.integerCounts[2], pmt1);
    }
    for (int channel = 0; channel < 3; ++channel) {
        result.p90[channel] = integerQuantile(result.integerCounts[channel], 0.90);
    }
    const auto uncertainty = bootstrapP90(result.integerCounts[0],
                                          stableSeed(path.string()));
    result.totalP90BootstrapSe = uncertainty[0];
    result.totalP90BootstrapLow95 = uncertainty[1];
    result.totalP90BootstrapHigh95 = uncertainty[2];
    if (result.nonzero == 0 || result.malformed != 0 || result.sumMismatch != 0 ||
        result.unknownPmtId != 0) {
        throw std::runtime_error("Invalid or empty MC PE vectors in " + path.string());
    }
    return result;
}

std::vector<std::pair<int, double>> responsePmf(int n, double factor) {
    if (n <= 0 || factor <= 0.0) return {{0, 1.0}};
    if (std::abs(factor - 1.0) < 1e-12) return {{n, 1.0}};
    if (factor > 1.0) {
        // Continuous extension above unity: retain the simulated PE and add an
        // independent Poisson component.  This keeps the kernel exactly the
        // identity at factor=1 and permits an under-bright MC point to be
        // diagnosed rather than silently pinning the fit at a probability bound.
        const double lambda = (factor - 1.0) * n;
        const double sigma = std::sqrt(lambda);
        const int lowExtra = std::max(0, static_cast<int>(std::floor(lambda - 9.0 * sigma - 3.0)));
        const int highExtra = static_cast<int>(std::ceil(lambda + 9.0 * sigma + 3.0));
        std::vector<std::pair<int, double>> result;
        result.reserve(highExtra - lowExtra + 1);
        double sum = 0.0;
        for (int extra = lowExtra; extra <= highExtra; ++extra) {
            const double logProbability = -lambda + extra * std::log(lambda) -
                                          std::lgamma(extra + 1.0);
            const double probability = std::exp(logProbability);
            if (probability > 1e-16) {
                result.emplace_back(n + extra, probability);
                sum += probability;
            }
        }
        if (!(sum > 0.0)) throw std::runtime_error("Numerical failure in Poisson PE-addition PMF");
        for (auto &[k, probability] : result) probability /= sum;
        return result;
    }

    const double mean = n * factor;
    const double sigma = std::sqrt(n * factor * (1.0 - factor));
    const int low = std::max(0, static_cast<int>(std::floor(mean - 9.0 * sigma - 3.0)));
    const int high = std::min(n, static_cast<int>(std::ceil(mean + 9.0 * sigma + 3.0)));
    std::vector<std::pair<int, double>> result;
    result.reserve(high - low + 1);
    double sum = 0.0;
    for (int k = low; k <= high; ++k) {
        const double logProbability = std::lgamma(n + 1.0) - std::lgamma(k + 1.0) -
                                      std::lgamma(n - k + 1.0) + k * std::log(factor) +
                                      (n - k) * std::log1p(-factor);
        const double probability = std::exp(logProbability);
        if (probability > 1e-16) {
            result.emplace_back(k, probability);
            sum += probability;
        }
    }
    if (!(sum > 0.0)) throw std::runtime_error("Numerical failure in binomial PMF");
    for (auto &[k, probability] : result) probability /= sum;
    return result;
}

double normalCdf(double x) {
    return 0.5 * std::erfc(-x / std::sqrt(2.0));
}

Spectrum morphPeResponse(const std::vector<double> &integerCounts, double survival,
                         double speResolution, double binWidth, double xMax) {
    Spectrum output = emptySpectrum(binWidth, xMax);
    if (!(survival > 0.0 && survival <= 2.0) || speResolution < 0.0) {
        throw std::runtime_error("Invalid PE response parameters");
    }
    std::vector<double> probability(output.bins(), 0.0);
    for (std::size_t nIndex = 0; nIndex < integerCounts.size(); ++nIndex) {
        const double events = integerCounts[nIndex];
        if (!(events > 0.0)) continue;
        std::fill(probability.begin(), probability.end(), 0.0);
        const auto pmf = responsePmf(static_cast<int>(nIndex), survival);
        for (const auto &[k, binomialProbability] : pmf) {
            const double sigma = speResolution * std::sqrt(static_cast<double>(k));
            if (sigma < 1e-9) {
                if (k >= 0 && static_cast<double>(k) < output.xMax) {
                    probability[static_cast<int>(k / output.binWidth)] += binomialProbability;
                }
                continue;
            }
            const int first = std::max(0, static_cast<int>(std::floor((k - 7.0 * sigma) /
                                                                      output.binWidth)));
            const int last = std::min(output.bins() - 1,
                                      static_cast<int>(std::floor((k + 7.0 * sigma) /
                                                                  output.binWidth)));
            for (int bin = first; bin <= last; ++bin) {
                const double low = bin * output.binWidth;
                const double high = low + output.binWidth;
                const double gaussianProbability = normalCdf((high - k) / sigma) -
                                                   normalCdf((low - k) / sigma);
                probability[bin] += binomialProbability * gaussianProbability;
            }
        }
        for (int bin = 0; bin < output.bins(); ++bin) {
            output.value[bin] += events * probability[bin];
            // Sum-of-squared template weights: finite-input-MC template variance.
            output.variance[bin] += events * probability[bin] * probability[bin];
        }
    }
    return output;
}

Comparison compareShape(const Spectrum &data, const Spectrum &model, double low, double high,
                        int fittedShapeParameters) {
    if (data.bins() != model.bins() || data.binWidth != model.binWidth) {
        throw std::runtime_error("Data/model spectrum binning mismatch");
    }
    double dataIntegral = 0.0;
    double modelIntegral = 0.0;
    for (int i = 0; i < data.bins(); ++i) {
        const double x = data.center(i);
        if (x >= low && x < high) {
            dataIntegral += std::max(0.0, data.value[i]);
            modelIntegral += std::max(0.0, model.value[i]);
        }
    }
    if (!(dataIntegral > 0.0 && modelIntegral > 0.0)) {
        throw std::runtime_error("Empty comparison window");
    }
    double amplitude = dataIntegral / modelIntegral;
    for (int iteration = 0; iteration < 12; ++iteration) {
        double numerator = 0.0;
        double denominator = 0.0;
        for (int i = 0; i < data.bins(); ++i) {
            const double x = data.center(i);
            if (!(x >= low && x < high) || data.variance[i] <= 0.0) continue;
            const double variance = data.variance[i] + amplitude * amplitude * model.variance[i];
            if (!(variance > 0.0)) continue;
            numerator += data.value[i] * model.value[i] / variance;
            denominator += model.value[i] * model.value[i] / variance;
        }
        if (!(denominator > 0.0)) break;
        const double next = std::max(0.0, numerator / denominator);
        if (std::abs(next - amplitude) < 1e-10 * std::max(1.0, amplitude)) {
            amplitude = next;
            break;
        }
        amplitude = next;
    }

    Comparison result;
    result.amplitude = amplitude;
    std::vector<double> dataProb;
    std::vector<double> modelProb;
    for (int i = 0; i < data.bins(); ++i) {
        const double x = data.center(i);
        if (!(x >= low && x < high) || data.variance[i] <= 0.0) continue;
        const double variance = data.variance[i] + amplitude * amplitude * model.variance[i];
        if (!(variance > 0.0)) continue;
        const double residual = data.value[i] - amplitude * model.value[i];
        result.chi2 += residual * residual / variance;
        ++result.binsUsed;
        dataProb.push_back(std::max(0.0, data.value[i]) / dataIntegral);
        modelProb.push_back(std::max(0.0, model.value[i]) / modelIntegral);
    }
    result.ndf = std::max(0, result.binsUsed - 1 - fittedShapeParameters);
    result.chi2Ndf = result.ndf > 0 ? result.chi2 / result.ndf : 0.0;

    double cdfData = 0.0;
    double cdfModel = 0.0;
    for (std::size_t i = 0; i < dataProb.size(); ++i) {
        const double middle = 0.5 * (dataProb[i] + modelProb[i]);
        if (dataProb[i] > 0.0 && middle > 0.0) {
            result.jsDivergence += 0.5 * dataProb[i] * std::log(dataProb[i] / middle);
        }
        if (modelProb[i] > 0.0 && middle > 0.0) {
            result.jsDivergence += 0.5 * modelProb[i] * std::log(modelProb[i] / middle);
        }
        cdfData += dataProb[i];
        cdfModel += modelProb[i];
        result.ksDistance = std::max(result.ksDistance, std::abs(cdfData - cdfModel));
    }
    return result;
}

FitResult fitCsResponse(const Spectrum &data, const std::vector<double> &mcCounts,
                        double low, double high) {
    const double dataP90 = quantile(data, 0.90);
    const double mcP90 = integerQuantile(mcCounts, 0.90);
    const double seed = std::clamp(dataP90 / std::max(1.0, mcP90), 0.03, 1.80);
    FitResult best;
    best.comparison.chi2Ndf = std::numeric_limits<double>::infinity();

    auto consider = [&](double survival, double resolution) {
        if (!(survival >= 0.01 && survival <= 2.0 && resolution >= 0.0 && resolution <= 1.5)) return;
        Spectrum morphed = morphPeResponse(mcCounts, survival, resolution, data.binWidth, data.xMax);
        Comparison comparison;
        try {
            comparison = compareShape(data, morphed, low, high, 2);
        } catch (const std::runtime_error &error) {
            if (std::string(error.what()) == "Empty comparison window") return;
            throw;
        }
        if (comparison.chi2Ndf < best.comparison.chi2Ndf) {
            best.survival = survival;
            best.speResolution = resolution;
            best.morphed = std::move(morphed);
            best.comparison = comparison;
        }
    };

    const double coarseLow = std::max(0.01, seed - 0.20);
    const double coarseHigh = std::min(2.0, seed + 0.20);
    for (double p = coarseLow; p <= coarseHigh + 1e-12; p += 0.01) {
        for (double r = 0.0; r <= 1.20 + 1e-12; r += 0.10) consider(p, r);
    }
    const double pCenter = best.survival;
    const double rCenter = best.speResolution;
    for (double p = std::max(0.01, pCenter - 0.018);
         p <= std::min(2.0, pCenter + 0.018) + 1e-12; p += 0.002) {
        for (double r = std::max(0.0, rCenter - 0.18);
             r <= std::min(1.5, rCenter + 0.18) + 1e-12; r += 0.02) consider(p, r);
    }
    if (!std::isfinite(best.comparison.chi2Ndf)) {
        throw std::runtime_error("No response parameter had support in the Cs fit window");
    }
    return best;
}

double fitChannelSurvival(const Spectrum &data, const std::vector<double> &mcCounts,
                          double fixedResolution) {
    const double low = quantile(data, 0.20);
    const double high = quantile(data, 0.98);
    const double seed = std::clamp(quantile(data, 0.90) /
                                   std::max(1.0, integerQuantile(mcCounts, 0.90)),
                                   0.02, 1.80);
    double bestP = seed;
    double bestChi = std::numeric_limits<double>::infinity();
    auto consider = [&](double p) {
        if (!(p >= 0.01 && p <= 2.0)) return;
        Spectrum morphed = morphPeResponse(mcCounts, p, fixedResolution,
                                           data.binWidth, data.xMax);
        Comparison comparison;
        try {
            comparison = compareShape(data, morphed, low, high, 1);
        } catch (const std::runtime_error &error) {
            if (std::string(error.what()) == "Empty comparison window") return;
            throw;
        }
        if (comparison.chi2Ndf < bestChi) {
            bestChi = comparison.chi2Ndf;
            bestP = p;
        }
    };
    for (double p = std::max(0.01, seed - 0.20); p <= std::min(2.0, seed + 0.20) + 1e-12;
         p += 0.005) consider(p);
    const double center = bestP;
    for (double p = std::max(0.01, center - 0.012); p <= std::min(2.0, center + 0.012) + 1e-12;
         p += 0.001) consider(p);
    return bestP;
}

TH1D *makeRootHist(const Spectrum &spectrum, const std::string &name) {
    auto *hist = new TH1D(name.c_str(), "", spectrum.bins(), 0.0, spectrum.xMax);
    hist->SetDirectory(nullptr);
    for (int i = 0; i < spectrum.bins(); ++i) {
        hist->SetBinContent(i + 1, spectrum.value[i]);
        hist->SetBinError(i + 1, std::sqrt(std::max(0.0, spectrum.variance[i])));
    }
    return hist;
}

std::unique_ptr<TH1D> normalizedForWindow(const Spectrum &spectrum, const std::string &name,
                                         double low, double high) {
    std::unique_ptr<TH1D> hist(makeRootHist(spectrum, name));
    for (int bin = 1; bin <= hist->GetNbinsX(); ++bin) {
        if (hist->GetBinContent(bin) < 0.0) hist->SetBinContent(bin, 0.0);
    }
    const int first = std::max(1, hist->FindFixBin(low));
    const int last = std::min(hist->GetNbinsX(), hist->FindFixBin(std::nextafter(high, low)));
    const double integral = hist->Integral(first, last);
    if (integral > 0.0) hist->Scale(1.0 / integral);
    return hist;
}

void drawModelOverlay(const ModelResult &model, const DataSource &cs, const DataSource &co,
                      const fs::path &output) {
    gStyle->SetOptStat(0);
    TCanvas canvas(("overlay_" + safeName(model.grid.id)).c_str(), "", 1500, 650);
    canvas.Divide(2, 1, 0.005, 0.005);
    const std::array<const DataSource *, 2> data{&cs, &co};
    const std::array<const Spectrum *, 2> predictions{&model.csFit.morphed, &model.coPrediction};
    const std::array<const Comparison *, 2> comparisons{&model.csFit.comparison, &model.coComparison};
    for (int source = 0; source < 2; ++source) {
        canvas.cd(source + 1);
        gPad->SetLeftMargin(0.13);
        gPad->SetBottomMargin(0.13);
        auto dataHist = normalizedForWindow(data[source]->signal[0],
                                             model.grid.id + "_data_" + std::to_string(source),
                                             data[source]->fitLow, data[source]->fitHigh);
        auto mcHist = normalizedForWindow(*predictions[source],
                                           model.grid.id + "_mc_" + std::to_string(source),
                                           data[source]->fitLow, data[source]->fitHigh);
        dataHist->SetLineColor(kBlack);
        dataHist->SetMarkerColor(kBlack);
        dataHist->SetMarkerStyle(20);
        dataHist->SetMarkerSize(0.55);
        mcHist->SetLineColor(kRed + 1);
        mcHist->SetLineWidth(3);
        const double maximum = std::max(dataHist->GetMaximum(), mcHist->GetMaximum());
        dataHist->SetMaximum(1.30 * maximum);
        dataHist->GetXaxis()->SetRangeUser(0.0, 1.10 * data[source]->fitHigh);
        dataHist->GetXaxis()->SetTitle("Total nominal NPE");
        dataHist->GetYaxis()->SetTitle("Window-normalized events / bin");
        dataHist->SetTitle("");
        dataHist->DrawCopy("E1");
        mcHist->DrawCopy("HIST SAME");
        TLine lowLine(data[source]->fitLow, 0.0, data[source]->fitLow, 0.9 * maximum);
        TLine highLine(data[source]->fitHigh, 0.0, data[source]->fitHigh, 0.9 * maximum);
        lowLine.SetLineStyle(2);
        highLine.SetLineStyle(2);
        lowLine.SetLineColor(kGray + 2);
        highLine.SetLineColor(kGray + 2);
        lowLine.DrawClone();
        highLine.DrawClone();
        TLegend legend(0.45, 0.65, 0.93, 0.88);
        legend.SetBorderSize(0);
        legend.SetFillStyle(0);
        legend.SetTextSize(0.027);
        legend.AddEntry(dataHist.get(), "TTT-scaled BG-subtracted data", "lep");
        legend.AddEntry(mcHist.get(), "Response-morphed MC", "l");
        legend.DrawClone();
        TLatex text;
        text.SetNDC();
        text.SetTextSize(0.036);
        text.DrawLatex(0.14, 0.94, (data[source]->label + ": " + model.grid.id).c_str());
        text.SetTextSize(0.027);
        text.DrawLatex(0.51, 0.58,
                       Form("s = %.3f, r_{SPE} = %.2f", model.csFit.survival,
                            model.csFit.speResolution));
        text.DrawLatex(0.51, 0.535,
                       Form("#chi^{2}/ndf = %.2f, JS = %.4f",
                            comparisons[source]->chi2Ndf,
                            comparisons[source]->jsDivergence));
        text.DrawLatex(0.51, 0.49, source == 0 ? "Cs: calibration" : "Co: frozen blind validation");
    }
    const std::string stem = "model_" + safeName(model.grid.id) + "_overlay";
    canvas.SaveAs((output / (stem + ".png")).c_str());
    canvas.SaveAs((output / (stem + ".pdf")).c_str());
}

void writeSpectrum(TDirectory *directory, const Spectrum &spectrum, const std::string &name) {
    directory->cd();
    std::unique_ptr<TH1D> hist(makeRootHist(spectrum, name));
    hist->Write();
}

void writeRootDiagnostics(const fs::path &path, const DataSource &cs, const DataSource &co,
                          const std::vector<ModelResult> &results) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "RECREATE"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot create " + path.string());
    TDirectory *dataDir = file->mkdir("data");
    writeSpectrum(dataDir, cs.signal[0], "Cs137_bg_subtracted_signed_total");
    writeSpectrum(dataDir, cs.signal[1], "Cs137_bg_subtracted_signed_ch0");
    writeSpectrum(dataDir, cs.signal[2], "Cs137_bg_subtracted_signed_ch1");
    writeSpectrum(dataDir, co.signal[0], "Co60_bg_subtracted_signed_total");
    writeSpectrum(dataDir, co.signal[1], "Co60_bg_subtracted_signed_ch0");
    writeSpectrum(dataDir, co.signal[2], "Co60_bg_subtracted_signed_ch1");
    for (const auto &result : results) {
        TDirectory *directory = file->mkdir(("model_" + safeName(result.grid.id)).c_str());
        writeSpectrum(directory, result.csFit.morphed, "Cs137_response_morphed_total");
        writeSpectrum(directory, result.coPrediction, "Co60_frozen_prediction_total");
        writeSpectrum(directory, result.coChannelPrediction[0], "Co60_frozen_prediction_pmt0");
        writeSpectrum(directory, result.coChannelPrediction[1], "Co60_frozen_prediction_pmt1");
    }
    file->Write();
}

void writeTsv(const fs::path &path, const std::vector<ModelResult> &results,
              const DataSource &cs, const DataSource &co) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "rank\tmodel_id\tdescription\tcs_response_factor_s\tcs_spe_resolution_r"
        << "\tcs_chi2_ndf\tcs_js\tcs_ks\tco_chi2_ndf\tco_js\tco_ks"
        << "\tcs_data_p90\tcs_mc_raw_p90\tco_data_p90\tco_mc_raw_p90"
        << "\tcs_mc_raw_p90_bootstrap_se\tcs_mc_raw_p90_bootstrap_low95"
        << "\tcs_mc_raw_p90_bootstrap_high95\tco_mc_raw_p90_bootstrap_se"
        << "\traw_cs_p90_response_ratio\traw_cs_p90_response_ratio_low95"
        << "\traw_cs_p90_response_ratio_high95"
        << "\tco_predicted_p90\tco_p90_fractional_residual\tabsolute_log_penalty"
        << "\tabsolute_response_pass\tco_q50_fractional_residual"
        << "\tco_q75_fractional_residual\tco_quantile_transfer_rms"
        << "\tcs_ch0_response_factor\tcs_ch1_response_factor"
        << "\tdata_cs_ch1_over_ch0_p90\tdata_co_ch1_over_ch0_p90"
        << "\tmc_cs_pmt1_over_pmt0_raw_p90\tmc_co_pmt1_over_pmt0_raw_p90"
        << "\tco_ch0_p90_fractional_residual"
        << "\tco_ch1_p90_fractional_residual\n";
    out << std::setprecision(12);
    for (const auto &result : results) {
        out << result.rank << '\t' << result.grid.id << '\t' << result.grid.description << '\t'
            << result.csFit.survival << '\t' << result.csFit.speResolution << '\t'
            << result.csFit.comparison.chi2Ndf << '\t'
            << result.csFit.comparison.jsDivergence << '\t'
            << result.csFit.comparison.ksDistance << '\t'
            << result.coComparison.chi2Ndf << '\t' << result.coComparison.jsDivergence << '\t'
            << result.coComparison.ksDistance << '\t' << cs.p90[0] << '\t'
            << result.csMc.p90[0] << '\t' << co.p90[0] << '\t' << result.coMc.p90[0] << '\t'
            << result.csMc.totalP90BootstrapSe << '\t'
            << result.csMc.totalP90BootstrapLow95 << '\t'
            << result.csMc.totalP90BootstrapHigh95 << '\t'
            << result.coMc.totalP90BootstrapSe << '\t'
            << result.rawCsP90ResponseRatio << '\t'
            << result.rawCsP90ResponseRatioLow95 << '\t'
            << result.rawCsP90ResponseRatioHigh95 << '\t'
            << result.coPredictedP90 << '\t' << result.coP90Residual << '\t'
            << result.absoluteLogPenalty << '\t' << (result.absoluteResponsePass ? 1 : 0) << '\t'
            << result.coQuantileResiduals[0] << '\t' << result.coQuantileResiduals[1] << '\t'
            << result.coQuantileTransferRms << '\t' << result.channelSurvival[0] << '\t'
            << result.channelSurvival[1] << '\t' << cs.p90[2] / cs.p90[1] << '\t'
            << co.p90[2] / co.p90[1] << '\t'
            << result.csMc.p90[2] / result.csMc.p90[1] << '\t'
            << result.coMc.p90[2] / result.coMc.p90[1] << '\t'
            << result.coChannelP90Residual[0] << '\t' << result.coChannelP90Residual[1] << '\n';
    }
}

void writeComparisonJson(std::ostream &out, const Comparison &comparison, int indent) {
    const std::string pad(indent, ' ');
    out << "{\n" << pad << "  \"amplitude_nuisance\": " << comparison.amplitude << ",\n"
        << pad << "  \"chi2\": " << comparison.chi2 << ",\n"
        << pad << "  \"ndf\": " << comparison.ndf << ",\n"
        << pad << "  \"chi2_ndf\": " << comparison.chi2Ndf << ",\n"
        << pad << "  \"jensen_shannon_divergence_nats\": " << comparison.jsDivergence << ",\n"
        << pad << "  \"ks_cdf_distance\": " << comparison.ksDistance << "\n"
        << pad << "}";
}

void writeJson(const fs::path &path, const Options &options, const DataSource &cs,
               const DataSource &co, const std::vector<ModelResult> &results) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << std::setprecision(12);
    out << "{\n  \"schema_version\": 1,\n  \"method\": {\n"
        << "    \"npe_per_charge_unit\": " << options.npePerChargeUnit << ",\n"
        << "    \"bin_width_nominal_npe\": " << options.binWidth << ",\n"
        << "    \"fit_quantiles\": [" << options.fitQlo << ", " << options.fitQhi << "],\n"
        << "    \"response_morph\": \"for s<=1, K|N~Binomial(N,s); for s>1, K=N+Poisson((s-1)N); followed by Gaussian SPE-charge smearing sigma=r*sqrt(K) nominal NPE\",\n"
        << "    \"calibration_validation\": \"fit response factor s and SPE width r on Cs137 only; freeze both for Co60\",\n"
        << "    \"shape_statistic\": \"background-subtracted binned chi-square with source+scaled-background variance and transformed finite-MC sumw2; independent amplitude nuisance per source\",\n"
        << "    \"raw_mc_p90_uncertainty\": \"500-replicate deterministic Poisson bootstrap of the selected nonzero-PE integer histogram; interval is percentile 95 percent\",\n"
        << "    \"absolute_response_tolerance_fraction\": " << options.absoluteRatioTolerance << ",\n"
        << "    \"ranking\": \"absolute-response pass first; then ascending Co60 q50/q75/q90 fractional-residual RMS, JS, and KS; failing points sort by abs(ln s) first\"\n"
        << "  },\n  \"data\": {\n";
    auto writeData = [&](const DataSource &source, const std::string &name, bool comma) {
        out << "    \"" << name << "\": {\n"
            << "      \"source_path\": \"" << jsonEscape(source.source.path.string()) << "\",\n"
            << "      \"background_path\": \"" << jsonEscape(source.background.path.string()) << "\",\n"
            << "      \"source_entries\": " << source.source.entries << ",\n"
            << "      \"background_entries\": " << source.background.entries << ",\n"
            << "      \"source_duration_seconds\": " << source.source.durationSeconds << ",\n"
            << "      \"background_duration_seconds\": " << source.background.durationSeconds << ",\n"
            << "      \"background_scale\": " << source.backgroundScale << ",\n"
            << "      \"fit_window_nominal_npe\": [" << source.fitLow << ", " << source.fitHigh << "],\n"
            << "      \"total_quantiles_q10_q20_q50_q75_q90_q95_q98\": [";
        for (std::size_t i = 0; i < source.totalQuantiles.size(); ++i) {
            if (i) out << ", ";
            out << source.totalQuantiles[i];
        }
        out << "],\n      \"p90_total_ch0_ch1\": [" << source.p90[0] << ", "
            << source.p90[1] << ", " << source.p90[2] << "]\n    }" << (comma ? "," : "") << "\n";
    };
    writeData(cs, "Cs137", true);
    writeData(co, "Co60", false);
    out << "  },\n  \"models\": [\n";
    for (std::size_t index = 0; index < results.size(); ++index) {
        const auto &result = results[index];
        out << "    {\n      \"rank\": " << result.rank << ",\n"
            << "      \"model_id\": \"" << jsonEscape(result.grid.id) << "\",\n"
            << "      \"description\": \"" << jsonEscape(result.grid.description) << "\",\n"
            << "      \"cs137_root\": \"" << jsonEscape(result.csMc.path.string()) << "\",\n"
            << "      \"co60_root\": \"" << jsonEscape(result.coMc.path.string()) << "\",\n"
            << "      \"metadata\": {";
        bool first = true;
        for (const auto &[key, value] : result.grid.metadata) {
            if (!first) out << ", ";
            first = false;
            out << "\"" << jsonEscape(key) << "\": \"" << jsonEscape(value) << "\"";
        }
        out << "},\n      \"mc_entries_generated_nonzero_cs_co\": ["
            << result.csMc.generated << ", " << result.csMc.nonzero << ", "
            << result.coMc.generated << ", " << result.coMc.nonzero << "],\n"
            << "      \"cs_calibration\": {\n"
            << "        \"effective_pe_response_factor\": " << result.csFit.survival << ",\n"
            << "        \"absolute_response_pass\": "
            << (result.absoluteResponsePass ? "true" : "false") << ",\n"
            << "        \"spe_charge_resolution_relative\": " << result.csFit.speResolution << ",\n"
            << "        \"raw_data_mc_p90\": [" << cs.p90[0] << ", " << result.csMc.p90[0] << "],\n"
            << "        \"raw_mc_p90_bootstrap_se_low95_high95\": ["
            << result.csMc.totalP90BootstrapSe << ", "
            << result.csMc.totalP90BootstrapLow95 << ", "
            << result.csMc.totalP90BootstrapHigh95 << "],\n"
            << "        \"raw_p90_response_ratio_data_over_mc\": "
            << result.rawCsP90ResponseRatio << ",\n"
            << "        \"raw_p90_response_ratio_low95_high95\": ["
            << result.rawCsP90ResponseRatioLow95 << ", "
            << result.rawCsP90ResponseRatioHigh95 << "],\n"
            << "        \"shape\": ";
        writeComparisonJson(out, result.csFit.comparison, 8);
        out << "\n      },\n      \"co_frozen_validation\": {\n"
            << "        \"raw_data_mc_p90\": [" << co.p90[0] << ", " << result.coMc.p90[0] << "],\n"
            << "        \"raw_mc_p90_bootstrap_se_low95_high95\": ["
            << result.coMc.totalP90BootstrapSe << ", "
            << result.coMc.totalP90BootstrapLow95 << ", "
            << result.coMc.totalP90BootstrapHigh95 << "],\n"
            << "        \"predicted_p90_nominal_npe\": " << result.coPredictedP90 << ",\n"
            << "        \"p90_fractional_residual_prediction_minus_data_over_data\": "
            << result.coP90Residual << ",\n        \"shape\": ";
        writeComparisonJson(out, result.coComparison, 8);
        out << ",\n        \"predicted_quantiles_q50_q75_q90\": ["
            << result.coPredictedQuantiles[0] << ", " << result.coPredictedQuantiles[1] << ", "
            << result.coPredictedQuantiles[2] << "],\n"
            << "        \"fractional_residuals_q50_q75_q90\": ["
            << result.coQuantileResiduals[0] << ", " << result.coQuantileResiduals[1] << ", "
            << result.coQuantileResiduals[2] << "],\n"
            << "        \"quantile_transfer_rms\": " << result.coQuantileTransferRms
            << "\n      },\n      \"channel_diagnostic\": {\n"
            << "        \"cs_fitted_response_factor_ch0_ch1\": [" << result.channelSurvival[0]
            << ", " << result.channelSurvival[1] << "],\n"
            << "        \"measured_p90_ch1_over_ch0_cs_co\": ["
            << cs.p90[2] / cs.p90[1] << ", " << co.p90[2] / co.p90[1] << "],\n"
            << "        \"raw_mc_p90_pmt1_over_pmt0_cs_co\": ["
            << result.csMc.p90[2] / result.csMc.p90[1] << ", "
            << result.coMc.p90[2] / result.coMc.p90[1] << "],\n"
            << "        \"co_p90_fractional_residual_ch0_ch1\": ["
            << result.coChannelP90Residual[0] << ", " << result.coChannelP90Residual[1] << "]\n"
            << "      },\n      \"absolute_response_log_penalty_abs_ln_p\": "
            << result.absoluteLogPenalty << "\n    }" << (index + 1 == results.size() ? "" : ",") << "\n";
    }
    out << "  ],\n  \"cautions\": [\n"
        << "    \"The fitted s is an effective response-factor diagnostic, not a unique measurement of PTFE reflectivity, Gd-LS light yield, attenuation, PMT QE, or collection efficiency.\",\n"
        << "    \"The q20-q98 fit removes the low-NPE trigger-turn-on region but cannot validate the electronics trigger model.\",\n"
        << "    \"Chi-square includes finite template statistics but not correlated optical-model systematics; JS and KS are supplied as scale-free ranking metrics.\",\n"
        << "    \"CH0/CH1 to physical PMT0/PMT1 mapping is not established; channel fits are diagnostics only.\"\n"
        << "  ]\n}\n";
}

void drawRanking(const std::vector<ModelResult> &results, const fs::path &output) {
    const int count = static_cast<int>(results.size());
    TCanvas canvas("systematics_ranking", "", 1500, 560);
    canvas.Divide(3, 1, 0.004, 0.004);
    std::vector<double> x(count), p(count), js(count), residual(count);
    for (int i = 0; i < count; ++i) {
        x[i] = i + 1;
        p[i] = results[i].csFit.survival;
        js[i] = results[i].coComparison.jsDivergence;
        residual[i] = 100.0 * results[i].coP90Residual;
    }
    const std::array<std::pair<std::vector<double> *, const char *>, 3> panels{{
        {&p, "Cs-fitted PE response factor s"},
        {&js, "Co validation JS divergence [nat]"},
        {&residual, "Co P90 residual [%]"}
    }};
    for (int panel = 0; panel < 3; ++panel) {
        canvas.cd(panel + 1);
        gPad->SetLeftMargin(0.16);
        gPad->SetBottomMargin(0.18);
        TGraph graph(count, x.data(), panels[panel].first->data());
        graph.SetMarkerStyle(20);
        graph.SetMarkerSize(1.2);
        graph.SetLineWidth(2);
        graph.SetTitle("");
        graph.GetXaxis()->SetTitle("Phase-2 screening rank");
        graph.GetYaxis()->SetTitle(panels[panel].second);
        graph.GetXaxis()->SetLimits(0.5, count + 0.5);
        graph.DrawClone("APL");
        TLatex label;
        label.SetTextAlign(22);
        label.SetTextSize(0.025);
        for (int i = 0; i < count; ++i) {
            label.DrawLatex(x[i], panels[panel].first->at(i), results[i].grid.id.c_str());
        }
    }
    canvas.SaveAs((output / "systematics_ranking.png").c_str());
    canvas.SaveAs((output / "systematics_ranking.pdf").c_str());
}

void writeSummary(const fs::path &path, const Options &options, const DataSource &cs,
                  const DataSource &co, const std::vector<ModelResult> &results) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "# Data/MC optical-systematics result\n\n"
        << "The fit excludes the lowest 20% of the background-subtracted spectrum and the"
        << " uppermost 2%. Cs-137 calibrates an effective PE response factor `s` and SPE charge"
        << " width `r`; those values are frozen before Co-60 validation. No source rate is"
        << " fitted or compared.\n\n"
        << "- Cs fit window: " << std::fixed << std::setprecision(2) << cs.fitLow << "--"
        << cs.fitHigh << " nominal NPE\n"
        << "- Co validation window: " << co.fitLow << "--" << co.fitHigh << " nominal NPE\n"
        << "- Bin width: " << options.binWidth << " nominal NPE\n"
        << "- Ranking: absolute-response band first, then frozen-Co quantile RMS, JS, and KS\n\n"
        << "| Rank | Model | Abs pass | Cs s | Raw Cs P90 ratio [95%] | SPE r | Cs chi2/ndf | Co chi2/ndf | Co JS | Co quantile RMS | Co P90 residual | |ln s| |\n"
        << "|---:|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n";
    for (const auto &result : results) {
        out << "| " << result.rank << " | " << result.grid.id << " | "
            << (result.absoluteResponsePass ? "yes" : "no") << " | "
            << std::setprecision(3) << result.csFit.survival << " | "
            << result.rawCsP90ResponseRatio << " [" << result.rawCsP90ResponseRatioLow95
            << ", " << result.rawCsP90ResponseRatioHigh95 << "] | "
            << result.csFit.speResolution << " | " << std::setprecision(2)
            << result.csFit.comparison.chi2Ndf << " | " << result.coComparison.chi2Ndf
            << " | " << std::setprecision(4) << result.coComparison.jsDivergence << " | "
            << result.coQuantileTransferRms << " | "
            << std::showpos << std::setprecision(2) << 100.0 * result.coP90Residual << "%"
            << std::noshowpos << " | " << std::setprecision(3) << result.absoluteLogPenalty
            << " |\n";
    }
    out << "\n`s=1` means the MC absolute PE response needs no global correction. `s<1` means"
        << " the model is too bright and `s>1` means it is too dim, but this does not identify"
        << " which optical input caused the difference. The default pilot absolute-response"
        << " band requires both |s-1| and |data/MC raw Cs P90-1| <= "
        << options.absoluteRatioTolerance << ". The raw MC P90 interval is a deterministic"
        << " 500-replicate Poisson bootstrap. Within that band the"
        << " frozen-Co q50/q75/q90 transfer is ranked before JS and KS.\n\n"
        << "Channel-specific Cs fits and Co predictions are in `metrics.tsv`/`metrics.json`."
        << " They diagnose the measured CH1/CH0 imbalance; they are not used to rank models"
        << " because the physical channel-to-PMT mapping is unavailable.\n";
}

int run(const Options &inputOptions) {
    Options options = inputOptions;
    options.grid = existingAbsolute(options.grid);
    options.csData = existingAbsolute(options.csData);
    options.coData = existingAbsolute(options.coData);
    options.background = existingAbsolute(options.background);
    options.output = fs::absolute(options.output);
    fs::create_directories(options.output);

    const auto grid = readGrid(options.grid);
    std::cout << "Reading measured Cs-137 and background..." << std::endl;
    const DataSource cs = buildDataSource("Cs-137", options.csData, options.background,
                                          options.binWidth, options.csXmax,
                                          options.npePerChargeUnit, options.fitQlo,
                                          options.fitQhi);
    std::cout << "Reading measured Co-60 and background..." << std::endl;
    const DataSource co = buildDataSource("Co-60", options.coData, options.background,
                                          options.binWidth, options.coXmax,
                                          options.npePerChargeUnit, options.fitQlo,
                                          options.fitQhi);

    std::vector<ModelResult> results;
    for (const auto &row : grid) {
        std::cout << "Fitting model " << row.id << "..." << std::endl;
        ModelResult result;
        result.grid = row;
        result.csMc = readMcSource(row.csPath);
        result.coMc = readMcSource(row.coPath);
        result.csFit = fitCsResponse(cs.signal[0], result.csMc.integerCounts[0],
                                     cs.fitLow, cs.fitHigh);
        result.coPrediction = morphPeResponse(result.coMc.integerCounts[0],
                                              result.csFit.survival,
                                              result.csFit.speResolution,
                                              co.signal[0].binWidth,
                                              co.signal[0].xMax);
        result.coComparison = compareShape(co.signal[0], result.coPrediction,
                                           co.fitLow, co.fitHigh, 0);
        const std::array<double, 3> transferProbabilities{0.50, 0.75, 0.90};
        double residualSquareSum = 0.0;
        for (std::size_t quantileIndex = 0; quantileIndex < transferProbabilities.size();
             ++quantileIndex) {
            const double dataQuantile = quantile(co.signal[0], transferProbabilities[quantileIndex]);
            result.coPredictedQuantiles[quantileIndex] =
                quantile(result.coPrediction, transferProbabilities[quantileIndex]);
            result.coQuantileResiduals[quantileIndex] =
                (result.coPredictedQuantiles[quantileIndex] - dataQuantile) / dataQuantile;
            residualSquareSum += result.coQuantileResiduals[quantileIndex] *
                                 result.coQuantileResiduals[quantileIndex];
        }
        result.coQuantileTransferRms = std::sqrt(residualSquareSum / 3.0);
        result.coPredictedP90 = result.coPredictedQuantiles[2];
        result.coP90Residual = result.coQuantileResiduals[2];
        result.absoluteLogPenalty = std::abs(std::log(result.csFit.survival));
        result.rawCsP90ResponseRatio = cs.p90[0] / result.csMc.p90[0];
        result.rawCsP90ResponseRatioLow95 =
            cs.p90[0] / result.csMc.totalP90BootstrapHigh95;
        result.rawCsP90ResponseRatioHigh95 =
            cs.p90[0] / result.csMc.totalP90BootstrapLow95;
        result.absoluteResponsePass =
            std::abs(result.csFit.survival - 1.0) <= options.absoluteRatioTolerance &&
            std::abs(result.rawCsP90ResponseRatio - 1.0) <= options.absoluteRatioTolerance;
        for (int channel = 0; channel < 2; ++channel) {
            result.channelSurvival[channel] = fitChannelSurvival(
                cs.signal[channel + 1], result.csMc.integerCounts[channel + 1],
                result.csFit.speResolution);
            result.coChannelPrediction[channel] = morphPeResponse(
                result.coMc.integerCounts[channel + 1], result.channelSurvival[channel],
                result.csFit.speResolution, co.signal[channel + 1].binWidth,
                co.signal[channel + 1].xMax);
            const double channelLow = quantile(co.signal[channel + 1], options.fitQlo);
            const double channelHigh = quantile(co.signal[channel + 1], options.fitQhi);
            result.coChannelComparison[channel] = compareShape(
                co.signal[channel + 1], result.coChannelPrediction[channel], channelLow,
                channelHigh, 0);
            result.coChannelPredictedP90[channel] = quantile(result.coChannelPrediction[channel], 0.90);
            result.coChannelP90Residual[channel] =
                (result.coChannelPredictedP90[channel] - co.p90[channel + 1]) /
                co.p90[channel + 1];
        }
        results.push_back(std::move(result));
    }

    std::sort(results.begin(), results.end(), [](const ModelResult &left, const ModelResult &right) {
        if (left.absoluteResponsePass != right.absoluteResponsePass) {
            return left.absoluteResponsePass > right.absoluteResponsePass;
        }
        if (!left.absoluteResponsePass &&
            left.absoluteLogPenalty != right.absoluteLogPenalty) {
            return left.absoluteLogPenalty < right.absoluteLogPenalty;
        }
        if (left.coQuantileTransferRms != right.coQuantileTransferRms) {
            return left.coQuantileTransferRms < right.coQuantileTransferRms;
        }
        if (left.coComparison.jsDivergence != right.coComparison.jsDivergence) {
            return left.coComparison.jsDivergence < right.coComparison.jsDivergence;
        }
        return left.coComparison.ksDistance < right.coComparison.ksDistance;
    });
    for (std::size_t i = 0; i < results.size(); ++i) results[i].rank = static_cast<int>(i + 1);

    writeTsv(options.output / "metrics.tsv", results, cs, co);
    writeJson(options.output / "metrics.json", options, cs, co, results);
    writeSummary(options.output / "RESULTS.md", options, cs, co, results);
    writeRootDiagnostics(options.output / "diagnostics.root", cs, co, results);
    for (const auto &result : results) drawModelOverlay(result, cs, co, options.output);
    drawRanking(results, options.output);
    std::cout << "Wrote systematic comparison to " << options.output << std::endl;
    return 0;
}

} // namespace md_systematics

int main(int argc, char **argv) {
    try {
        return md_systematics::run(md_systematics::parseOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
