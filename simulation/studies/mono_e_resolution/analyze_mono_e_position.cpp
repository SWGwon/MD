#include <TBranch.h>
#include <TFile.h>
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
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr std::array<double, 3> kPositionsMm{-400.0, 0.0, 400.0};
constexpr double kPseudoCount = 0.5;
constexpr double kQ16 = 0.15865;
constexpr double kQ84 = 0.84135;

struct Options {
    fs::path calibrationSpecs;
    fs::path validationSpecs;
    fs::path output;
    int bootstrapReplicates = 500;
    std::uint64_t bootstrapSeed = 2026082201ULL;
    bool selfTest = false;
};

struct InputSpec {
    double xMm = 0.0;
    fs::path rootPath;
};

struct NpeBin {
    int npe0 = 0;
    int npe1 = 0;
    long long count = 0;
    double u = 0.0;
};

struct Sample {
    InputSpec input;
    long long generatedEntries = 0;
    long long detectedEntries = 0;
    long long zeroTotalEntries = 0;
    long long zeroPmt0DetectedEntries = 0;
    long long zeroPmt1DetectedEntries = 0;
    std::vector<NpeBin> bins;
};

using Counts = std::vector<long long>;

struct Calibration {
    double interceptMm = 0.0;
    double slopeMmPerU = 0.0;
    std::array<double, 3> meanU{};
    std::array<double, 3> centroidResidualMm{};
    bool strictlyMonotonic = false;
};

struct PositionMetrics {
    double xTrueMm = 0.0;
    long long detectedEntries = 0;
    double meanXhatMm = 0.0;
    double medianXhatMm = 0.0;
    double biasMm = 0.0;
    double rmsSpreadMm = 0.0;
    double rmseMm = 0.0;
    double q16XhatMm = 0.0;
    double q84XhatMm = 0.0;
    double central68HalfWidthMm = 0.0;
};

struct MetricInterval {
    double nominal = 0.0;
    double bootstrapMean = 0.0;
    double bootstrapStandardError = 0.0;
    double low68 = 0.0;
    double high68 = 0.0;
    double low95 = 0.0;
    double high95 = 0.0;
};

struct MetricSeries {
    std::vector<double> bias;
    std::vector<double> rmsSpread;
    std::vector<double> rmse;
    std::vector<double> central68;
};

struct BootstrapSummary {
    int requested = 0;
    int successful = 0;
    std::uint64_t seed = 0;
    std::vector<double> intercept;
    std::vector<double> slope;
    std::array<MetricSeries, 3> positions;
};

fs::path requireFile(const fs::path &input) {
    const fs::path path = fs::weakly_canonical(input);
    if (!fs::is_regular_file(path) || fs::file_size(path) == 0) {
        throw std::runtime_error("missing or empty input: " + path.string());
    }
    return path;
}

double parseDouble(const std::string &text, const std::string &label) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("invalid " + label + ": " + text);
    }
    return value;
}

long long parseInteger(const std::string &text, const std::string &label) {
    std::size_t used = 0;
    const long long value = std::stoll(text, &used);
    if (used != text.size()) {
        throw std::runtime_error("invalid " + label + ": " + text);
    }
    return value;
}

Options parseOptions(int argc, char **argv) {
    Options result;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--self-test") {
            result.selfTest = true;
            continue;
        }
        if (index + 1 >= argc) {
            throw std::runtime_error("missing value after " + argument);
        }
        const std::string value = argv[++index];
        if (argument == "--calibration-specs") result.calibrationSpecs = value;
        else if (argument == "--validation-specs") result.validationSpecs = value;
        else if (argument == "--output") result.output = value;
        else if (argument == "--bootstrap-replicates") {
            result.bootstrapReplicates = static_cast<int>(parseInteger(value, argument));
        } else if (argument == "--bootstrap-seed") {
            const long long parsed = parseInteger(value, argument);
            if (parsed < 0) throw std::runtime_error("bootstrap seed must be non-negative");
            result.bootstrapSeed = static_cast<std::uint64_t>(parsed);
        } else {
            throw std::runtime_error("unknown argument: " + argument);
        }
    }
    if (result.selfTest) return result;
    if (result.calibrationSpecs.empty() || result.validationSpecs.empty() ||
        result.output.empty()) {
        throw std::runtime_error(
            "--calibration-specs, --validation-specs, and --output are required");
    }
    if (result.bootstrapReplicates < 500) {
        throw std::runtime_error("production bootstrap requires at least 500 replicates");
    }
    return result;
}

std::vector<std::string> splitTabs(const std::string &line) {
    std::vector<std::string> fields;
    std::size_t start = 0;
    while (true) {
        const std::size_t position = line.find('\t', start);
        if (position == std::string::npos) {
            fields.push_back(line.substr(start));
            break;
        }
        fields.push_back(line.substr(start, position - start));
        start = position + 1;
    }
    return fields;
}

std::array<InputSpec, 3> readSpecs(const fs::path &input) {
    const fs::path path = requireFile(input);
    std::ifstream stream(path);
    std::map<double, fs::path> byPosition;
    std::string line;
    while (std::getline(stream, line)) {
        if (line.empty() || line.front() == '#') continue;
        const auto fields = splitTabs(line);
        if (fields.size() != 2) {
            throw std::runtime_error("spec row must contain x_mm and ROOT path");
        }
        const double x = parseDouble(fields[0], "x position");
        const fs::path root = requireFile(fields[1]);
        if (!byPosition.emplace(x, root).second) {
            throw std::runtime_error("duplicate x position in specs");
        }
    }
    std::array<InputSpec, 3> result{};
    for (std::size_t index = 0; index < kPositionsMm.size(); ++index) {
        const auto found = byPosition.find(kPositionsMm[index]);
        if (found == byPosition.end()) {
            throw std::runtime_error("specs must contain x=-400,0,+400 mm exactly");
        }
        result[index] = {found->first, found->second};
    }
    if (byPosition.size() != result.size()) {
        throw std::runtime_error("specs contain an unrecognized x position");
    }
    return result;
}

double asymmetryCoordinate(int npe0, int npe1) {
    if (npe0 < 0 || npe1 < 0) {
        throw std::runtime_error("negative per-PMT NPE");
    }
    return 0.5 * std::log((static_cast<double>(npe1) + kPseudoCount) /
                          (static_cast<double>(npe0) + kPseudoCount));
}

void requireBranch(TTree *tree, const char *name, const fs::path &path) {
    if (!tree->GetBranch(name)) {
        throw std::runtime_error("missing branch '" + std::string(name) + "' in " +
                                 path.string());
    }
}

Sample readSample(const InputSpec &spec) {
    std::unique_ptr<TFile> file(TFile::Open(spec.rootPath.c_str(), "READ"));
    if (!file || file->IsZombie()) {
        throw std::runtime_error("cannot open " + spec.rootPath.string());
    }
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + spec.rootPath.string());
    for (const char *branch : {"mcpecount", "mcPMTID", "mcPMTNPE"}) {
        requireBranch(tree, branch, spec.rootPath);
    }

    int totalNpe = 0;
    std::vector<int> *pmtIds = nullptr;
    std::vector<int> *pmtNpes = nullptr;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchStatus("mcPMTID", 1);
    tree->SetBranchStatus("mcPMTNPE", 1);
    tree->SetBranchAddress("mcpecount", &totalNpe);
    tree->SetBranchAddress("mcPMTID", &pmtIds);
    tree->SetBranchAddress("mcPMTNPE", &pmtNpes);

    Sample result;
    result.input = spec;
    result.generatedEntries = tree->GetEntries();
    std::map<std::pair<int, int>, long long> histogram;
    long long malformed = 0;
    long long unknownPmt = 0;
    long long negativeNpe = 0;
    long long negativeTotalNpe = 0;
    long long totalMismatch = 0;
    for (long long entry = 0; entry < result.generatedEntries; ++entry) {
        tree->GetEntry(entry);
        if (totalNpe < 0) {
            ++negativeTotalNpe;
            continue;
        }
        // RAT can leave both vector pointers null for a true zero-PE event.
        // A one-sided null or a null vector accompanying nonzero mcpecount is
        // malformed.  This mirrors the locked mono-energy analyzer contract.
        if (!pmtIds || !pmtNpes) {
            if (pmtIds != pmtNpes || totalNpe != 0) ++malformed;
            if (totalNpe == 0) ++result.zeroTotalEntries;
            continue;
        }
        if (pmtIds->size() != pmtNpes->size()) {
            ++malformed;
            continue;
        }
        int npe0 = 0;
        int npe1 = 0;
        for (std::size_t index = 0; index < pmtIds->size(); ++index) {
            const int npe = pmtNpes->at(index);
            if (npe < 0) {
                ++negativeNpe;
                continue;
            }
            if (pmtIds->at(index) == 0) npe0 += npe;
            else if (pmtIds->at(index) == 1) npe1 += npe;
            else ++unknownPmt;
        }
        if (npe0 + npe1 != totalNpe) ++totalMismatch;
        if (npe0 + npe1 == 0) {
            ++result.zeroTotalEntries;
            continue;
        }
        ++result.detectedEntries;
        if (npe0 == 0) ++result.zeroPmt0DetectedEntries;
        if (npe1 == 0) ++result.zeroPmt1DetectedEntries;
        ++histogram[{npe0, npe1}];
    }
    if (malformed || unknownPmt || negativeNpe || negativeTotalNpe || totalMismatch) {
        std::ostringstream message;
        message << "PMT-vector QA failed for " << spec.rootPath
                << ": malformed=" << malformed << ", unknown=" << unknownPmt
                << ", negative_per_pmt=" << negativeNpe
                << ", negative_total=" << negativeTotalNpe
                << ", total_mismatch=" << totalMismatch;
        throw std::runtime_error(message.str());
    }
    if (result.generatedEntries < 100000 || result.detectedEntries == 0 ||
        result.detectedEntries + result.zeroTotalEntries != result.generatedEntries) {
        throw std::runtime_error("invalid event accounting or fewer than 100000 events in " +
                                 spec.rootPath.string());
    }
    for (const auto &[pair, count] : histogram) {
        result.bins.push_back(
            {pair.first, pair.second, count, asymmetryCoordinate(pair.first, pair.second)});
    }
    return result;
}

Counts nominalCounts(const Sample &sample) {
    Counts result;
    result.reserve(sample.bins.size());
    for (const auto &bin : sample.bins) result.push_back(bin.count);
    return result;
}

long long totalCount(const Counts &counts) {
    return std::accumulate(counts.begin(), counts.end(), 0LL);
}

double weightedMeanU(const Sample &sample, const Counts &counts) {
    if (sample.bins.size() != counts.size()) {
        throw std::runtime_error("sample/count size mismatch");
    }
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("empty detected sample");
    long double sum = 0.0L;
    for (std::size_t index = 0; index < counts.size(); ++index) {
        sum += static_cast<long double>(counts[index]) * sample.bins[index].u;
    }
    return static_cast<double>(sum / entries);
}

Calibration fitCalibration(const std::array<Sample, 3> &samples,
                           const std::array<Counts, 3> &counts) {
    Calibration result;
    for (std::size_t index = 0; index < samples.size(); ++index) {
        result.meanU[index] = weightedMeanU(samples[index], counts[index]);
    }
    result.strictlyMonotonic =
        ((result.meanU[0] < result.meanU[1] && result.meanU[1] < result.meanU[2]) ||
         (result.meanU[0] > result.meanU[1] && result.meanU[1] > result.meanU[2]));
    if (!result.strictlyMonotonic) {
        throw std::runtime_error("three calibration centroids are not strictly monotonic");
    }
    const double meanU =
        (result.meanU[0] + result.meanU[1] + result.meanU[2]) / 3.0;
    constexpr double meanX = 0.0;
    double numerator = 0.0;
    double denominator = 0.0;
    for (std::size_t index = 0; index < samples.size(); ++index) {
        numerator += (result.meanU[index] - meanU) * (kPositionsMm[index] - meanX);
        denominator += (result.meanU[index] - meanU) *
                       (result.meanU[index] - meanU);
    }
    if (!(denominator > 0.0)) throw std::runtime_error("zero calibration span");
    result.slopeMmPerU = numerator / denominator;
    result.interceptMm = meanX - result.slopeMmPerU * meanU;
    if (!std::isfinite(result.slopeMmPerU) ||
        std::abs(result.slopeMmPerU) < 1e-12) {
        throw std::runtime_error("invalid position calibration slope");
    }
    for (std::size_t index = 0; index < samples.size(); ++index) {
        result.centroidResidualMm[index] =
            result.interceptMm + result.slopeMmPerU * result.meanU[index] -
            kPositionsMm[index];
    }
    return result;
}

double weightedOrderStatistic(std::vector<std::pair<double, long long>> values,
                              long long index) {
    std::sort(values.begin(), values.end(), [](const auto &left, const auto &right) {
        return left.first < right.first;
    });
    long long cumulative = 0;
    for (const auto &[value, count] : values) {
        cumulative += count;
        if (index < cumulative) return value;
    }
    throw std::runtime_error("weighted order-statistic index out of range");
}

double weightedQuantile(const std::vector<std::pair<double, long long>> &values,
                        long long entries, double probability) {
    if (entries <= 0 || probability < 0.0 || probability > 1.0) {
        throw std::runtime_error("invalid weighted quantile request");
    }
    const double coordinate = probability * static_cast<double>(entries - 1);
    const long long low = static_cast<long long>(std::floor(coordinate));
    const long long high = static_cast<long long>(std::ceil(coordinate));
    const double fraction = coordinate - static_cast<double>(low);
    const double lowValue = weightedOrderStatistic(values, low);
    const double highValue = weightedOrderStatistic(values, high);
    return lowValue + fraction * (highValue - lowValue);
}

PositionMetrics calculateMetrics(const Sample &sample, const Counts &counts,
                                 const Calibration &calibration) {
    PositionMetrics result;
    result.xTrueMm = sample.input.xMm;
    result.detectedEntries = totalCount(counts);
    if (result.detectedEntries <= 0) throw std::runtime_error("empty validation sample");
    std::vector<std::pair<double, long long>> values;
    values.reserve(counts.size());
    long double sum = 0.0L;
    long double sumSquare = 0.0L;
    long double squaredError = 0.0L;
    for (std::size_t index = 0; index < counts.size(); ++index) {
        if (counts[index] <= 0) continue;
        const double xhat = calibration.interceptMm +
                            calibration.slopeMmPerU * sample.bins[index].u;
        values.emplace_back(xhat, counts[index]);
        sum += static_cast<long double>(counts[index]) * xhat;
        sumSquare += static_cast<long double>(counts[index]) * xhat * xhat;
        const long double error = xhat - sample.input.xMm;
        squaredError += static_cast<long double>(counts[index]) * error * error;
    }
    result.meanXhatMm = static_cast<double>(sum / result.detectedEntries);
    result.biasMm = result.meanXhatMm - sample.input.xMm;
    const double secondMoment = static_cast<double>(sumSquare / result.detectedEntries);
    result.rmsSpreadMm = std::sqrt(std::max(
        0.0, secondMoment - result.meanXhatMm * result.meanXhatMm));
    result.rmseMm = std::sqrt(static_cast<double>(squaredError / result.detectedEntries));
    result.medianXhatMm = weightedQuantile(values, result.detectedEntries, 0.5);
    result.q16XhatMm = weightedQuantile(values, result.detectedEntries, kQ16);
    result.q84XhatMm = weightedQuantile(values, result.detectedEntries, kQ84);
    result.central68HalfWidthMm = 0.5 * (result.q84XhatMm - result.q16XhatMm);
    return result;
}

Counts multinomialResample(const Counts &counts, std::mt19937_64 &generator) {
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("cannot resample an empty histogram");
    Counts result(counts.size(), 0);
    long long remainingDraws = entries;
    long long remainingPopulation = entries;
    for (std::size_t index = 0; index < counts.size(); ++index) {
        if (index + 1 == counts.size()) {
            result[index] = remainingDraws;
            break;
        }
        const long long population = counts[index];
        if (population < 0 || population > remainingPopulation) {
            throw std::runtime_error("invalid multinomial histogram");
        }
        if (population == 0 || remainingDraws == 0) {
            result[index] = 0;
        } else if (population == remainingPopulation) {
            result[index] = remainingDraws;
        } else {
            const double probability = static_cast<double>(population) /
                                       static_cast<double>(remainingPopulation);
            result[index] =
                std::binomial_distribution<long long>(remainingDraws, probability)(generator);
        }
        remainingDraws -= result[index];
        remainingPopulation -= population;
    }
    if (totalCount(result) != entries) {
        throw std::runtime_error("multinomial resample changed event count");
    }
    return result;
}

BootstrapSummary runBootstrap(const std::array<Sample, 3> &calibrationSamples,
                              const std::array<Sample, 3> &validationSamples,
                              int requested, std::uint64_t seed) {
    BootstrapSummary result;
    result.requested = requested;
    result.seed = seed;
    std::mt19937_64 generator(seed);
    for (int replicate = 0; replicate < requested; ++replicate) {
        try {
            std::array<Counts, 3> calibrationCounts;
            std::array<Counts, 3> validationCounts;
            for (std::size_t index = 0; index < 3; ++index) {
                calibrationCounts[index] =
                    multinomialResample(nominalCounts(calibrationSamples[index]), generator);
                validationCounts[index] =
                    multinomialResample(nominalCounts(validationSamples[index]), generator);
            }
            const Calibration calibration =
                fitCalibration(calibrationSamples, calibrationCounts);
            result.intercept.push_back(calibration.interceptMm);
            result.slope.push_back(calibration.slopeMmPerU);
            for (std::size_t index = 0; index < 3; ++index) {
                const PositionMetrics metrics = calculateMetrics(
                    validationSamples[index], validationCounts[index], calibration);
                result.positions[index].bias.push_back(metrics.biasMm);
                result.positions[index].rmsSpread.push_back(metrics.rmsSpreadMm);
                result.positions[index].rmse.push_back(metrics.rmseMm);
                result.positions[index].central68.push_back(
                    metrics.central68HalfWidthMm);
            }
            ++result.successful;
        } catch (const std::runtime_error &) {
            // Counted by the explicit convergence fraction gate in the output.
        }
    }
    return result;
}

double type7Quantile(std::vector<double> values, double probability) {
    if (values.empty()) throw std::runtime_error("empty bootstrap metric");
    std::sort(values.begin(), values.end());
    const double coordinate = probability * static_cast<double>(values.size() - 1);
    const std::size_t low = static_cast<std::size_t>(std::floor(coordinate));
    const std::size_t high = static_cast<std::size_t>(std::ceil(coordinate));
    const double fraction = coordinate - static_cast<double>(low);
    return values[low] + fraction * (values[high] - values[low]);
}

MetricInterval interval(const std::vector<double> &values, double nominal) {
    if (values.size() < 2) throw std::runtime_error("too few bootstrap values");
    MetricInterval result;
    result.nominal = nominal;
    const long double sum = std::accumulate(values.begin(), values.end(), 0.0L);
    result.bootstrapMean = static_cast<double>(sum / values.size());
    long double squareSum = 0.0L;
    for (const double value : values) {
        const long double offset = value - result.bootstrapMean;
        squareSum += offset * offset;
    }
    result.bootstrapStandardError =
        std::sqrt(static_cast<double>(squareSum / (values.size() - 1)));
    result.low68 = type7Quantile(values, kQ16);
    result.high68 = type7Quantile(values, kQ84);
    result.low95 = type7Quantile(values, 0.025);
    result.high95 = type7Quantile(values, 0.975);
    return result;
}

std::string jsonEscape(const std::string &value) {
    std::ostringstream output;
    for (const unsigned char character : value) {
        switch (character) {
            case '\\': output << "\\\\"; break;
            case '"': output << "\\\""; break;
            case '\n': output << "\\n"; break;
            case '\r': output << "\\r"; break;
            case '\t': output << "\\t"; break;
            default: output << character;
        }
    }
    return output.str();
}

void writeInterval(std::ostream &output, const MetricInterval &value,
                   const std::string &indent) {
    output << "{\n"
           << indent << "  \"nominal\": " << value.nominal << ",\n"
           << indent << "  \"bootstrap_mean\": " << value.bootstrapMean << ",\n"
           << indent << "  \"bootstrap_standard_error\": "
           << value.bootstrapStandardError << ",\n"
           << indent << "  \"central_68_interval\": [" << value.low68 << ", "
           << value.high68 << "],\n"
           << indent << "  \"central_95_interval\": [" << value.low95 << ", "
           << value.high95 << "]\n"
           << indent << "}";
}

void writeOutput(const Options &options,
                 const std::array<Sample, 3> &calibrationSamples,
                 const std::array<Sample, 3> &validationSamples,
                 const Calibration &calibration,
                 const std::array<PositionMetrics, 3> &validationMetrics,
                 const BootstrapSummary &bootstrap) {
    const double convergence = static_cast<double>(bootstrap.successful) /
                               static_cast<double>(bootstrap.requested);
    if (convergence < 0.99) {
        throw std::runtime_error("position bootstrap convergence fraction below 0.99");
    }
    std::ofstream output(options.output);
    if (!output) throw std::runtime_error("cannot write " + options.output.string());
    output << std::setprecision(15)
           << "{\n  \"schema_version\": 1,\n"
           << "  \"study\": \"conditional_three_point_mc_position_resolution\",\n"
           << "  \"contract\": {\n"
           << "    \"energy_kev\": 477.334,\n"
           << "    \"positions_mm\": [-400, 0, 400],\n"
           << "    \"pseudocount_pe_per_pmt\": 0.5,\n"
           << "    \"estimator\": \"u=0.5*ln((NPE_PMT1+0.5)/(NPE_PMT0+0.5)); xhat=intercept+slope*u\",\n"
           << "    \"calibration\": \"equal-weight least-squares line through the three seed1 mean-u centroids\",\n"
           << "    \"quoted_sample\": \"independent seed2 validation only\",\n"
           << "    \"zero_total_npe\": \"excluded as non-reconstructable and reported as inefficiency\",\n"
           << "    \"one_sided_zero_npe\": \"included through the fixed 0.5 pseudocount\",\n"
           << "    \"rms_spread_definition\": \"population standard deviation of xhat about mean(xhat)\",\n"
           << "    \"rmse_definition\": \"sqrt(mean((xhat-x_true)^2))\",\n"
           << "    \"central68_definition\": \"half-width between type-7 q15.865 and q84.135 of xhat\",\n"
           << "    \"response_scope\": \"intrinsic integer-photoelectron response; no fitted-a channel-noise split is applied\",\n"
           << "    \"interpretation\": \"three-point conditional MC resolution only; not a global or interpolation-validated detector position resolution\"\n"
           << "  },\n"
           << "  \"calibration_seed1\": {\n"
           << "    \"intercept_mm\": " << calibration.interceptMm << ",\n"
           << "    \"slope_mm_per_u\": " << calibration.slopeMmPerU << ",\n"
           << "    \"mean_u_by_x\": [" << calibration.meanU[0] << ", "
           << calibration.meanU[1] << ", " << calibration.meanU[2] << "],\n"
           << "    \"centroid_residual_mm_by_x\": ["
           << calibration.centroidResidualMm[0] << ", "
           << calibration.centroidResidualMm[1] << ", "
           << calibration.centroidResidualMm[2] << "],\n"
           << "    \"strictly_monotonic\": true,\n"
           << "    \"bootstrap_intercept_mm\": ";
    writeInterval(output, interval(bootstrap.intercept, calibration.interceptMm), "    ");
    output << ",\n    \"bootstrap_slope_mm_per_u\": ";
    writeInterval(output, interval(bootstrap.slope, calibration.slopeMmPerU), "    ");
    output << "\n  },\n"
           << "  \"bootstrap\": {\n"
           << "    \"method\": \"independent histogram-multinomial resampling of each of the three seed1 calibration and three seed2 validation samples; calibration is refit in every replicate\",\n"
           << "    \"conditioning\": \"detected events (total NPE > 0); detected sample size is held fixed within each input histogram\",\n"
           << "    \"requested_replicates\": " << bootstrap.requested << ",\n"
           << "    \"successful_replicates\": " << bootstrap.successful << ",\n"
           << "    \"convergence_fraction\": " << convergence << ",\n"
           << "    \"minimum_convergence_fraction\": 0.99,\n"
           << "    \"seed\": " << bootstrap.seed << "\n"
           << "  },\n"
           << "  \"samples\": {\n";
    const auto writeSamples = [&](const char *name, const std::array<Sample, 3> &samples,
                                  bool comma) {
        output << "    \"" << name << "\": [\n";
        for (std::size_t index = 0; index < samples.size(); ++index) {
            const Sample &sample = samples[index];
            output << "      {\"x_mm\": " << sample.input.xMm
                   << ", \"root_path\": \""
                   << jsonEscape(sample.input.rootPath.string())
                   << "\", \"generated_entries\": " << sample.generatedEntries
                   << ", \"detected_entries\": " << sample.detectedEntries
                   << ", \"zero_total_npe_entries\": " << sample.zeroTotalEntries
                   << ", \"zero_total_npe_fraction\": "
                   << static_cast<double>(sample.zeroTotalEntries) /
                          static_cast<double>(sample.generatedEntries)
                   << ", \"detected_fraction\": "
                   << static_cast<double>(sample.detectedEntries) /
                          static_cast<double>(sample.generatedEntries)
                   << ", \"zero_pmt0_detected_entries\": "
                   << sample.zeroPmt0DetectedEntries
                   << ", \"zero_pmt1_detected_entries\": "
                   << sample.zeroPmt1DetectedEntries << "}"
                   << (index + 1 == samples.size() ? "\n" : ",\n");
        }
        output << "    ]" << (comma ? ",\n" : "\n");
    };
    writeSamples("calibration_seed1", calibrationSamples, true);
    writeSamples("validation_seed2", validationSamples, false);
    output << "  },\n  \"validation_seed2_position_metrics\": [\n";
    for (std::size_t index = 0; index < validationMetrics.size(); ++index) {
        const PositionMetrics &value = validationMetrics[index];
        const MetricSeries &series = bootstrap.positions[index];
        output << "    {\n"
               << "      \"x_true_mm\": " << value.xTrueMm << ",\n"
               << "      \"detected_entries\": " << value.detectedEntries << ",\n"
               << "      \"mean_xhat_mm\": " << value.meanXhatMm << ",\n"
               << "      \"median_xhat_mm\": " << value.medianXhatMm << ",\n"
               << "      \"q16_xhat_mm\": " << value.q16XhatMm << ",\n"
               << "      \"q84_xhat_mm\": " << value.q84XhatMm << ",\n"
               << "      \"bias_mm\": ";
        writeInterval(output, interval(series.bias, value.biasMm), "      ");
        output << ",\n      \"rms_spread_mm\": ";
        writeInterval(output, interval(series.rmsSpread, value.rmsSpreadMm), "      ");
        output << ",\n      \"rmse_mm\": ";
        writeInterval(output, interval(series.rmse, value.rmseMm), "      ");
        output << ",\n      \"central68_half_width_mm\": ";
        writeInterval(output, interval(series.central68,
                                       value.central68HalfWidthMm), "      ");
        output << "\n    }" << (index + 1 == validationMetrics.size() ? "\n" : ",\n");
    }
    double maximumAbsoluteBias = 0.0;
    double minimumRms = std::numeric_limits<double>::infinity();
    double maximumRms = 0.0;
    double minimumCentral = std::numeric_limits<double>::infinity();
    double maximumCentral = 0.0;
    for (const auto &value : validationMetrics) {
        maximumAbsoluteBias = std::max(maximumAbsoluteBias, std::abs(value.biasMm));
        minimumRms = std::min(minimumRms, value.rmsSpreadMm);
        maximumRms = std::max(maximumRms, value.rmsSpreadMm);
        minimumCentral = std::min(minimumCentral, value.central68HalfWidthMm);
        maximumCentral = std::max(maximumCentral, value.central68HalfWidthMm);
    }
    output << "  ],\n  \"quoted_validation_summary\": {\n"
           << "    \"maximum_absolute_bias_mm\": " << maximumAbsoluteBias << ",\n"
           << "    \"rms_spread_range_mm\": [" << minimumRms << ", "
           << maximumRms << "],\n"
           << "    \"central68_half_width_range_mm\": [" << minimumCentral << ", "
           << maximumCentral << "],\n"
           << "    \"single_global_resolution_reported\": false,\n"
           << "    \"additional_requirement\": \"fresh +/-200 mm MC (and +/-20 cm Data when available) is required to validate interpolation/nonlinearity before quoting a global detector position resolution\"\n"
           << "  }\n}\n";
}

Sample syntheticSample(double x, std::initializer_list<std::tuple<int, int, long long>> bins) {
    Sample result;
    result.input = {x, fs::path("synthetic")};
    for (const auto &[npe0, npe1, count] : bins) {
        result.bins.push_back({npe0, npe1, count, asymmetryCoordinate(npe0, npe1)});
        result.detectedEntries += count;
    }
    result.generatedEntries = result.detectedEntries;
    return result;
}

using SyntheticBins = std::vector<std::tuple<int, int, long long>>;

void writeSyntheticRoot(const fs::path &path, const SyntheticBins &bins) {
    TFile file(path.c_str(), "RECREATE");
    if (file.IsZombie()) throw std::runtime_error("cannot create synthetic ROOT fixture");
    TTree tree("output", "output");
    int totalNpe = 0;
    std::vector<int> pmtIds;
    std::vector<int> pmtNpes;
    tree.Branch("mcpecount", &totalNpe);
    tree.Branch("mcPMTID", &pmtIds);
    tree.Branch("mcPMTNPE", &pmtNpes);
    long long entries = 0;
    for (const auto &[npe0, npe1, count] : bins) {
        if (npe0 < 0 || npe1 < 0 || count < 0) {
            throw std::runtime_error("invalid synthetic ROOT bin");
        }
        for (long long index = 0; index < count; ++index) {
            totalNpe = npe0 + npe1;
            pmtIds.clear();
            pmtNpes.clear();
            if (npe0 > 0) {
                pmtIds.push_back(0);
                pmtNpes.push_back(npe0);
            }
            if (npe1 > 0) {
                pmtIds.push_back(1);
                pmtNpes.push_back(npe1);
            }
            tree.Fill();
            ++entries;
        }
    }
    if (entries != 100000) {
        throw std::runtime_error("synthetic ROOT fixture must contain 100000 entries");
    }
    tree.Write();
    file.Close();
}

struct TemporaryDirectoryGuard {
    fs::path path;
    ~TemporaryDirectoryGuard() {
        std::error_code ignored;
        fs::remove_all(path, ignored);
    }
};

int selfTest(const fs::path &requestedOutput) {
    if (!std::isfinite(asymmetryCoordinate(0, 10)) ||
        !std::isfinite(asymmetryCoordinate(10, 0))) {
        throw std::runtime_error("pseudocount zero-side regression failed");
    }
    const std::array<Sample, 3> calibrationSamples{
        syntheticSample(-400.0, {{52, 6, 100}, {50, 7, 800}, {48, 8, 100}}),
        syntheticSample(0.0, {{27, 23, 100}, {25, 25, 800}, {23, 27, 100}}),
        syntheticSample(400.0, {{8, 48, 100}, {7, 50, 800}, {6, 52, 100}})};
    const std::array<Sample, 3> validationSamples{
        syntheticSample(-400.0, {{52, 6, 120}, {50, 7, 760}, {48, 8, 120}}),
        syntheticSample(0.0, {{27, 23, 120}, {25, 25, 760}, {23, 27, 120}}),
        syntheticSample(400.0, {{8, 48, 120}, {7, 50, 760}, {6, 52, 120}})};
    std::array<Counts, 3> calibrationCounts;
    std::array<Counts, 3> validationCounts;
    for (std::size_t index = 0; index < 3; ++index) {
        calibrationCounts[index] = nominalCounts(calibrationSamples[index]);
        validationCounts[index] = nominalCounts(validationSamples[index]);
    }
    const Calibration calibration = fitCalibration(calibrationSamples, calibrationCounts);
    if (!calibration.strictlyMonotonic ||
        std::abs(calibration.interceptMm) > 1e-10 ||
        !(std::abs(calibration.slopeMmPerU) > 100.0)) {
        throw std::runtime_error("synthetic calibration regression failed");
    }
    for (std::size_t index = 0; index < 3; ++index) {
        const PositionMetrics metrics =
            calculateMetrics(validationSamples[index], validationCounts[index], calibration);
        if (!(metrics.rmsSpreadMm > 0.0) || !(metrics.rmseMm >= metrics.rmsSpreadMm) ||
            !(metrics.central68HalfWidthMm >= 0.0)) {
            throw std::runtime_error("synthetic validation metric regression failed");
        }
    }
    const BootstrapSummary bootstrap =
        runBootstrap(calibrationSamples, validationSamples, 20, 980006);
    if (bootstrap.successful != 20 || bootstrap.slope.size() != 20) {
        throw std::runtime_error("synthetic bootstrap regression failed");
    }

    const fs::path fixtureDirectory =
        fs::temp_directory_path() /
        ("md_mono_e_position_fixture_" +
         std::to_string(std::random_device{}()) + "_" +
         std::to_string(std::random_device{}()));
    if (!fs::create_directories(fixtureDirectory)) {
        throw std::runtime_error("cannot create synthetic fixture directory");
    }
    const TemporaryDirectoryGuard cleanup{fixtureDirectory};
    const std::array<SyntheticBins, 3> rootCalibrationBins{
        SyntheticBins{{52, 6, 10000}, {50, 7, 79000}, {48, 8, 10000},
                      {0, 20, 500}, {20, 0, 490}, {0, 0, 10}},
        SyntheticBins{{27, 23, 10000}, {25, 25, 79000}, {23, 27, 10000},
                      {0, 20, 495}, {20, 0, 495}, {0, 0, 10}},
        SyntheticBins{{8, 48, 10000}, {7, 50, 79000}, {6, 52, 10000},
                      {0, 20, 490}, {20, 0, 500}, {0, 0, 10}}};
    const std::array<SyntheticBins, 3> rootValidationBins{
        SyntheticBins{{52, 6, 12000}, {50, 7, 75000}, {48, 8, 12000},
                      {0, 20, 500}, {20, 0, 490}, {0, 0, 10}},
        SyntheticBins{{27, 23, 12000}, {25, 25, 75000}, {23, 27, 12000},
                      {0, 20, 495}, {20, 0, 495}, {0, 0, 10}},
        SyntheticBins{{8, 48, 12000}, {7, 50, 75000}, {6, 52, 12000},
                      {0, 20, 490}, {20, 0, 500}, {0, 0, 10}}};
    std::array<Sample, 3> rootCalibrationSamples;
    std::array<Sample, 3> rootValidationSamples;
    for (std::size_t index = 0; index < 3; ++index) {
        const fs::path calibrationPath =
            fixtureDirectory / ("calibration_" + std::to_string(index) + ".root");
        const fs::path validationPath =
            fixtureDirectory / ("validation_" + std::to_string(index) + ".root");
        writeSyntheticRoot(calibrationPath, rootCalibrationBins[index]);
        writeSyntheticRoot(validationPath, rootValidationBins[index]);
        rootCalibrationSamples[index] =
            readSample({kPositionsMm[index], calibrationPath});
        rootValidationSamples[index] =
            readSample({kPositionsMm[index], validationPath});
        if (rootCalibrationSamples[index].generatedEntries != 100000 ||
            rootCalibrationSamples[index].zeroTotalEntries != 10 ||
            rootValidationSamples[index].detectedEntries != 99990) {
            throw std::runtime_error("synthetic ROOT event-accounting regression failed");
        }
    }
    std::array<Counts, 3> rootCalibrationCounts;
    std::array<Counts, 3> rootValidationCounts;
    for (std::size_t index = 0; index < 3; ++index) {
        rootCalibrationCounts[index] = nominalCounts(rootCalibrationSamples[index]);
        rootValidationCounts[index] = nominalCounts(rootValidationSamples[index]);
    }
    const Calibration rootCalibration =
        fitCalibration(rootCalibrationSamples, rootCalibrationCounts);
    std::array<PositionMetrics, 3> rootMetrics;
    for (std::size_t index = 0; index < 3; ++index) {
        rootMetrics[index] = calculateMetrics(
            rootValidationSamples[index], rootValidationCounts[index], rootCalibration);
    }
    const BootstrapSummary rootBootstrap =
        runBootstrap(rootCalibrationSamples, rootValidationSamples, 20, 980007);
    Options outputOptions;
    outputOptions.output = requestedOutput.empty()
                               ? fixtureDirectory / "synthetic_summary.json"
                               : requestedOutput;
    writeOutput(outputOptions, rootCalibrationSamples, rootValidationSamples,
                rootCalibration, rootMetrics, rootBootstrap);
    std::ifstream summaryStream(outputOptions.output);
    const std::string summary((std::istreambuf_iterator<char>(summaryStream)),
                              std::istreambuf_iterator<char>());
    if (summary.find("conditional_three_point_mc_position_resolution") ==
            std::string::npos ||
        summary.find("\"detected_fraction\"") == std::string::npos ||
        summary.find("not a global or interpolation-validated") == std::string::npos) {
        throw std::runtime_error("synthetic JSON serialization regression failed");
    }
    std::cout << "analyze_mono_e_position self-test PASS" << std::endl;
    return 0;
}

int run(const Options &options) {
    const auto calibrationSpecs = readSpecs(options.calibrationSpecs);
    const auto validationSpecs = readSpecs(options.validationSpecs);
    std::map<fs::path, std::string> uniqueInputs;
    for (const auto &[label, specs] : {
             std::pair<const char *, const std::array<InputSpec, 3> *>(
                 {"calibration", &calibrationSpecs}),
             {"validation", &validationSpecs}}) {
        for (const InputSpec &spec : *specs) {
            const std::string description =
                std::string(label) + " x=" + std::to_string(spec.xMm);
            const auto [prior, inserted] =
                uniqueInputs.emplace(spec.rootPath, description);
            if (!inserted) {
                throw std::runtime_error("ROOT input reused by " + prior->second +
                                         " and " + description);
            }
        }
    }
    std::array<Sample, 3> calibrationSamples;
    std::array<Sample, 3> validationSamples;
    for (std::size_t index = 0; index < 3; ++index) {
        calibrationSamples[index] = readSample(calibrationSpecs[index]);
        validationSamples[index] = readSample(validationSpecs[index]);
    }
    std::array<Counts, 3> calibrationCounts;
    std::array<Counts, 3> validationCounts;
    for (std::size_t index = 0; index < 3; ++index) {
        calibrationCounts[index] = nominalCounts(calibrationSamples[index]);
        validationCounts[index] = nominalCounts(validationSamples[index]);
    }
    const Calibration calibration = fitCalibration(calibrationSamples, calibrationCounts);
    std::array<PositionMetrics, 3> validationMetrics;
    for (std::size_t index = 0; index < 3; ++index) {
        validationMetrics[index] =
            calculateMetrics(validationSamples[index], validationCounts[index], calibration);
    }
    const BootstrapSummary bootstrap = runBootstrap(
        calibrationSamples, validationSamples, options.bootstrapReplicates,
        options.bootstrapSeed);
    writeOutput(options, calibrationSamples, validationSamples, calibration,
                validationMetrics, bootstrap);
    std::cout << "Wrote conditional three-point position resolution to "
              << options.output << std::endl;
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        const Options options = parseOptions(argc, argv);
        return options.selfTest ? selfTest(options.output) : run(options);
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
