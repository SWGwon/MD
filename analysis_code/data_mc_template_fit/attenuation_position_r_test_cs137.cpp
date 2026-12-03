#define MD_POSITION_R_TEST_NO_MAIN
#include "position_r_test_cs137.cpp"

// This translation unit deliberately reuses the frozen position-R tuple
// profiler.  It adds only a discrete outer profile over independently
// simulated GdLS attenuation-scale grids; the latent likelihood is unchanged.

namespace {

struct AttenuationGridSpec {
    double scale = std::numeric_limits<double>::quiet_NaN();
    fs::path path;
};

struct AttenuationPositionRTestOptions {
    Options fit;
    std::vector<AttenuationGridSpec> grids;
    fs::path output;
    int jobs = 1;
    std::string coreSha256 = "not_provided_direct_executable";
    std::string positionRScannerSha256 = "not_provided_direct_executable";
    std::string attenuationScannerSha256 = "not_provided_direct_executable";
    std::string wrapperSha256 = "not_provided_direct_executable";
};

void attenuationPositionRUsage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --scale-grid SCALE=GRID [--scale-grid SCALE=GRID ...]"
        << " --data-minus FILE --data-center FILE --data-plus FILE"
        << " --background FILE --output DIR [--jobs N] [fit options]\n"
        << "Each scale is profiled with the exact common-a position-R tuple"
        << " scanner. H0 is the minimum over scale and diagonal tuples; H1 is"
        << " the minimum over scale and all tuples.\n";
}

AttenuationGridSpec parseAttenuationGridSpec(const std::string &text) {
    const std::size_t separator = text.find('=');
    if (separator == std::string::npos || separator == 0 ||
        separator + 1 >= text.size()) {
        throw std::runtime_error(
            "--scale-grid must have the form SCALE=GRID: " + text);
    }
    AttenuationGridSpec result;
    result.scale = parseDouble(text.substr(0, separator), "--scale-grid scale");
    result.path = text.substr(separator + 1);
    if (!(result.scale > 0.0 && std::isfinite(result.scale))) {
        throw std::runtime_error("Attenuation scale must be finite and positive");
    }
    return result;
}

AttenuationPositionRTestOptions parseAttenuationPositionROptions(
    int argc, char **argv) {
    AttenuationPositionRTestOptions options;
    options.fit.directNodesOnly = true;
    options.fit.finiteMcLikelihood = true;
    options.fit.allowPositionTilt = false;
    options.fit.rMax = kAMax;
    options.fit.coarseResolutionStep = kCoarseAStep;
    options.fit.fineResolutionStep = kFineAStep;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (argument == "--help" || argument == "-h") {
            attenuationPositionRUsage(argv[0]);
            std::exit(0);
        }
        if (index + 1 >= argc) {
            throw std::runtime_error("Missing value after " + argument);
        }
        const std::string value = argv[++index];
        if (argument == "--scale-grid") {
            options.grids.push_back(parseAttenuationGridSpec(value));
        } else if (argument == "--data-minus") {
            options.fit.dataMinus = value;
        } else if (argument == "--data-center") {
            options.fit.dataCenter = value;
        } else if (argument == "--data-plus") {
            options.fit.dataPlus = value;
        } else if (argument == "--background") {
            options.fit.background = value;
        } else if (argument == "--output") {
            options.output = value;
        } else if (argument == "--jobs") {
            options.jobs = parsePositiveInt(value, argument);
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
        } else if (argument == "--core-sha256") {
            options.coreSha256 = value;
        } else if (argument == "--position-r-scanner-sha256") {
            options.positionRScannerSha256 = value;
        } else if (argument == "--attenuation-scanner-sha256") {
            options.attenuationScannerSha256 = value;
        } else if (argument == "--wrapper-sha256") {
            options.wrapperSha256 = value;
        } else {
            throw std::runtime_error(
                "Unknown attenuation position-R option: " + argument);
        }
    }
    if (options.grids.size() < 2) {
        throw std::runtime_error("At least two --scale-grid inputs are required");
    }
    for (const fs::path &path : {options.fit.dataMinus, options.fit.dataCenter,
                                 options.fit.dataPlus, options.fit.background,
                                 options.output}) {
        if (path.empty()) {
            attenuationPositionRUsage(argv[0]);
            throw std::runtime_error("All data/background/output paths are required");
        }
    }
    if (!(options.fit.npePerCharge > 0.0 && options.fit.binWidth > 0.0 &&
          options.fit.xMax > 0.0 && options.fit.backgroundAlphaScale > 0.0)) {
        throw std::runtime_error("Invalid attenuation position-R numeric configuration");
    }
    for (std::size_t position = 0; position < options.fit.windowLow.size(); ++position) {
        if (!(options.fit.windowLow[position] >= 0.0 &&
              options.fit.windowHigh[position] >
                  options.fit.windowLow[position] + 5.0 * options.fit.binWidth &&
              options.fit.windowHigh[position] <= options.fit.xMax)) {
            throw std::runtime_error("Invalid attenuation position-R fit window");
        }
    }
    std::sort(options.grids.begin(), options.grids.end(),
              [](const auto &left, const auto &right) {
                  return left.scale < right.scale;
              });
    for (std::size_t index = 1; index < options.grids.size(); ++index) {
        if (atValue(options.grids[index - 1].scale, options.grids[index].scale)) {
            throw std::runtime_error("Attenuation scale values must be unique");
        }
    }
    return options;
}

struct AttenuationGrid {
    double scale = std::numeric_limits<double>::quiet_NaN();
    fs::path path;
    std::map<double, std::vector<McNode>> grid;
    std::vector<double> reflectivityNodes;
    std::vector<PositionTuple> tuples;
};

struct AttenuationTupleResult {
    double scale = std::numeric_limits<double>::quiet_NaN();
    PositionRTupleResult profile;
};

bool attenuationTupleResultBetter(const AttenuationTupleResult &candidate,
                                  const AttenuationTupleResult &current) {
    if (!std::isfinite(current.profile.best.deviance)) return true;
    const double tolerance = devianceTieTolerance(
        candidate.profile.best.deviance, current.profile.best.deviance);
    if (candidate.profile.best.deviance <
        current.profile.best.deviance - tolerance) return true;
    if (std::abs(candidate.profile.best.deviance -
                 current.profile.best.deviance) <= tolerance) {
        if (candidate.scale < current.scale - 1.0e-14) return true;
        if (atValue(candidate.scale, current.scale)) {
            if (tupleLexicographicLess(candidate.profile.tuple,
                                       current.profile.tuple)) return true;
            if (candidate.profile.tuple.reflectivity ==
                current.profile.tuple.reflectivity) {
                return candidate.profile.best.resolution <
                       current.profile.best.resolution - 1.0e-14;
            }
        }
    }
    return false;
}

std::vector<double> reflectivityNodesForGrid(
    const std::map<double, std::vector<McNode>> &grid) {
    const std::array<double, 3> positions{-400.0, 0.0, 400.0};
    std::vector<double> reference;
    for (std::size_t position = 0; position < positions.size(); ++position) {
        const auto found = grid.find(positions[position]);
        if (found == grid.end()) {
            throw std::runtime_error("Attenuation grid lacks a required source position");
        }
        std::vector<double> values;
        for (const auto &node : found->second) values.push_back(node.reflectivity);
        if (values.size() < 2) {
            throw std::runtime_error("Attenuation grid requires at least two R nodes");
        }
        if (position == 0) {
            reference = values;
        } else if (values != reference) {
            throw std::runtime_error(
                "Attenuation grid R nodes differ between source positions");
        }
    }
    return reference;
}

struct AttenuationScaleSummary {
    double scale = std::numeric_limits<double>::quiet_NaN();
    AttenuationTupleResult h0;
    AttenuationTupleResult h1;
    std::size_t diagonalCount = 0;
};

void updateConvergenceSummary(const PositionRTupleResult &result,
                              std::size_t &evaluations,
                              int &maximumIterations,
                              double &maximumKkt,
                              double &maximumRelativeChange) {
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

void writeAttenuationSurface(
    const fs::path &path, const std::vector<AttenuationTupleResult> &results,
    double globalMinimum) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "gdls_attenuation_scale\tR_m400\tR_0\tR_p400\ta\tD"
        << "\tdelta_global\tis_diagonal\tstage\tprofiler_iterations"
        << "\tprofiler_max_scaled_kkt\tprofiler_relative_deviance_change\n"
        << std::setprecision(17);
    for (const auto &result : results) {
        for (const auto &row : result.profile.rows) {
            out << result.scale << '\t' << row.tuple.reflectivity[0] << '\t'
                << row.tuple.reflectivity[1] << '\t'
                << row.tuple.reflectivity[2] << '\t' << row.resolution << '\t'
                << row.fit.deviance << '\t'
                << row.fit.deviance - globalMinimum << '\t'
                << (isDiagonal(row.tuple) ? 1 : 0) << '\t' << row.stage << '\t'
                << row.fit.latentProfilerIterations << '\t'
                << row.fit.latentProfilerMaxScaledScore << '\t'
                << row.fit.latentProfilerRelativeDevianceChange << '\n';
        }
    }
}

void writeAttenuationTupleProfile(
    const fs::path &path, const std::vector<AttenuationTupleResult> &results,
    double globalMinimum) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "gdls_attenuation_scale\tR_m400\tR_0\tR_p400\tbest_a\tbest_D"
        << "\tdelta_global\tis_diagonal\tcoarse_best_a\tfine_low\tfine_high"
        << "\tfine_low_clipped\tfine_high_clipped\tbest_at_clipped_fine_edge"
        << "\tprofiler_iterations\tprofiler_max_scaled_kkt"
        << "\tprofiler_relative_deviance_change\tevaluations\n"
        << std::setprecision(17);
    for (const auto &result : results) {
        const auto &tuple = result.profile;
        out << result.scale << '\t' << tuple.tuple.reflectivity[0] << '\t'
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

void writeNamedAttenuationResultJson(std::ofstream &out,
                                     const AttenuationTupleResult &result) {
    out << "{\"gdls_attenuation_scale\": " << result.scale
        << ", \"position_R\": ";
    writeTupleJson(out, result.profile);
    out << "}";
}

void writeAttenuationPositionRJson(
    const fs::path &path, const AttenuationPositionRTestOptions &options,
    const std::vector<AttenuationGrid> &grids,
    const std::vector<AttenuationTupleResult> &results,
    const std::vector<AttenuationScaleSummary> &perScale,
    const AttenuationTupleResult &h0, const AttenuationTupleResult &h1,
    double nestedMatch, double runtimeSeconds, std::size_t evaluations,
    int maximumIterations, double maximumKkt, double maximumRelativeChange) {
    const double delta = h0.profile.best.deviance - h1.profile.best.deviance;
    const double scaleLow = grids.front().scale;
    const double scaleHigh = grids.back().scale;
    const double rLow = grids.front().reflectivityNodes.front();
    const double rHigh = grids.front().reflectivityNodes.back();
    const bool h0ScaleBoundary = atValue(h0.scale, scaleLow) ||
                                 atValue(h0.scale, scaleHigh);
    const bool h1ScaleBoundary = atValue(h1.scale, scaleLow) ||
                                 atValue(h1.scale, scaleHigh);
    const bool h0RBoundary = atValue(h0.profile.tuple.reflectivity[0], rLow) ||
                             atValue(h0.profile.tuple.reflectivity[0], rHigh);
    const bool h1RBoundary = std::any_of(
        h1.profile.tuple.reflectivity.begin(), h1.profile.tuple.reflectivity.end(),
        [&](double value) { return atValue(value, rLow) || atValue(value, rHigh); });
    const bool h0PhysicalLowerA = atValue(h0.profile.best.resolution, kAMin);
    const bool h1PhysicalLowerA = atValue(h1.profile.best.resolution, kAMin);
    const bool h0ArtificialUpperA =
        atValue(h0.profile.best.resolution, kAMax) ||
        clippedFineHighBoundary(h0.profile);
    const bool h1ArtificialUpperA =
        atValue(h1.profile.best.resolution, kAMax) ||
        clippedFineHighBoundary(h1.profile);
    const bool h0FineBoundary = clippedFineEdgeBoundary(h0.profile);
    const bool h1FineBoundary = clippedFineEdgeBoundary(h1.profile);
    bool anyConditionalH0RBoundary = false;
    bool anyConditionalH1RBoundary = false;
    bool anyConditionalH0ArtificialUpperA = false;
    bool anyConditionalH1ArtificialUpperA = false;
    for (const auto &summary : perScale) {
        anyConditionalH0RBoundary = anyConditionalH0RBoundary ||
            atValue(summary.h0.profile.tuple.reflectivity[0], rLow) ||
            atValue(summary.h0.profile.tuple.reflectivity[0], rHigh);
        anyConditionalH1RBoundary = anyConditionalH1RBoundary || std::any_of(
            summary.h1.profile.tuple.reflectivity.begin(),
            summary.h1.profile.tuple.reflectivity.end(),
            [&](double value) {
                return atValue(value, rLow) || atValue(value, rHigh);
            });
        anyConditionalH0ArtificialUpperA =
            anyConditionalH0ArtificialUpperA ||
            atValue(summary.h0.profile.best.resolution, kAMax) ||
            clippedFineHighBoundary(summary.h0.profile);
        anyConditionalH1ArtificialUpperA =
            anyConditionalH1ArtificialUpperA ||
            atValue(summary.h1.profile.best.resolution, kAMax) ||
            clippedFineHighBoundary(summary.h1.profile);
    }
    const bool allConditionalRMinimaInterior =
        !(anyConditionalH0RBoundary || anyConditionalH1RBoundary);
    const bool noConditionalArtificialUpperA =
        !(anyConditionalH0ArtificialUpperA ||
          anyConditionalH1ArtificialUpperA);
    const bool boundaryEligibleForFutureToys =
        !(h0ScaleBoundary || h1ScaleBoundary || h0RBoundary || h1RBoundary ||
          h0ArtificialUpperA || h1ArtificialUpperA) &&
        allConditionalRMinimaInterior && noConditionalArtificialUpperA;

    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << std::setprecision(17)
        << "{\n  \"schema_version\": 1,\n"
        << "  \"method\": \"joint discrete GdLS attenuation-scale profile of the nested common-vs-position-specific direct-node R_eff likelihood\",\n"
        << "  \"code\": {\"core_fitter_sha256\": \""
        << jsonEscape(options.coreSha256)
        << "\", \"position_r_scanner_sha256\": \""
        << jsonEscape(options.positionRScannerSha256)
        << "\", \"attenuation_scanner_sha256\": \""
        << jsonEscape(options.attenuationScannerSha256)
        << "\", \"wrapper_sha256\": \""
        << jsonEscape(options.wrapperSha256) << "\"},\n"
        << "  \"contract\": {\n"
        << "    \"attenuation_coordinate\": \"gdls_attenuation_scale multiplies the complete nominal GdLS spectral ABSLENGTH curve\",\n"
        << "    \"H0\": \"minimum over one common discrete attenuation scale and that scale's diagonal (R,R,R) tuples\",\n"
        << "    \"H1\": \"minimum over one common discrete attenuation scale and that scale's all position-specific R tuples\",\n"
        << "    \"common_within_hypothesis\": [\"gdls_attenuation_scale across all positions\", \"a across all positions\"],\n"
        << "    \"H0_H1_scale_MLE_may_differ\": true,\n"
        << "    \"scale_selection_rule\": \"select H0 scale by minimum D_H0(s) and H1 scale independently by minimum D_H1(s); never select a scale by minimum conditional delta_D(s)\",\n"
        << "    \"global_delta_definition\": \"min_s D_H0(s) - min_s D_H1(s), not min_s [D_H0(s)-D_H1(s)]\",\n"
        << "    \"deterministic_tie_rule\": \"deviances within 1e-12 relative are tied; choose (gdls_attenuation_scale,R_m400,R_0,R_p400,a) lexicographically ascending\",\n"
        << "    \"a_scan\": {\"range\": [0, 1], \"coarse_step\": 0.05, \"tuple_local_fine_half_width\": 0.125, \"fine_step\": 0.005},\n"
        << "    \"background_alpha_scale\": "
        << options.fit.backgroundAlphaScale << ",\n"
        << "    \"windows_npe\": {\"m400\": [" << options.fit.windowLow[0]
        << ", " << options.fit.windowHigh[0] << "], \"0\": ["
        << options.fit.windowLow[1] << ", " << options.fit.windowHigh[1]
        << "], \"p400\": [" << options.fit.windowLow[2] << ", "
        << options.fit.windowHigh[2] << "]}\n  },\n"
        << "  \"attenuation_scales\": [";
    for (std::size_t index = 0; index < grids.size(); ++index) {
        if (index) out << ", ";
        out << grids[index].scale;
    }
    out << "],\n  \"reflectivity_nodes\": [";
    for (std::size_t index = 0;
         index < grids.front().reflectivityNodes.size(); ++index) {
        if (index) out << ", ";
        out << grids.front().reflectivityNodes[index];
    }
    out << "],\n  \"tuple_counts\": {\"attenuation_scales\": " << grids.size()
        << ", \"H0_diagonal_total\": "
        << grids.size() * grids.front().reflectivityNodes.size()
        << ", \"H1_all_total\": " << results.size()
        << ", \"evaluated\": " << results.size() << "},\n"
        << "  \"per_scale_conditional_minima\": [\n";
    for (std::size_t index = 0; index < perScale.size(); ++index) {
        const auto &summary = perScale[index];
        const bool conditionalH0RBoundary =
            atValue(summary.h0.profile.tuple.reflectivity[0], rLow) ||
            atValue(summary.h0.profile.tuple.reflectivity[0], rHigh);
        const bool conditionalH1RBoundary = std::any_of(
            summary.h1.profile.tuple.reflectivity.begin(),
            summary.h1.profile.tuple.reflectivity.end(),
            [&](double value) {
                return atValue(value, rLow) || atValue(value, rHigh);
            });
        const bool conditionalH0A0 =
            atValue(summary.h0.profile.best.resolution, kAMin);
        const bool conditionalH1A0 =
            atValue(summary.h1.profile.best.resolution, kAMin);
        const bool conditionalH0AUpper =
            atValue(summary.h0.profile.best.resolution, kAMax) ||
            clippedFineHighBoundary(summary.h0.profile);
        const bool conditionalH1AUpper =
            atValue(summary.h1.profile.best.resolution, kAMax) ||
            clippedFineHighBoundary(summary.h1.profile);
        out << "    {\"gdls_attenuation_scale\": " << summary.scale
            << ", \"H0\": ";
        writeTupleJson(out, summary.h0.profile);
        out << ", \"H1\": ";
        writeTupleJson(out, summary.h1.profile);
        out << ", \"delta_D\": "
            << summary.h0.profile.best.deviance - summary.h1.profile.best.deviance
            << ", \"boundary\": {\"H0_R_at_grid_boundary\": "
            << (conditionalH0RBoundary ? "true" : "false")
            << ", \"H1_any_R_at_grid_boundary\": "
            << (conditionalH1RBoundary ? "true" : "false")
            << ", \"H0_physical_lower_a_boundary\": "
            << (conditionalH0A0 ? "true" : "false")
            << ", \"H1_physical_lower_a_boundary\": "
            << (conditionalH1A0 ? "true" : "false")
            << ", \"H0_artificial_upper_a_boundary\": "
            << (conditionalH0AUpper ? "true" : "false")
            << ", \"H1_artificial_upper_a_boundary\": "
            << (conditionalH1AUpper ? "true" : "false")
            << ", \"H0_best_at_clipped_fine_edge\": "
            << (clippedFineEdgeBoundary(summary.h0.profile) ? "true" : "false")
            << ", \"H1_best_at_clipped_fine_edge\": "
            << (clippedFineEdgeBoundary(summary.h1.profile) ? "true" : "false")
            << "}"
            << "}" << (index + 1 == perScale.size() ? "\n" : ",\n");
    }
    out << "  ],\n  \"H0\": ";
    writeNamedAttenuationResultJson(out, h0);
    out << ",\n  \"H1\": ";
    writeNamedAttenuationResultJson(out, h1);
    out << ",\n  \"delta_D\": " << delta
        << ",\n  \"nested_diagonal_D_match_abs\": " << nestedMatch << ",\n"
        << "  \"convergence\": {\"all_points_passed\": true, \"relative_deviance_gate\": 2e-9, \"maximum_scaled_KKT_gate\": 1e-5, \"evaluations\": "
        << evaluations << ", \"maximum_iterations\": " << maximumIterations
        << ", \"maximum_scaled_KKT\": " << maximumKkt
        << ", \"maximum_relative_deviance_change\": "
        << maximumRelativeChange << "},\n"
        << "  \"boundary\": {\"H0_Lscale_at_grid_boundary\": "
        << (h0ScaleBoundary ? "true" : "false")
        << ", \"H1_Lscale_at_grid_boundary\": "
        << (h1ScaleBoundary ? "true" : "false")
        << ", \"H0_R_at_grid_boundary\": "
        << (h0RBoundary ? "true" : "false")
        << ", \"H1_any_R_at_grid_boundary\": "
        << (h1RBoundary ? "true" : "false")
        << ", \"H0_physical_lower_a_boundary\": "
        << (h0PhysicalLowerA ? "true" : "false")
        << ", \"H1_physical_lower_a_boundary\": "
        << (h1PhysicalLowerA ? "true" : "false")
        << ", \"H0_artificial_upper_a_boundary\": "
        << (h0ArtificialUpperA ? "true" : "false")
        << ", \"H1_artificial_upper_a_boundary\": "
        << (h1ArtificialUpperA ? "true" : "false")
        << ", \"H0_best_at_clipped_fine_edge\": "
        << (h0FineBoundary ? "true" : "false")
        << ", \"H1_best_at_clipped_fine_edge\": "
        << (h1FineBoundary ? "true" : "false")
        << ", \"any_conditional_H0_R_at_grid_boundary\": "
        << (anyConditionalH0RBoundary ? "true" : "false")
        << ", \"any_conditional_H1_R_at_grid_boundary\": "
        << (anyConditionalH1RBoundary ? "true" : "false")
        << ", \"all_per_scale_conditional_R_minima_interior\": "
        << (allConditionalRMinimaInterior ? "true" : "false")
        << ", \"any_conditional_H0_artificial_upper_a_boundary\": "
        << (anyConditionalH0ArtificialUpperA ? "true" : "false")
        << ", \"any_conditional_H1_artificial_upper_a_boundary\": "
        << (anyConditionalH1ArtificialUpperA ? "true" : "false")
        << ", \"no_per_scale_conditional_artificial_a_upper_boundary\": "
        << (noConditionalArtificialUpperA ? "true" : "false")
        << ", \"finite_candidate_result_defined\": true"
        << ", \"continuous_L_and_R_interpretation_allowed\": false"
        << ", \"finite_grid_minima_bracketed_away_from_declared_endpoints\": "
        << (boundaryEligibleForFutureToys ? "true" : "false")
        << ", \"asymptotic_interpretation_allowed\": false"
        << ", \"boundary_eligible_for_future_full_refit_toys\": "
        << (boundaryEligibleForFutureToys ? "true" : "false")
        << ", \"toy_calibration_allowed\": false"
        << ", \"coarse_audit_only\": true"
        << ", \"failure_action\": \"A global attenuation-scale endpoint or any per-scale conditional H0/H1 R endpoint or artificial a upper hit requires a uniform grid extension and complete rerun; physical a=0 is allowed only with constrained full-refit toys\"},\n"
        << "  \"toy_calibration\": {\"status\": \"not_authorized_for_coarse_100k_audit; promote an identical-support boundary-safe grid under a separately frozen production contract first\", \"p_value\": null},\n"
        << "  \"warning\": \"This coarse-grid observed delta_D has no chi-square p-value. Valid toys must draw one shared on/off dataset, fluctuate every (attenuation scale,R,position) MC auxiliary independently, and profile attenuation scale in both H0 and H1.\",\n"
        << "  \"runtime\": {\"wall_seconds\": " << runtimeSeconds
        << ", \"jobs\": " << options.jobs << "}\n}\n";
}

int runAttenuationPositionRTest(const AttenuationPositionRTestOptions &input) {
    AttenuationPositionRTestOptions options = input;
    options.fit.dataMinus = requireFile(options.fit.dataMinus);
    options.fit.dataCenter = requireFile(options.fit.dataCenter);
    options.fit.dataPlus = requireFile(options.fit.dataPlus);
    options.fit.background = requireFile(options.fit.background);
    options.output = fs::absolute(options.output);
    fs::create_directories(options.output);
    for (auto &spec : options.grids) spec.path = requireFile(spec.path);

    const auto started = std::chrono::steady_clock::now();
    const RawData background = readData(options.fit.background,
        options.fit.binWidth, options.fit.xMax, options.fit.npePerCharge);
    const std::array<DataPosition, 3> data{
        buildDataPosition("m400", -400.0, options.fit.dataMinus,
                          background, options.fit),
        buildDataPosition("0", 0.0, options.fit.dataCenter,
                          background, options.fit),
        buildDataPosition("p400", 400.0, options.fit.dataPlus,
                          background, options.fit)};

    std::vector<AttenuationGrid> grids;
    for (const auto &spec : options.grids) {
        AttenuationGrid item;
        item.scale = spec.scale;
        item.path = spec.path;
        item.grid = readGrid(spec.path, false);
        verifyZeroWidthContinuity(item.grid, options.fit);
        item.reflectivityNodes = reflectivityNodesForGrid(item.grid);
        item.tuples = enumerateTuples(item.reflectivityNodes);
        grids.push_back(std::move(item));
    }
    for (std::size_t index = 1; index < grids.size(); ++index) {
        if (grids[index].reflectivityNodes != grids.front().reflectivityNodes) {
            throw std::runtime_error(
                "All attenuation scales must use the same direct R node set");
        }
    }

    struct Task { std::size_t scaleIndex; PositionTuple tuple; };
    std::vector<Task> tasks;
    for (std::size_t scaleIndex = 0; scaleIndex < grids.size(); ++scaleIndex) {
        for (const auto &tuple : grids[scaleIndex].tuples) {
            tasks.push_back({scaleIndex, tuple});
        }
    }
    std::vector<AttenuationTupleResult> results(tasks.size());
    std::atomic<std::size_t> next{0};
    std::atomic<std::size_t> completed{0};
    std::atomic<bool> stop{false};
    std::mutex errorMutex;
    std::exception_ptr firstError;
    const int workers = std::min<int>(options.jobs, static_cast<int>(tasks.size()));
    auto worker = [&]() {
        while (!stop.load()) {
            const std::size_t index = next.fetch_add(1);
            if (index >= tasks.size()) return;
            try {
                const auto &task = tasks[index];
                results[index].scale = grids[task.scaleIndex].scale;
                results[index].profile = profilePositionRTuple(
                    task.tuple, data, grids[task.scaleIndex].grid, options.fit);
                const std::size_t done = completed.fetch_add(1) + 1;
                if (done % 16 == 0 || done == tasks.size()) {
                    std::cout << "Profiled " << done << "/" << tasks.size()
                              << " attenuation/R tuples" << std::endl;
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
    for (int index = 0; index < workers; ++index) threads.emplace_back(worker);
    for (auto &thread : threads) thread.join();
    if (firstError) std::rethrow_exception(firstError);
    if (completed.load() != tasks.size()) {
        throw std::runtime_error("Attenuation/R tuple scan ended before completion");
    }

    std::vector<AttenuationScaleSummary> perScale(grids.size());
    for (std::size_t index = 0; index < grids.size(); ++index) {
        perScale[index].scale = grids[index].scale;
    }
    AttenuationTupleResult h0;
    AttenuationTupleResult h1;
    std::size_t evaluations = 0;
    int maximumIterations = 0;
    double maximumKkt = 0.0;
    double maximumRelativeChange = 0.0;
    for (const auto &result : results) {
        const auto found = std::find_if(
            perScale.begin(), perScale.end(), [&](const auto &summary) {
                return atValue(summary.scale, result.scale);
            });
        if (found == perScale.end()) {
            throw std::runtime_error("Internal attenuation-scale lookup failed");
        }
        if (attenuationTupleResultBetter(result, found->h1)) found->h1 = result;
        if (attenuationTupleResultBetter(result, h1)) h1 = result;
        if (isDiagonal(result.profile.tuple)) {
            ++found->diagonalCount;
            if (attenuationTupleResultBetter(result, found->h0)) found->h0 = result;
            if (attenuationTupleResultBetter(result, h0)) h0 = result;
        }
        updateConvergenceSummary(result.profile, evaluations, maximumIterations,
                                 maximumKkt, maximumRelativeChange);
    }
    for (std::size_t index = 0; index < grids.size(); ++index) {
        if (perScale[index].diagonalCount != grids[index].reflectivityNodes.size() ||
            !std::isfinite(perScale[index].h0.profile.best.deviance) ||
            !std::isfinite(perScale[index].h1.profile.best.deviance)) {
            throw std::runtime_error("A per-scale nested minimum is incomplete");
        }
    }
    if (!std::isfinite(h0.profile.best.deviance) ||
        !std::isfinite(h1.profile.best.deviance)) {
        throw std::runtime_error("Global attenuation/R nested minima are incomplete");
    }
    const double delta = h0.profile.best.deviance - h1.profile.best.deviance;
    if (delta < -1.0e-8) {
        throw std::runtime_error("Joint attenuation/R scan produced delta_D < -1e-8");
    }
    AttenuationTupleResult diagonalCheck;
    for (const auto &result : results) {
        if (isDiagonal(result.profile.tuple) &&
            attenuationTupleResultBetter(result, diagonalCheck)) {
            diagonalCheck = result;
        }
    }
    const double nestedMatch = std::abs(
        diagonalCheck.profile.best.deviance - h0.profile.best.deviance);
    if (nestedMatch > 1.0e-8 *
        std::max(1.0, h0.profile.best.deviance)) {
        throw std::runtime_error("Joint attenuation/R diagonal nesting mismatch");
    }

    writeAttenuationSurface(options.output / "attenuation_position_r_profile.tsv",
                            results, h1.profile.best.deviance);
    writeAttenuationTupleProfile(
        options.output / "attenuation_position_r_tuple_profile.tsv",
        results, h1.profile.best.deviance);
    const double runtimeSeconds = std::chrono::duration<double>(
        std::chrono::steady_clock::now() - started).count();
    writeAttenuationPositionRJson(
        options.output / "ATTENUATION_POSITION_R_TEST.json", options, grids,
        results, perScale, h0, h1, nestedMatch, runtimeSeconds, evaluations,
        maximumIterations, maximumKkt, maximumRelativeChange);
    std::cout << std::setprecision(12)
              << "Joint attenuation/R observed scan: H0 scale=" << h0.scale
              << ", H0 D=" << h0.profile.best.deviance
              << ", H1 scale=" << h1.scale
              << ", H1 D=" << h1.profile.best.deviance
              << ", delta_D=" << delta
              << ", wall=" << runtimeSeconds << " s" << std::endl;
    return 0;
}

}  // namespace

#ifndef MD_ATTENUATION_POSITION_R_TEST_NO_MAIN
int main(int argc, char **argv) {
    try {
        return runAttenuationPositionRTest(
            parseAttenuationPositionROptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
#endif
