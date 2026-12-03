#define main frozen_all_event_analyzer_main
#include "analyze_mono_e_response.cpp"
#undef main

// This is a deliberately separate, versioned analysis.  The included source is
// the frozen all-event analyzer and supplies the already-validated integer-NPE,
// Gaussian-mixture, quantile, and bootstrap primitives.  No symbol or behavior
// in that frozen executable is changed.

namespace {

constexpr double kContainmentHalfWidthMev = 0.001;

struct DeficitStats {
    bool available = false;
    double meanKev = 0.0;
    double minimumKev = 0.0;
    double q50Kev = 0.0;
    double q90Kev = 0.0;
    double q99Kev = 0.0;
    double maximumKev = 0.0;
};

struct ContainedSample {
    InputSpec input;
    long long generatedEntries = 0;
    long long containedEntries = 0;
    long long excludedEntries = 0;
    long long nonfiniteEdepEntries = 0;
    long long nonfiniteMckeEntries = 0;
    long long mckeMismatchEntries = 0;
    long long negativeDeficitBeyond1KevEntries = 0;
    QA qa;
    bool eventAccountingPass = false;
    std::vector<long long> allCounts;
    std::vector<long long> containedCounts;
    std::vector<long long> excludedCounts;
    DeficitStats excludedDeficit;
    ResponseStats allIntrinsic;
    ResponseStats allTotal;
    ResponseStats containedIntrinsic;
    ResponseStats containedTotal;
    bool excludedResponseAvailable = false;
    ResponseStats excludedIntrinsic;
    ResponseStats excludedTotal;
    AnalyzedSample bootstrapSample;
};

bool isTruthContained(double scintEdepMev, double kineticEnergyKev) {
    return std::isfinite(scintEdepMev) &&
           std::abs(scintEdepMev - kineticEnergyKev / 1000.0) <=
               kContainmentHalfWidthMev;
}

void incrementCount(std::vector<long long> &counts, int npe) {
    if (npe < 0) return;
    if (static_cast<std::size_t>(npe) >= counts.size()) {
        counts.resize(static_cast<std::size_t>(npe) + 1, 0);
    }
    ++counts[static_cast<std::size_t>(npe)];
}

DeficitStats calculateDeficitStats(const std::vector<double> &values) {
    DeficitStats result;
    if (values.empty()) return result;
    for (const double value : values) {
        if (!std::isfinite(value)) {
            throw std::runtime_error("non-finite excluded-event energy deficit");
        }
    }
    result.available = true;
    result.meanKev = static_cast<double>(
        std::accumulate(values.begin(), values.end(), 0.0L) / values.size());
    const auto extremes = std::minmax_element(values.begin(), values.end());
    result.minimumKev = *extremes.first;
    result.maximumKev = *extremes.second;
    result.q50Kev = sampleQuantile(values, 0.50);
    result.q90Kev = sampleQuantile(values, 0.90);
    result.q99Kev = sampleQuantile(values, 0.99);
    return result;
}

ContainedSample analyzeTruthContained(const InputSpec &spec, double fittedA) {
    std::unique_ptr<TFile> file(TFile::Open(spec.rootPath.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("cannot open " + spec.rootPath);
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + spec.rootPath);

    int totalNpe = 0;
    double mcke = 0.0;
    double scintEdep = 0.0;
    std::vector<int> *ids = nullptr;
    std::vector<int> *npes = nullptr;
    tree->SetBranchStatus("*", 0);
    for (const char *name : {"mcpecount", "mcPMTID", "mcPMTNPE", "mcke",
                             "scintEdep"}) {
        if (!tree->GetBranch(name)) {
            throw std::runtime_error(std::string("missing branch ") + name + " in " +
                                     spec.rootPath);
        }
        tree->SetBranchStatus(name, 1);
    }
    tree->SetBranchAddress("mcpecount", &totalNpe);
    tree->SetBranchAddress("mcPMTID", &ids);
    tree->SetBranchAddress("mcPMTNPE", &npes);
    tree->SetBranchAddress("mcke", &mcke);
    tree->SetBranchAddress("scintEdep", &scintEdep);

    ContainedSample result;
    result.input = spec;
    result.generatedEntries = tree->GetEntries();
    if (result.generatedEntries <= 0) {
        throw std::runtime_error("empty output tree in " + spec.rootPath);
    }
    result.allCounts.assign(1, 0);
    result.containedCounts.assign(1, 0);
    result.excludedCounts.assign(1, 0);
    std::vector<double> excludedDeficitsKev;

    for (long long entry = 0; entry < result.generatedEntries; ++entry) {
        tree->GetEntry(entry);
        const bool finiteEdep = std::isfinite(scintEdep);
        const bool contained = isTruthContained(scintEdep, spec.energyKev);
        if (contained) ++result.containedEntries;
        else ++result.excludedEntries;
        if (!finiteEdep) ++result.nonfiniteEdepEntries;
        if (!std::isfinite(mcke)) ++result.nonfiniteMckeEntries;
        else if (std::abs(1000.0 * mcke - spec.energyKev) > 1e-6) {
            ++result.mckeMismatchEntries;
        }

        if (totalNpe < 0) {
            ++result.qa.negativeNpe;
        } else {
            incrementCount(result.allCounts, totalNpe);
            incrementCount(contained ? result.containedCounts : result.excludedCounts,
                           totalNpe);
        }

        int vectorSum = 0;
        if (!ids || !npes) {
            if (ids != npes || totalNpe != 0) ++result.qa.malformedVector;
        } else if (ids->size() != npes->size()) {
            ++result.qa.malformedVector;
        } else {
            for (std::size_t index = 0; index < ids->size(); ++index) {
                vectorSum += npes->at(index);
                if (ids->at(index) != 0 && ids->at(index) != 1) {
                    ++result.qa.unknownPmt;
                }
            }
        }
        if (vectorSum != totalNpe) ++result.qa.sumMismatch;

        if (!contained && finiteEdep) {
            const double deficitKev = spec.energyKev - 1000.0 * scintEdep;
            excludedDeficitsKev.push_back(deficitKev);
            if (deficitKev < -1.0) ++result.negativeDeficitBeyond1KevEntries;
        }
    }

    result.eventAccountingPass =
        result.containedEntries + result.excludedEntries == result.generatedEntries &&
        totalCount(result.allCounts) == result.generatedEntries &&
        totalCount(result.containedCounts) == result.containedEntries &&
        totalCount(result.excludedCounts) == result.excludedEntries &&
        static_cast<long long>(excludedDeficitsKev.size()) == result.excludedEntries;
    if (totalCount(result.containedCounts) <= 0) {
        throw std::runtime_error("truth-contained selection is empty in " + spec.rootPath);
    }
    result.excludedDeficit = calculateDeficitStats(excludedDeficitsKev);
    result.allIntrinsic = intrinsicStats(result.allCounts);
    result.allTotal = totalStats(result.allCounts, fittedA, result.allIntrinsic);
    result.containedIntrinsic = intrinsicStats(result.containedCounts);
    result.containedTotal =
        totalStats(result.containedCounts, fittedA, result.containedIntrinsic);
    if (totalCount(result.excludedCounts) > 0) {
        result.excludedResponseAvailable = true;
        result.excludedIntrinsic = intrinsicStats(result.excludedCounts);
        result.excludedTotal =
            totalStats(result.excludedCounts, fittedA, result.excludedIntrinsic);
    }

    Row bootstrapRow;
    bootstrapRow.input = spec;
    bootstrapRow.entries = result.containedEntries;
    bootstrapRow.intrinsic = result.containedIntrinsic;
    bootstrapRow.total = result.containedTotal;
    result.bootstrapSample = {bootstrapRow, result.containedCounts};
    return result;
}

BootstrapSummary bootstrapTruthContained(
    const std::vector<AnalyzedSample> &samples, double fittedA,
    const std::vector<double> &aDraws, int requested, std::uint64_t seed) {
    if (requested < 500) {
        throw std::runtime_error("event bootstrap requires at least 500 replicates");
    }
    if (!aDraws.empty() && aDraws.size() != static_cast<std::size_t>(requested)) {
        throw std::runtime_error(
            "raw fitted-a draw count must exactly equal bootstrap replicate count");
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
    std::mt19937_64 generator(seed);
    const std::array<double, 3> positions = {-400.0, 0.0, 400.0};

    for (int replicate = 0; replicate < requested; ++replicate) {
        std::vector<std::vector<long long>> sampledCounts;
        sampledCounts.reserve(samples.size());
        for (const auto &sample : samples) {
            sampledCounts.push_back(multinomialResample(sample.integerCounts, generator));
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
                // Each of the frozen 500 Cs draws is consumed exactly once, in file
                // order.  The same draw is shared across all nine samples in a
                // replicate, preserving the common detector-response nuisance.
                const auto jointRows =
                    rowsForCounts(samples, sampledCounts, aDraws[replicate]);
                std::array<PositionResolution, 3> jointPositions;
                for (std::size_t index = 0; index < positions.size(); ++index) {
                    jointPositions[index] =
                        positionResolution(jointRows, positions[index]);
                }
                for (std::size_t index = 0; index < jointRows.size(); ++index) {
                    appendResponse(result.jointTotalRows[index], jointRows[index].total);
                }
                for (std::size_t index = 0; index < positions.size(); ++index) {
                    appendPosition(result.jointTotalPositions[index],
                                   jointPositions[index], false);
                }
                ++result.jointSuccessful;
            }
        } catch (const std::runtime_error &) {
            // The convergence fraction records any non-positive resampled slope or
            // other invalid replicate; production requires at least 99% success.
        }
    }
    return result;
}

void writeNullableStats(std::ostream &output, bool available,
                        const ResponseStats &stats, const std::string &indent) {
    if (!available) output << "null";
    else writeStats(output, stats, indent);
}

void writeDeficit(std::ostream &output, const DeficitStats &stats,
                  const std::string &indent) {
    if (!stats.available) {
        output << "null";
        return;
    }
    output << "{\n"
           << indent << "  \"mean_kev\": " << stats.meanKev << ",\n"
           << indent << "  \"minimum_kev\": " << stats.minimumKev << ",\n"
           << indent << "  \"q50_kev\": " << stats.q50Kev << ",\n"
           << indent << "  \"q90_kev\": " << stats.q90Kev << ",\n"
           << indent << "  \"q99_kev\": " << stats.q99Kev << ",\n"
           << indent << "  \"maximum_kev\": " << stats.maximumKev << "\n"
           << indent << "}";
}

void writeContainedOutput(const std::string &path, double fittedA,
                          const std::vector<ContainedSample> &samples,
                          const std::vector<PositionResolution> &resolutions,
                          const BootstrapSummary &bootstrap) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create output JSON: " + path);
    if (samples.size() != 9 || resolutions.size() != 3 ||
        bootstrap.intrinsicPositions.size() != 3) {
        throw std::runtime_error("contained output dimension mismatch");
    }
    const double conditionalConvergence =
        static_cast<double>(bootstrap.conditionalSuccessful) / bootstrap.requested;
    const double jointConvergence = bootstrap.hasADraws
                                        ? static_cast<double>(bootstrap.jointSuccessful) /
                                              bootstrap.requested
                                        : 0.0;
    const bool accountingPass = std::all_of(
        samples.begin(), samples.end(), [](const ContainedSample &sample) {
            return sample.eventAccountingPass && sample.nonfiniteEdepEntries == 0 &&
                   sample.nonfiniteMckeEntries == 0 &&
                   sample.mckeMismatchEntries == 0 &&
                   sample.qa.negativeNpe == 0 && sample.qa.malformedVector == 0 &&
                   sample.qa.sumMismatch == 0 && sample.qa.unknownPmt == 0 &&
                   sample.negativeDeficitBeyond1KevEntries == 0;
        });
    const bool positiveSlopePass = std::all_of(
        resolutions.begin(), resolutions.end(), [](const PositionResolution &value) {
            return value.intrinsicSlopeNpePerMev > 0.0 &&
                   value.totalSlopeNpePerMev > 0.0;
        });
    const bool curvaturePointPass = std::all_of(
        resolutions.begin(), resolutions.end(), [](const PositionResolution &value) {
            return value.intrinsicCurvatureRatio <= 0.05;
        });
    bool curvatureBootstrapPass = true;
    for (std::size_t index = 0; index < resolutions.size(); ++index) {
        if (bootstrap.intrinsicPositions[index].curvatureRatio.size() < 2 ||
            metricInterval(bootstrap.intrinsicPositions[index].curvatureRatio,
                           resolutions[index].intrinsicCurvatureRatio)
                    .high95 > 0.05) {
            curvatureBootstrapPass = false;
        }
    }
    const bool bootstrapPass = conditionalConvergence >= 0.99 &&
                               (!bootstrap.hasADraws || jointConvergence >= 0.99);
    const bool preClosurePass = accountingPass && positiveSlopePass &&
                                curvaturePointPass && curvatureBootstrapPass &&
                                bootstrapPass;

    output << std::setprecision(15);
    output << "{\n"
           << "  \"raw_schema_version\": 1,\n"
           << "  \"study\": \"truth_contained_fixed_position_mono_e_energy_resolution\",\n"
           << "  \"fitted_a\": " << fittedA << ",\n"
           << "  \"selection\": {\n"
           << "    \"predicate\": \"abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV\",\n"
           << "    \"half_width_mev\": 0.001,\n"
           << "    \"immutable_and_not_threshold_scanned\": true,\n"
           << "    \"uses_simulation_truth_unavailable_in_real_data\": true\n"
           << "  },\n"
           << "  \"estimand\": \"truth-contained mono-electron MC response at fixed x, conditional on the selected optical point; never all-event, detector-Data, global, or position-interpolated energy resolution\",\n"
           << "  \"all_event_response_status\": \"physical-loss-tail diagnostic only; not accepted as the intrinsic contained resolution\",\n"
           << "  \"quantiles\": \"type-7 empirical integer-NPE quantiles; exact Gaussian-mixture CDF for fitted-a response\",\n"
           << "  \"bootstrap\": {\n"
           << "    \"method\": \"independent histogram-multinomial event bootstrap of each truth-contained sample\",\n"
           << "    \"requested_replicates\": " << bootstrap.requested << ",\n"
           << "    \"seed\": " << bootstrap.seed << ",\n"
           << "    \"conditional_successful_replicates\": "
           << bootstrap.conditionalSuccessful << ",\n"
           << "    \"conditional_convergence_fraction\": "
           << conditionalConvergence << ",\n"
           << "    \"raw_fitted_a_draws_enabled\": "
           << (bootstrap.hasADraws ? "true" : "false") << ",\n"
           << "    \"raw_fitted_a_draw_count\": " << bootstrap.aDrawCount << ",\n"
           << "    \"raw_draw_consumption\": \"each frozen draw exactly once in file order, shared across all nine samples in its replicate\",\n"
           << "    \"joint_successful_replicates\": "
           << bootstrap.jointSuccessful << ",\n"
           << "    \"joint_convergence_fraction\": ";
    if (bootstrap.hasADraws) output << jointConvergence;
    else output << "null";
    output << ",\n"
           << "    \"interval_semantics\": \"empirical propagation intervals, not coverage-calibrated confidence limits\"\n"
           << "  },\n"
           << "  \"quality_gates_before_seed_closure\": {\n"
           << "    \"pmt_vector_and_event_accounting_zero_failures\": "
           << (accountingPass ? "true" : "false") << ",\n"
           << "    \"all_samples_edep_not_above_ekin_by_more_than_1kev\": "
           << (std::all_of(samples.begin(), samples.end(),
                           [](const ContainedSample &sample) {
                               return sample.negativeDeficitBeyond1KevEntries == 0;
                           })
                   ? "true"
                   : "false")
           << ",\n"
           << "    \"all_three_local_slopes_positive\": "
           << (positiveSlopePass ? "true" : "false") << ",\n"
           << "    \"maximum_curvature_ratio\": 0.05,\n"
           << "    \"curvature_all_three_x_point_estimates_pass\": "
           << (curvaturePointPass ? "true" : "false") << ",\n"
           << "    \"curvature_all_three_x_bootstrap95_upper_bounds_pass\": "
           << (curvatureBootstrapPass ? "true" : "false") << ",\n"
           << "    \"minimum_bootstrap_convergence_fraction\": 0.99,\n"
           << "    \"bootstrap_convergence_pass\": "
           << (bootstrapPass ? "true" : "false") << ",\n"
           << "    \"containment_efficiency_threshold_applied\": false,\n"
           << "    \"pass\": " << (preClosurePass ? "true" : "false") << "\n"
           << "  },\n"
           << "  \"rows\": [\n";
    for (std::size_t index = 0; index < samples.size(); ++index) {
        const auto &sample = samples[index];
        const auto interval =
            wilson95Interval(sample.containedEntries, sample.generatedEntries);
        output << "    {\n"
               << "      \"kinetic_energy_kev\": " << sample.input.energyKev << ",\n"
               << "      \"x_mm\": " << sample.input.xMm << ",\n"
               << "      \"input_root\": \"" << jsonEscape(sample.input.rootPath)
               << "\",\n"
               << "      \"event_counts\": {\"total\": "
               << sample.generatedEntries << ", \"truth_contained\": "
               << sample.containedEntries << ", \"excluded\": "
               << sample.excludedEntries << "},\n"
               << "      \"containment_fraction\": "
               << static_cast<double>(sample.containedEntries) /
                      sample.generatedEntries
               << ",\n"
               << "      \"containment_wilson_95_interval\": ["
               << interval.first << ", " << interval.second << "],\n"
               << "      \"excluded_deficit_kev\": ";
        writeDeficit(output, sample.excludedDeficit, "      ");
        output << ",\n"
               << "      \"excluded_edep_above_ekin_by_more_than_1kev_entries\": "
               << sample.negativeDeficitBeyond1KevEntries << ",\n"
               << "      \"qa\": {\n"
               << "        \"negative_mcpecount_entries\": " << sample.qa.negativeNpe
               << ",\n"
               << "        \"malformed_pmt_vector_entries\": "
               << sample.qa.malformedVector << ",\n"
               << "        \"pmt_sum_mismatch_entries\": "
               << sample.qa.sumMismatch << ",\n"
               << "        \"unknown_pmt_id_occurrences\": " << sample.qa.unknownPmt
               << ",\n"
               << "        \"nonfinite_scint_edep_entries\": "
               << sample.nonfiniteEdepEntries << ",\n"
               << "        \"nonfinite_mcke_entries\": "
               << sample.nonfiniteMckeEntries << ",\n"
               << "        \"mcke_mismatch_vs_requested_energy_entries\": "
               << sample.mckeMismatchEntries << ",\n"
               << "        \"mcke_match_tolerance_kev\": 1e-6,\n"
               << "        \"event_accounting_pass\": "
               << (sample.eventAccountingPass ? "true" : "false") << "\n"
               << "      },\n"
               << "      \"all_event_integer_pe_physical_loss_tail_diagnostic\": ";
        writeStats(output, sample.allIntrinsic, "      ");
        output << ",\n      \"truth_contained_integer_pe\": ";
        writeStats(output, sample.containedIntrinsic, "      ");
        output << ",\n      \"truth_contained_total_with_fitted_a\": ";
        writeStats(output, sample.containedTotal, "      ");
        output << ",\n      \"excluded_integer_pe_physical_loss_tail_diagnostic\": ";
        writeNullableStats(output, sample.excludedResponseAvailable,
                           sample.excludedIntrinsic, "      ");
        output << ",\n      \"contained_vs_excluded_mean_npe\": {\n"
               << "        \"truth_contained_mean_npe\": "
               << sample.containedIntrinsic.mean << ",\n"
               << "        \"excluded_mean_npe\": ";
        if (sample.excludedResponseAvailable) output << sample.excludedIntrinsic.mean;
        else output << "null";
        output << "\n      }\n"
               << "    }" << (index + 1 == samples.size() ? "\n" : ",\n");
    }
    output << "  ],\n  \"x_dependent_truth_contained_energy_resolution\": [\n";
    for (std::size_t index = 0; index < resolutions.size(); ++index) {
        const auto &value = resolutions[index];
        const auto curvatureInterval = metricInterval(
            bootstrap.intrinsicPositions[index].curvatureRatio,
            value.intrinsicCurvatureRatio);
        output << "    {\n"
               << "      \"x_mm\": " << value.xMm << ",\n"
               << "      \"intrinsic_integer_pe\": {\n"
               << "        \"local_slope_npe_per_mev\": "
               << value.intrinsicSlopeNpePerMev << ",\n"
               << "        \"curvature_ratio\": "
               << value.intrinsicCurvatureRatio << ",\n"
               << "        \"sigma_E_over_E_rms_at_477p334kev\": "
               << value.intrinsicSigmaEOverERms << ",\n"
               << "        \"sigma_E_over_E_central68_at_477p334kev\": "
               << value.intrinsicSigmaEOverECentral68 << "\n"
               << "      },\n"
               << "      \"total_with_fitted_a\": {\n"
               << "        \"local_slope_npe_per_mev\": "
               << value.totalSlopeNpePerMev << ",\n"
               << "        \"curvature_ratio\": " << value.totalCurvatureRatio
               << ",\n"
               << "        \"sigma_E_over_E_rms_at_477p334kev\": "
               << value.totalSigmaEOverERms << ",\n"
               << "        \"sigma_E_over_E_central68_at_477p334kev\": "
               << value.totalSigmaEOverECentral68 << "\n"
               << "      },\n"
               << "      \"curvature_ratio_bootstrap_95_interval\": ["
               << curvatureInterval.low95 << ", " << curvatureInterval.high95
               << "],\n"
               << "      \"curvature_point_gate_pass\": "
               << (value.intrinsicCurvatureRatio <= 0.05 ? "true" : "false")
               << ",\n"
               << "      \"curvature_bootstrap95_upper_gate_pass\": "
               << (curvatureInterval.high95 <= 0.05 ? "true" : "false")
               << ",\n"
               << "      \"mc_stat_bootstrap_conditional_on_fitted_a\": {\n"
               << "        \"intrinsic_integer_pe\": ";
        writePositionBootstrap(output, bootstrap.intrinsicPositions[index], value, true,
                               "        ");
        output << ",\n        \"total_with_fitted_a\": ";
        writePositionBootstrap(output, bootstrap.conditionalTotalPositions[index], value,
                               false, "        ");
        output << "\n      },\n"
               << "      \"mc_and_raw_fitted_a_draws_conditional_on_selected_r_eff\": ";
        if (bootstrap.hasADraws) {
            writePositionBootstrap(output, bootstrap.jointTotalPositions[index], value,
                                   false, "      ");
        } else {
            output << "null";
        }
        output << "\n    }"
               << (index + 1 == resolutions.size() ? "\n" : ",\n");
    }
    output << "  ]\n}\n";
}

ContainedSample syntheticContainedSample(double xMm, double energyKev,
                                         double fittedA) {
    ContainedSample result;
    result.input = {energyKev, xMm, "synthetic_truth_contained.root"};
    result.generatedEntries = 1000;
    result.containedEntries = 996;
    result.excludedEntries = 4;
    result.allCounts.assign(256, 0);
    result.containedCounts.assign(256, 0);
    result.excludedCounts.assign(256, 0);
    const int mean = static_cast<int>(std::llround(0.4 * energyKev + xMm / 400.0));
    result.containedCounts[mean - 5] = 498;
    result.containedCounts[mean + 5] = 498;
    result.excludedCounts[mean - 64] = 1;
    result.excludedCounts[mean - 56] = 1;
    result.excludedCounts[mean - 48] = 1;
    result.excludedCounts[mean - 40] = 1;
    for (std::size_t index = 0; index < result.allCounts.size(); ++index) {
        result.allCounts[index] =
            result.containedCounts[index] + result.excludedCounts[index];
    }
    result.eventAccountingPass = true;
    result.excludedDeficit = calculateDeficitStats({50.0, 60.0, 70.0, 80.0});
    result.allIntrinsic = intrinsicStats(result.allCounts);
    result.allTotal = totalStats(result.allCounts, fittedA, result.allIntrinsic);
    result.containedIntrinsic = intrinsicStats(result.containedCounts);
    result.containedTotal =
        totalStats(result.containedCounts, fittedA, result.containedIntrinsic);
    result.excludedResponseAvailable = true;
    result.excludedIntrinsic = intrinsicStats(result.excludedCounts);
    result.excludedTotal =
        totalStats(result.excludedCounts, fittedA, result.excludedIntrinsic);
    Row row;
    row.input = result.input;
    row.entries = result.containedEntries;
    row.intrinsic = result.containedIntrinsic;
    row.total = result.containedTotal;
    result.bootstrapSample = {row, result.containedCounts};
    return result;
}

int containedSelfTest(const std::string &outputPath) {
    const double energyKev = 477.334;
    if (!isTruthContained(energyKev / 1000.0, energyKev) ||
        !isTruthContained(energyKev / 1000.0 + 0.000999, energyKev) ||
        isTruthContained(energyKev / 1000.0 + 0.001001, energyKev) ||
        isTruthContained(energyKev / 1000.0 - 0.001001, energyKev)) {
        std::cerr << "truth-contained predicate self-test failed\n";
        return 2;
    }
    const auto deficit = calculateDeficitStats({50.0, 60.0, 70.0, 80.0});
    if (!deficit.available || std::abs(deficit.meanKev - 65.0) > 1e-12 ||
        std::abs(deficit.q50Kev - 65.0) > 1e-12 || deficit.maximumKev != 80.0) {
        std::cerr << "excluded deficit self-test failed\n";
        return 3;
    }
    std::vector<ContainedSample> samples;
    for (const double xMm : {-400.0, 0.0, 400.0}) {
        for (const double energy : {452.334, 477.334, 502.334}) {
            samples.push_back(syntheticContainedSample(xMm, energy, 0.0));
        }
    }
    std::vector<AnalyzedSample> bootstrapSamples;
    std::vector<Row> rows;
    for (const auto &sample : samples) {
        bootstrapSamples.push_back(sample.bootstrapSample);
        rows.push_back(sample.bootstrapSample.row);
    }
    std::vector<PositionResolution> resolutions;
    for (const double xMm : {-400.0, 0.0, 400.0}) {
        resolutions.push_back(positionResolution(rows, xMm));
    }
    std::vector<double> draws(500, 0.0);
    for (std::size_t index = 0; index < draws.size(); ++index) {
        draws[index] = 0.01 * static_cast<double>(index % 16);
    }
    const auto bootstrap =
        bootstrapTruthContained(bootstrapSamples, 0.0, draws, 500, 8675309);
    if (bootstrap.conditionalSuccessful != 500 || bootstrap.jointSuccessful != 500 ||
        bootstrap.aDrawCount != 500 ||
        std::abs(resolutions[1].intrinsicSlopeNpePerMev - 400.0) > 1e-12 ||
        resolutions[1].intrinsicCurvatureRatio > 1e-12) {
        std::cerr << "truth-contained response/bootstrap self-test failed\n";
        return 4;
    }
    if (!outputPath.empty()) {
        writeContainedOutput(outputPath, 0.0, samples, resolutions, bootstrap);
    }
    std::cout << "analyze_truth_contained_energy self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--self-test") {
            return containedSelfTest("");
        }
        if (argc == 3 && std::string(argv[1]) == "--self-test-output") {
            return containedSelfTest(argv[2]);
        }
        std::string outputPath;
        std::string specsPath;
        std::string aDrawsPath;
        double fittedA = std::numeric_limits<double>::quiet_NaN();
        int bootstrapReplicates = 500;
        std::uint64_t bootstrapSeed = 26082012ULL;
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
                "usage: analyze_truth_contained_energy --output FILE --fitted-a A "
                "--specs TSV [--bootstrap-replicates N>=500] "
                "[--bootstrap-seed SEED] [--fitted-a-draws ONE_COLUMN_FILE]");
        }
        const auto specs = readSpecs(specsPath);
        std::vector<ContainedSample> samples;
        samples.reserve(specs.size());
        for (const auto &spec : specs) {
            samples.push_back(analyzeTruthContained(spec, fittedA));
        }
        std::sort(samples.begin(), samples.end(),
                  [](const ContainedSample &left, const ContainedSample &right) {
                      return std::tie(left.input.xMm, left.input.energyKev) <
                             std::tie(right.input.xMm, right.input.energyKev);
                  });
        std::vector<AnalyzedSample> bootstrapSamples;
        std::vector<Row> rows;
        for (const auto &sample : samples) {
            bootstrapSamples.push_back(sample.bootstrapSample);
            rows.push_back(sample.bootstrapSample.row);
        }
        std::vector<PositionResolution> resolutions;
        for (const double xMm : {-400.0, 0.0, 400.0}) {
            resolutions.push_back(positionResolution(rows, xMm));
        }
        const auto aDraws = readADraws(aDrawsPath);
        const auto bootstrap = bootstrapTruthContained(
            bootstrapSamples, fittedA, aDraws, bootstrapReplicates, bootstrapSeed);
        writeContainedOutput(outputPath, fittedA, samples, resolutions, bootstrap);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "analyze_truth_contained_energy: " << error.what() << '\n';
        return 1;
    }
}
