// Opt-in parametric goodness-of-fit toys for the stable Cs-137 latent fitter.
// The production fitter is included, not modified: all likelihood and profiling
// routines are therefore compiled from the exact source whose SHA is recorded
// by the Python wrapper.
#define main md_embedded_cs137_template_main
#include "fit_cs137_template.cpp"
#undef main

#include <chrono>
#include <cstdint>

namespace {

struct GofOptions {
    Options fit;
    fs::path outputTsv;
    fs::path stateOutput;
    double nominalReflectivity = std::numeric_limits<double>::quiet_NaN();
    double nominalResolution = std::numeric_limits<double>::quiet_NaN();
    double observedDeviance = std::numeric_limits<double>::quiet_NaN();
    int toyStart = 0;
    int toys = 0;
    std::uint64_t seed = 2026082026ULL;
};

void gofUsage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --grid FILE --data-minus FILE --data-center FILE --data-plus FILE"
        << " --background FILE --output-tsv FILE --nominal-r X --nominal-a X"
        << " --observed-deviance X --toys N [--toy-start N] [--seed N]"
        << " [--state-output FILE] plus the nominal fitter numeric/window options\n";
}

GofOptions parseGofOptions(int argc, char **argv) {
    GofOptions options;
    options.fit.directNodesOnly = true;
    options.fit.finiteMcLikelihood = true;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            gofUsage(argv[0]);
            std::exit(0);
        }
        if (index + 1 >= argc) {
            throw std::runtime_error("Missing value after " + argument);
        }
        const std::string value = argv[++index];
        if (argument == "--grid") options.fit.grid = value;
        else if (argument == "--data-minus") options.fit.dataMinus = value;
        else if (argument == "--data-center") options.fit.dataCenter = value;
        else if (argument == "--data-plus") options.fit.dataPlus = value;
        else if (argument == "--background") options.fit.background = value;
        else if (argument == "--output-tsv") options.outputTsv = value;
        else if (argument == "--state-output") options.stateOutput = value;
        else if (argument == "--nominal-r") {
            options.nominalReflectivity = parseDouble(value, argument);
        } else if (argument == "--nominal-a") {
            options.nominalResolution = parseDouble(value, argument);
        } else if (argument == "--observed-deviance") {
            options.observedDeviance = parseDouble(value, argument);
        } else if (argument == "--toys") {
            options.toys = static_cast<int>(parseDouble(value, argument));
        } else if (argument == "--toy-start") {
            options.toyStart = static_cast<int>(parseDouble(value, argument));
        } else if (argument == "--seed") {
            options.seed = static_cast<std::uint64_t>(parseDouble(value, argument));
        } else if (argument == "--npe-per-charge") {
            options.fit.npePerCharge = parseDouble(value, argument);
        } else if (argument == "--bin-width") {
            options.fit.binWidth = parseDouble(value, argument);
        } else if (argument == "--xmax") {
            options.fit.xMax = parseDouble(value, argument);
        } else if (argument == "--background-alpha-scale") {
            options.fit.backgroundAlphaScale = parseDouble(value, argument);
        } else if (argument == "--rmax") {
            options.fit.rMax = parseDouble(value, argument);
        } else if (argument == "--coarse-r-step") {
            options.fit.coarseRStep = parseDouble(value, argument);
        } else if (argument == "--coarse-resolution-step") {
            options.fit.coarseResolutionStep = parseDouble(value, argument);
        } else if (argument == "--fine-r-step") {
            options.fit.fineRStep = parseDouble(value, argument);
        } else if (argument == "--fine-resolution-step") {
            options.fit.fineResolutionStep = parseDouble(value, argument);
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
            throw std::runtime_error("Unknown GOF option: " + argument);
        }
    }
    for (const fs::path *path : {&options.fit.grid, &options.fit.dataMinus,
                                 &options.fit.dataCenter, &options.fit.dataPlus,
                                 &options.fit.background}) {
        if (path->empty()) throw std::runtime_error("Missing required input path");
    }
    if (options.outputTsv.empty() || options.toys < 0 || options.toyStart < 0 ||
        !std::isfinite(options.nominalReflectivity) ||
        !std::isfinite(options.nominalResolution) ||
        !std::isfinite(options.observedDeviance)) {
        throw std::runtime_error("Incomplete or invalid GOF configuration");
    }
    if (!(options.fit.npePerCharge > 0.0 && options.fit.binWidth > 0.0 &&
          options.fit.xMax > 0.0 && options.fit.backgroundAlphaScale > 0.0 &&
          options.fit.rMax > 0.0 && options.fit.coarseRStep > 0.0 &&
          options.fit.coarseResolutionStep > 0.0 &&
          options.fit.fineResolutionStep > 0.0)) {
        throw std::runtime_error("Invalid nominal fitter numeric options");
    }
    for (std::size_t position = 0; position < 3; ++position) {
        if (!(options.fit.windowHigh[position] > options.fit.windowLow[position] +
              5.0 * options.fit.binWidth)) {
            throw std::runtime_error("Invalid GOF fit window");
        }
    }
    return options;
}

struct H0State {
    std::array<LatentPositionModel, 3> models;
    Spectrum measuredOff;
    std::vector<double> offMean;
    std::vector<bool> activeBin;
    double deviance = std::numeric_limits<double>::infinity();
    int iterations = 0;
    double maximumScaledScore = std::numeric_limits<double>::infinity();
    double relativeDevianceChange = std::numeric_limits<double>::infinity();
};

H0State profileH0State(const std::array<DataPosition, 3> &data,
                       const std::array<const McNode *, 3> &nodes,
                       double resolution, const Options &options) {
    H0State state;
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
    double previous = fullLatentDeviance(state.models, state.measuredOff,
                                         state.offMean, state.activeBin);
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
            throw std::runtime_error("H0 latent-state profiler lost monotonicity");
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
    if (!converged) throw std::runtime_error("H0 latent state failed convergence gate");
    state.deviance = previous;
    return state;
}

std::array<const McNode *, 3> directNodesAt(
    const std::array<DataPosition, 3> &data,
    const std::map<double, std::vector<McNode>> &grid,
    double reflectivity) {
    std::array<const McNode *, 3> result{};
    for (std::size_t position = 0; position < data.size(); ++position) {
        const auto &nodes = grid.at(data[position].xMm);
        const auto found = std::find_if(nodes.begin(), nodes.end(),
            [&](const McNode &node) {
                return std::abs(node.reflectivity - reflectivity) < 1.0e-10;
            });
        if (found == nodes.end()) {
            throw std::runtime_error("Nominal R_eff is not a direct MC node");
        }
        result[position] = &*found;
    }
    return result;
}

Evaluation evaluateGofPoint(double reflectivity, double resolution,
                            const std::array<DataPosition, 3> &data,
                            const std::map<double, std::vector<McNode>> &grid,
                            const Options &options) {
    const auto nodes = directNodesAt(data, grid, reflectivity);
    Evaluation result = profileJointLatent(data, nodes, resolution, options);
    result.reflectivity = reflectivity;
    result.resolution = resolution;
    return result;
}

Evaluation scanGofRectangle(const std::vector<double> &reflectivities,
                            const std::vector<double> &resolutions,
                            const std::array<DataPosition, 3> &data,
                            const std::map<double, std::vector<McNode>> &grid,
                            const Options &options) {
    Evaluation best;
    for (const double resolution : resolutions) {
        for (const double reflectivity : reflectivities) {
            const Evaluation candidate = evaluateGofPoint(
                reflectivity, resolution, data, grid, options);
            if (better(candidate, best)) best = candidate;
        }
    }
    return best;
}

Evaluation refitGofToy(const std::array<DataPosition, 3> &data,
                       const std::map<double, std::vector<McNode>> &grid,
                       const Options &options) {
    std::vector<double> directNodes;
    for (const auto &node : grid.begin()->second) {
        directNodes.push_back(node.reflectivity);
    }
    const auto coarseA = inclusiveRange(0.0, options.rMax,
                                        options.coarseResolutionStep);
    Evaluation best = scanGofRectangle(directNodes, coarseA, data, grid, options);
    const double gridLow = directNodes.front();
    const double gridHigh = directNodes.back();
    const double fineRLow = std::max(gridLow,
        best.reflectivity - 2.0 * options.coarseRStep);
    const double fineRHigh = std::min(gridHigh,
        best.reflectivity + 2.0 * options.coarseRStep);
    std::vector<double> fineDirectNodes;
    std::copy_if(directNodes.begin(), directNodes.end(),
                 std::back_inserter(fineDirectNodes), [&](double value) {
                     return value >= fineRLow - 1.0e-12 &&
                            value <= fineRHigh + 1.0e-12;
                 });
    if (fineDirectNodes.empty()) fineDirectNodes.push_back(best.reflectivity);
    const double fineALow = std::max(0.0,
        best.resolution - 2.5 * options.coarseResolutionStep);
    const double fineAHigh = std::min(options.rMax,
        best.resolution + 2.5 * options.coarseResolutionStep);
    const Evaluation fine = scanGofRectangle(
        fineDirectNodes,
        inclusiveRange(fineALow, fineAHigh, options.fineResolutionStep),
        data, grid, options);
    if (better(fine, best)) best = fine;
    return evaluateGofPoint(best.reflectivity, best.resolution,
                            data, grid, options);
}

std::uint64_t splitmix64(std::uint64_t value) {
    value += 0x9e3779b97f4a7c15ULL;
    value = (value ^ (value >> 30U)) * 0xbf58476d1ce4e5b9ULL;
    value = (value ^ (value >> 27U)) * 0x94d049bb133111ebULL;
    return value ^ (value >> 31U);
}

void generateH0Toy(const std::array<DataPosition, 3> &nominalData,
                   const std::map<double, std::vector<McNode>> &nominalGrid,
                   const H0State &state, double nominalReflectivity,
                   std::mt19937_64 &random,
                   std::array<DataPosition, 3> &toyData,
                   std::map<double, std::vector<McNode>> &toyGrid) {
    toyData = nominalData;
    toyGrid = nominalGrid;

    // All simulated grid auxiliaries fluctuate independently. At the selected
    // H0 node the means are the fitted lambda_pn; other R nodes use their own
    // observed auxiliary MLEs as plug-in generation means.
    for (auto &[x, nodes] : toyGrid) {
        const auto &nominalNodes = nominalGrid.at(x);
        std::size_t position = x == -400.0 ? 0 : (x == 0.0 ? 1 : 2);
        for (std::size_t nodeIndex = 0; nodeIndex < nodes.size(); ++nodeIndex) {
            const auto &nominalNode = nominalNodes[nodeIndex];
            std::vector<double> means = nominalNode.integerCounts;
            if (std::abs(nodes[nodeIndex].reflectivity - nominalReflectivity) < 1e-10) {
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
            const double onMean = model.exposureScale *
                model.basePrediction[local] + model.alpha * state.offMean[bin];
            const double toyOn = samplePoisson(onMean, random);
            toyData[position].source.total.value[bin] = toyOn;
            toyData[position].source.total.variance[bin] = toyOn;
            toyData[position].subtracted.value[bin] =
                toyOn - model.alpha * toyOff;
            toyData[position].subtracted.variance[bin] =
                toyOn + model.alpha * model.alpha * toyOff;
        }
    }
}

std::string cleanTsv(std::string value) {
    for (char &character : value) {
        if (character == '\t' || character == '\n' || character == '\r') character = ' ';
    }
    return value;
}

void writeH0State(const fs::path &path, const H0State &state) {
    if (path.empty()) return;
    fs::create_directories(fs::absolute(path).parent_path());
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write H0 state: " + path.string());
    out << "component\tposition_index\tcoordinate\tobserved\tfitted\n";
    out << std::setprecision(17);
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

int runGof(const GofOptions &input) {
    GofOptions options = input;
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
    const auto nominalNodes = directNodesAt(data, grid, options.nominalReflectivity);
    const H0State state = profileH0State(
        data, nominalNodes, options.nominalResolution, options.fit);
    const double tolerance = std::max(1.0e-5,
        1.0e-8 * std::max(1.0, std::abs(options.observedDeviance)));
    if (std::abs(state.deviance - options.observedDeviance) > tolerance) {
        std::ostringstream message;
        message << "Reconstructed H0 deviance " << state.deviance
                << " differs from nominal fit " << options.observedDeviance
                << " by more than " << tolerance;
        throw std::runtime_error(message.str());
    }
    writeH0State(options.stateOutput, state);

    std::ofstream out(options.outputTsv);
    if (!out) throw std::runtime_error("Cannot write " + options.outputTsv.string());
    out << "toy_index\ttoy_seed\tstatus\tdeviance_min\tR_eff\tr_extra"
        << "\tprofiler_converged\tprofiler_iterations\tprofiler_max_scaled_kkt"
        << "\tprofiler_relative_deviance_change\tR_grid_boundary"
        << "\ta_grid_boundary\twall_seconds\terror\n";
    out << std::setprecision(17);
    const double gridLow = grid.begin()->second.front().reflectivity;
    const double gridHigh = grid.begin()->second.back().reflectivity;
    for (int localToy = 0; localToy < options.toys; ++localToy) {
        const int toyIndex = options.toyStart + localToy;
        const std::uint64_t toySeed = splitmix64(
            options.seed ^ static_cast<std::uint64_t>(toyIndex));
        const auto start = std::chrono::steady_clock::now();
        try {
            std::mt19937_64 random(toySeed);
            std::array<DataPosition, 3> toyData;
            std::map<double, std::vector<McNode>> toyGrid;
            generateH0Toy(data, grid, state, options.nominalReflectivity,
                          random, toyData, toyGrid);
            const Evaluation fit = refitGofToy(toyData, toyGrid, options.fit);
            const double seconds = std::chrono::duration<double>(
                std::chrono::steady_clock::now() - start).count();
            const bool rBoundary = fit.reflectivity <= gridLow + 1e-12 ||
                                   fit.reflectivity >= gridHigh - 1e-12;
            const bool aBoundary = fit.resolution <= 1e-12 ||
                                   fit.resolution >= options.fit.rMax - 1e-12;
            out << toyIndex << '\t' << toySeed << "\tok\t" << fit.deviance
                << '\t' << fit.reflectivity << '\t' << fit.resolution << "\t1\t"
                << fit.latentProfilerIterations << '\t'
                << fit.latentProfilerMaxScaledScore << '\t'
                << fit.latentProfilerRelativeDevianceChange << '\t'
                << (rBoundary ? 1 : 0) << '\t' << (aBoundary ? 1 : 0)
                << '\t' << seconds << "\t\n";
        } catch (const std::exception &error) {
            const double seconds = std::chrono::duration<double>(
                std::chrono::steady_clock::now() - start).count();
            out << toyIndex << '\t' << toySeed
                << "\tfailed\tnan\tnan\tnan\t0\t0\tnan\tnan\t0\t0\t"
                << seconds << '\t' << cleanTsv(error.what()) << '\n';
        }
        out.flush();
    }
    std::cout << std::setprecision(12)
              << "H0 state deviance=" << state.deviance
              << ", toys=" << options.toys
              << ", toy_start=" << options.toyStart << std::endl;
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        return runGof(parseGofOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
