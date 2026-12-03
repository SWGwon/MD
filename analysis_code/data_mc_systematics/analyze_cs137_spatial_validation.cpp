// Fixed-node, single-position Cs-137 full-latent plug-in GOF.
//
// The validated production likelihood is included rather than copied.  This
// executable adds only the single-position profile, deterministic toy
// generation, and a deliberately narrow I/O contract needed by the separate
// +/-20 cm spatial validation.
#define main md_embedded_cs137_template_main
#include "../data_mc_template_fit/fit_cs137_template.cpp"
#undef main

#include <atomic>
#include <cstdint>
#include <mutex>
#include <thread>

namespace {

constexpr double kSpatialKktGate = 1.0e-5;
constexpr double kSpatialRelativeGate = 2.0e-9;
constexpr int kSpatialMaximumIterations = 200;

struct SpatialOptions {
    fs::path data;
    fs::path background;
    fs::path mc;
    fs::path output;
    std::string label;
    std::string role;
    double xMm = std::numeric_limits<double>::quiet_NaN();
    double windowLow = std::numeric_limits<double>::quiet_NaN();
    double windowHigh = std::numeric_limits<double>::quiet_NaN();
    double alphaScale = 0.988;
    double npePerCharge = 0.003047797883;
    double xMax = 400.0;
    Long64_t expectedEvents = 300000;
    int toys = 500;
    int toyStart = 0;
    int jobs = 1;
    std::uint64_t seed = 2026082404ULL;
};

struct SpatialState {
    LatentPositionModel model;
    Spectrum measuredOff;
    std::vector<double> offMean;
    std::vector<bool> activeBin;
    double deviance = std::numeric_limits<double>::infinity();
    int iterations = 0;
    double maximumScaledKkt = std::numeric_limits<double>::infinity();
    double relativeDevianceChange = std::numeric_limits<double>::infinity();
    bool converged = false;
};

struct SpatialResponse {
    double meanAllGenerated = 0.0;
    double zeroPeFraction = 0.0;
    double p90Nonzero = 0.0;
};

struct ToyRow {
    int toyIndex = -1;
    std::uint64_t toySeed = 0;
    std::string status = "failed";
    double deviance = std::numeric_limits<double>::quiet_NaN();
    int iterations = 0;
    double maximumScaledKkt = std::numeric_limits<double>::quiet_NaN();
    double relativeDevianceChange = std::numeric_limits<double>::quiet_NaN();
    std::string error;
};

std::string spatialJsonEscape(const std::string &text) {
    std::string result;
    for (const char character : text) {
        switch (character) {
            case '\\': result += "\\\\"; break;
            case '"': result += "\\\""; break;
            case '\n': result += "\\n"; break;
            case '\r': result += "\\r"; break;
            case '\t': result += "\\t"; break;
            default: result += character; break;
        }
    }
    return result;
}

std::string cleanSpatialTsv(std::string text) {
    for (char &character : text) {
        if (character == '\t' || character == '\n' || character == '\r') character = ' ';
    }
    return text;
}

long long spatialInteger(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const long long result = std::stoll(text, &used);
    if (used != text.size()) throw std::runtime_error("Invalid integer " + name);
    return result;
}

SpatialOptions parseSpatialOptions(int argc, char **argv) {
    SpatialOptions options;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            std::cout
                << "Usage: " << argv[0]
                << " --data FILE --background FILE --mc FILE --output DIR"
                << " --label NAME --role ROLE --x-mm X --window-low X"
                << " --window-high X [--toys 500 --toy-start 0 --jobs N"
                << " --seed N --expected-events 300000 --alpha-scale .988]\\n";
            std::exit(0);
        }
        if (index + 1 >= argc) throw std::runtime_error("Missing value after " + argument);
        const std::string value = argv[++index];
        if (argument == "--data") options.data = value;
        else if (argument == "--background") options.background = value;
        else if (argument == "--mc") options.mc = value;
        else if (argument == "--output") options.output = value;
        else if (argument == "--label") options.label = value;
        else if (argument == "--role") options.role = value;
        else if (argument == "--x-mm") options.xMm = parseDouble(value, argument);
        else if (argument == "--window-low") options.windowLow = parseDouble(value, argument);
        else if (argument == "--window-high") options.windowHigh = parseDouble(value, argument);
        else if (argument == "--alpha-scale") options.alphaScale = parseDouble(value, argument);
        else if (argument == "--npe-per-charge") options.npePerCharge = parseDouble(value, argument);
        else if (argument == "--xmax") options.xMax = parseDouble(value, argument);
        else if (argument == "--expected-events") options.expectedEvents = spatialInteger(value, argument);
        else if (argument == "--toys") options.toys = static_cast<int>(spatialInteger(value, argument));
        else if (argument == "--toy-start") options.toyStart = static_cast<int>(spatialInteger(value, argument));
        else if (argument == "--jobs") options.jobs = static_cast<int>(spatialInteger(value, argument));
        else if (argument == "--seed") {
            const long long parsed = spatialInteger(value, argument);
            if (parsed <= 0) throw std::runtime_error("Seed must be positive");
            options.seed = static_cast<std::uint64_t>(parsed);
        } else {
            throw std::runtime_error("Unknown option: " + argument);
        }
    }
    if (options.data.empty() || options.background.empty() || options.mc.empty() ||
        options.output.empty() || options.label.empty() || options.role.empty()) {
        throw std::runtime_error("Missing required spatial argument");
    }
    if (!std::isfinite(options.xMm) || !std::isfinite(options.windowLow) ||
        !std::isfinite(options.windowHigh) ||
        !(options.windowHigh > options.windowLow + 8.0) ||
        !(options.alphaScale > 0.0) || !(options.npePerCharge > 0.0) ||
        !(options.xMax > options.windowHigh + 1.0) || options.expectedEvents <= 0 ||
        options.toys < 0 || options.toyStart < 0 || options.jobs <= 0) {
        throw std::runtime_error("Invalid spatial numeric argument");
    }
    return options;
}

DataPosition buildSpatialData(const SpatialOptions &options, const RawData &background) {
    DataPosition result;
    result.label = options.label;
    result.xMm = options.xMm;
    result.source = readData(options.data, 1.0, options.xMax, options.npePerCharge);
    result.backgroundScale = result.source.durationSeconds /
                             background.durationSeconds * options.alphaScale;
    result.backgroundExpected = scaleSpectrum(background.total, result.backgroundScale);
    result.subtracted = subtract(result.source.total, result.backgroundExpected);
    result.fitLow = options.windowLow;
    result.fitHigh = options.windowHigh;
    return result;
}

double singleLatentDeviance(const SpatialState &state) {
    double value = latentPositionDeviance(state.model, state.offMean);
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (state.activeBin[bin]) {
            value += poissonDevianceTerm(state.measuredOff.value[bin],
                                         std::max(1.0e-300, state.offMean[bin]));
        }
    }
    return value;
}

void profileSingleBackground(SpatialState &state) {
    const auto &model = state.model;
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        const int local = model.binToLocal[bin];
        if (local < 0) throw std::runtime_error("Active-bin map inconsistency");
        const double observedOff = state.measuredOff.value[bin];
        double value = std::max(1.0e-12, state.offMean[bin]);
        auto objective = [&](double candidate) {
            const double signal = model.exposureScale * model.basePrediction[local];
            return poissonDevianceTerm(observedOff, candidate) +
                poissonDevianceTerm(model.observed[local],
                    std::max(1.0e-300, signal + model.alpha * candidate));
        };
        double current = objective(value);
        for (int iteration = 0; iteration < 80; ++iteration) {
            const double signal = model.exposureScale * model.basePrediction[local];
            const double expected = std::max(1.0e-300, signal + model.alpha * value);
            const double gradient = 1.0 - observedOff / value +
                model.alpha * (1.0 - model.observed[local] / expected);
            const double curvature = observedOff / (value * value) +
                model.alpha * model.alpha * model.observed[local] /
                    (expected * expected);
            if (!(curvature > 0.0 && std::isfinite(curvature))) break;
            const double step = gradient / curvature;
            double multiplier = 1.0;
            bool accepted = false;
            for (int line = 0; line < 60; ++line) {
                const double candidate = value - multiplier * step;
                if (candidate > 0.0 && std::isfinite(candidate)) {
                    const double candidateObjective = objective(candidate);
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
        state.offMean[bin] = std::max(1.0e-12, value);
    }
}

double singleMaximumScaledKkt(const SpatialState &state) {
    const auto &model = state.model;
    std::vector<double> expected(model.bins.size(), 0.0);
    for (std::size_t local = 0; local < model.bins.size(); ++local) {
        expected[local] = std::max(1.0e-300,
            model.exposureScale * model.basePrediction[local] +
            model.alpha * state.offMean[model.bins[local]]);
    }
    double maximum = 0.0;
    double scaleGradient = 0.0;
    double scaleDenominator = 0.0;
    for (std::size_t local = 0; local < model.bins.size(); ++local) {
        const double base = model.basePrediction[local];
        scaleGradient += base * (1.0 - model.observed[local] / expected[local]);
        scaleDenominator += base * (1.0 + model.observed[local] / expected[local]);
    }
    maximum = std::max(maximum, std::abs(scaleGradient) /
        std::max(1.0e-300, scaleDenominator));
    for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
        const double lambda = std::max(1.0e-300, model.lambda[latent]);
        double gradient = 1.0 - model.mcObserved[latent] / lambda;
        double denominator = 1.0 + model.mcObserved[latent] / lambda;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            const double term = model.exposureScale * model.kernel[latent][local];
            gradient += term * (1.0 - model.observed[local] / expected[local]);
            denominator += term * (1.0 + model.observed[local] / expected[local]);
        }
        const double violation = (model.mcObserved[latent] == 0.0 &&
                                  model.lambda[latent] <= 2.0e-12)
            ? std::max(0.0, -gradient) : std::abs(gradient);
        maximum = std::max(maximum, violation /
            std::max(1.0e-300, denominator));
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        const int local = model.binToLocal[bin];
        const double b = std::max(1.0e-300, state.offMean[bin]);
        const double expectedOn = expected[static_cast<std::size_t>(local)];
        const double gradient = 1.0 - state.measuredOff.value[bin] / b +
            model.alpha * (1.0 - model.observed[static_cast<std::size_t>(local)] /
                                     expectedOn);
        const double denominator = 1.0 + state.measuredOff.value[bin] / b +
            model.alpha * (1.0 + model.observed[static_cast<std::size_t>(local)] /
                                     expectedOn);
        const double violation = (b <= 2.0e-12 && gradient >= 0.0)
            ? 0.0 : std::abs(gradient);
        maximum = std::max(maximum, violation /
            std::max(1.0e-300, denominator));
    }
    return maximum;
}

SpatialState profileSpatial(const DataPosition &data, const RawData &rawOff,
                            const McNode &node) {
    SpatialState state;
    state.model = buildLatentPosition(data, node, 0.0, 1.0, data.source.total.xMax);
    state.measuredOff = rawOff.total;
    state.offMean.assign(state.measuredOff.bins(), 1.0);
    state.activeBin.assign(state.measuredOff.bins(), false);
    for (const int bin : state.model.bins) state.activeBin[bin] = true;
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        state.offMean[bin] = state.measuredOff.value[bin] + 0.5;
    }
    double previous = singleLatentDeviance(state);
    for (int iteration = 0; iteration < kSpatialMaximumIterations; ++iteration) {
        profileSingleBackground(state);
        profileLatentExposure(state.model, state.offMean);
        profileLatentLambda(state.model, state.offMean);
        profileLatentScaleGauge(state.model);
        profileSingleBackground(state);
        profileLatentExposure(state.model, state.offMean);
        profileLatentScaleGauge(state.model);
        const double current = singleLatentDeviance(state);
        if (current > previous + 1.0e-6 * std::max(1.0, std::abs(previous))) {
            throw std::runtime_error("Single-position latent profiler lost monotonicity");
        }
        state.relativeDevianceChange = std::abs(current - previous) /
            std::max(1.0, std::abs(current));
        state.maximumScaledKkt = singleMaximumScaledKkt(state);
        state.iterations = iteration + 1;
        state.deviance = current;
        previous = current;
        if (state.relativeDevianceChange < kSpatialRelativeGate &&
            state.maximumScaledKkt < kSpatialKktGate) {
            state.converged = true;
            break;
        }
    }
    if (!state.converged) {
        std::ostringstream message;
        message << "Single-position latent profiler failed: iterations="
                << state.iterations << ", relD=" << state.relativeDevianceChange
                << ", KKT=" << state.maximumScaledKkt;
        throw std::runtime_error(message.str());
    }
    return state;
}

std::uint64_t spatialSplitmix64(std::uint64_t value) {
    value += 0x9e3779b97f4a7c15ULL;
    value = (value ^ (value >> 30U)) * 0xbf58476d1ce4e5b9ULL;
    value = (value ^ (value >> 27U)) * 0x94d049bb133111ebULL;
    return value ^ (value >> 31U);
}

void generateSpatialToy(const DataPosition &nominalData, const RawData &nominalOff,
                        const McNode &nominalNode, const SpatialState &state,
                        std::mt19937_64 &random, DataPosition &toyData,
                        RawData &toyOff, McNode &toyNode) {
    toyData = nominalData;
    toyOff = nominalOff;
    toyNode = nominalNode;
    std::vector<double> means = nominalNode.integerCounts;
    for (std::size_t latent = 0; latent < state.model.lambda.size(); ++latent) {
        const std::size_t n = state.model.integerNpe[latent];
        if (means.size() <= n) means.resize(n + 1, 0.0);
        means[n] = state.model.lambda[latent];
    }
    toyNode.integerCounts.assign(means.size(), 0.0);
    toyNode.nonzero = 0;
    for (std::size_t n = 0; n < means.size(); ++n) {
        const double draw = samplePoisson(means[n], random);
        toyNode.integerCounts[n] = draw;
        toyNode.nonzero += static_cast<Long64_t>(std::llround(draw));
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        const double off = samplePoisson(state.offMean[bin], random);
        toyOff.total.value[bin] = off;
        toyOff.total.variance[bin] = off;
        toyData.backgroundExpected.value[bin] = state.model.alpha * off;
        toyData.backgroundExpected.variance[bin] =
            state.model.alpha * state.model.alpha * off;
        const int local = state.model.binToLocal[bin];
        const double onMean = state.model.exposureScale *
            state.model.basePrediction[static_cast<std::size_t>(local)] +
            state.model.alpha * state.offMean[bin];
        const double on = samplePoisson(onMean, random);
        toyData.source.total.value[bin] = on;
        toyData.source.total.variance[bin] = on;
        toyData.subtracted.value[bin] = on - state.model.alpha * off;
        toyData.subtracted.variance[bin] = on +
            state.model.alpha * state.model.alpha * off;
    }
}

SpatialResponse spatialResponse(const McNode &node) {
    SpatialResponse response;
    double nonzero = 0.0;
    double sum = 0.0;
    for (std::size_t n = 1; n < node.integerCounts.size(); ++n) {
        nonzero += node.integerCounts[n];
        sum += static_cast<double>(n) * node.integerCounts[n];
    }
    if (!(node.generated > 0 && nonzero > 0.0 && nonzero <= node.generated + 1.0e-9)) {
        throw std::runtime_error("Invalid MC response accounting");
    }
    response.meanAllGenerated = sum / static_cast<double>(node.generated);
    response.zeroPeFraction = 1.0 - nonzero / static_cast<double>(node.generated);
    const double target = 0.90 * (nonzero - 1.0);
    const double lower = std::floor(target);
    const double upper = std::ceil(target);
    auto valueAt = [&](double rank) {
        double cumulative = 0.0;
        for (std::size_t n = 1; n < node.integerCounts.size(); ++n) {
            cumulative += node.integerCounts[n];
            if (cumulative > rank + 1.0e-12) return static_cast<double>(n);
        }
        return static_cast<double>(node.integerCounts.size() - 1);
    };
    response.p90Nonzero = valueAt(lower) +
        (target - lower) * (valueAt(upper) - valueAt(lower));
    return response;
}

void writeSpatialState(const fs::path &path, const SpatialState &state) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("Cannot create " + path.string());
    output << "component\tcoordinate\tobserved\tfitted\n" << std::setprecision(17);
    output << "deviance\t-1\t0\t" << state.deviance << '\n';
    output << "iterations\t-1\t0\t" << state.iterations << '\n';
    output << "maximum_scaled_kkt\t-1\t0\t" << state.maximumScaledKkt << '\n';
    output << "relative_deviance_change\t-1\t0\t"
           << state.relativeDevianceChange << '\n';
    output << "source_exposure\t-1\t0\t" << state.model.exposureScale << '\n';
    for (std::size_t latent = 0; latent < state.model.lambda.size(); ++latent) {
        output << "mc_lambda\t" << state.model.integerNpe[latent] << '\t'
               << state.model.mcObserved[latent] << '\t'
               << state.model.lambda[latent] << '\n';
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        output << "off_mean\t" << bin << '\t' << state.measuredOff.value[bin]
               << '\t' << state.offMean[bin] << '\n';
    }
    for (std::size_t local = 0; local < state.model.bins.size(); ++local) {
        const int bin = state.model.bins[local];
        const double expected = state.model.exposureScale *
            state.model.basePrediction[local] +
            state.model.alpha * state.offMean[bin];
        output << "on_mean\t" << bin << '\t' << state.model.observed[local]
               << '\t' << expected << '\n';
    }
    if (!output) throw std::runtime_error("Failed writing " + path.string());
}

int runSpatial(const SpatialOptions &input) {
    SpatialOptions options = input;
    options.data = requireFile(options.data);
    options.background = requireFile(options.background);
    options.mc = requireFile(options.mc);
    options.output = fs::absolute(options.output);
    if (fs::exists(options.output)) {
        throw std::runtime_error("Output already exists: " + options.output.string());
    }
    fs::create_directories(options.output);
    const RawData background = readData(options.background, 1.0, options.xMax,
                                        options.npePerCharge);
    const DataPosition data = buildSpatialData(options, background);
    const McNode node = readMcNode(options.xMm, 0.57, options.mc);
    if (node.generated != options.expectedEvents) {
        throw std::runtime_error("MC generated-event count mismatch");
    }
    Options continuityOptions;
    continuityOptions.binWidth = 1.0;
    continuityOptions.xMax = options.xMax;
    verifyZeroWidthContinuity({{options.xMm, {node}}}, continuityOptions);
    const SpatialResponse response = spatialResponse(node);
    const SpatialState nominal = profileSpatial(data, background, node);
    writeSpatialState(options.output / "profiled_state.tsv", nominal);

    std::vector<ToyRow> rows(static_cast<std::size_t>(options.toys));
    std::atomic<int> next{0};
    std::mutex errorMutex;
    const int workers = std::min(options.jobs, std::max(1, options.toys));
    std::vector<std::thread> threads;
    for (int worker = 0; worker < workers; ++worker) {
        threads.emplace_back([&]() {
            while (true) {
                const int local = next.fetch_add(1);
                if (local >= options.toys) break;
                ToyRow row;
                row.toyIndex = options.toyStart + local;
                row.toySeed = spatialSplitmix64(options.seed ^
                    static_cast<std::uint64_t>(row.toyIndex));
                try {
                    std::mt19937_64 random(row.toySeed);
                    DataPosition toyData;
                    RawData toyOff;
                    McNode toyNode;
                    generateSpatialToy(data, background, node, nominal, random,
                                       toyData, toyOff, toyNode);
                    const SpatialState fitted = profileSpatial(toyData, toyOff, toyNode);
                    row.status = "ok";
                    row.deviance = fitted.deviance;
                    row.iterations = fitted.iterations;
                    row.maximumScaledKkt = fitted.maximumScaledKkt;
                    row.relativeDevianceChange = fitted.relativeDevianceChange;
                } catch (const std::exception &error) {
                    row.error = error.what();
                }
                rows[static_cast<std::size_t>(local)] = std::move(row);
            }
        });
    }
    for (auto &thread : threads) thread.join();

    std::ofstream toys(options.output / "toys.tsv");
    if (!toys) throw std::runtime_error("Cannot create toys.tsv");
    toys << "toy_index\ttoy_seed\tstatus\tdeviance\titerations"
         << "\tmaximum_scaled_kkt\trelative_deviance_change\terror\n"
         << std::setprecision(17);
    int failed = 0;
    double maximumKkt = nominal.maximumScaledKkt;
    double maximumRelative = nominal.relativeDevianceChange;
    for (const auto &row : rows) {
        toys << row.toyIndex << '\t' << row.toySeed << '\t' << row.status << '\t';
        if (row.status == "ok") {
            toys << row.deviance << '\t' << row.iterations << '\t'
                 << row.maximumScaledKkt << '\t' << row.relativeDevianceChange
                 << "\t\n";
            maximumKkt = std::max(maximumKkt, row.maximumScaledKkt);
            maximumRelative = std::max(maximumRelative, row.relativeDevianceChange);
        } else {
            ++failed;
            toys << "nan\t0\tnan\tnan\t" << cleanSpatialTsv(row.error) << '\n';
        }
    }
    toys.close();
    if (!toys) throw std::runtime_error("Failed writing toys.tsv");

    std::ofstream status(options.output / "backend_status.json");
    if (!status) throw std::runtime_error("Cannot create backend_status.json");
    status << std::setprecision(17)
           << "{\n"
           << "  \"schema_version\": 1,\n"
           << "  \"status\": \"complete\",\n"
           << "  \"label\": \"" << spatialJsonEscape(options.label) << "\",\n"
           << "  \"role\": \"" << spatialJsonEscape(options.role) << "\",\n"
           << "  \"x_mm\": " << options.xMm << ",\n"
           << "  \"window_npe_half_open\": [" << options.windowLow << ", "
           << options.windowHigh << "],\n"
           << "  \"background_alpha_scale\": " << options.alphaScale << ",\n"
           << "  \"fixed_a\": 0.0,\n"
           << "  \"fixed_gain\": 1.0,\n"
           << "  \"zero_width_kernel_continuity_verified\": true,\n"
           << "  \"observed_deviance\": " << nominal.deviance << ",\n"
           << "  \"nominal_profiler\": {\"iterations\": " << nominal.iterations
           << ", \"maximum_scaled_kkt\": " << nominal.maximumScaledKkt
           << ", \"relative_deviance_change\": "
           << nominal.relativeDevianceChange << "},\n"
           << "  \"mc_response_diagnostic\": {\"mean_all_generated\": "
           << response.meanAllGenerated << ", \"zero_pe_fraction\": "
           << response.zeroPeFraction << ", \"p90_nonzero\": "
           << response.p90Nonzero << "},\n"
           << "  \"toy_contract\": {\n"
           << "    \"generation\": \"m~Pois(fitted lambda); one raw off~Pois(fitted b); on~Pois(fitted exposure*lambda+alpha*b)\",\n"
           << "    \"refit\": \"same fixed-node a=0,g=1 full latent likelihood with exposure/lambda/off profiled\",\n"
           << "    \"tail\": \"D_toy >= D_observed\",\n"
           << "    \"base_seed\": " << options.seed << ",\n"
           << "    \"toy_start\": " << options.toyStart << ",\n"
           << "    \"requested\": " << options.toys << ",\n"
           << "    \"failed\": " << failed << "\n"
           << "  },\n"
           << "  \"convergence\": {\"maximum_scaled_kkt\": " << maximumKkt
           << ", \"maximum_relative_deviance_change\": " << maximumRelative
           << ", \"kkt_gate\": " << kSpatialKktGate
           << ", \"relative_deviance_gate\": " << kSpatialRelativeGate << "},\n"
           << "  \"input_accounting\": {\"data_entries\": " << data.source.entries
           << ", \"data_tree_cycle\": " << data.source.treeCycle
           << ", \"data_duration_seconds\": " << data.source.durationSeconds
           << ", \"background_entries\": " << background.entries
           << ", \"background_tree_cycle\": " << background.treeCycle
           << ", \"background_duration_seconds\": " << background.durationSeconds
           << ", \"mc_generated\": " << node.generated << "}\n"
           << "}\n";
    status.close();
    if (!status) throw std::runtime_error("Failed writing backend_status.json");
    if (failed != 0) throw std::runtime_error("One or more toy refits failed");
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        return runSpatial(parseSpatialOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
