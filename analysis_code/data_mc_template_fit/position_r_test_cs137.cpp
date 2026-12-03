#define main md_cs137_template_fitter_embedded_main
#include "fit_cs137_template.cpp"
#undef main

#include <atomic>
#include <chrono>
#include <mutex>
#include <thread>

namespace {

constexpr double kAMin = 0.0;
constexpr double kAMax = 1.0;
constexpr double kCoarseAStep = 0.05;
constexpr double kFineAStep = 0.005;
constexpr double kFineAHalfWidth = 0.125;
constexpr double kTieRelativeTolerance = 1.0e-12;

struct PositionRTestOptions {
    Options fit;
    fs::path output;
    int jobs = 1;
    std::string coreSha256 = "not_provided_direct_executable";
    std::string scannerSha256 = "not_provided_direct_executable";
    std::string wrapperSha256 = "not_provided_direct_executable";
};

void positionRUsage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --grid normalized_grid.tsv --data-minus FILE --data-center FILE"
        << " --data-plus FILE --background FILE --output DIR [--jobs N]\n"
        << "Required fit convention: N common direct R_eff nodes, common a in [0,1],"
        << " coarse step 0.05, tuple-local fine step 0.005, no tilt.\n"
        << "Options: --npe-per-charge X --bin-width X --xmax X"
        << " --background-alpha-scale X --window-m400-low X"
        << " --window-m400-high X --window-center-low X"
        << " --window-center-high X --window-p400-low X"
        << " --window-p400-high X --core-sha256 TEXT"
        << " --scanner-sha256 TEXT --wrapper-sha256 TEXT\n";
}

int parsePositiveInt(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const long value = std::stol(text, &used);
    if (used != text.size() || value <= 0 ||
        value > static_cast<long>(std::numeric_limits<int>::max())) {
        throw std::runtime_error("Invalid value for " + name + ": " + text);
    }
    return static_cast<int>(value);
}

[[maybe_unused]] PositionRTestOptions parsePositionROptions(int argc, char **argv) {
    PositionRTestOptions options;
    options.fit.directNodesOnly = true;
    options.fit.finiteMcLikelihood = true;
    options.fit.allowPositionTilt = false;
    options.fit.rMax = kAMax;
    options.fit.coarseResolutionStep = kCoarseAStep;
    options.fit.fineResolutionStep = kFineAStep;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            positionRUsage(argv[0]);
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
        else if (argument == "--output") options.output = value;
        else if (argument == "--jobs") options.jobs = parsePositiveInt(value, argument);
        else if (argument == "--npe-per-charge") {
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
        } else if (argument == "--core-sha256") {
            options.coreSha256 = value;
        } else if (argument == "--scanner-sha256") {
            options.scannerSha256 = value;
        } else if (argument == "--wrapper-sha256") {
            options.wrapperSha256 = value;
        } else {
            throw std::runtime_error("Unknown position-R option: " + argument);
        }
    }
    for (const fs::path &path : {options.fit.grid, options.fit.dataMinus,
                                 options.fit.dataCenter, options.fit.dataPlus,
                                 options.fit.background, options.output}) {
        if (path.empty()) {
            positionRUsage(argv[0]);
            throw std::runtime_error("All input and output paths are required");
        }
    }
    if (!(options.fit.npePerCharge > 0.0 && options.fit.binWidth > 0.0 &&
          options.fit.xMax > 0.0 && options.fit.backgroundAlphaScale > 0.0)) {
        throw std::runtime_error("Invalid position-R numeric configuration");
    }
    for (std::size_t position = 0; position < options.fit.windowLow.size(); ++position) {
        if (!(options.fit.windowLow[position] >= 0.0 &&
              options.fit.windowHigh[position] >
                  options.fit.windowLow[position] + 5.0 * options.fit.binWidth &&
              options.fit.windowHigh[position] <= options.fit.xMax)) {
            throw std::runtime_error("Invalid position-R fixed fit window");
        }
    }
    return options;
}

struct PositionTuple {
    std::array<double, 3> reflectivity{};
};

struct PositionRScanRow {
    PositionTuple tuple;
    double resolution = 0.0;
    Evaluation fit;
    std::string stage;
};

struct PositionRTupleResult {
    PositionTuple tuple;
    Evaluation best;
    double coarseBestA = std::numeric_limits<double>::quiet_NaN();
    double fineLow = std::numeric_limits<double>::quiet_NaN();
    double fineHigh = std::numeric_limits<double>::quiet_NaN();
    bool fineLowClipped = false;
    bool fineHighClipped = false;
    std::vector<PositionRScanRow> rows;
};

bool isDiagonal(const PositionTuple &tuple) {
    return std::abs(tuple.reflectivity[0] - tuple.reflectivity[1]) < 1.0e-12 &&
           std::abs(tuple.reflectivity[1] - tuple.reflectivity[2]) < 1.0e-12;
}

bool tupleLexicographicLess(const PositionTuple &left, const PositionTuple &right) {
    return left.reflectivity < right.reflectivity;
}

double devianceTieTolerance(double left, double right) {
    return kTieRelativeTolerance *
           std::max({1.0, std::abs(left), std::abs(right)});
}

bool evaluationBetter(const Evaluation &candidate, double candidateA,
                      const Evaluation &current, double currentA) {
    if (!std::isfinite(current.deviance)) return true;
    const double tolerance = devianceTieTolerance(candidate.deviance, current.deviance);
    if (candidate.deviance < current.deviance - tolerance) return true;
    if (std::abs(candidate.deviance - current.deviance) <= tolerance) {
        return candidateA < currentA - 1.0e-14;
    }
    return false;
}

bool tupleResultBetter(const PositionRTupleResult &candidate,
                       const PositionRTupleResult &current) {
    if (!std::isfinite(current.best.deviance)) return true;
    const double tolerance = devianceTieTolerance(
        candidate.best.deviance, current.best.deviance);
    if (candidate.best.deviance < current.best.deviance - tolerance) return true;
    if (std::abs(candidate.best.deviance - current.best.deviance) <= tolerance) {
        if (tupleLexicographicLess(candidate.tuple, current.tuple)) return true;
        if (candidate.tuple.reflectivity == current.tuple.reflectivity) {
            return candidate.best.resolution < current.best.resolution - 1.0e-14;
        }
    }
    return false;
}

const McNode *nodeAt(const std::vector<McNode> &nodes, double reflectivity) {
    const auto found = std::find_if(nodes.begin(), nodes.end(), [&](const McNode &node) {
        return std::abs(node.reflectivity - reflectivity) < 1.0e-12;
    });
    if (found == nodes.end()) {
        throw std::runtime_error("Position-R tuple contains a non-grid reflectivity");
    }
    return &*found;
}

Evaluation evaluatePositionRTuple(
    const PositionTuple &tuple, double resolution,
    const std::array<DataPosition, 3> &data,
    const std::map<double, std::vector<McNode>> &grid,
    const Options &options) {
    const std::array<double, 3> positions{-400.0, 0.0, 400.0};
    std::array<const McNode *, 3> nodes{};
    for (std::size_t position = 0; position < positions.size(); ++position) {
        nodes[position] = nodeAt(grid.at(positions[position]),
                                tuple.reflectivity[position]);
    }
    Evaluation result = profileJointLatent(data, nodes, resolution, options);
    result.reflectivity = tuple.reflectivity[0];
    result.resolution = resolution;
    return result;
}

void appendUnique(std::vector<double> &values, double value) {
    if (std::none_of(values.begin(), values.end(), [&](double existing) {
            return std::abs(existing - value) < 1.0e-12;
        })) {
        values.push_back(value);
    }
}

PositionRTupleResult profilePositionRTuple(
    const PositionTuple &tuple, const std::array<DataPosition, 3> &data,
    const std::map<double, std::vector<McNode>> &grid,
    const Options &options) {
    PositionRTupleResult result;
    result.tuple = tuple;
    double bestA = std::numeric_limits<double>::infinity();
    for (const double resolution : inclusiveRange(kAMin, kAMax, kCoarseAStep)) {
        const Evaluation fit = evaluatePositionRTuple(
            tuple, resolution, data, grid, options);
        result.rows.push_back({tuple, resolution, fit, "coarse"});
        if (evaluationBetter(fit, resolution, result.best, bestA)) {
            result.best = fit;
            bestA = resolution;
        }
    }
    result.coarseBestA = bestA;
    const double rawLow = bestA - kFineAHalfWidth;
    const double rawHigh = bestA + kFineAHalfWidth;
    result.fineLow = std::max(kAMin, rawLow);
    result.fineHigh = std::min(kAMax, rawHigh);
    result.fineLowClipped = rawLow < kAMin - 1.0e-12;
    result.fineHighClipped = rawHigh > kAMax + 1.0e-12;
    std::vector<double> fineValues = inclusiveRange(
        result.fineLow, result.fineHigh, kFineAStep);
    appendUnique(fineValues, bestA);
    std::sort(fineValues.begin(), fineValues.end());
    for (const double resolution : fineValues) {
        const Evaluation fit = evaluatePositionRTuple(
            tuple, resolution, data, grid, options);
        result.rows.push_back({tuple, resolution, fit, "fine"});
        if (evaluationBetter(fit, resolution, result.best, bestA)) {
            result.best = fit;
            bestA = resolution;
        }
    }
    // Re-evaluate the retained coordinate exactly through the same profiler.
    // This is deliberately a separate stage so a consumer can audit that the
    // tuple minimum is not a stale object from either scan loop.
    const Evaluation retained = evaluatePositionRTuple(
        tuple, bestA, data, grid, options);
    const double retainedTolerance = devianceTieTolerance(
        retained.deviance, result.best.deviance);
    if (std::abs(retained.deviance - result.best.deviance) > retainedTolerance) {
        throw std::runtime_error("Exact tuple-minimum re-evaluation changed deviance");
    }
    result.rows.push_back({tuple, bestA, retained, "final"});
    result.best = retained;
    result.best.resolution = bestA;
    return result;
}

std::vector<PositionTuple> enumerateTuples(const std::vector<double> &nodes) {
    std::vector<PositionTuple> tuples;
    tuples.reserve(nodes.size() * nodes.size() * nodes.size());
    for (const double minus : nodes) {
        for (const double center : nodes) {
            for (const double plus : nodes) {
                tuples.push_back({{{minus, center, plus}}});
            }
        }
    }
    return tuples;
}

bool atValue(double value, double target) {
    return std::abs(value - target) < 1.0e-12;
}

bool clippedFineEdgeBoundary(const PositionRTupleResult &result) {
    return (result.fineLowClipped && atValue(result.best.resolution, result.fineLow)) ||
           (result.fineHighClipped && atValue(result.best.resolution, result.fineHigh));
}

bool clippedFineHighBoundary(const PositionRTupleResult &result) {
    return result.fineHighClipped &&
           atValue(result.best.resolution, result.fineHigh);
}

void writePositionRSurface(const fs::path &path,
                           const std::vector<PositionRTupleResult> &tuples,
                           double globalMinimum) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "R_m400\tR_0\tR_p400\ta\tD\tdelta_global\tis_diagonal\tstage"
        << "\tprofiler_iterations\tprofiler_max_scaled_kkt"
        << "\tprofiler_relative_deviance_change\n";
    out << std::setprecision(17);
    for (const auto &tuple : tuples) {
        for (const auto &row : tuple.rows) {
            out << row.tuple.reflectivity[0] << '\t'
                << row.tuple.reflectivity[1] << '\t'
                << row.tuple.reflectivity[2] << '\t'
                << row.resolution << '\t' << row.fit.deviance << '\t'
                << row.fit.deviance - globalMinimum << '\t'
                << (isDiagonal(row.tuple) ? 1 : 0) << '\t' << row.stage << '\t'
                << row.fit.latentProfilerIterations << '\t'
                << row.fit.latentProfilerMaxScaledScore << '\t'
                << row.fit.latentProfilerRelativeDevianceChange << '\n';
        }
    }
}

void writePositionRTupleProfile(const fs::path &path,
                                const std::vector<PositionRTupleResult> &tuples,
                                double globalMinimum) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "R_m400\tR_0\tR_p400\tbest_a\tbest_D\tdelta_global\tis_diagonal"
        << "\tcoarse_best_a\tfine_low\tfine_high\tfine_low_clipped"
        << "\tfine_high_clipped\tbest_at_clipped_fine_edge"
        << "\tprofiler_iterations\tprofiler_max_scaled_kkt"
        << "\tprofiler_relative_deviance_change\tevaluations\n";
    out << std::setprecision(17);
    for (const auto &tuple : tuples) {
        out << tuple.tuple.reflectivity[0] << '\t'
            << tuple.tuple.reflectivity[1] << '\t'
            << tuple.tuple.reflectivity[2] << '\t'
            << tuple.best.resolution << '\t' << tuple.best.deviance << '\t'
            << tuple.best.deviance - globalMinimum << '\t'
            << (isDiagonal(tuple.tuple) ? 1 : 0) << '\t'
            << tuple.coarseBestA << '\t' << tuple.fineLow << '\t'
            << tuple.fineHigh << '\t' << (tuple.fineLowClipped ? 1 : 0) << '\t'
            << (tuple.fineHighClipped ? 1 : 0) << '\t'
            << (clippedFineEdgeBoundary(tuple) ? 1 : 0) << '\t'
            << tuple.best.latentProfilerIterations << '\t'
            << tuple.best.latentProfilerMaxScaledScore << '\t'
            << tuple.best.latentProfilerRelativeDevianceChange << '\t'
            << tuple.rows.size() << '\n';
    }
}

void writeTupleJson(std::ofstream &out, const PositionRTupleResult &result) {
    out << "{\"R_m400\": " << result.tuple.reflectivity[0]
        << ", \"R_0\": " << result.tuple.reflectivity[1]
        << ", \"R_p400\": " << result.tuple.reflectivity[2]
        << ", \"a\": " << result.best.resolution
        << ", \"D\": " << result.best.deviance
        << ", \"profiler_iterations\": " << result.best.latentProfilerIterations
        << ", \"profiler_max_scaled_kkt\": "
        << result.best.latentProfilerMaxScaledScore
        << ", \"profiler_relative_deviance_change\": "
        << result.best.latentProfilerRelativeDevianceChange
        << ", \"coarse_best_a\": " << result.coarseBestA
        << ", \"tuple_local_fine_range\": [" << result.fineLow << ", "
        << result.fineHigh << "]"
        << ", \"tuple_local_fine_low_clipped\": "
        << (result.fineLowClipped ? "true" : "false")
        << ", \"tuple_local_fine_high_clipped\": "
        << (result.fineHighClipped ? "true" : "false")
        << ", \"best_at_clipped_fine_edge\": "
        << (clippedFineEdgeBoundary(result) ? "true" : "false") << "}";
}

void writePositionRJson(
    const fs::path &path, const PositionRTestOptions &options,
    const std::vector<double> &nodes,
    const std::vector<PositionRTupleResult> &tuples,
    const PositionRTupleResult &h0, const PositionRTupleResult &h1,
    double nestedMatch, double runtimeSeconds, std::size_t evaluations,
    int maximumIterations, double maximumKkt, double maximumRelativeChange) {
    const double delta = h0.best.deviance - h1.best.deviance;
    const bool h0RBoundary = atValue(h0.tuple.reflectivity[0], nodes.front()) ||
                             atValue(h0.tuple.reflectivity[0], nodes.back());
    const bool h1RBoundary = std::any_of(
        h1.tuple.reflectivity.begin(), h1.tuple.reflectivity.end(),
        [&](double value) {
            return atValue(value, nodes.front()) || atValue(value, nodes.back());
        });
    const bool h0ABoundary = atValue(h0.best.resolution, kAMin) ||
                             atValue(h0.best.resolution, kAMax);
    const bool h1ABoundary = atValue(h1.best.resolution, kAMin) ||
                             atValue(h1.best.resolution, kAMax);
    const bool h0FineBoundary = clippedFineEdgeBoundary(h0);
    const bool h1FineBoundary = clippedFineEdgeBoundary(h1);
    const bool h0PhysicalLowerA = atValue(h0.best.resolution, kAMin);
    const bool h1PhysicalLowerA = atValue(h1.best.resolution, kAMin);
    const bool h0ArtificialUpperA = atValue(h0.best.resolution, kAMax) ||
                                    clippedFineHighBoundary(h0);
    const bool h1ArtificialUpperA = atValue(h1.best.resolution, kAMax) ||
                                    clippedFineHighBoundary(h1);
    const bool interpretationAllowed = !(h0RBoundary || h1RBoundary ||
        h0ABoundary || h1ABoundary || h0FineBoundary || h1FineBoundary);
    const bool toyCalibrationAllowed = !(h0RBoundary || h1RBoundary ||
        h0ArtificialUpperA || h1ArtificialUpperA);

    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << std::setprecision(17)
        << "{\n  \"schema_version\": 1,\n"
        << "  \"method\": \"observed nested common-vs-position-specific direct-node R_eff likelihood-ratio scan\",\n"
        << "  \"code\": {\"core_fitter_sha256\": \""
        << jsonEscape(options.coreSha256) << "\", \"scanner_sha256\": \""
        << jsonEscape(options.scannerSha256) << "\", \"wrapper_sha256\": \""
        << jsonEscape(options.wrapperSha256) << "\"},\n"
        << "  \"contract\": {\n"
        << "    \"H0\": \"minimum of the N diagonal (R,R,R) tuple rows\",\n"
        << "    \"H1\": \"minimum of all N^3 position-specific direct-node tuples\",\n"
        << "    \"common_parameters\": [\"a\"],\n"
        << "    \"profiled_nuisances\": [\"three source exposures\", \"position-specific latent lambda_pn\", \"one shared off mean b_i per active bin\"],\n"
        << "    \"excluded_nuisances\": [\"position tilt\", \"sigma0\", \"gain\", \"PMT collection\"],\n"
        << "    \"likelihood\": \"same full latent integer-NPE MC plus shared raw-off plus three raw-on joint Poisson deviance as the frozen core fitter\",\n"
        << "    \"deterministic_tie_rule\": \"deviances within 1e-12 relative are tied; choose (R_m400,R_0,R_p400,a) lexicographically ascending\",\n"
        << "    \"a_scan\": {\"range\": [0, 1], \"coarse_step\": 0.05, \"tuple_local_fine_half_width\": 0.125, \"fine_step\": 0.005, \"exact_coarse_best_included\": true},\n"
        << "    \"background_alpha_scale\": "
        << options.fit.backgroundAlphaScale << ",\n"
        << "    \"windows_npe\": {\"m400\": [" << options.fit.windowLow[0]
        << ", " << options.fit.windowHigh[0] << "], \"0\": ["
        << options.fit.windowLow[1] << ", " << options.fit.windowHigh[1]
        << "], \"p400\": [" << options.fit.windowLow[2] << ", "
        << options.fit.windowHigh[2] << "]}\n  },\n"
        << "  \"reflectivity_nodes\": [";
    for (std::size_t index = 0; index < nodes.size(); ++index) {
        if (index) out << ", ";
        out << nodes[index];
    }
    out << "],\n  \"tuple_counts\": {\"nodes_per_position\": "
        << nodes.size() << ", \"H0_diagonal\": " << nodes.size()
        << ", \"H1_all\": " << tuples.size() << ", \"evaluated\": "
        << tuples.size() << "},\n  \"H0\": ";
    writeTupleJson(out, h0);
    out << ",\n  \"H1\": ";
    writeTupleJson(out, h1);
    out << ",\n  \"delta_D\": " << delta
        << ",\n  \"nested_diagonal_D_match_abs\": " << nestedMatch << ",\n"
        << "  \"convergence\": {\"all_points_passed\": true, \"relative_deviance_gate\": 2e-9, \"maximum_scaled_KKT_gate\": 1e-5, \"evaluations\": "
        << evaluations << ", \"maximum_iterations\": " << maximumIterations
        << ", \"maximum_scaled_KKT\": " << maximumKkt
        << ", \"maximum_relative_deviance_change\": "
        << maximumRelativeChange << "},\n"
        << "  \"boundary\": {\"H0_R_at_grid_boundary\": "
        << (h0RBoundary ? "true" : "false")
        << ", \"H1_any_R_at_grid_boundary\": "
        << (h1RBoundary ? "true" : "false")
        << ", \"H0_a_at_0_or_1\": " << (h0ABoundary ? "true" : "false")
        << ", \"H1_a_at_0_or_1\": " << (h1ABoundary ? "true" : "false")
        << ", \"H0_best_at_clipped_fine_edge\": "
        << (h0FineBoundary ? "true" : "false")
        << ", \"H1_best_at_clipped_fine_edge\": "
        << (h1FineBoundary ? "true" : "false")
        << ", \"H0_physical_lower_a_boundary\": "
        << (h0PhysicalLowerA ? "true" : "false")
        << ", \"H1_physical_lower_a_boundary\": "
        << (h1PhysicalLowerA ? "true" : "false")
        << ", \"H0_artificial_upper_a_boundary\": "
        << (h0ArtificialUpperA ? "true" : "false")
        << ", \"H1_artificial_upper_a_boundary\": "
        << (h1ArtificialUpperA ? "true" : "false")
        << ", \"interpretation_allowed\": "
        << (interpretationAllowed ? "true" : "false")
        << ", \"asymptotic_interpretation_allowed\": false"
        << ", \"toy_calibration_allowed\": "
        << (toyCalibrationAllowed ? "true" : "false")
        << ", \"physical_a0_policy\": \"a=0 is the physical lower width boundary, not a missing negative scan range; it is allowed only for constrained parametric-toy calibration shared by H0 and H1\""
        << ", \"failure_action\": \"R min/max or artificial a upper-edge hits require extension and rerunning observed plus toys; physical a=0 requires one-sided inference and constrained toys\"},\n"
        << "  \"toy_calibration\": {\"status\": \""
        << (toyCalibrationAllowed
                ? "allowed_not_run; physical_a0_nonregularity_requires_empirical_nested_refit_toys"
                : "blocked_by_R_or_artificial_a_upper_boundary")
        << "\", \"p_value\": null},\n"
        << "  \"warning\": \"Observed delta_D has no chi-square p-value. A physical a=0 boundary is calibrated only by the declared constrained parametric nested-refit toys.\",\n"
        << "  \"runtime\": {\"wall_seconds\": " << runtimeSeconds
        << ", \"jobs\": " << options.jobs << "}\n}\n";
}

[[maybe_unused]] int runPositionRTest(const PositionRTestOptions &input) {
    PositionRTestOptions options = input;
    options.fit.grid = requireFile(options.fit.grid);
    options.fit.dataMinus = requireFile(options.fit.dataMinus);
    options.fit.dataCenter = requireFile(options.fit.dataCenter);
    options.fit.dataPlus = requireFile(options.fit.dataPlus);
    options.fit.background = requireFile(options.fit.background);
    options.output = fs::absolute(options.output);
    fs::create_directories(options.output);

    const auto started = std::chrono::steady_clock::now();
    std::cout << "Reading shared background, data, and direct-node MC grid..." << std::endl;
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
    std::vector<double> nodes;
    for (const auto &node : grid.at(-400.0)) nodes.push_back(node.reflectivity);
    if (nodes.size() < 2) {
        throw std::runtime_error("Position-R test requires at least two direct R_eff nodes");
    }
    const auto tuples = enumerateTuples(nodes);
    if (tuples.size() != nodes.size() * nodes.size() * nodes.size()) {
        throw std::runtime_error("Internal tuple-count error");
    }

    std::vector<PositionRTupleResult> results(tuples.size());
    std::atomic<std::size_t> next{0};
    std::atomic<std::size_t> completed{0};
    std::atomic<bool> stop{false};
    std::mutex errorMutex;
    std::exception_ptr firstError;
    const int workers = std::min<int>(options.jobs, static_cast<int>(tuples.size()));
    auto worker = [&]() {
        while (!stop.load()) {
            const std::size_t index = next.fetch_add(1);
            if (index >= tuples.size()) return;
            try {
                results[index] = profilePositionRTuple(
                    tuples[index], data, grid, options.fit);
                const std::size_t done = completed.fetch_add(1) + 1;
                if (done % 10 == 0 || done == tuples.size()) {
                    std::cout << "Profiled " << done << "/" << tuples.size()
                              << " R tuples" << std::endl;
                }
            } catch (...) {
                {
                    std::lock_guard<std::mutex> lock(errorMutex);
                    if (!firstError) firstError = std::current_exception();
                }
                stop.store(true);
                return;
            }
        }
    };
    std::vector<std::thread> threads;
    threads.reserve(workers);
    for (int index = 0; index < workers; ++index) threads.emplace_back(worker);
    for (auto &thread : threads) thread.join();
    if (firstError) std::rethrow_exception(firstError);
    if (completed.load() != tuples.size()) {
        throw std::runtime_error("Position-R tuple scan ended before all tuples completed");
    }

    PositionRTupleResult h0;
    PositionRTupleResult h1;
    std::size_t diagonalCount = 0;
    std::size_t evaluations = 0;
    int maximumIterations = 0;
    double maximumKkt = 0.0;
    double maximumRelativeChange = 0.0;
    for (const auto &result : results) {
        if (tupleResultBetter(result, h1)) h1 = result;
        if (isDiagonal(result.tuple)) {
            ++diagonalCount;
            if (tupleResultBetter(result, h0)) h0 = result;
        }
        evaluations += result.rows.size();
        for (const auto &row : result.rows) {
            maximumIterations = std::max(
                maximumIterations, row.fit.latentProfilerIterations);
            maximumKkt = std::max(
                maximumKkt, row.fit.latentProfilerMaxScaledScore);
            maximumRelativeChange = std::max(
                maximumRelativeChange,
                row.fit.latentProfilerRelativeDevianceChange);
        }
    }
    if (diagonalCount != nodes.size() || !std::isfinite(h0.best.deviance) ||
        !std::isfinite(h1.best.deviance)) {
        throw std::runtime_error("Position-R nested minima are incomplete");
    }
    const double delta = h0.best.deviance - h1.best.deviance;
    if (delta < -1.0e-8) {
        throw std::runtime_error("Nested scan produced delta_D < -1e-8");
    }
    PositionRTupleResult diagonalSubsetCheck;
    for (const auto &result : results) {
        if (isDiagonal(result.tuple) &&
            tupleResultBetter(result, diagonalSubsetCheck)) {
            diagonalSubsetCheck = result;
        }
    }
    if (!std::isfinite(diagonalSubsetCheck.best.deviance)) {
        throw std::runtime_error("Could not recover diagonal subset minimum");
    }
    const double nestedMatch = std::abs(
        diagonalSubsetCheck.best.deviance - h0.best.deviance);
    if (nestedMatch > 1.0e-8 * std::max(1.0, h0.best.deviance)) {
        throw std::runtime_error("Diagonal H1/H0 deviance mismatch exceeds gate");
    }

    writePositionRSurface(options.output / "position_r_profile.tsv",
                          results, h1.best.deviance);
    writePositionRTupleProfile(options.output / "position_r_tuple_profile.tsv",
                               results, h1.best.deviance);
    const double runtimeSeconds = std::chrono::duration<double>(
        std::chrono::steady_clock::now() - started).count();
    writePositionRJson(options.output / "POSITION_R_TEST.json", options, nodes,
                       results, h0, h1, nestedMatch, runtimeSeconds, evaluations,
                       maximumIterations, maximumKkt, maximumRelativeChange);
    std::cout << std::setprecision(12)
              << "Position-R observed scan: H0 D=" << h0.best.deviance
              << ", H1 D=" << h1.best.deviance
              << ", delta_D=" << delta
              << ", wall=" << runtimeSeconds << " s" << std::endl;
    return 0;
}

}  // namespace

#ifndef MD_POSITION_R_TEST_NO_MAIN
int main(int argc, char **argv) {
    try {
        return runPositionRTest(parsePositionROptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
#endif
