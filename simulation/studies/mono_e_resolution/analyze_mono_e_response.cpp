#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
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

namespace {

constexpr double kQ16 = 0.15865525393145707;
constexpr double kQ84 = 0.84134474606854293;
constexpr double kCenterEnergyKev = 477.334;

struct InputSpec {
    double energyKev = 0.0;
    double xMm = 0.0;
    std::string rootPath;
};

struct QA {
    long long negativeNpe = 0;
    long long malformedVector = 0;
    long long sumMismatch = 0;
    long long unknownPmt = 0;
};

struct ResponseStats {
    double mean = 0.0;
    double rms = 0.0;
    double q16 = 0.0;
    double median = 0.0;
    double q84 = 0.0;
    double central68HalfWidth = 0.0;
    double skewness = 0.0;
    double lowTailBeyondTwoRms = 0.0;
    double highTailBeyondTwoRms = 0.0;
    double totalTailBeyondTwoRms = 0.0;
};

struct Row {
    InputSpec input;
    long long entries = 0;
    QA qa;
    double scintEdepMeanMev = 0.0;
    double scintEdepRmsMev = 0.0;
    long long fullDepositWithin1KevEntries = 0;
    double fullDepositWithin1KevFraction = 0.0;
    ResponseStats intrinsic;
    ResponseStats total;
};

struct PositionResolution {
    double xMm = 0.0;
    double intrinsicSlopeNpePerMev = 0.0;
    double intrinsicCurvatureNpe = 0.0;
    double intrinsicCurvatureRatio = 0.0;
    double intrinsicSigmaEOverERms = 0.0;
    double intrinsicSigmaEOverECentral68 = 0.0;
    double intrinsicNpeRelativeRms = 0.0;
    double totalSlopeNpePerMev = 0.0;
    double totalCurvatureNpe = 0.0;
    double totalCurvatureRatio = 0.0;
    double totalSigmaEOverERms = 0.0;
    double totalSigmaEOverECentral68 = 0.0;
    double totalNpeRelativeRms = 0.0;
};

struct AnalyzedSample {
    Row row;
    std::vector<long long> integerCounts;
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

struct ResponseSeries {
    std::vector<double> mean;
    std::vector<double> rms;
    std::vector<double> central68;
    std::vector<double> skewness;
    std::vector<double> tailFraction;
};

struct PositionSeries {
    std::vector<double> slope;
    std::vector<double> curvature;
    std::vector<double> curvatureRatio;
    std::vector<double> sigmaEOverERms;
    std::vector<double> sigmaEOverECentral68;
    std::vector<double> npeRelativeRms;
};

struct BootstrapSummary {
    int requested = 0;
    std::uint64_t seed = 0;
    int conditionalSuccessful = 0;
    int jointSuccessful = 0;
    bool hasADraws = false;
    std::size_t aDrawCount = 0;
    std::vector<ResponseSeries> intrinsicRows;
    std::vector<ResponseSeries> conditionalTotalRows;
    std::vector<ResponseSeries> jointTotalRows;
    std::vector<PositionSeries> intrinsicPositions;
    std::vector<PositionSeries> conditionalTotalPositions;
    std::vector<PositionSeries> jointTotalPositions;
};

std::string jsonEscape(const std::string &value) {
    std::ostringstream output;
    for (const unsigned char character : value) {
        switch (character) {
            case '\\': output << "\\\\"; break;
            case '"': output << "\\\""; break;
            case '\n': output << "\\n"; break;
            case '\r': output << "\\r"; break;
            case '\t': output << "\\t"; break;
            default:
                if (character < 0x20) {
                    output << "\\u" << std::hex << std::setw(4) << std::setfill('0')
                           << static_cast<int>(character) << std::dec << std::setfill(' ');
                } else {
                    output << character;
                }
        }
    }
    return output.str();
}

std::vector<std::string> splitTabs(const std::string &line) {
    std::vector<std::string> fields;
    std::size_t start = 0;
    while (true) {
        const std::size_t position = line.find('\t', start);
        if (position == std::string::npos) {
            fields.push_back(line.substr(start));
            return fields;
        }
        fields.push_back(line.substr(start, position - start));
        start = position + 1;
    }
}

std::vector<InputSpec> readSpecs(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open specs TSV: " + path);
    std::vector<InputSpec> specs;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        if (line.empty() || line.front() == '#') continue;
        const auto fields = splitTabs(line);
        if (fields.size() != 3) {
            throw std::runtime_error("malformed specs line " + std::to_string(lineNumber));
        }
        InputSpec spec;
        try {
            spec.energyKev = std::stod(fields[0]);
            spec.xMm = std::stod(fields[1]);
        } catch (const std::exception &) {
            throw std::runtime_error("non-numeric specs field on line " +
                                     std::to_string(lineNumber));
        }
        spec.rootPath = fields[2];
        if (!std::isfinite(spec.energyKev) || !std::isfinite(spec.xMm) ||
            spec.energyKev <= 0.0 || spec.rootPath.empty()) {
            throw std::runtime_error("invalid specs value on line " +
                                     std::to_string(lineNumber));
        }
        specs.push_back(spec);
    }
    if (specs.size() != 9) {
        throw std::runtime_error("specs must contain exactly nine input ROOT files");
    }
    return specs;
}

double normalCdf(double value) {
    return 0.5 * std::erfc(-value / std::sqrt(2.0));
}

long long totalCount(const std::vector<long long> &counts) {
    long long result = 0;
    for (const long long count : counts) result += count;
    return result;
}

double integerAtRank(const std::vector<long long> &counts, long long rank) {
    long long cumulative = 0;
    for (std::size_t value = 0; value < counts.size(); ++value) {
        cumulative += counts[value];
        if (rank < cumulative) return static_cast<double>(value);
    }
    throw std::runtime_error("integer rank exceeds count support");
}

double empiricalQuantile(const std::vector<long long> &counts, double probability) {
    const long long entries = totalCount(counts);
    if (entries <= 0 || probability < 0.0 || probability > 1.0) {
        throw std::runtime_error("invalid empirical quantile request");
    }
    const double position = probability * static_cast<double>(entries - 1);
    const long long lower = static_cast<long long>(std::floor(position));
    const long long upper = static_cast<long long>(std::ceil(position));
    const double fraction = position - static_cast<double>(lower);
    const double lowValue = integerAtRank(counts, lower);
    const double highValue = integerAtRank(counts, upper);
    return lowValue + fraction * (highValue - lowValue);
}

double intrinsicCdf(const std::vector<long long> &counts, double threshold) {
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("empty intrinsic distribution");
    long long selected = 0;
    for (std::size_t value = 0; value < counts.size(); ++value) {
        if (static_cast<double>(value) <= threshold) selected += counts[value];
    }
    return static_cast<double>(selected) / static_cast<double>(entries);
}

double mixtureCdf(const std::vector<long long> &counts, double fittedA, double threshold) {
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("empty total-response distribution");
    long double cumulative = 0.0L;
    for (std::size_t npe = 0; npe < counts.size(); ++npe) {
        if (counts[npe] <= 0) continue;
        const double sigma = fittedA * std::sqrt(static_cast<double>(npe));
        double probability = 0.0;
        if (sigma < 1e-14) {
            probability = threshold >= static_cast<double>(npe) ? 1.0 : 0.0;
        } else {
            probability = normalCdf((threshold - static_cast<double>(npe)) / sigma);
        }
        cumulative += static_cast<long double>(counts[npe]) * probability;
    }
    return std::clamp(
        static_cast<double>(cumulative / static_cast<long double>(entries)), 0.0, 1.0);
}

double mixtureQuantile(const std::vector<long long> &counts, double fittedA,
                       double probability) {
    if (fittedA < 1e-14) return empiricalQuantile(counts, probability);
    std::size_t maximum = counts.empty() ? 0 : counts.size() - 1;
    while (maximum > 0 && counts[maximum] == 0) --maximum;
    const double margin = 12.0 * fittedA * std::sqrt(std::max(1.0, static_cast<double>(maximum)))
                          + 2.0;
    double low = -margin;
    double high = static_cast<double>(maximum) + margin;
    // Sixty-four bisections exceed IEEE-754 double mantissa precision for the
    // bounded PE interval while avoiding unnecessary CDF scans in bootstraps.
    for (int iteration = 0; iteration < 64; ++iteration) {
        const double middle = 0.5 * (low + high);
        if (mixtureCdf(counts, fittedA, middle) < probability) low = middle;
        else high = middle;
    }
    return 0.5 * (low + high);
}

ResponseStats intrinsicStats(const std::vector<long long> &counts) {
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("empty integer-PE response");
    long double sum = 0.0L;
    for (std::size_t npe = 0; npe < counts.size(); ++npe) {
        sum += static_cast<long double>(counts[npe]) * static_cast<long double>(npe);
    }
    ResponseStats result;
    result.mean = static_cast<double>(sum / static_cast<long double>(entries));
    long double second = 0.0L;
    long double third = 0.0L;
    for (std::size_t npe = 0; npe < counts.size(); ++npe) {
        const long double offset = static_cast<long double>(npe) - result.mean;
        second += static_cast<long double>(counts[npe]) * offset * offset;
        third += static_cast<long double>(counts[npe]) * offset * offset * offset;
    }
    const double variance = static_cast<double>(second / static_cast<long double>(entries));
    result.rms = std::sqrt(std::max(0.0, variance));
    result.skewness = result.rms > 0.0
                            ? static_cast<double>(third / static_cast<long double>(entries)) /
                                  std::pow(result.rms, 3)
                            : 0.0;
    result.q16 = empiricalQuantile(counts, kQ16);
    result.median = empiricalQuantile(counts, 0.5);
    result.q84 = empiricalQuantile(counts, kQ84);
    result.central68HalfWidth = 0.5 * (result.q84 - result.q16);
    if (result.rms > 0.0) {
        result.lowTailBeyondTwoRms = intrinsicCdf(counts, result.mean - 2.0 * result.rms);
        result.highTailBeyondTwoRms =
            1.0 - intrinsicCdf(counts, result.mean + 2.0 * result.rms);
    }
    result.totalTailBeyondTwoRms =
        result.lowTailBeyondTwoRms + result.highTailBeyondTwoRms;
    return result;
}

ResponseStats totalStats(const std::vector<long long> &counts, double fittedA,
                         const ResponseStats &intrinsic, bool calculateMedian = true) {
    const long long entries = totalCount(counts);
    ResponseStats result;
    result.mean = intrinsic.mean;
    long double varianceSum = 0.0L;
    long double thirdSum = 0.0L;
    for (std::size_t npe = 0; npe < counts.size(); ++npe) {
        if (counts[npe] <= 0) continue;
        const long double n = static_cast<long double>(npe);
        const long double offset = n - result.mean;
        const long double conditionalVariance = fittedA * fittedA * n;
        varianceSum += static_cast<long double>(counts[npe]) *
                       (offset * offset + conditionalVariance);
        thirdSum += static_cast<long double>(counts[npe]) *
                    (offset * offset * offset + 3.0L * offset * conditionalVariance);
    }
    const double variance = static_cast<double>(varianceSum / entries);
    result.rms = std::sqrt(std::max(0.0, variance));
    result.skewness = result.rms > 0.0
                            ? static_cast<double>(thirdSum / entries) /
                                  std::pow(result.rms, 3)
                            : 0.0;
    result.q16 = mixtureQuantile(counts, fittedA, kQ16);
    result.median = calculateMedian ? mixtureQuantile(counts, fittedA, 0.5)
                                    : intrinsic.median;
    result.q84 = mixtureQuantile(counts, fittedA, kQ84);
    result.central68HalfWidth = 0.5 * (result.q84 - result.q16);
    if (result.rms > 0.0) {
        result.lowTailBeyondTwoRms =
            mixtureCdf(counts, fittedA, result.mean - 2.0 * result.rms);
        result.highTailBeyondTwoRms =
            1.0 - mixtureCdf(counts, fittedA, result.mean + 2.0 * result.rms);
    }
    result.totalTailBeyondTwoRms =
        result.lowTailBeyondTwoRms + result.highTailBeyondTwoRms;
    return result;
}

template <typename T>
void requireBranch(TTree *tree, const char *name, T *address, const std::string &path) {
    if (!tree->GetBranch(name)) {
        throw std::runtime_error(std::string("missing branch ") + name + " in " + path);
    }
    tree->SetBranchAddress(name, address);
}

AnalyzedSample analyzeOne(const InputSpec &spec, double fittedA) {
    std::unique_ptr<TFile> file(TFile::Open(spec.rootPath.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("cannot open " + spec.rootPath);
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + spec.rootPath);

    int totalNpe = 0;
    double scintEdep = 0.0;
    std::vector<int> *ids = nullptr;
    std::vector<int> *npes = nullptr;
    tree->SetBranchStatus("*", 0);
    for (const char *name : {"mcpecount", "mcPMTID", "mcPMTNPE", "scintEdep"}) {
        if (!tree->GetBranch(name)) {
            throw std::runtime_error(std::string("missing branch ") + name + " in " +
                                     spec.rootPath);
        }
        tree->SetBranchStatus(name, 1);
    }
    tree->SetBranchAddress("mcpecount", &totalNpe);
    tree->SetBranchAddress("mcPMTID", &ids);
    tree->SetBranchAddress("mcPMTNPE", &npes);
    tree->SetBranchAddress("scintEdep", &scintEdep);

    Row row;
    row.input = spec;
    row.entries = tree->GetEntries();
    if (row.entries <= 0) throw std::runtime_error("empty output tree in " + spec.rootPath);
    std::vector<long long> counts(1, 0);
    long double edepSum = 0.0L;
    long double edepSquareSum = 0.0L;
    long long fullDeposit = 0;
    const double expectedMev = spec.energyKev / 1000.0;

    for (long long entry = 0; entry < row.entries; ++entry) {
        tree->GetEntry(entry);
        if (totalNpe < 0) {
            ++row.qa.negativeNpe;
            continue;
        }
        if (static_cast<std::size_t>(totalNpe) >= counts.size()) {
            counts.resize(static_cast<std::size_t>(totalNpe) + 1, 0);
        }
        ++counts[static_cast<std::size_t>(totalNpe)];
        int vectorSum = 0;
        bool unknown = false;
        if (!ids || !npes) {
            // RAT may leave both vector pointers null for a true zero-PE event.
            // That is a valid response outcome and must remain in the intrinsic
            // distribution.  A one-sided null or a null vector with nonzero
            // mcpecount is malformed.
            if (ids != npes || totalNpe != 0) ++row.qa.malformedVector;
        } else if (ids->size() != npes->size()) {
            ++row.qa.malformedVector;
        } else {
            for (std::size_t index = 0; index < ids->size(); ++index) {
                vectorSum += npes->at(index);
                if (ids->at(index) != 0 && ids->at(index) != 1) unknown = true;
            }
        }
        if (unknown) ++row.qa.unknownPmt;
        if (vectorSum != totalNpe) ++row.qa.sumMismatch;
        edepSum += scintEdep;
        edepSquareSum += scintEdep * scintEdep;
        if (std::abs(scintEdep - expectedMev) <= 0.001) ++fullDeposit;
    }
    if (totalCount(counts) != row.entries - row.qa.negativeNpe) {
        throw std::runtime_error("internal event-count inconsistency in " + spec.rootPath);
    }
    row.scintEdepMeanMev = static_cast<double>(edepSum / row.entries);
    const double edepVariance = static_cast<double>(edepSquareSum / row.entries) -
                                row.scintEdepMeanMev * row.scintEdepMeanMev;
    row.scintEdepRmsMev = std::sqrt(std::max(0.0, edepVariance));
    row.fullDepositWithin1KevEntries = fullDeposit;
    row.fullDepositWithin1KevFraction = static_cast<double>(fullDeposit) / row.entries;
    row.intrinsic = intrinsicStats(counts);
    row.total = totalStats(counts, fittedA, row.intrinsic);
    return {row, counts};
}

const Row &findRow(const std::vector<Row> &rows, double xMm, double energyKev) {
    for (const Row &row : rows) {
        if (std::abs(row.input.xMm - xMm) < 1e-6 &&
            std::abs(row.input.energyKev - energyKev) < 1e-6) {
            return row;
        }
    }
    throw std::runtime_error("missing energy/position row while calculating slope");
}

PositionResolution positionResolution(const std::vector<Row> &rows, double xMm) {
    const Row &low = findRow(rows, xMm, 452.334);
    const Row &center = findRow(rows, xMm, kCenterEnergyKev);
    const Row &high = findRow(rows, xMm, 502.334);
    const double deltaMev = (high.input.energyKev - low.input.energyKev) / 1000.0;
    const double centerMev = kCenterEnergyKev / 1000.0;
    PositionResolution result;
    result.xMm = xMm;
    const auto fill = [&](const ResponseStats &lowStats, const ResponseStats &centerStats,
                          const ResponseStats &highStats, double &slope, double &curvature,
                          double &curvatureRatio, double &rmsResolution,
                          double &centralResolution, double &relativeRms) {
        slope = (highStats.mean - lowStats.mean) / deltaMev;
        curvature = highStats.mean - 2.0 * centerStats.mean + lowStats.mean;
        const double responseSpan = std::abs(highStats.mean - lowStats.mean);
        if (!(slope > 0.0) || !(responseSpan > 0.0)) {
            throw std::runtime_error("non-positive local light-response slope at x=" +
                                     std::to_string(xMm));
        }
        curvatureRatio = std::abs(curvature) / responseSpan;
        rmsResolution = centerStats.rms / (centerMev * slope);
        centralResolution = centerStats.central68HalfWidth / (centerMev * slope);
        relativeRms = centerStats.mean > 0.0 ? centerStats.rms / centerStats.mean : 0.0;
    };
    fill(low.intrinsic, center.intrinsic, high.intrinsic,
         result.intrinsicSlopeNpePerMev, result.intrinsicCurvatureNpe,
         result.intrinsicCurvatureRatio,
         result.intrinsicSigmaEOverERms, result.intrinsicSigmaEOverECentral68,
         result.intrinsicNpeRelativeRms);
    fill(low.total, center.total, high.total, result.totalSlopeNpePerMev,
         result.totalCurvatureNpe, result.totalCurvatureRatio,
         result.totalSigmaEOverERms,
         result.totalSigmaEOverECentral68, result.totalNpeRelativeRms);
    return result;
}

std::vector<long long> multinomialResample(const std::vector<long long> &counts,
                                           std::mt19937_64 &generator) {
    const long long entries = totalCount(counts);
    if (entries <= 0) throw std::runtime_error("cannot bootstrap an empty histogram");
    std::vector<long long> result(counts.size(), 0);
    long long remainingDraws = entries;
    long long remainingPopulation = entries;
    for (std::size_t index = 0; index < counts.size(); ++index) {
        if (index + 1 == counts.size()) {
            result[index] = remainingDraws;
            break;
        }
        const long long population = counts[index];
        if (population < 0 || population > remainingPopulation) {
            throw std::runtime_error("invalid histogram count during bootstrap");
        }
        if (population == 0 || remainingDraws == 0) {
            result[index] = 0;
        } else if (population == remainingPopulation) {
            result[index] = remainingDraws;
        } else {
            const double probability = static_cast<double>(population) /
                                       static_cast<double>(remainingPopulation);
            std::binomial_distribution<long long> draw(remainingDraws, probability);
            result[index] = draw(generator);
        }
        remainingDraws -= result[index];
        remainingPopulation -= population;
    }
    if (totalCount(result) != entries) {
        throw std::runtime_error("bootstrap resample changed the event count");
    }
    return result;
}

double sampleQuantile(std::vector<double> values, double probability) {
    if (values.empty() || probability < 0.0 || probability > 1.0) {
        throw std::runtime_error("invalid bootstrap quantile request");
    }
    for (const double value : values) {
        if (!std::isfinite(value)) {
            throw std::runtime_error("non-finite bootstrap statistic");
        }
    }
    std::sort(values.begin(), values.end());
    const double position = probability * static_cast<double>(values.size() - 1);
    const std::size_t lower = static_cast<std::size_t>(std::floor(position));
    const std::size_t upper = static_cast<std::size_t>(std::ceil(position));
    const double fraction = position - static_cast<double>(lower);
    return values[lower] + fraction * (values[upper] - values[lower]);
}

MetricInterval metricInterval(const std::vector<double> &values, double nominal) {
    if (values.size() < 2) {
        throw std::runtime_error("at least two successful bootstrap replicates are required");
    }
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
    result.low68 = sampleQuantile(values, kQ16);
    result.high68 = sampleQuantile(values, kQ84);
    result.low95 = sampleQuantile(values, 0.025);
    result.high95 = sampleQuantile(values, 0.975);
    return result;
}

std::pair<double, double> wilson95Interval(long long successes, long long trials) {
    if (trials <= 0 || successes < 0 || successes > trials) {
        throw std::runtime_error("invalid binomial counts for Wilson interval");
    }
    constexpr double z = 1.959963984540054;
    const double n = static_cast<double>(trials);
    const double p = static_cast<double>(successes) / n;
    const double z2OverN = z * z / n;
    const double denominator = 1.0 + z2OverN;
    const double center = (p + 0.5 * z2OverN) / denominator;
    const double halfWidth =
        z * std::sqrt((p * (1.0 - p) / n) + (z * z / (4.0 * n * n))) /
        denominator;
    return {std::max(0.0, center - halfWidth), std::min(1.0, center + halfWidth)};
}

void appendResponse(ResponseSeries &series, const ResponseStats &stats) {
    series.mean.push_back(stats.mean);
    series.rms.push_back(stats.rms);
    series.central68.push_back(stats.central68HalfWidth);
    series.skewness.push_back(stats.skewness);
    series.tailFraction.push_back(stats.totalTailBeyondTwoRms);
}

void appendPosition(PositionSeries &series, const PositionResolution &value,
                    bool intrinsic) {
    if (intrinsic) {
        series.slope.push_back(value.intrinsicSlopeNpePerMev);
        series.curvature.push_back(value.intrinsicCurvatureNpe);
        series.curvatureRatio.push_back(value.intrinsicCurvatureRatio);
        series.sigmaEOverERms.push_back(value.intrinsicSigmaEOverERms);
        series.sigmaEOverECentral68.push_back(value.intrinsicSigmaEOverECentral68);
        series.npeRelativeRms.push_back(value.intrinsicNpeRelativeRms);
    } else {
        series.slope.push_back(value.totalSlopeNpePerMev);
        series.curvature.push_back(value.totalCurvatureNpe);
        series.curvatureRatio.push_back(value.totalCurvatureRatio);
        series.sigmaEOverERms.push_back(value.totalSigmaEOverERms);
        series.sigmaEOverECentral68.push_back(value.totalSigmaEOverECentral68);
        series.npeRelativeRms.push_back(value.totalNpeRelativeRms);
    }
}

std::vector<double> readADraws(const std::string &path) {
    if (path.empty()) return {};
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open fitted-a draws file: " + path);
    std::vector<double> result;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        const std::size_t comment = line.find('#');
        if (comment != std::string::npos) line.erase(comment);
        const std::size_t first = line.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) continue;
        const std::size_t last = line.find_last_not_of(" \t\r\n");
        const std::string token = line.substr(first, last - first + 1);
        std::size_t consumed = 0;
        double value = 0.0;
        try {
            value = std::stod(token, &consumed);
        } catch (const std::exception &) {
            throw std::runtime_error("invalid fitted-a draw on line " +
                                     std::to_string(lineNumber));
        }
        if (consumed != token.size() || !std::isfinite(value) || value < 0.0) {
            throw std::runtime_error("invalid fitted-a draw on line " +
                                     std::to_string(lineNumber));
        }
        result.push_back(value);
    }
    if (result.size() < 500) {
        throw std::runtime_error("fitted-a draws file must contain at least 500 draws");
    }
    return result;
}

std::vector<Row> rowsForCounts(const std::vector<AnalyzedSample> &samples,
                               const std::vector<std::vector<long long>> &counts,
                               double fittedA) {
    if (samples.size() != counts.size()) {
        throw std::runtime_error("bootstrap row/count size mismatch");
    }
    std::vector<Row> rows;
    rows.reserve(samples.size());
    for (std::size_t index = 0; index < samples.size(); ++index) {
        Row row = samples[index].row;
        row.entries = totalCount(counts[index]);
        row.intrinsic = intrinsicStats(counts[index]);
        row.total = totalStats(counts[index], fittedA, row.intrinsic, false);
        rows.push_back(std::move(row));
    }
    return rows;
}

BootstrapSummary bootstrapResponses(const std::vector<AnalyzedSample> &samples,
                                    double fittedA, const std::vector<double> &aDraws,
                                    int requested, std::uint64_t seed) {
    if (requested < 500) {
        throw std::runtime_error("event bootstrap requires at least 500 replicates");
    }
    BootstrapSummary result;
    result.requested = requested;
    result.seed = seed;
    result.hasADraws = !aDraws.empty();
    result.aDrawCount = aDraws.size();
    result.intrinsicRows.resize(samples.size());
    result.conditionalTotalRows.resize(samples.size());
    result.jointTotalRows.resize(samples.size());
    result.intrinsicPositions.resize(3);
    result.conditionalTotalPositions.resize(3);
    result.jointTotalPositions.resize(3);

    std::mt19937_64 eventGenerator(seed);
    std::mt19937_64 aGenerator(seed ^ 0x9e3779b97f4a7c15ULL);
    std::uniform_int_distribution<std::size_t> aIndex(
        0, aDraws.empty() ? 0 : aDraws.size() - 1);
    const std::array<double, 3> positions = {-400.0, 0.0, 400.0};
    for (int replicate = 0; replicate < requested; ++replicate) {
        std::vector<std::vector<long long>> sampledCounts;
        sampledCounts.reserve(samples.size());
        for (const auto &sample : samples) {
            sampledCounts.push_back(
                multinomialResample(sample.integerCounts, eventGenerator));
        }

        try {
            const auto conditionalRows = rowsForCounts(samples, sampledCounts, fittedA);
            std::array<PositionResolution, 3> conditionalPositions;
            for (std::size_t index = 0; index < positions.size(); ++index) {
                conditionalPositions[index] =
                    positionResolution(conditionalRows, positions[index]);
            }
            for (std::size_t index = 0; index < conditionalRows.size(); ++index) {
                appendResponse(result.intrinsicRows[index],
                               conditionalRows[index].intrinsic);
                appendResponse(result.conditionalTotalRows[index],
                               conditionalRows[index].total);
            }
            for (std::size_t index = 0; index < positions.size(); ++index) {
                appendPosition(result.intrinsicPositions[index],
                               conditionalPositions[index], true);
                appendPosition(result.conditionalTotalPositions[index],
                               conditionalPositions[index], false);
            }
            ++result.conditionalSuccessful;

            if (result.hasADraws) {
                const double sampledA = aDraws[aIndex(aGenerator)];
                const auto jointRows = rowsForCounts(samples, sampledCounts, sampledA);
                std::array<PositionResolution, 3> jointPositions;
                for (std::size_t index = 0; index < positions.size(); ++index) {
                    jointPositions[index] = positionResolution(jointRows, positions[index]);
                }
                for (std::size_t index = 0; index < jointRows.size(); ++index) {
                    appendResponse(result.jointTotalRows[index], jointRows[index].total);
                }
                for (std::size_t index = 0; index < positions.size(); ++index) {
                    appendPosition(result.jointTotalPositions[index], jointPositions[index],
                                   false);
                }
                ++result.jointSuccessful;
            }
        } catch (const std::runtime_error &) {
            // A non-positive resampled slope or another non-finite statistic is a
            // failed bootstrap replicate and is accounted for by the convergence gate.
        }
    }
    return result;
}

void writeStats(std::ostream &output, const ResponseStats &stats, const std::string &indent) {
    output << "{\n"
           << indent << "  \"mean_npe\": " << stats.mean << ",\n"
           << indent << "  \"rms_npe\": " << stats.rms << ",\n"
           << indent << "  \"q16_npe\": " << stats.q16 << ",\n"
           << indent << "  \"median_npe\": " << stats.median << ",\n"
           << indent << "  \"q84_npe\": " << stats.q84 << ",\n"
           << indent << "  \"central68_half_width_npe\": "
           << stats.central68HalfWidth << ",\n"
           << indent << "  \"skewness\": " << stats.skewness << ",\n"
           << indent << "  \"low_tail_fraction_beyond_mean_minus_2rms\": "
           << stats.lowTailBeyondTwoRms << ",\n"
           << indent << "  \"high_tail_fraction_beyond_mean_plus_2rms\": "
           << stats.highTailBeyondTwoRms << ",\n"
           << indent << "  \"total_tail_fraction_beyond_2rms\": "
           << stats.totalTailBeyondTwoRms << "\n"
           << indent << "}";
}

void writeMetric(std::ostream &output, const std::vector<double> &values, double nominal,
                 const std::string &indent) {
    if (values.size() < 2) {
        output << "null";
        return;
    }
    const MetricInterval interval = metricInterval(values, nominal);
    output << "{\n"
           << indent << "  \"nominal\": " << interval.nominal << ",\n"
           << indent << "  \"bootstrap_mean\": " << interval.bootstrapMean << ",\n"
           << indent << "  \"bootstrap_standard_error\": "
           << interval.bootstrapStandardError << ",\n"
           << indent << "  \"central_68_interval\": [" << interval.low68 << ", "
           << interval.high68 << "],\n"
           << indent << "  \"central_95_interval\": [" << interval.low95 << ", "
           << interval.high95 << "]\n"
           << indent << "}";
}

void writeResponseBootstrap(std::ostream &output, const ResponseSeries &series,
                            const ResponseStats &nominal, const std::string &indent) {
    output << "{\n" << indent << "  \"mean_npe\": ";
    writeMetric(output, series.mean, nominal.mean, indent + "  ");
    output << ",\n" << indent << "  \"rms_npe\": ";
    writeMetric(output, series.rms, nominal.rms, indent + "  ");
    output << ",\n" << indent << "  \"central68_half_width_npe\": ";
    writeMetric(output, series.central68, nominal.central68HalfWidth, indent + "  ");
    output << ",\n" << indent << "  \"skewness\": ";
    writeMetric(output, series.skewness, nominal.skewness, indent + "  ");
    output << ",\n" << indent << "  \"total_tail_fraction_beyond_2rms\": ";
    writeMetric(output, series.tailFraction, nominal.totalTailBeyondTwoRms,
                indent + "  ");
    output << "\n" << indent << "}";
}

void writePositionBootstrap(std::ostream &output, const PositionSeries &series,
                            const PositionResolution &nominal, bool intrinsic,
                            const std::string &indent) {
    const double slope = intrinsic ? nominal.intrinsicSlopeNpePerMev
                                   : nominal.totalSlopeNpePerMev;
    const double curvature = intrinsic ? nominal.intrinsicCurvatureNpe
                                       : nominal.totalCurvatureNpe;
    const double curvatureRatio = intrinsic ? nominal.intrinsicCurvatureRatio
                                            : nominal.totalCurvatureRatio;
    const double rmsResolution = intrinsic ? nominal.intrinsicSigmaEOverERms
                                           : nominal.totalSigmaEOverERms;
    const double centralResolution = intrinsic
                                         ? nominal.intrinsicSigmaEOverECentral68
                                         : nominal.totalSigmaEOverECentral68;
    const double relativeRms = intrinsic ? nominal.intrinsicNpeRelativeRms
                                         : nominal.totalNpeRelativeRms;
    output << "{\n" << indent << "  \"local_slope_npe_per_mev\": ";
    writeMetric(output, series.slope, slope, indent + "  ");
    output << ",\n" << indent << "  \"three_point_curvature_npe\": ";
    writeMetric(output, series.curvature, curvature, indent + "  ");
    output << ",\n" << indent << "  \"curvature_ratio\": ";
    writeMetric(output, series.curvatureRatio, curvatureRatio, indent + "  ");
    output << ",\n" << indent << "  \"sigma_E_over_E_rms_at_477p334kev\": ";
    writeMetric(output, series.sigmaEOverERms, rmsResolution, indent + "  ");
    output << ",\n" << indent
           << "  \"sigma_E_over_E_central68_at_477p334kev\": ";
    writeMetric(output, series.sigmaEOverECentral68, centralResolution,
                indent + "  ");
    output << ",\n" << indent
           << "  \"sigma_npe_over_mean_npe_at_477p334kev\": ";
    writeMetric(output, series.npeRelativeRms, relativeRms, indent + "  ");
    output << "\n" << indent << "}";
}

void writeOutput(const std::string &path, double fittedA, const std::vector<Row> &rows,
                 const std::vector<PositionResolution> &resolutions,
                 const BootstrapSummary &bootstrap) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create output JSON: " + path);
    if (bootstrap.intrinsicRows.size() != rows.size() ||
        bootstrap.conditionalTotalRows.size() != rows.size() ||
        bootstrap.intrinsicPositions.size() != resolutions.size() ||
        bootstrap.conditionalTotalPositions.size() != resolutions.size()) {
        throw std::runtime_error("bootstrap/output dimension mismatch");
    }
    const double conditionalConvergence =
        static_cast<double>(bootstrap.conditionalSuccessful) / bootstrap.requested;
    const double jointConvergence = bootstrap.hasADraws
                                        ? static_cast<double>(bootstrap.jointSuccessful) /
                                              bootstrap.requested
                                        : 0.0;
    const bool fullDepositPointPass = std::all_of(
        rows.begin(), rows.end(), [](const Row &row) {
            return row.fullDepositWithin1KevFraction >= 0.999;
        });
    const bool fullDepositConfidencePass = std::all_of(
        rows.begin(), rows.end(), [](const Row &row) {
            return wilson95Interval(row.fullDepositWithin1KevEntries, row.entries).first >=
                   0.999;
        });
    const bool curvaturePointPass = std::all_of(
        resolutions.begin(), resolutions.end(), [](const PositionResolution &value) {
            return value.intrinsicCurvatureRatio <= 0.05;
        });
    bool curvatureConfidencePass = true;
    for (std::size_t index = 0; index < resolutions.size(); ++index) {
        if (bootstrap.intrinsicPositions[index].curvatureRatio.size() < 2 ||
            metricInterval(bootstrap.intrinsicPositions[index].curvatureRatio,
                           resolutions[index].intrinsicCurvatureRatio)
                    .high95 > 0.05) {
            curvatureConfidencePass = false;
        }
    }
    const bool bootstrapPass = conditionalConvergence >= 0.99 &&
                               (!bootstrap.hasADraws || jointConvergence >= 0.99);
    const bool preSeedClosurePass = fullDepositPointPass && fullDepositConfidencePass &&
                                    curvaturePointPass && curvatureConfidencePass &&
                                    bootstrapPass;
    output << std::setprecision(15);
    output << "{\n"
           << "  \"raw_schema_version\": 2,\n"
           << "  \"fitted_a\": " << fittedA << ",\n"
           << "  \"metric_semantics\": \"x-dependent fixed-position ENERGY resolution; "
              "this is not reconstructed position resolution\",\n"
           << "  \"uncertainty_scope\": \"MC statistics plus optional fitted-a "
              "bootstrap draws, all conditional on the selected fixed R_eff; R_eff "
              "selection uncertainty is excluded\",\n"
           << "  \"quantiles\": \"type-7 for integer PE; exact Gaussian-mixture CDF "
              "for fitted-a response\",\n"
           << "  \"tail_definition\": \"fractions below/above mean plus or minus two "
              "population RMS\",\n"
           << "  \"bootstrap\": {\n"
           << "    \"method\": \"independent nonparametric event bootstrap for each of "
              "the nine fixed-position samples; histogram-multinomial implementation\",\n"
           << "    \"requested_replicates\": " << bootstrap.requested << ",\n"
           << "    \"seed\": " << bootstrap.seed << ",\n"
           << "    \"conditional_on_point_fitted_a\": {\n"
           << "      \"successful_replicates\": " << bootstrap.conditionalSuccessful
           << ",\n"
           << "      \"convergence_fraction\": " << conditionalConvergence << "\n"
           << "    },\n"
           << "    \"mc_and_fitted_a_conditional_on_selected_r_eff\": {\n"
           << "      \"enabled\": " << (bootstrap.hasADraws ? "true" : "false")
           << ",\n"
           << "      \"draw_contract\": \"raw replicate-level fitted-a draws from a "
              "Cs bootstrap with R_eff fixed at the selected value\",\n"
           << "      \"a_draw_count\": " << bootstrap.aDrawCount << ",\n"
           << "      \"successful_replicates\": " << bootstrap.jointSuccessful
           << ",\n"
           << "      \"convergence_fraction\": ";
    if (bootstrap.hasADraws) output << jointConvergence;
    else output << "null";
    output << "\n    },\n"
           << "    \"intervals\": \"percentile central 68.27% and 95%; bootstrap "
              "standard_error is the replicate sample standard deviation\"\n"
           << "  },\n"
           << "  \"quality_gates_before_seed_closure\": {\n"
           << "    \"full_deposit_minimum_fraction\": 0.999,\n"
           << "    \"full_deposit_all_nine_point_estimates_pass\": "
           << (fullDepositPointPass ? "true" : "false") << ",\n"
           << "    \"full_deposit_all_nine_wilson95_lower_bounds_pass\": "
           << (fullDepositConfidencePass ? "true" : "false") << ",\n"
           << "    \"maximum_curvature_ratio\": 0.05,\n"
           << "    \"curvature_all_three_x_point_estimates_pass\": "
           << (curvaturePointPass ? "true" : "false") << ",\n"
           << "    \"curvature_all_three_x_bootstrap95_upper_bounds_pass\": "
           << (curvatureConfidencePass ? "true" : "false") << ",\n"
           << "    \"minimum_bootstrap_convergence_fraction\": 0.99,\n"
           << "    \"bootstrap_convergence_pass\": "
           << (bootstrapPass ? "true" : "false") << ",\n"
           << "    \"pass\": " << (preSeedClosurePass ? "true" : "false") << "\n"
           << "  },\n"
           << "  \"rows\": [\n";
    for (std::size_t index = 0; index < rows.size(); ++index) {
        const Row &row = rows[index];
        const auto fullDepositInterval =
            wilson95Interval(row.fullDepositWithin1KevEntries, row.entries);
        output << "    {\n"
               << "      \"kinetic_energy_kev\": " << row.input.energyKev << ",\n"
               << "      \"x_mm\": " << row.input.xMm << ",\n"
               << "      \"input_root\": \"" << jsonEscape(row.input.rootPath) << "\",\n"
               << "      \"generated_entries\": " << row.entries << ",\n"
               << "      \"scint_edep_mean_mev\": " << row.scintEdepMeanMev << ",\n"
               << "      \"scint_edep_rms_mev\": " << row.scintEdepRmsMev << ",\n"
               << "      \"full_deposit_within_1kev_fraction\": "
               << row.fullDepositWithin1KevFraction << ",\n"
               << "      \"full_deposit_within_1kev_entries\": "
               << row.fullDepositWithin1KevEntries << ",\n"
               << "      \"full_deposit_wilson_95_interval\": ["
               << fullDepositInterval.first << ", " << fullDepositInterval.second
               << "],\n"
               << "      \"full_deposit_point_gate_pass\": "
               << (row.fullDepositWithin1KevFraction >= 0.999 ? "true" : "false")
               << ",\n"
               << "      \"full_deposit_wilson95_lower_gate_pass\": "
               << (fullDepositInterval.first >= 0.999 ? "true" : "false") << ",\n"
               << "      \"qa\": {\n"
               << "        \"negative_mcpecount_entries\": " << row.qa.negativeNpe << ",\n"
               << "        \"malformed_pmt_vector_entries\": " << row.qa.malformedVector
               << ",\n"
               << "        \"pmt_sum_mismatch_entries\": " << row.qa.sumMismatch << ",\n"
               << "        \"unknown_pmt_id_occurrences\": " << row.qa.unknownPmt << "\n"
               << "      },\n"
               << "      \"intrinsic_integer_pe\": ";
        writeStats(output, row.intrinsic, "      ");
        output << ",\n      \"total_with_fitted_a\": ";
        writeStats(output, row.total, "      ");
        output << ",\n      \"mc_stat_bootstrap_conditional_on_fitted_a\": {\n"
               << "        \"intrinsic_integer_pe\": ";
        writeResponseBootstrap(output, bootstrap.intrinsicRows[index], row.intrinsic,
                               "        ");
        output << ",\n        \"total_with_fitted_a\": ";
        writeResponseBootstrap(output, bootstrap.conditionalTotalRows[index], row.total,
                               "        ");
        output << "\n      },\n      \"bootstrap_mc_and_fitted_a_conditional_on_selected_r_eff\": ";
        if (bootstrap.hasADraws) {
            writeResponseBootstrap(output, bootstrap.jointTotalRows[index], row.total,
                                   "      ");
        } else {
            output << "null";
        }
        output << "\n    }" << (index + 1 == rows.size() ? "\n" : ",\n");
    }
    output << "  ],\n  \"x_dependent_energy_resolutions\": [\n";
    for (std::size_t index = 0; index < resolutions.size(); ++index) {
        const auto &value = resolutions[index];
        const MetricInterval curvatureInterval = metricInterval(
            bootstrap.intrinsicPositions[index].curvatureRatio,
            value.intrinsicCurvatureRatio);
        output << "    {\n"
               << "      \"x_mm\": " << value.xMm << ",\n"
               << "      \"intrinsic_integer_pe\": {\n"
               << "        \"local_slope_npe_per_mev\": "
               << value.intrinsicSlopeNpePerMev << ",\n"
               << "        \"three_point_curvature_npe\": "
               << value.intrinsicCurvatureNpe << ",\n"
               << "        \"curvature_ratio\": "
               << value.intrinsicCurvatureRatio << ",\n"
               << "        \"sigma_E_over_E_rms_at_477p334kev\": "
               << value.intrinsicSigmaEOverERms << ",\n"
               << "        \"sigma_E_over_E_central68_at_477p334kev\": "
               << value.intrinsicSigmaEOverECentral68 << ",\n"
               << "        \"sigma_npe_over_mean_npe_at_477p334kev\": "
               << value.intrinsicNpeRelativeRms << "\n"
               << "      },\n"
               << "      \"total_with_fitted_a\": {\n"
               << "        \"local_slope_npe_per_mev\": " << value.totalSlopeNpePerMev
               << ",\n"
               << "        \"three_point_curvature_npe\": " << value.totalCurvatureNpe
               << ",\n"
               << "        \"curvature_ratio\": " << value.totalCurvatureRatio << ",\n"
               << "        \"sigma_E_over_E_rms_at_477p334kev\": "
               << value.totalSigmaEOverERms << ",\n"
               << "        \"sigma_E_over_E_central68_at_477p334kev\": "
               << value.totalSigmaEOverECentral68 << ",\n"
               << "        \"sigma_npe_over_mean_npe_at_477p334kev\": "
               << value.totalNpeRelativeRms << "\n"
               << "      },\n"
               << "      \"curvature_ratio_bootstrap_95_interval\": ["
               << curvatureInterval.low95 << ", " << curvatureInterval.high95 << "],\n"
               << "      \"curvature_point_gate_pass\": "
               << (value.intrinsicCurvatureRatio <= 0.05 ? "true" : "false") << ",\n"
               << "      \"curvature_bootstrap95_upper_gate_pass\": "
               << (curvatureInterval.high95 <= 0.05 ? "true" : "false") << ",\n"
               << "      \"mc_stat_bootstrap_conditional_on_fitted_a\": {\n"
               << "        \"intrinsic_integer_pe\": ";
        writePositionBootstrap(output, bootstrap.intrinsicPositions[index], value, true,
                               "        ");
        output << ",\n        \"total_with_fitted_a\": ";
        writePositionBootstrap(output, bootstrap.conditionalTotalPositions[index], value,
                               false, "        ");
        output << "\n      },\n      \"bootstrap_mc_and_fitted_a_conditional_on_selected_r_eff\": ";
        if (bootstrap.hasADraws) {
            writePositionBootstrap(output, bootstrap.jointTotalPositions[index], value,
                                   false, "      ");
        } else {
            output << "null";
        }
        output << "\n"
               << "    }" << (index + 1 == resolutions.size() ? "\n" : ",\n");
    }
    output << "  ]\n}\n";
}

int selfTest(const std::string &jsonOutputPath = "") {
    std::vector<long long> counts(31, 0);
    counts[10] = 1;
    counts[20] = 1;
    counts[30] = 1;
    const auto intrinsic = intrinsicStats(counts);
    const auto total = totalStats(counts, 0.5, intrinsic);
    const double expectedIntrinsicVariance = 200.0 / 3.0;
    const double expectedTotalVariance = expectedIntrinsicVariance + 0.25 * 20.0;
    if (std::abs(intrinsic.mean - 20.0) > 1e-12 ||
        std::abs(intrinsic.rms * intrinsic.rms - expectedIntrinsicVariance) > 1e-10 ||
        std::abs(total.rms * total.rms - expectedTotalVariance) > 1e-10 ||
        !(total.q16 < total.median && total.median < total.q84)) {
        std::cerr << "mono-electron analyzer self-test failed\n";
        return 2;
    }
    std::vector<Row> syntheticRows;
    for (const double xMm : {-400.0, 0.0, 400.0}) {
        for (const double energyKev : {452.334, 477.334, 502.334}) {
            Row row;
            row.input.xMm = xMm;
            row.input.energyKev = energyKev;
            row.intrinsic.mean = 0.1 * energyKev;
            row.intrinsic.rms = 5.0;
            row.intrinsic.central68HalfWidth = 4.8;
            row.total.mean = row.intrinsic.mean;
            row.total.rms = 6.0;
            row.total.central68HalfWidth = 5.7;
            syntheticRows.push_back(row);
        }
    }
    const auto resolution = positionResolution(syntheticRows, 0.0);
    const double expectedRmsResolution = 5.0 / (0.477334 * 100.0);
    if (std::abs(resolution.intrinsicSlopeNpePerMev - 100.0) > 1e-10 ||
        std::abs(resolution.intrinsicCurvatureNpe) > 1e-10 ||
        std::abs(resolution.intrinsicCurvatureRatio) > 1e-10 ||
        std::abs(resolution.intrinsicSigmaEOverERms - expectedRmsResolution) > 1e-10 ||
        !(resolution.totalSigmaEOverERms > resolution.intrinsicSigmaEOverERms)) {
        std::cerr << "mono-electron local-slope self-test failed\n";
        return 3;
    }
    std::mt19937_64 generator(12345);
    std::vector<long long> bootstrapInput = {10, 20, 30, 40};
    const auto bootstrapOutput = multinomialResample(bootstrapInput, generator);
    if (totalCount(bootstrapOutput) != totalCount(bootstrapInput)) {
        std::cerr << "mono-electron multinomial-bootstrap self-test failed\n";
        return 4;
    }
    const auto interval = metricInterval({1.0, 2.0, 3.0, 4.0}, 2.5);
    if (std::abs(interval.nominal - 2.5) > 1e-12 ||
        std::abs(interval.bootstrapMean - 2.5) > 1e-12 ||
        !(interval.bootstrapStandardError > 1.0) ||
        !(interval.low95 < interval.low68 && interval.high68 < interval.high95)) {
        std::cerr << "mono-electron bootstrap-interval self-test failed\n";
        return 5;
    }
    std::vector<AnalyzedSample> syntheticSamples;
    constexpr long long syntheticEntries = 100000;
    for (const double xMm : {-400.0, 0.0, 400.0}) {
        for (const double energyKev : {452.334, 477.334, 502.334}) {
            const double expectedMean = 0.1 * energyKev;
            const std::size_t lower = static_cast<std::size_t>(std::floor(expectedMean));
            const long long upperCount = static_cast<long long>(
                std::llround(syntheticEntries *
                             (expectedMean - std::floor(expectedMean))));
            std::vector<long long> sampleCounts(lower + 2, 0);
            sampleCounts[lower] = syntheticEntries - upperCount;
            sampleCounts[lower + 1] = upperCount;
            Row row;
            row.input.xMm = xMm;
            row.input.energyKev = energyKev;
            row.input.rootPath = "synthetic_self_test.root";
            row.entries = syntheticEntries;
            row.fullDepositWithin1KevEntries = syntheticEntries;
            row.fullDepositWithin1KevFraction = 1.0;
            row.intrinsic = intrinsicStats(sampleCounts);
            row.total = totalStats(sampleCounts, 0.0, row.intrinsic);
            syntheticSamples.push_back({row, sampleCounts});
        }
    }
    const auto bootstrap = bootstrapResponses(
        syntheticSamples, 0.0, std::vector<double>(500, 0.0), 500, 67890);
    if (bootstrap.conditionalSuccessful < 495 || bootstrap.jointSuccessful < 495 ||
        bootstrap.intrinsicPositions.size() != 3 ||
        bootstrap.intrinsicPositions[1].sigmaEOverERms.size() < 495) {
        std::cerr << "mono-electron event-bootstrap self-test failed\n";
        return 6;
    }
    if (!jsonOutputPath.empty()) {
        std::vector<Row> bootstrapRows;
        for (const auto &sample : syntheticSamples) bootstrapRows.push_back(sample.row);
        std::vector<PositionResolution> bootstrapResolutions;
        for (const double xMm : {-400.0, 0.0, 400.0}) {
            bootstrapResolutions.push_back(positionResolution(bootstrapRows, xMm));
        }
        writeOutput(jsonOutputPath, 0.0, bootstrapRows, bootstrapResolutions, bootstrap);
    }
    std::cout << "analyze_mono_e_response self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--self-test") return selfTest();
        if (argc == 3 && std::string(argv[1]) == "--self-test-output") {
            return selfTest(argv[2]);
        }
        std::string outputPath;
        std::string specsPath;
        std::string aDrawsPath;
        double fittedA = std::numeric_limits<double>::quiet_NaN();
        int bootstrapReplicates = 500;
        std::uint64_t bootstrapSeed = 26082002ULL;
        for (int index = 1; index < argc; ++index) {
            const std::string argument = argv[index];
            if (argument == "--output" && index + 1 < argc) outputPath = argv[++index];
            else if (argument == "--specs" && index + 1 < argc) specsPath = argv[++index];
            else if (argument == "--fitted-a" && index + 1 < argc) {
                fittedA = std::stod(argv[++index]);
            } else if (argument == "--bootstrap-replicates" && index + 1 < argc) {
                bootstrapReplicates = std::stoi(argv[++index]);
            } else if (argument == "--bootstrap-seed" && index + 1 < argc) {
                bootstrapSeed = std::stoull(argv[++index]);
            } else if (argument == "--fitted-a-draws" && index + 1 < argc) {
                aDrawsPath = argv[++index];
            } else {
                throw std::runtime_error("unknown or incomplete argument: " + argument);
            }
        }
        if (outputPath.empty() || specsPath.empty() || !std::isfinite(fittedA) ||
            fittedA < 0.0 || bootstrapReplicates < 500) {
            throw std::runtime_error(
                "usage: analyze_mono_e_response --output FILE --fitted-a A --specs TSV "
                "[--bootstrap-replicates N>=500] [--bootstrap-seed SEED] "
                "[--fitted-a-draws ONE_COLUMN_FILE]");
        }
        const auto specs = readSpecs(specsPath);
        std::vector<AnalyzedSample> samples;
        samples.reserve(specs.size());
        for (const auto &spec : specs) samples.push_back(analyzeOne(spec, fittedA));
        std::sort(samples.begin(), samples.end(),
                  [](const AnalyzedSample &left, const AnalyzedSample &right) {
            return std::tie(left.row.input.xMm, left.row.input.energyKev) <
                   std::tie(right.row.input.xMm, right.row.input.energyKev);
        });
        std::vector<Row> rows;
        rows.reserve(samples.size());
        for (const auto &sample : samples) rows.push_back(sample.row);
        std::vector<PositionResolution> resolutions;
        for (const double xMm : {-400.0, 0.0, 400.0}) {
            resolutions.push_back(positionResolution(rows, xMm));
        }
        const auto aDraws = readADraws(aDrawsPath);
        const auto bootstrap = bootstrapResponses(
            samples, fittedA, aDraws, bootstrapReplicates, bootstrapSeed);
        writeOutput(outputPath, fittedA, rows, resolutions, bootstrap);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "analyze_mono_e_response: " << error.what() << '\n';
        return 1;
    }
}
