#define MD_POSITION_R_TEST_NO_MAIN
#include "position_r_test_cs137.cpp"

namespace {

struct PositionRToyOptions {
    Options fit;
    fs::path outputTsv;
    fs::path stateOutput;
    double nominalCommonR = std::numeric_limits<double>::quiet_NaN();
    double nominalA = std::numeric_limits<double>::quiet_NaN();
    double observedH0Deviance = std::numeric_limits<double>::quiet_NaN();
    double observedDelta = std::numeric_limits<double>::quiet_NaN();
    std::uint64_t seed = 2026082027ULL;
    int toyStart = 0;
    int toys = 0;
    int innerJobs = 1;
};

void positionRToyUsage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --grid GRID --data-minus FILE --data-center FILE --data-plus FILE"
        << " --background FILE --output-tsv FILE --nominal-common-r X"
        << " --nominal-a X --observed-h0-deviance X --observed-delta X"
        << " --toy-start N --toys N --seed N --inner-jobs N [fit options]\n";
}

std::uint64_t parseUint64(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const unsigned long long value = std::stoull(text, &used);
    if (used != text.size()) {
        throw std::runtime_error("Invalid value for " + name + ": " + text);
    }
    return static_cast<std::uint64_t>(value);
}

int parseNonnegativeInt(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const long value = std::stol(text, &used);
    if (used != text.size() || value < 0 ||
        value > static_cast<long>(std::numeric_limits<int>::max())) {
        throw std::runtime_error("Invalid value for " + name + ": " + text);
    }
    return static_cast<int>(value);
}

PositionRToyOptions parsePositionRToyOptions(int argc, char **argv) {
    PositionRToyOptions options;
    options.fit.directNodesOnly = true;
    options.fit.finiteMcLikelihood = true;
    options.fit.allowPositionTilt = false;
    options.fit.rMax = kAMax;
    options.fit.coarseResolutionStep = kCoarseAStep;
    options.fit.fineResolutionStep = kFineAStep;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            positionRToyUsage(argv[0]);
            std::exit(0);
        }
        if (index + 1 >= argc) throw std::runtime_error("Missing value after " + argument);
        const std::string value = argv[++index];
        if (argument == "--grid") options.fit.grid = value;
        else if (argument == "--data-minus") options.fit.dataMinus = value;
        else if (argument == "--data-center") options.fit.dataCenter = value;
        else if (argument == "--data-plus") options.fit.dataPlus = value;
        else if (argument == "--background") options.fit.background = value;
        else if (argument == "--output-tsv") options.outputTsv = value;
        else if (argument == "--state-output") options.stateOutput = value;
        else if (argument == "--nominal-common-r") {
            options.nominalCommonR = parseDouble(value, argument);
        } else if (argument == "--nominal-a") {
            options.nominalA = parseDouble(value, argument);
        } else if (argument == "--observed-h0-deviance") {
            options.observedH0Deviance = parseDouble(value, argument);
        } else if (argument == "--observed-delta") {
            options.observedDelta = parseDouble(value, argument);
        } else if (argument == "--seed") {
            options.seed = parseUint64(value, argument);
        } else if (argument == "--toy-start") {
            options.toyStart = parseNonnegativeInt(value, argument);
        } else if (argument == "--toys") {
            options.toys = parseNonnegativeInt(value, argument);
        } else if (argument == "--inner-jobs") {
            options.innerJobs = parsePositiveInt(value, argument);
        } else if (argument == "--npe-per-charge") {
            options.fit.npePerCharge = parseDouble(value, argument);
        } else if (argument == "--bin-width") {
            options.fit.binWidth = parseDouble(value, argument);
        } else if (argument == "--xmax") {
            options.fit.xMax = parseDouble(value, argument);
        } else if (argument == "--background-alpha-scale") {
            options.fit.backgroundAlphaScale = parseDouble(value, argument);
        } else if (argument == "--window-m400-low") {
            options.fit.windowLow[0] = parseDouble(value, argument);
        } else if (argument == "--window-m400-high") {
            options.fit.windowHigh[0] = parseDouble(value, argument);
        } else if (argument == "--window-center-low") {
            options.fit.windowLow[1] = parseDouble(value, argument);
        } else if (argument == "--window-center-high") {
            options.fit.windowHigh[1] = parseDouble(value, argument);
        } else if (argument == "--window-p400-low") {
            options.fit.windowLow[2] = parseDouble(value, argument);
        } else if (argument == "--window-p400-high") {
            options.fit.windowHigh[2] = parseDouble(value, argument);
        } else {
            throw std::runtime_error("Unknown position-R toy option: " + argument);
        }
    }
    for (const fs::path &path : {options.fit.grid, options.fit.dataMinus,
                                 options.fit.dataCenter, options.fit.dataPlus,
                                 options.fit.background, options.outputTsv}) {
        if (path.empty()) throw std::runtime_error("Missing required toy input/output path");
    }
    if (!(std::isfinite(options.nominalCommonR) &&
          std::isfinite(options.nominalA) && options.nominalA >= kAMin &&
          options.nominalA <= kAMax &&
          std::isfinite(options.observedH0Deviance) &&
          std::isfinite(options.observedDelta) && options.observedDelta >= -1.0e-8 &&
          options.fit.npePerCharge > 0.0 && options.fit.binWidth > 0.0 &&
          options.fit.xMax > 0.0 && options.fit.backgroundAlphaScale > 0.0)) {
        throw std::runtime_error("Incomplete or invalid position-R toy configuration");
    }
    return options;
}

struct PositionRH0State {
    std::array<LatentPositionModel, 3> models;
    Spectrum measuredOff;
    std::vector<double> offMean;
    std::vector<bool> activeBin;
    double deviance = std::numeric_limits<double>::infinity();
    int iterations = 0;
    double maximumScaledScore = std::numeric_limits<double>::infinity();
    double relativeDevianceChange = std::numeric_limits<double>::infinity();
};

PositionRH0State profilePositionRH0(
    const std::array<DataPosition, 3> &data,
    const std::array<const McNode *, 3> &nodes,
    double resolution, const Options &options) {
    PositionRH0State state;
    for (std::size_t position = 0; position < data.size(); ++position) {
        state.models[position] = buildLatentPosition(
            data[position], *nodes[position], resolution,
            options.binWidth, options.xMax);
    }
    state.measuredOff = emptySpectrum(options.binWidth, options.xMax);
    state.offMean.assign(state.measuredOff.bins(), 1.0);
    state.activeBin.assign(state.measuredOff.bins(), false);
    for (const auto &model : state.models) {
        for (const int bin : model.bins) state.activeBin[bin] = true;
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        state.measuredOff.value[bin] = data[0].backgroundExpected.value[bin] /
                                       data[0].backgroundScale;
        state.offMean[bin] = state.measuredOff.value[bin] + 0.5;
    }
    double previous = fullLatentDeviance(
        state.models, state.measuredOff, state.offMean, state.activeBin);
    bool converged = false;
    for (int outer = 0; outer < 200; ++outer) {
        profileLatentBackground(state.models, state.measuredOff,
                                state.activeBin, state.offMean);
        for (auto &model : state.models) profileLatentExposure(model, state.offMean);
        for (auto &model : state.models) profileLatentLambda(model, state.offMean);
        for (auto &model : state.models) profileLatentScaleGauge(model);
        profileLatentBackground(state.models, state.measuredOff,
                                state.activeBin, state.offMean);
        for (auto &model : state.models) profileLatentExposure(model, state.offMean);
        for (auto &model : state.models) profileLatentScaleGauge(model);
        const double current = fullLatentDeviance(
            state.models, state.measuredOff, state.offMean, state.activeBin);
        if (current > previous + 1.0e-6 * std::max(1.0, std::abs(previous))) {
            throw std::runtime_error("Position-R H0 profiler lost monotonicity");
        }
        state.relativeDevianceChange = std::abs(current - previous) /
                                       std::max(1.0, std::abs(current));
        state.maximumScaledScore = latentMaximumScaledScore(
            state.models, state.measuredOff, state.offMean, state.activeBin);
        state.iterations = outer + 1;
        previous = current;
        if (state.relativeDevianceChange < 2.0e-9 &&
            state.maximumScaledScore < 1.0e-5) {
            converged = true;
            break;
        }
    }
    if (!converged) throw std::runtime_error("Position-R H0 state failed convergence gate");
    state.deviance = previous;
    return state;
}

void writePositionRH0State(const fs::path &path, const PositionRH0State &state) {
    if (path.empty()) return;
    fs::create_directories(fs::absolute(path).parent_path());
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write H0 state: " + path.string());
    out << "component\tposition_index\tcoordinate\tobserved\tfitted\n"
        << std::setprecision(17);
    out << "h0_deviance\t-1\t-1\t0\t" << state.deviance << '\n';
    out << "h0_profiler_iterations\t-1\t-1\t0\t" << state.iterations << '\n';
    out << "h0_profiler_max_scaled_kkt\t-1\t-1\t0\t"
        << state.maximumScaledScore << '\n';
    out << "h0_profiler_relative_deviance_change\t-1\t-1\t0\t"
        << state.relativeDevianceChange << '\n';
    for (std::size_t position = 0; position < state.models.size(); ++position) {
        const auto &model = state.models[position];
        out << "source_exposure\t" << position << "\t-1\t0\t"
            << model.exposureScale << '\n';
        for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
            out << "mc_lambda\t" << position << '\t' << model.integerNpe[latent]
                << '\t' << model.mcObserved[latent] << '\t'
                << model.lambda[latent] << '\n';
        }
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        out << "shared_off\t-1\t" << bin << '\t'
            << state.measuredOff.value[bin] << '\t' << state.offMean[bin] << '\n';
    }
}

std::uint64_t positionRSplitmix64(std::uint64_t value) {
    value += 0x9e3779b97f4a7c15ULL;
    value = (value ^ (value >> 30U)) * 0xbf58476d1ce4e5b9ULL;
    value = (value ^ (value >> 27U)) * 0x94d049bb133111ebULL;
    return value ^ (value >> 31U);
}

void generatePositionRH0Toy(
    const std::array<DataPosition, 3> &nominalData,
    const std::map<double, std::vector<McNode>> &nominalGrid,
    const PositionRH0State &state, double nominalCommonR,
    std::mt19937_64 &random,
    std::array<DataPosition, 3> &toyData,
    std::map<double, std::vector<McNode>> &toyGrid) {
    toyData = nominalData;
    toyGrid = nominalGrid;
    for (auto &[x, nodes] : toyGrid) {
        const auto &nominalNodes = nominalGrid.at(x);
        const std::size_t position = x == -400.0 ? 0 : (x == 0.0 ? 1 : 2);
        for (std::size_t nodeIndex = 0; nodeIndex < nodes.size(); ++nodeIndex) {
            const auto &nominalNode = nominalNodes[nodeIndex];
            std::vector<double> means = nominalNode.integerCounts;
            if (std::abs(nodes[nodeIndex].reflectivity - nominalCommonR) < 1.0e-12) {
                const auto &model = state.models[position];
                for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
                    const std::size_t n = model.integerNpe[latent];
                    if (means.size() <= n) means.resize(n + 1, 0.0);
                    means[n] = model.lambda[latent];
                }
            }
            nodes[nodeIndex].integerCounts.assign(means.size(), 0.0);
            for (std::size_t n = 0; n < means.size(); ++n) {
                nodes[nodeIndex].integerCounts[n] = samplePoisson(means[n], random);
            }
        }
    }
    for (int bin = 0; bin < state.measuredOff.bins(); ++bin) {
        if (!state.activeBin[bin]) continue;
        const double toyOff = samplePoisson(state.offMean[bin], random);
        for (std::size_t position = 0; position < toyData.size(); ++position) {
            const auto &model = state.models[position];
            toyData[position].backgroundExpected.value[bin] = model.alpha * toyOff;
            toyData[position].backgroundExpected.variance[bin] =
                model.alpha * model.alpha * toyOff;
            const int local = model.binToLocal[bin];
            if (local < 0) continue;
            const double onMean = model.exposureScale * model.basePrediction[local] +
                                  model.alpha * state.offMean[bin];
            const double toyOn = samplePoisson(onMean, random);
            toyData[position].source.total.value[bin] = toyOn;
            toyData[position].source.total.variance[bin] = toyOn;
            toyData[position].subtracted.value[bin] = toyOn - model.alpha * toyOff;
            toyData[position].subtracted.variance[bin] =
                toyOn + model.alpha * model.alpha * toyOff;
        }
    }
}

struct PositionRToyFit {
    PositionRTupleResult h0;
    PositionRTupleResult h1;
    std::size_t evaluations = 0;
    int maximumIterations = 0;
    double maximumKkt = 0.0;
    double maximumRelativeChange = 0.0;
    double nestedDiagonalMatchAbs = std::numeric_limits<double>::infinity();
};

PositionRToyFit refitPositionRToy(
    const std::array<DataPosition, 3> &data,
    const std::map<double, std::vector<McNode>> &grid,
    const Options &options, int jobs) {
    std::vector<double> nodes;
    for (const auto &node : grid.at(-400.0)) nodes.push_back(node.reflectivity);
    const auto tuples = enumerateTuples(nodes);
    std::vector<PositionRTupleResult> results(tuples.size());
    std::atomic<std::size_t> next{0};
    std::atomic<std::size_t> completed{0};
    std::atomic<bool> stop{false};
    std::mutex errorMutex;
    std::exception_ptr firstError;
    const int workers = std::min<int>(jobs, static_cast<int>(tuples.size()));
    auto worker = [&]() {
        while (!stop.load()) {
            const std::size_t index = next.fetch_add(1);
            if (index >= tuples.size()) return;
            try {
                results[index] = profilePositionRTuple(
                    tuples[index], data, grid, options);
                completed.fetch_add(1);
            } catch (...) {
                std::lock_guard<std::mutex> lock(errorMutex);
                if (!firstError) firstError = std::current_exception();
                stop.store(true);
                return;
            }
        }
    };
    std::vector<std::thread> threads;
    for (int index = 0; index < workers; ++index) threads.emplace_back(worker);
    for (auto &thread : threads) thread.join();
    if (firstError) std::rethrow_exception(firstError);
    if (completed.load() != tuples.size()) {
        throw std::runtime_error("Position-R toy scan did not complete all tuples");
    }

    PositionRToyFit fit;
    std::size_t diagonalCount = 0;
    for (const auto &result : results) {
        if (!std::isfinite(result.best.deviance)) {
            throw std::runtime_error("Position-R toy contains an unprofiled tuple");
        }
        if (tupleResultBetter(result, fit.h1)) fit.h1 = result;
        if (isDiagonal(result.tuple)) {
            ++diagonalCount;
            if (tupleResultBetter(result, fit.h0)) fit.h0 = result;
        }
        fit.evaluations += result.rows.size();
        for (const auto &row : result.rows) {
            fit.maximumIterations = std::max(
                fit.maximumIterations, row.fit.latentProfilerIterations);
            fit.maximumKkt = std::max(
                fit.maximumKkt, row.fit.latentProfilerMaxScaledScore);
            fit.maximumRelativeChange = std::max(
                fit.maximumRelativeChange,
                row.fit.latentProfilerRelativeDevianceChange);
        }
    }
    if (diagonalCount != nodes.size()) {
        throw std::runtime_error("Position-R toy diagonal subset is incomplete");
    }
    if (fit.h0.best.deviance - fit.h1.best.deviance < -1.0e-8) {
        throw std::runtime_error("Position-R toy nested delta is negative");
    }
    PositionRTupleResult diagonalCheck;
    for (const auto &result : results) {
        if (isDiagonal(result.tuple) && tupleResultBetter(result, diagonalCheck)) {
            diagonalCheck = result;
        }
    }
    fit.nestedDiagonalMatchAbs = std::abs(
        diagonalCheck.best.deviance - fit.h0.best.deviance);
    if (fit.nestedDiagonalMatchAbs >
        1.0e-8 * std::max(1.0, fit.h0.best.deviance)) {
        throw std::runtime_error("Position-R toy diagonal nesting mismatch");
    }
    return fit;
}

std::string cleanPositionRTsv(std::string value) {
    for (char &character : value) {
        if (character == '\t' || character == '\n' || character == '\r') character = ' ';
    }
    return value;
}

int runPositionRToys(const PositionRToyOptions &input) {
    PositionRToyOptions options = input;
    options.fit.grid = requireFile(options.fit.grid);
    options.fit.dataMinus = requireFile(options.fit.dataMinus);
    options.fit.dataCenter = requireFile(options.fit.dataCenter);
    options.fit.dataPlus = requireFile(options.fit.dataPlus);
    options.fit.background = requireFile(options.fit.background);
    options.outputTsv = fs::absolute(options.outputTsv);
    fs::create_directories(options.outputTsv.parent_path());

    const RawData background = readData(options.fit.background,
        options.fit.binWidth, options.fit.xMax, options.fit.npePerCharge);
    const std::array<DataPosition, 3> data{
        buildDataPosition("m400", -400.0, options.fit.dataMinus,
                          background, options.fit),
        buildDataPosition("0", 0.0, options.fit.dataCenter,
                          background, options.fit),
        buildDataPosition("p400", 400.0, options.fit.dataPlus,
                          background, options.fit)};
    const auto grid = readGrid(options.fit.grid, false);
    verifyZeroWidthContinuity(grid, options.fit);
    std::array<const McNode *, 3> nominalNodes{};
    const std::array<double, 3> positions{-400.0, 0.0, 400.0};
    for (std::size_t position = 0; position < positions.size(); ++position) {
        nominalNodes[position] = nodeAt(
            grid.at(positions[position]), options.nominalCommonR);
    }
    const PositionRH0State state = profilePositionRH0(
        data, nominalNodes, options.nominalA, options.fit);
    const double tolerance = std::max(
        1.0e-5, 1.0e-8 * std::max(1.0, std::abs(options.observedH0Deviance)));
    if (std::abs(state.deviance - options.observedH0Deviance) > tolerance) {
        throw std::runtime_error("Reconstructed position-R H0 deviance differs from observed H0");
    }
    writePositionRH0State(options.stateOutput, state);

    std::ofstream out(options.outputTsv);
    if (!out) throw std::runtime_error("Cannot write " + options.outputTsv.string());
    out << "toy_index\ttoy_seed\tstatus\tD_H0\tD_H1\tdelta_D"
        << "\tnested_diagonal_D_match_abs"
        << "\tH0_R\tH0_a\tH1_R_m400\tH1_R_0\tH1_R_p400\tH1_a"
        << "\tevaluations\tmaximum_iterations\tmaximum_scaled_kkt"
        << "\tmaximum_relative_deviance_change\tH0_R_boundary\tH1_R_boundary"
        << "\tH0_a0_physical\tH1_a0_physical\tH0_a_upper_boundary"
        << "\tH1_a_upper_boundary\twall_seconds\terror\n"
        << std::setprecision(17);
    const double gridLow = grid.at(-400.0).front().reflectivity;
    const double gridHigh = grid.at(-400.0).back().reflectivity;
    for (int local = 0; local < options.toys; ++local) {
        const int toyIndex = options.toyStart + local;
        const std::uint64_t toySeed = positionRSplitmix64(
            options.seed ^ static_cast<std::uint64_t>(toyIndex));
        const auto started = std::chrono::steady_clock::now();
        try {
            std::mt19937_64 random(toySeed);
            std::array<DataPosition, 3> toyData;
            std::map<double, std::vector<McNode>> toyGrid;
            generatePositionRH0Toy(data, grid, state, options.nominalCommonR,
                                   random, toyData, toyGrid);
            const PositionRToyFit fit = refitPositionRToy(
                toyData, toyGrid, options.fit, options.innerJobs);
            const double delta = fit.h0.best.deviance - fit.h1.best.deviance;
            const bool h0RBoundary =
                atValue(fit.h0.tuple.reflectivity[0], gridLow) ||
                atValue(fit.h0.tuple.reflectivity[0], gridHigh);
            const bool h1RBoundary = std::any_of(
                fit.h1.tuple.reflectivity.begin(), fit.h1.tuple.reflectivity.end(),
                [&](double value) { return atValue(value, gridLow) ||
                                           atValue(value, gridHigh); });
            const bool h0A0 = atValue(fit.h0.best.resolution, kAMin);
            const bool h1A0 = atValue(fit.h1.best.resolution, kAMin);
            const bool h0AUpper = atValue(fit.h0.best.resolution, kAMax) ||
                                  clippedFineHighBoundary(fit.h0);
            const bool h1AUpper = atValue(fit.h1.best.resolution, kAMax) ||
                                  clippedFineHighBoundary(fit.h1);
            const double seconds = std::chrono::duration<double>(
                std::chrono::steady_clock::now() - started).count();
            out << toyIndex << '\t' << toySeed << "\tok\t"
                << fit.h0.best.deviance << '\t' << fit.h1.best.deviance << '\t'
                << delta << '\t' << fit.nestedDiagonalMatchAbs << '\t'
                << fit.h0.tuple.reflectivity[0] << '\t'
                << fit.h0.best.resolution << '\t'
                << fit.h1.tuple.reflectivity[0] << '\t'
                << fit.h1.tuple.reflectivity[1] << '\t'
                << fit.h1.tuple.reflectivity[2] << '\t'
                << fit.h1.best.resolution << '\t' << fit.evaluations << '\t'
                << fit.maximumIterations << '\t' << fit.maximumKkt << '\t'
                << fit.maximumRelativeChange << '\t'
                << (h0RBoundary ? 1 : 0) << '\t' << (h1RBoundary ? 1 : 0) << '\t'
                << (h0A0 ? 1 : 0) << '\t' << (h1A0 ? 1 : 0) << '\t'
                << (h0AUpper ? 1 : 0) << '\t' << (h1AUpper ? 1 : 0) << '\t'
                << seconds << "\t\n";
        } catch (const std::exception &error) {
            const double seconds = std::chrono::duration<double>(
                std::chrono::steady_clock::now() - started).count();
            out << toyIndex << '\t' << toySeed
                << "\tfailed\tnan\tnan\tnan\tnan\tnan\tnan\tnan\tnan\tnan\tnan"
                << "\t0\t0\tnan\tnan\t0\t0\t0\t0\t0\t0\t"
                << seconds << '\t' << cleanPositionRTsv(error.what()) << '\n';
        }
        out.flush();
        std::cout << "Position-R toy " << local + 1 << "/" << options.toys
                  << " (global " << toyIndex << ")" << std::endl;
    }
    std::cout << std::setprecision(12)
              << "Position-R H0 state D=" << state.deviance
              << ", observed delta=" << options.observedDelta
              << ", toys=" << options.toys << std::endl;
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        return runPositionRToys(parsePositionRToyOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
