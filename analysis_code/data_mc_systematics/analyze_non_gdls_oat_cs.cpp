#include <TFile.h>
#include <TKey.h>
#include <TTree.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kTttClockHz = 125.0e6;
constexpr double kNpePerCharge = 0.003047797883;
constexpr double kCsLow = 35.0;
constexpr double kCsHigh = 58.0;
constexpr double kCsAlphaScale = 0.988;
constexpr double kCoLow = 65.0;
constexpr double kCoHigh = 150.0;
constexpr double kCoAlphaScale = 1.0;
constexpr int kMaximumIterations = 200;
constexpr double kRelativeDevianceGate = 2.0e-9;
constexpr double kScaledKktGate = 1.0e-5;

struct Options {
    fs::path specs;
    fs::path csData;
    fs::path coData;
    fs::path background;
    fs::path output;
    int replicates = 500;
    std::uint64_t seed = 2026082403ULL;
    int jobs = 1;
};

struct Spec {
    std::string node;
    std::string role;
    std::string family;
    std::string direction;
    fs::path csRoot;
    fs::path coRoot;
    Long64_t expectedEvents = 0;
};

struct DataSample {
    fs::path path;
    Long64_t entries = 0;
    int treeCycle = 0;
    double durationSeconds = 0.0;
    std::vector<double> totalBins;
    double channel0WindowSum = 0.0;
    double channel1WindowSum = 0.0;
};

struct DataModel {
    std::string source;
    double low = 0.0;
    double high = 0.0;
    double alphaScale = 1.0;
    double alpha = 0.0;
    DataSample on;
    DataSample off;
    std::vector<double> observedOn;
    std::vector<double> observedOff;
    double channelLogRatio = std::numeric_limits<double>::quiet_NaN();
};

struct Category {
    int pmt0 = 0;
    int pmt1 = 0;
    Long64_t count = 0;
};

struct McSample {
    fs::path path;
    Long64_t generated = 0;
    std::vector<Category> categories;
};

struct ResponseMetrics {
    double meanAllGenerated = 0.0;
    double zeroPeFraction = 0.0;
    double p90Nonzero = 0.0;
    double channelLogRatio = std::numeric_limits<double>::quiet_NaN();
};

struct FitResult {
    double deviance = std::numeric_limits<double>::infinity();
    double exposure = std::numeric_limits<double>::quiet_NaN();
    int iterations = 0;
    double maximumScaledKkt = std::numeric_limits<double>::infinity();
    double relativeDevianceChange = std::numeric_limits<double>::infinity();
    bool converged = false;
};

struct BootstrapRow {
    int replicate = -1;
    ResponseMetrics response;
    FitResult fit;
};

struct SampleResult {
    Spec spec;
    std::string source;
    ResponseMetrics nominalResponse;
    FitResult nominalFit;
    std::vector<BootstrapRow> bootstrap;
};

[[noreturn]] void fail(const std::string &message) {
    throw std::runtime_error(message);
}

std::vector<std::string> split(const std::string &text, char delimiter) {
    std::vector<std::string> fields;
    std::stringstream stream(text);
    std::string field;
    while (std::getline(stream, field, delimiter)) fields.push_back(field);
    if (!text.empty() && text.back() == delimiter) fields.emplace_back();
    return fields;
}

std::string jsonEscape(const std::string &text) {
    std::string escaped;
    escaped.reserve(text.size());
    for (const char character : text) {
        switch (character) {
            case '\\': escaped += "\\\\"; break;
            case '"': escaped += "\\\""; break;
            case '\n': escaped += "\\n"; break;
            case '\r': escaped += "\\r"; break;
            case '\t': escaped += "\\t"; break;
            default: escaped += character; break;
        }
    }
    return escaped;
}

fs::path requireFile(const fs::path &input) {
    const fs::path path = fs::weakly_canonical(input);
    if (!fs::is_regular_file(path) || fs::file_size(path) == 0) {
        fail("Missing or empty input: " + path.string());
    }
    return path;
}

long long parseInteger(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const long long value = std::stoll(text, &used);
    if (used != text.size()) fail("Invalid integer " + name + ": " + text);
    return value;
}

Options parseOptions(int argc, char **argv) {
    Options options;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            std::cout
                << "Usage: " << argv[0]
                << " --specs FILE --cs-data FILE --co-data FILE --background FILE"
                << " --output DIR [--replicates 500 --seed N --jobs N]\n";
            std::exit(0);
        }
        if (index + 1 >= argc) fail("Missing value after " + argument);
        const std::string value = argv[++index];
        if (argument == "--specs") options.specs = value;
        else if (argument == "--cs-data") options.csData = value;
        else if (argument == "--co-data") options.coData = value;
        else if (argument == "--background") options.background = value;
        else if (argument == "--output") options.output = value;
        else if (argument == "--replicates") {
            options.replicates = static_cast<int>(parseInteger(value, argument));
        } else if (argument == "--seed") {
            const long long parsed = parseInteger(value, argument);
            if (parsed <= 0) fail("Seed must be positive");
            options.seed = static_cast<std::uint64_t>(parsed);
        } else if (argument == "--jobs") {
            options.jobs = static_cast<int>(parseInteger(value, argument));
        } else {
            fail("Unknown option: " + argument);
        }
    }
    if (options.specs.empty() || options.csData.empty() || options.coData.empty() ||
        options.background.empty() || options.output.empty()) {
        fail("All required paths must be supplied");
    }
    if (options.replicates <= 0 || options.jobs <= 0) {
        fail("replicates and jobs must be positive");
    }
    return options;
}

std::vector<Spec> readSpecs(const fs::path &input) {
    const fs::path path = requireFile(input);
    std::ifstream stream(path);
    std::string line;
    if (!std::getline(stream, line)) fail("Empty specs TSV");
    if (line != "node\trole\tfamily\tdirection\tcs_root\tco_root\texpected_events") {
        fail("Unexpected specs TSV header");
    }
    std::vector<Spec> specs;
    std::map<std::string, int> seen;
    while (std::getline(stream, line)) {
        if (line.empty()) continue;
        const auto fields = split(line, '\t');
        if (fields.size() != 7) fail("Malformed specs TSV row");
        Spec spec;
        spec.node = fields[0];
        spec.role = fields[1];
        spec.family = fields[2];
        spec.direction = fields[3];
        spec.csRoot = requireFile(fields[4]);
        spec.coRoot = requireFile(fields[5]);
        spec.expectedEvents = parseInteger(fields[6], "expected_events");
        if (spec.node.empty() || spec.family.empty() || spec.expectedEvents <= 0) {
            fail("Invalid specs TSV content");
        }
        if (++seen[spec.node] != 1) fail("Duplicate node in specs TSV: " + spec.node);
        specs.push_back(std::move(spec));
    }
    if (specs.empty()) fail("No specs TSV rows");
    return specs;
}

void requireBranch(TTree *tree, const char *name, const fs::path &path) {
    if (!tree->GetBranch(name)) fail("Missing branch '" + std::string(name) + "' in " + path.string());
}

int integerBin(double npe, int bins) {
    if (!(npe >= -0.5 && npe < static_cast<double>(bins) - 0.5)) return -1;
    return static_cast<int>(std::floor(npe + 0.5));
}

DataSample readDataSample(const fs::path &input, double low, double high,
                          int maximumBin = 220) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) fail("Cannot open data ROOT: " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    auto *key = file->GetKey("phys_tree");
    if (!tree) fail("phys_tree missing in " + path.string());
    for (const char *branch : {"SyncTime_TTT", "Charge_CH0", "Charge_CH1"}) {
        requireBranch(tree, branch, path);
    }
    DataSample sample;
    sample.path = path;
    sample.entries = tree->GetEntries();
    sample.treeCycle = key ? key->GetCycle() : 0;
    sample.totalBins.assign(maximumBin + 1, 0.0);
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
    for (Long64_t entry = 0; entry < sample.entries; ++entry) {
        tree->GetEntry(entry);
        if (!std::isfinite(charge0) || !std::isfinite(charge1)) {
            fail("Non-finite charge in " + path.string());
        }
        minimum = std::min(minimum, ttt);
        maximum = std::max(maximum, ttt);
        const double npe0 = charge0 * kNpePerCharge;
        const double npe1 = charge1 * kNpePerCharge;
        const double total = npe0 + npe1;
        const int bin = integerBin(total, static_cast<int>(sample.totalBins.size()));
        if (bin >= 0) sample.totalBins[bin] += 1.0;
        // Match the primary histogram selection exactly: the integer-centered
        // 1-NPE bin, rather than the unbinned charge value, must have its center
        // in the declared fit window.
        const int firstWindowBin = static_cast<int>(std::ceil(low - 1.0e-12));
        const int lastWindowBin = static_cast<int>(std::ceil(high - 1.0e-12));
        if (bin >= firstWindowBin && bin < lastWindowBin) {
            sample.channel0WindowSum += npe0;
            sample.channel1WindowSum += npe1;
        }
    }
    if (sample.entries <= 0 || maximum <= minimum) {
        fail("Invalid entries/TTT range in " + path.string());
    }
    sample.durationSeconds = static_cast<double>(maximum - minimum) / kTttClockHz;
    if (!(sample.durationSeconds > 0.0)) fail("Non-positive duration in " + path.string());
    return sample;
}

DataModel buildDataModel(const std::string &source, const fs::path &onPath,
                         const fs::path &offPath, double low, double high,
                         double alphaScale) {
    DataModel model;
    model.source = source;
    model.low = low;
    model.high = high;
    model.alphaScale = alphaScale;
    model.on = readDataSample(onPath, low, high);
    model.off = readDataSample(offPath, low, high);
    model.alpha = model.on.durationSeconds / model.off.durationSeconds * alphaScale;
    const int first = static_cast<int>(std::ceil(low - 1.0e-12));
    const int last = static_cast<int>(std::ceil(high - 1.0e-12));
    for (int n = first; n < last; ++n) {
        model.observedOn.push_back(model.on.totalBins.at(static_cast<std::size_t>(n)));
        model.observedOff.push_back(model.off.totalBins.at(static_cast<std::size_t>(n)));
    }
    const double channel0 = model.on.channel0WindowSum -
                            model.alpha * model.off.channel0WindowSum;
    const double channel1 = model.on.channel1WindowSum -
                            model.alpha * model.off.channel1WindowSum;
    if (!(channel0 > 0.0 && channel1 > 0.0)) {
        fail("Non-positive background-subtracted channel sum for " + source);
    }
    model.channelLogRatio = std::log(channel1 / channel0);
    return model;
}

McSample readMcSample(const fs::path &input, Long64_t expectedEvents) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) fail("Cannot open MC ROOT: " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) fail("output tree missing in " + path.string());
    for (const char *branch : {"mcpecount", "mcPMTID", "mcPMTNPE"}) {
        requireBranch(tree, branch, path);
    }
    McSample sample;
    sample.path = path;
    sample.generated = tree->GetEntries();
    if (sample.generated != expectedEvents) {
        fail("MC entry mismatch in " + path.string());
    }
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
    std::map<std::pair<int, int>, Long64_t> counts;
    for (Long64_t entry = 0; entry < sample.generated; ++entry) {
        tree->GetEntry(entry);
        if (total < 0 || !ids || !npes || ids->size() != npes->size()) {
            fail("Malformed/negative MC PE entry in " + path.string());
        }
        int pmt0 = 0;
        int pmt1 = 0;
        for (std::size_t index = 0; index < ids->size(); ++index) {
            if (npes->at(index) < 0) fail("Negative PMT NPE in " + path.string());
            if (ids->at(index) == 0) pmt0 += npes->at(index);
            else if (ids->at(index) == 1) pmt1 += npes->at(index);
            else fail("Unknown PMT ID in " + path.string());
        }
        if (pmt0 + pmt1 != total) fail("PMT sum mismatch in " + path.string());
        ++counts[{pmt0, pmt1}];
    }
    for (const auto &[key, count] : counts) {
        sample.categories.push_back(Category{key.first, key.second, count});
    }
    return sample;
}

double type7QuantileFromCounts(const std::vector<double> &counts, double probability,
                               bool excludeZero) {
    double count = 0.0;
    for (std::size_t n = excludeZero ? 1 : 0; n < counts.size(); ++n) count += counts[n];
    if (!(count > 0.0)) fail("Cannot compute quantile from empty counts");
    const double position = probability * (count - 1.0);
    const double lowerRank = std::floor(position);
    const double upperRank = std::ceil(position);
    auto valueAt = [&](double targetRank) {
        double cumulative = 0.0;
        for (std::size_t n = excludeZero ? 1 : 0; n < counts.size(); ++n) {
            cumulative += counts[n];
            if (cumulative > targetRank + 1.0e-12) return static_cast<double>(n);
        }
        return static_cast<double>(counts.size() - 1);
    };
    const double low = valueAt(lowerRank);
    const double high = valueAt(upperRank);
    return low + (position - lowerRank) * (high - low);
}

ResponseMetrics responseMetrics(const McSample &sample,
                                const std::vector<double> &weights,
                                double low, double high,
                                std::vector<double> *integerCounts = nullptr) {
    if (weights.size() != sample.categories.size()) fail("Category weight-size mismatch");
    int maximum = 0;
    for (const auto &category : sample.categories) {
        maximum = std::max(maximum, category.pmt0 + category.pmt1);
    }
    std::vector<double> counts(static_cast<std::size_t>(maximum) + 1, 0.0);
    double events = 0.0;
    double sumTotal = 0.0;
    double sum0Window = 0.0;
    double sum1Window = 0.0;
    for (std::size_t index = 0; index < sample.categories.size(); ++index) {
        const double weight = weights[index];
        if (!(weight >= 0.0 && std::isfinite(weight))) fail("Invalid bootstrap weight");
        const auto &category = sample.categories[index];
        const int total = category.pmt0 + category.pmt1;
        counts[static_cast<std::size_t>(total)] += weight;
        events += weight;
        sumTotal += weight * static_cast<double>(total);
        if (static_cast<double>(total) >= low && static_cast<double>(total) < high) {
            sum0Window += weight * static_cast<double>(category.pmt0);
            sum1Window += weight * static_cast<double>(category.pmt1);
        }
    }
    if (!(events > 0.0 && sum0Window > 0.0 && sum1Window > 0.0)) {
        fail("Bootstrap/nominal response has empty event or channel support");
    }
    ResponseMetrics result;
    result.meanAllGenerated = sumTotal / events;
    result.zeroPeFraction = counts.empty() ? 0.0 : counts[0] / events;
    result.p90Nonzero = type7QuantileFromCounts(counts, 0.90, true);
    result.channelLogRatio = std::log(sum1Window / sum0Window);
    if (integerCounts) *integerCounts = std::move(counts);
    return result;
}

double poissonDeviance(double observed, double expected) {
    if (!(expected > 0.0 && observed >= 0.0)) fail("Invalid Poisson arguments");
    if (observed == 0.0) return 2.0 * expected;
    return 2.0 * (expected - observed + observed * std::log(observed / expected));
}

double objective(const std::vector<double> &y, const std::vector<double> &z,
                 const std::vector<double> &m, const std::vector<double> &lambda,
                 const std::vector<double> &background, double exposure,
                 double alpha) {
    double value = 0.0;
    for (std::size_t index = 0; index < y.size(); ++index) {
        value += poissonDeviance(m[index], std::max(1.0e-300, lambda[index]));
        value += poissonDeviance(z[index], std::max(1.0e-300, background[index]));
        value += poissonDeviance(y[index], std::max(1.0e-300,
            exposure * lambda[index] + alpha * background[index]));
    }
    return value;
}

template <typename Function>
double positiveNewton(double initial, Function function) {
    double value = std::max(1.0e-12, initial);
    double current = std::get<2>(function(value));
    for (int iteration = 0; iteration < 80; ++iteration) {
        const auto [gradient, curvature, ignored] = function(value);
        (void)ignored;
        if (!(curvature > 0.0 && std::isfinite(curvature))) break;
        const double step = gradient / curvature;
        double multiplier = 1.0;
        bool accepted = false;
        for (int line = 0; line < 60; ++line) {
            const double candidate = value - multiplier * step;
            if (candidate > 0.0 && std::isfinite(candidate)) {
                const double candidateObjective = std::get<2>(function(candidate));
                if (candidateObjective <= current + 1.0e-11) {
                    value = candidate;
                    current = candidateObjective;
                    accepted = true;
                    break;
                }
            }
            multiplier *= 0.5;
        }
        if (!accepted || std::abs(multiplier * step) <=
                         2.0e-12 * std::max(1.0, value)) break;
    }
    return std::max(1.0e-12, value);
}

FitResult fitLatentA0(const DataModel &data, const std::vector<double> &counts) {
    const int first = static_cast<int>(std::ceil(data.low - 1.0e-12));
    const std::size_t bins = data.observedOn.size();
    std::vector<double> m(bins, 0.0);
    for (std::size_t local = 0; local < bins; ++local) {
        const std::size_t n = static_cast<std::size_t>(first) + local;
        if (n < counts.size()) m[local] = counts[n];
    }
    const double observedMc = std::accumulate(m.begin(), m.end(), 0.0);
    if (!(observedMc > 0.0)) fail("No MC support in fixed fit window");
    std::vector<double> lambda(bins, 1.0e-12);
    std::vector<double> background(bins, 1.0);
    for (std::size_t index = 0; index < bins; ++index) {
        lambda[index] = std::max(1.0e-12, m[index]);
        background[index] = std::max(1.0e-12, data.observedOff[index] + 0.5);
    }
    double signalEstimate = 0.0;
    for (std::size_t index = 0; index < bins; ++index) {
        signalEstimate += data.observedOn[index] - data.alpha * data.observedOff[index];
    }
    double exposure = std::max(1.0e-12, signalEstimate / observedMc);
    auto profileBackground = [&]() {
        for (std::size_t index = 0; index < bins; ++index) {
            const double y = data.observedOn[index];
            const double z = data.observedOff[index];
            const double signal = exposure * lambda[index];
            background[index] = positiveNewton(background[index], [&](double candidate) {
                const double expected = std::max(1.0e-300, signal + data.alpha * candidate);
                const double gradient = 1.0 - z / candidate +
                                        data.alpha * (1.0 - y / expected);
                const double curvature = z / (candidate * candidate) +
                    data.alpha * data.alpha * y / (expected * expected);
                const double value = poissonDeviance(z, candidate) +
                                     poissonDeviance(y, expected);
                return std::tuple<double, double, double>{gradient, curvature, value};
            });
        }
    };
    auto profileLambda = [&]() {
        for (std::size_t index = 0; index < bins; ++index) {
            const double y = data.observedOn[index];
            const double observed = m[index];
            const double off = data.alpha * background[index];
            lambda[index] = positiveNewton(lambda[index], [&](double candidate) {
                const double expected = std::max(1.0e-300, exposure * candidate + off);
                const double gradient = 1.0 - observed / candidate +
                                        exposure * (1.0 - y / expected);
                const double curvature = observed / (candidate * candidate) +
                    exposure * exposure * y / (expected * expected);
                const double value = poissonDeviance(observed, candidate) +
                                     poissonDeviance(y, expected);
                return std::tuple<double, double, double>{gradient, curvature, value};
            });
        }
    };
    auto profileExposure = [&]() {
        exposure = positiveNewton(exposure, [&](double candidate) {
            double gradient = 0.0;
            double curvature = 0.0;
            double value = 0.0;
            for (std::size_t index = 0; index < bins; ++index) {
                const double expected = std::max(1.0e-300,
                    candidate * lambda[index] + data.alpha * background[index]);
                gradient += lambda[index] * (1.0 - data.observedOn[index] / expected);
                curvature += data.observedOn[index] * lambda[index] * lambda[index] /
                             (expected * expected);
                value += poissonDeviance(data.observedOn[index], expected);
            }
            return std::tuple<double, double, double>{gradient, curvature, value};
        });
    };
    auto gauge = [&]() {
        const double fitted = std::accumulate(lambda.begin(), lambda.end(), 0.0);
        if (!(fitted > 0.0)) fail("Invalid latent scale gauge");
        const double factor = observedMc / fitted;
        for (double &value : lambda) value *= factor;
        exposure /= factor;
    };
    auto maximumKkt = [&]() {
        double maximum = 0.0;
        double exposureGradient = 0.0;
        double exposureDenominator = 0.0;
        for (std::size_t index = 0; index < bins; ++index) {
            const double expected = std::max(1.0e-300,
                exposure * lambda[index] + data.alpha * background[index]);
            const double gradientLambda = 1.0 - m[index] / lambda[index] +
                exposure * (1.0 - data.observedOn[index] / expected);
            const double denominatorLambda = 1.0 + m[index] / lambda[index] +
                exposure * (1.0 + data.observedOn[index] / expected);
            const double violationLambda =
                (lambda[index] <= 2.0e-12 && gradientLambda >= 0.0)
                ? 0.0 : std::abs(gradientLambda) / std::max(1.0e-300, denominatorLambda);
            const double gradientBackground = 1.0 - data.observedOff[index] / background[index] +
                data.alpha * (1.0 - data.observedOn[index] / expected);
            const double denominatorBackground = 1.0 + data.observedOff[index] / background[index] +
                data.alpha * (1.0 + data.observedOn[index] / expected);
            const double violationBackground =
                (background[index] <= 2.0e-12 && gradientBackground >= 0.0)
                ? 0.0 : std::abs(gradientBackground) /
                         std::max(1.0e-300, denominatorBackground);
            maximum = std::max({maximum, violationLambda, violationBackground});
            exposureGradient += lambda[index] *
                (1.0 - data.observedOn[index] / expected);
            exposureDenominator += exposure * lambda[index] *
                (1.0 + data.observedOn[index] / expected);
        }
        const double exposureViolation = std::abs(exposure * exposureGradient) /
            std::max(1.0e-300, exposureDenominator);
        return std::max(maximum, exposureViolation);
    };

    double previous = objective(data.observedOn, data.observedOff, m, lambda,
                                background, exposure, data.alpha);
    FitResult result;
    for (int iteration = 0; iteration < kMaximumIterations; ++iteration) {
        profileBackground();
        profileExposure();
        profileLambda();
        gauge();
        profileBackground();
        profileExposure();
        gauge();
        const double current = objective(data.observedOn, data.observedOff, m, lambda,
                                         background, exposure, data.alpha);
        if (current > previous + 1.0e-6 * std::max(1.0, std::abs(previous))) {
            fail("Latent profiler lost monotonicity");
        }
        result.relativeDevianceChange = std::abs(current - previous) /
                                        std::max(1.0, std::abs(current));
        result.maximumScaledKkt = maximumKkt();
        result.iterations = iteration + 1;
        result.deviance = current;
        result.exposure = exposure;
        previous = current;
        if (result.relativeDevianceChange < kRelativeDevianceGate &&
            result.maximumScaledKkt < kScaledKktGate) {
            result.converged = true;
            break;
        }
    }
    if (!result.converged) {
        std::ostringstream message;
        message << "Latent profiler failed: iterations=" << result.iterations
                << " relD=" << result.relativeDevianceChange
                << " KKT=" << result.maximumScaledKkt;
        fail(message.str());
    }
    return result;
}

std::uint64_t stableSeed(const std::string &text, std::uint64_t base) {
    std::uint64_t hash = 1469598103934665603ULL ^ base;
    for (const unsigned char character : text) {
        hash ^= character;
        hash *= 1099511628211ULL;
    }
    return hash;
}

std::vector<double> nominalWeights(const McSample &sample) {
    std::vector<double> weights;
    weights.reserve(sample.categories.size());
    for (const auto &category : sample.categories) {
        weights.push_back(static_cast<double>(category.count));
    }
    return weights;
}

SampleResult analyzeSample(const Spec &spec, const std::string &source,
                           const McSample &sample, const DataModel &data,
                           int replicates, std::uint64_t seed) {
    SampleResult result;
    result.spec = spec;
    result.source = source;
    std::vector<double> integerCounts;
    result.nominalResponse = responseMetrics(sample, nominalWeights(sample),
                                             data.low, data.high, &integerCounts);
    result.nominalFit = fitLatentA0(data, integerCounts);
    result.bootstrap.reserve(static_cast<std::size_t>(replicates));
    std::mt19937_64 random(stableSeed(spec.node + ":" + source, seed));
    std::vector<double> weights(sample.categories.size(), 0.0);
    for (int replicate = 0; replicate < replicates; ++replicate) {
        for (std::size_t index = 0; index < sample.categories.size(); ++index) {
            std::poisson_distribution<Long64_t> poisson(sample.categories[index].count);
            weights[index] = static_cast<double>(poisson(random));
        }
        BootstrapRow row;
        row.replicate = replicate;
        row.response = responseMetrics(sample, weights, data.low, data.high, &integerCounts);
        row.fit = fitLatentA0(data, integerCounts);
        result.bootstrap.push_back(std::move(row));
    }
    return result;
}

void writeOutputs(const fs::path &output, const Options &options,
                  const std::vector<SampleResult> &results,
                  const DataModel &cs, const DataModel &co) {
    fs::create_directories(output);
    const fs::path nominalPath = output / "nominal.tsv";
    const fs::path bootstrapPath = output / "bootstrap.tsv";
    const fs::path statusPath = output / "backend_status.json";
    std::ofstream nominal(nominalPath);
    std::ofstream bootstrap(bootstrapPath);
    if (!nominal || !bootstrap) fail("Cannot create output TSV files");
    nominal << "node\trole\tfamily\tdirection\tsource\tmean_all_generated"
            << "\tzero_pe_fraction\tp90_nonzero\tchannel_log_ratio"
            << "\tdata_channel_log_ratio\tchannel_log_ratio_residual"
            << "\tdeviance\texposure\titerations\tmax_scaled_kkt\trel_deviance_change\n";
    bootstrap << "node\trole\tfamily\tdirection\tsource\treplicate"
              << "\tmean_all_generated\tzero_pe_fraction\tp90_nonzero"
              << "\tchannel_log_ratio\tdeviance\texposure\titerations"
              << "\tmax_scaled_kkt\trel_deviance_change\n";
    nominal << std::setprecision(17);
    bootstrap << std::setprecision(17);
    int completed = 0;
    double maximumKkt = 0.0;
    double maximumRelative = 0.0;
    for (const auto &result : results) {
        const DataModel &data = result.source == "Cs137" ? cs : co;
        nominal << result.spec.node << '\t' << result.spec.role << '\t'
                << result.spec.family << '\t' << result.spec.direction << '\t'
                << result.source << '\t' << result.nominalResponse.meanAllGenerated << '\t'
                << result.nominalResponse.zeroPeFraction << '\t'
                << result.nominalResponse.p90Nonzero << '\t'
                << result.nominalResponse.channelLogRatio << '\t'
                << data.channelLogRatio << '\t'
                << result.nominalResponse.channelLogRatio - data.channelLogRatio << '\t'
                << result.nominalFit.deviance << '\t' << result.nominalFit.exposure << '\t'
                << result.nominalFit.iterations << '\t'
                << result.nominalFit.maximumScaledKkt << '\t'
                << result.nominalFit.relativeDevianceChange << '\n';
        maximumKkt = std::max(maximumKkt, result.nominalFit.maximumScaledKkt);
        maximumRelative = std::max(maximumRelative,
                                   result.nominalFit.relativeDevianceChange);
        for (const auto &row : result.bootstrap) {
            bootstrap << result.spec.node << '\t' << result.spec.role << '\t'
                      << result.spec.family << '\t' << result.spec.direction << '\t'
                      << result.source << '\t' << row.replicate << '\t'
                      << row.response.meanAllGenerated << '\t'
                      << row.response.zeroPeFraction << '\t'
                      << row.response.p90Nonzero << '\t'
                      << row.response.channelLogRatio << '\t'
                      << row.fit.deviance << '\t' << row.fit.exposure << '\t'
                      << row.fit.iterations << '\t' << row.fit.maximumScaledKkt << '\t'
                      << row.fit.relativeDevianceChange << '\n';
            ++completed;
            maximumKkt = std::max(maximumKkt, row.fit.maximumScaledKkt);
            maximumRelative = std::max(maximumRelative,
                                       row.fit.relativeDevianceChange);
        }
    }
    nominal.close();
    bootstrap.close();
    if (!nominal || !bootstrap) fail("Failed writing output TSV files");
    std::ofstream status(statusPath);
    if (!status) fail("Cannot create backend_status.json");
    status << std::setprecision(17)
           << "{\n"
           << "  \"schema_version\": 1,\n"
           << "  \"status\": \"complete\",\n"
           << "  \"method\": {\n"
           << "    \"primary_statistic\": \"single-position full latent integer-NPE Poisson deviance with raw on, raw shared-off, and MC auxiliary terms\",\n"
           << "    \"fixed_a\": 0.0,\n"
           << "    \"fixed_gain\": 1.0,\n"
           << "    \"profiled_nuisances\": [\"source_exposure\", \"off_mean_per_bin\", \"latent_integer_npe_expectation\"],\n"
           << "    \"bootstrap\": \"independent Pois(1) MC-event weights aggregated by joint (PMT0,PMT1) cell; Data on/off fixed; noncoverage MC-noise propagation\",\n"
           << "    \"mean_universe\": \"all generated events including zero-PE\",\n"
           << "    \"p90_universe\": \"generated events with total NPE > 0; diagnostic only\",\n"
           << "    \"channel_metric\": \"log(sum PMT1 NPE / sum PMT0 NPE) among events in integer-centered 1-NPE bins whose centers are in the fixed total-NPE window; Data uses raw on minus alpha times raw off channel sums\"\n"
           << "  },\n"
           << "  \"configuration\": {\n"
           << "    \"replicates\": " << options.replicates << ",\n"
           << "    \"seed\": " << options.seed << ",\n"
           << "    \"jobs\": " << options.jobs << ",\n"
           << "    \"npe_per_charge\": " << kNpePerCharge << ",\n"
           << "    \"Cs137\": {\"window_npe\": [" << kCsLow << ", " << kCsHigh
           << "], \"background_alpha_scale\": " << kCsAlphaScale << "},\n"
           << "    \"Co60\": {\"window_npe\": [" << kCoLow << ", " << kCoHigh
           << "], \"background_alpha_scale\": " << kCoAlphaScale
           << ", \"diagnostic_only\": true}\n"
           << "  },\n"
           << "  \"data\": {\n"
           << "    \"Cs137\": {\"path\": \"" << jsonEscape(cs.on.path.string())
           << "\", \"entries\": " << cs.on.entries << ", \"tree_cycle\": "
           << cs.on.treeCycle << ", \"duration_seconds\": " << cs.on.durationSeconds
           << ", \"background_alpha\": " << cs.alpha
           << ", \"channel_log_ratio\": " << cs.channelLogRatio << "},\n"
           << "    \"Co60\": {\"path\": \"" << jsonEscape(co.on.path.string())
           << "\", \"entries\": " << co.on.entries << ", \"tree_cycle\": "
           << co.on.treeCycle << ", \"duration_seconds\": " << co.on.durationSeconds
           << ", \"background_alpha\": " << co.alpha
           << ", \"channel_log_ratio\": " << co.channelLogRatio << "},\n"
           << "    \"background\": {\"path\": \"" << jsonEscape(cs.off.path.string())
           << "\", \"entries\": " << cs.off.entries << ", \"tree_cycle\": "
           << cs.off.treeCycle << ", \"duration_seconds\": " << cs.off.durationSeconds
           << "}\n"
           << "  },\n"
           << "  \"convergence\": {\n"
           << "    \"nominal_fits\": " << results.size() << ",\n"
           << "    \"bootstrap_fits\": " << completed << ",\n"
           << "    \"failed_fits\": 0,\n"
           << "    \"maximum_scaled_kkt\": " << maximumKkt << ",\n"
           << "    \"maximum_relative_deviance_change\": " << maximumRelative << ",\n"
           << "    \"kkt_gate\": " << kScaledKktGate << ",\n"
           << "    \"relative_deviance_gate\": " << kRelativeDevianceGate << "\n"
           << "  }\n"
           << "}\n";
    status.close();
    if (!status) fail("Failed writing backend_status.json");
}

}  // namespace

int main(int argc, char **argv) {
    try {
        const Options options = parseOptions(argc, argv);
        const std::vector<Spec> specs = readSpecs(options.specs);
        const DataModel cs = buildDataModel("Cs137", options.csData,
                                            options.background, kCsLow, kCsHigh,
                                            kCsAlphaScale);
        const DataModel co = buildDataModel("Co60", options.coData,
                                            options.background, kCoLow, kCoHigh,
                                            kCoAlphaScale);
        struct Task {
            std::size_t specIndex = 0;
            std::string source;
            McSample sample;
            const DataModel *data = nullptr;
        };
        // ROOT's global object registries are not relied upon for concurrent I/O.
        // Read and validate every input serially, then parallelize pure C++ fits.
        std::vector<Task> tasks;
        for (std::size_t index = 0; index < specs.size(); ++index) {
            tasks.push_back(Task{index, "Cs137",
                                 readMcSample(specs[index].csRoot,
                                              specs[index].expectedEvents), &cs});
            tasks.push_back(Task{index, "Co60",
                                 readMcSample(specs[index].coRoot,
                                              specs[index].expectedEvents), &co});
        }
        std::vector<SampleResult> results(tasks.size());
        std::atomic<std::size_t> next{0};
        std::mutex errorMutex;
        std::string firstError;
        const int workers = std::min<int>(options.jobs, static_cast<int>(tasks.size()));
        std::vector<std::thread> threads;
        for (int worker = 0; worker < workers; ++worker) {
            threads.emplace_back([&]() {
                while (true) {
                    const std::size_t taskIndex = next.fetch_add(1);
                    if (taskIndex >= tasks.size()) break;
                    try {
                        const auto &task = tasks[taskIndex];
                        results[taskIndex] = analyzeSample(specs[task.specIndex],
                                                          task.source, task.sample,
                                                          *task.data, options.replicates,
                                                          options.seed);
                    } catch (const std::exception &error) {
                        std::lock_guard<std::mutex> lock(errorMutex);
                        if (firstError.empty()) firstError = error.what();
                        break;
                    }
                }
            });
        }
        for (auto &thread : threads) thread.join();
        if (!firstError.empty()) fail(firstError);
        writeOutputs(options.output, options, results, cs, co);
        std::cout << "Wrote non-GdLS OAT backend artifacts to " << options.output << '\n';
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
