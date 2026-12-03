#define main frozen_all_event_analyzer_main_for_seed3
#include "analyze_mono_e_response.cpp"
#undef main

namespace {

constexpr double kAdjContainmentHalfWidthMev = 0.001;
constexpr int kAdjBootstrapReplicates = 10000;
constexpr double kBonferroniLower = 0.008333333333333333;
constexpr double kBonferroniUpper = 0.9916666666666667;

struct AdjudicationSpec {
    int seedIndex = 0;
    InputSpec input;
};

struct AdjudicationSample {
    AdjudicationSpec spec;
    long long generated = 0;
    long long contained = 0;
    long long excluded = 0;
    long long nonfiniteEdep = 0;
    long long nonfiniteMcke = 0;
    long long mckeMismatch = 0;
    long long negativeDeficitBeyond1Kev = 0;
    long long finiteExcludedDeficits = 0;
    QA qa;
    bool accountingPass = false;
    std::vector<long long> containedCounts;
};

struct NominalResponseSet {
    std::string label;
    double fittedA = 0.0;
    std::vector<Row> rows;
    std::array<PositionResolution, 3> positions;
    std::array<double, 3> signedCurvature{};
};

struct BootstrapSeries {
    std::array<std::vector<double>, 3> deltaSignedCurvatureSeed3MinusSeed2;
    std::array<std::vector<double>, 3> pooledAbsoluteCurvature;
    std::array<std::array<std::vector<double>, 3>, 4> rmsResolution;
    std::array<std::array<std::vector<double>, 3>, 4> central68Resolution;
};

struct BootstrapResult {
    int requested = 0;
    int successful = 0;
    std::uint64_t seed = 0;
    BootstrapSeries series;
};

struct RawAResult {
    int requested = 0;
    int successful = 0;
    std::uint64_t seed = 0;
    std::array<std::vector<double>, 3> rmsResolution;
    std::array<std::vector<double>, 3> central68Resolution;
};

std::vector<AdjudicationSpec> readAdjudicationSpecs(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open adjudication specs TSV: " + path);
    std::vector<AdjudicationSpec> result;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        if (line.empty() || line.front() == '#') continue;
        const auto fields = splitTabs(line);
        if (fields.size() != 4) {
            throw std::runtime_error("malformed adjudication specs line " +
                                     std::to_string(lineNumber));
        }
        AdjudicationSpec value;
        try {
            value.seedIndex = std::stoi(fields[0]);
            value.input.energyKev = std::stod(fields[1]);
            value.input.xMm = std::stod(fields[2]);
        } catch (const std::exception &) {
            throw std::runtime_error("non-numeric adjudication spec on line " +
                                     std::to_string(lineNumber));
        }
        value.input.rootPath = fields[3];
        if (value.seedIndex < 1 || value.seedIndex > 3 ||
            !std::isfinite(value.input.energyKev) || value.input.energyKev <= 0.0 ||
            !std::isfinite(value.input.xMm) || value.input.rootPath.empty()) {
            throw std::runtime_error("invalid adjudication spec on line " +
                                     std::to_string(lineNumber));
        }
        result.push_back(std::move(value));
    }
    if (result.size() != 27) {
        throw std::runtime_error("adjudication specs must contain exactly 27 ROOT files");
    }
    std::sort(result.begin(), result.end(),
              [](const AdjudicationSpec &left, const AdjudicationSpec &right) {
                  return std::tie(left.seedIndex, left.input.xMm,
                                  left.input.energyKev) <
                         std::tie(right.seedIndex, right.input.xMm,
                                  right.input.energyKev);
              });
    const std::array<double, 3> positions = {-400.0, 0.0, 400.0};
    const std::array<double, 3> energies = {452.334, 477.334, 502.334};
    std::size_t index = 0;
    for (int seed = 1; seed <= 3; ++seed) {
        for (const double x : positions) {
            for (const double energy : energies) {
                const auto &value = result.at(index++);
                if (value.seedIndex != seed ||
                    std::abs(value.input.xMm - x) > 1e-9 ||
                    std::abs(value.input.energyKev - energy) > 1e-9) {
                    throw std::runtime_error("adjudication specs coordinate set mismatch");
                }
            }
        }
    }
    return result;
}

bool adjudicationContained(double scintEdepMev, double kineticEnergyKev) {
    return std::isfinite(scintEdepMev) &&
           std::abs(scintEdepMev - kineticEnergyKev / 1000.0) <=
               kAdjContainmentHalfWidthMev;
}

void adjudicationIncrement(std::vector<long long> &counts, int npe) {
    if (npe < 0) return;
    if (static_cast<std::size_t>(npe) >= counts.size()) {
        counts.resize(static_cast<std::size_t>(npe) + 1, 0);
    }
    ++counts[static_cast<std::size_t>(npe)];
}

AdjudicationSample analyzeAdjudicationSample(const AdjudicationSpec &spec) {
    std::unique_ptr<TFile> file(TFile::Open(spec.input.rootPath.c_str(), "READ"));
    if (!file || file->IsZombie()) {
        throw std::runtime_error("cannot open " + spec.input.rootPath);
    }
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + spec.input.rootPath);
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
                                     spec.input.rootPath);
        }
        tree->SetBranchStatus(name, 1);
    }
    tree->SetBranchAddress("mcpecount", &totalNpe);
    tree->SetBranchAddress("mcPMTID", &ids);
    tree->SetBranchAddress("mcPMTNPE", &npes);
    tree->SetBranchAddress("mcke", &mcke);
    tree->SetBranchAddress("scintEdep", &scintEdep);

    AdjudicationSample result;
    result.spec = spec;
    result.generated = tree->GetEntries();
    if (result.generated <= 0) throw std::runtime_error("empty adjudication ROOT tree");
    result.containedCounts.assign(1, 0);
    for (long long entry = 0; entry < result.generated; ++entry) {
        tree->GetEntry(entry);
        const bool finiteEdep = std::isfinite(scintEdep);
        const bool contained = adjudicationContained(scintEdep, spec.input.energyKev);
        if (contained) ++result.contained;
        else ++result.excluded;
        if (!finiteEdep) ++result.nonfiniteEdep;
        if (!std::isfinite(mcke)) ++result.nonfiniteMcke;
        else if (std::abs(1000.0 * mcke - spec.input.energyKev) > 1e-6) {
            ++result.mckeMismatch;
        }
        if (totalNpe < 0) {
            ++result.qa.negativeNpe;
        } else if (contained) {
            adjudicationIncrement(result.containedCounts, totalNpe);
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
            ++result.finiteExcludedDeficits;
            const double deficitKev = spec.input.energyKev - 1000.0 * scintEdep;
            if (deficitKev < -1.0) ++result.negativeDeficitBeyond1Kev;
        }
    }
    result.accountingPass =
        result.contained + result.excluded == result.generated &&
        totalCount(result.containedCounts) == result.contained &&
        result.finiteExcludedDeficits == result.excluded &&
        result.nonfiniteEdep == 0 &&
        result.nonfiniteMcke == 0 && result.mckeMismatch == 0 &&
        result.qa.negativeNpe == 0 && result.qa.malformedVector == 0 &&
        result.qa.sumMismatch == 0 && result.qa.unknownPmt == 0 &&
        result.negativeDeficitBeyond1Kev == 0;
    if (totalCount(result.containedCounts) <= 0) {
        throw std::runtime_error("empty truth-contained adjudication histogram");
    }
    return result;
}

std::vector<long long> addCounts(const std::vector<long long> &left,
                                 const std::vector<long long> &right) {
    std::vector<long long> result(std::max(left.size(), right.size()), 0);
    for (std::size_t index = 0; index < left.size(); ++index) result[index] += left[index];
    for (std::size_t index = 0; index < right.size(); ++index) result[index] += right[index];
    return result;
}

Row rowFromCounts(const InputSpec &input, const std::vector<long long> &counts,
                  double fittedA) {
    Row row;
    row.input = input;
    row.entries = totalCount(counts);
    row.intrinsic = intrinsicStats(counts);
    row.total = totalStats(counts, fittedA, row.intrinsic, false);
    return row;
}

double signedCurvature(const std::vector<Row> &rows, double xMm) {
    const Row &low = findRow(rows, xMm, 452.334);
    const Row &center = findRow(rows, xMm, 477.334);
    const Row &high = findRow(rows, xMm, 502.334);
    const double denominator = high.intrinsic.mean - low.intrinsic.mean;
    if (!(denominator > 0.0)) {
        throw std::runtime_error("signed curvature requires positive response slope");
    }
    return (high.intrinsic.mean - 2.0 * center.intrinsic.mean +
            low.intrinsic.mean) /
           denominator;
}

NominalResponseSet responseSet(const std::string &label,
                               const std::vector<InputSpec> &inputs,
                               const std::vector<std::vector<long long>> &counts,
                               double fittedA) {
    if (inputs.size() != 9 || counts.size() != 9) {
        throw std::runtime_error("response set requires exactly nine samples");
    }
    NominalResponseSet result;
    result.label = label;
    result.fittedA = fittedA;
    for (std::size_t index = 0; index < inputs.size(); ++index) {
        result.rows.push_back(rowFromCounts(inputs[index], counts[index], fittedA));
    }
    const std::array<double, 3> positions = {-400.0, 0.0, 400.0};
    for (std::size_t index = 0; index < positions.size(); ++index) {
        result.positions[index] = positionResolution(result.rows, positions[index]);
        result.signedCurvature[index] = signedCurvature(result.rows, positions[index]);
    }
    return result;
}

std::vector<InputSpec> seedInputs(const std::vector<AdjudicationSample> &samples,
                                  int seedIndex) {
    std::vector<InputSpec> result;
    for (const auto &sample : samples) {
        if (sample.spec.seedIndex == seedIndex) result.push_back(sample.spec.input);
    }
    if (result.size() != 9) throw std::runtime_error("missing seed input set");
    return result;
}

std::vector<std::vector<long long>> seedCounts(
    const std::vector<AdjudicationSample> &samples, int seedIndex) {
    std::vector<std::vector<long long>> result;
    for (const auto &sample : samples) {
        if (sample.spec.seedIndex == seedIndex) result.push_back(sample.containedCounts);
    }
    if (result.size() != 9) throw std::runtime_error("missing seed count set");
    return result;
}

void writeBootstrapHeader(std::ostream &output) {
    output << "replicate\tok";
    for (const double x : {-400.0, 0.0, 400.0}) {
        const std::string tag = x < 0 ? "m400" : (x > 0 ? "p400" : "0");
        output << "\tdelta_signed_c_" << tag << "\tpool_abs_c_" << tag;
        for (const char *set : {"seed1", "seed2", "seed3", "pool"}) {
            output << "\t" << set << "_rms_" << tag << "\t" << set
                   << "_c68_" << tag;
        }
    }
    output << '\n';
}

BootstrapResult runAdjudicationBootstrap(
    const std::vector<InputSpec> &inputs,
    const std::array<std::vector<std::vector<long long>>, 3> &original,
    int requested, std::uint64_t seed, const std::string &rawPath) {
    if (requested != kAdjBootstrapReplicates) {
        throw std::runtime_error("adjudication bootstrap requires exactly 10000 draws");
    }
    std::ofstream raw(rawPath);
    if (!raw) throw std::runtime_error("cannot create adjudication raw TSV");
    raw << std::setprecision(17);
    writeBootstrapHeader(raw);
    BootstrapResult result;
    result.requested = requested;
    result.seed = seed;
    std::mt19937_64 generator(seed);
    for (int replicate = 0; replicate < requested; ++replicate) {
        std::array<std::vector<std::vector<long long>>, 3> sampled;
        for (std::size_t seedIndex = 0; seedIndex < 3; ++seedIndex) {
            for (const auto &counts : original[seedIndex]) {
                sampled[seedIndex].push_back(multinomialResample(counts, generator));
            }
        }
        std::vector<std::vector<long long>> pool;
        for (std::size_t index = 0; index < 9; ++index) {
            pool.push_back(addCounts(sampled[1][index], sampled[2][index]));
        }
        raw << replicate;
        try {
            std::array<NominalResponseSet, 4> sets = {
                responseSet("seed1", inputs, sampled[0], 0.0),
                responseSet("seed2", inputs, sampled[1], 0.0),
                responseSet("seed3", inputs, sampled[2], 0.0),
                responseSet("pool", inputs, pool, 0.0),
            };
            raw << "\t1";
            for (std::size_t position = 0; position < 3; ++position) {
                const double delta = sets[2].signedCurvature[position] -
                                     sets[1].signedCurvature[position];
                const double poolAbs = std::abs(sets[3].signedCurvature[position]);
                result.series.deltaSignedCurvatureSeed3MinusSeed2[position].push_back(
                    delta);
                result.series.pooledAbsoluteCurvature[position].push_back(poolAbs);
                raw << '\t' << delta << '\t' << poolAbs;
                for (std::size_t set = 0; set < sets.size(); ++set) {
                    const auto &value = sets[set].positions[position];
                    result.series.rmsResolution[set][position].push_back(
                        value.intrinsicSigmaEOverERms);
                    result.series.central68Resolution[set][position].push_back(
                        value.intrinsicSigmaEOverECentral68);
                    raw << '\t' << value.intrinsicSigmaEOverERms << '\t'
                        << value.intrinsicSigmaEOverECentral68;
                }
            }
            ++result.successful;
        } catch (const std::runtime_error &) {
            raw << "\t0";
            for (int column = 0; column < 30; ++column) raw << "\tnan";
        }
        raw << '\n';
    }
    return result;
}

RawAResult runRawAPropagation(
    const std::vector<InputSpec> &inputs,
    const std::vector<std::vector<long long>> &seed2,
    const std::vector<std::vector<long long>> &seed3,
    const std::vector<double> &aDraws, std::uint64_t seed,
    const std::string &rawPath) {
    if (aDraws.size() != 500) {
        throw std::runtime_error("raw-a propagation requires exactly 500 frozen draws");
    }
    std::ofstream raw(rawPath);
    if (!raw) throw std::runtime_error("cannot create pooled raw-a TSV");
    raw << std::setprecision(17)
        << "replicate\ta\tok\tpool_rms_m400\tpool_c68_m400\tpool_rms_0"
           "\tpool_c68_0\tpool_rms_p400\tpool_c68_p400\n";
    RawAResult result;
    result.requested = static_cast<int>(aDraws.size());
    result.seed = seed;
    std::mt19937_64 generator(seed);
    for (std::size_t replicate = 0; replicate < aDraws.size(); ++replicate) {
        std::vector<std::vector<long long>> pool;
        for (std::size_t index = 0; index < 9; ++index) {
            const auto left = multinomialResample(seed2[index], generator);
            const auto right = multinomialResample(seed3[index], generator);
            pool.push_back(addCounts(left, right));
        }
        raw << replicate << '\t' << aDraws[replicate];
        try {
            const auto response = responseSet("pool_raw_a", inputs, pool,
                                              aDraws[replicate]);
            raw << "\t1";
            for (std::size_t position = 0; position < 3; ++position) {
                const auto &value = response.positions[position];
                result.rmsResolution[position].push_back(value.totalSigmaEOverERms);
                result.central68Resolution[position].push_back(
                    value.totalSigmaEOverECentral68);
                raw << '\t' << value.totalSigmaEOverERms << '\t'
                    << value.totalSigmaEOverECentral68;
            }
            ++result.successful;
        } catch (const std::runtime_error &) {
            raw << "\t0\tnan\tnan\tnan\tnan\tnan\tnan";
        }
        raw << '\n';
    }
    return result;
}

double standardError(const std::vector<double> &values) {
    if (values.size() < 2) throw std::runtime_error("too few bootstrap values");
    const long double mean =
        std::accumulate(values.begin(), values.end(), 0.0L) / values.size();
    long double squares = 0.0L;
    for (const double value : values) {
        const long double offset = value - mean;
        squares += offset * offset;
    }
    return std::sqrt(static_cast<double>(squares / (values.size() - 1)));
}

void writeResponseSet(std::ostream &output, const NominalResponseSet &set,
                      const std::string &indent) {
    output << "{\n" << indent << "  \"fitted_a\": " << set.fittedA << ",\n"
           << indent << "  \"positions\": [\n";
    const std::array<double, 3> xValues = {-400.0, 0.0, 400.0};
    for (std::size_t index = 0; index < 3; ++index) {
        const auto &value = set.positions[index];
        output << indent << "    {\"x_mm\": " << xValues[index]
               << ", \"signed_curvature\": " << set.signedCurvature[index]
               << ", \"absolute_curvature\": "
               << std::abs(set.signedCurvature[index])
               << ", \"local_slope_npe_per_mev\": "
               << value.intrinsicSlopeNpePerMev
               << ", \"sigma_E_over_E_rms\": "
               << (set.fittedA == 0.0 ? value.intrinsicSigmaEOverERms
                                      : value.totalSigmaEOverERms)
               << ", \"sigma_E_over_E_central68\": "
               << (set.fittedA == 0.0 ? value.intrinsicSigmaEOverECentral68
                                      : value.totalSigmaEOverECentral68)
               << "}" << (index == 2 ? "\n" : ",\n");
    }
    output << indent << "  ]\n" << indent << "}";
}

void writeAdjudicationOutput(
    const std::string &path, const std::vector<AdjudicationSample> &samples,
    const std::array<NominalResponseSet, 4> &nominal,
    const NominalResponseSet &poolA011, const BootstrapResult &bootstrap,
    const RawAResult &rawA) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create adjudication JSON");
    output << std::setprecision(17)
           << "{\n"
           << "  \"raw_schema_version\": 1,\n"
           << "  \"study\": \"prospective_seed3_truth_contained_adjudication_backend\",\n"
           << "  \"selection_predicate\": \"abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV\",\n"
           << "  \"signed_curvature_definition\": \"(mu_high-2*mu_center+mu_low)/(mu_high-mu_low), with required positive denominator\",\n"
           << "  \"quantiles\": \"type-7\",\n"
           << "  \"sample_counts\": [\n";
    for (std::size_t index = 0; index < samples.size(); ++index) {
        const auto &sample = samples[index];
        output << "    {\"seed_index\": " << sample.spec.seedIndex
               << ", \"x_mm\": " << sample.spec.input.xMm
               << ", \"kinetic_energy_kev\": " << sample.spec.input.energyKev
               << ", \"input_root\": \"" << jsonEscape(sample.spec.input.rootPath)
               << "\", \"total\": " << sample.generated
               << ", \"contained\": " << sample.contained
               << ", \"excluded\": " << sample.excluded
               << ", \"contained_histogram_entries\": "
               << totalCount(sample.containedCounts)
               << ", \"finite_excluded_deficit_entries\": "
               << sample.finiteExcludedDeficits
               << ", \"nonfinite_scint_edep_entries\": "
               << sample.nonfiniteEdep
               << ", \"nonfinite_mcke_entries\": " << sample.nonfiniteMcke
               << ", \"mcke_mismatch_entries\": " << sample.mckeMismatch
               << ", \"negative_mcpecount_entries\": "
               << sample.qa.negativeNpe
               << ", \"malformed_pmt_vector_entries\": "
               << sample.qa.malformedVector
               << ", \"pmt_sum_mismatch_entries\": "
               << sample.qa.sumMismatch
               << ", \"unknown_pmt_id_occurrences\": "
               << sample.qa.unknownPmt
               << ", \"excluded_edep_above_ekin_by_more_than_1kev_entries\": "
               << sample.negativeDeficitBeyond1Kev
               << ", \"accounting_and_event_integrity_pass\": "
               << (sample.accountingPass ? "true" : "false") << "}"
               << (index + 1 == samples.size() ? "\n" : ",\n");
    }
    output << "  ],\n  \"nominal_response_sets\": {\n";
    for (std::size_t index = 0; index < nominal.size(); ++index) {
        output << "    \"" << nominal[index].label << "\": ";
        writeResponseSet(output, nominal[index], "    ");
        output << ",\n";
    }
    output << "    \"pool_fixed_a_0p11_sensitivity\": ";
    writeResponseSet(output, poolA011, "    ");
    output << "\n  },\n"
           << "  \"bootstrap\": {\n"
           << "    \"requested\": " << bootstrap.requested << ",\n"
           << "    \"successful\": " << bootstrap.successful << ",\n"
           << "    \"convergence_fraction\": "
           << static_cast<double>(bootstrap.successful) / bootstrap.requested << ",\n"
           << "    \"seed\": " << bootstrap.seed << ",\n"
           << "    \"bonferroni_three_position_quantiles\": ["
           << kBonferroniLower << ", " << kBonferroniUpper << "],\n"
           << "    \"positions\": [\n";
    const std::array<double, 3> xValues = {-400.0, 0.0, 400.0};
    for (std::size_t position = 0; position < 3; ++position) {
        output << "      {\n"
               << "        \"x_mm\": " << xValues[position] << ",\n"
               << "        \"seed3_minus_seed2_signed_curvature_interval\": ["
               << sampleQuantile(
                      bootstrap.series.deltaSignedCurvatureSeed3MinusSeed2[position],
                      kBonferroniLower)
               << ", "
               << sampleQuantile(
                      bootstrap.series.deltaSignedCurvatureSeed3MinusSeed2[position],
                      kBonferroniUpper)
               << "],\n"
               << "        \"pooled_absolute_curvature_q0p991667\": "
               << sampleQuantile(bootstrap.series.pooledAbsoluteCurvature[position],
                                 kBonferroniUpper)
               << ",\n"
               << "        \"resolution_bootstrap_standard_errors\": {\n";
        for (std::size_t set = 0; set < nominal.size(); ++set) {
            output << "          \"" << nominal[set].label << "\": {"
                   << "\"rms\": "
                   << standardError(bootstrap.series.rmsResolution[set][position])
                   << ", \"central68\": "
                   << standardError(
                          bootstrap.series.central68Resolution[set][position])
                   << "}" << (set + 1 == nominal.size() ? "\n" : ",\n");
        }
        output << "        }\n      }" << (position == 2 ? "\n" : ",\n");
    }
    output << "    ]\n  },\n"
           << "  \"raw_a_pooled_validation\": {\n"
           << "    \"requested\": " << rawA.requested << ",\n"
           << "    \"successful\": " << rawA.successful << ",\n"
           << "    \"seed\": " << rawA.seed << ",\n"
           << "    \"interval_semantics\": \"empirical propagation, not coverage\",\n"
           << "    \"positions\": [\n";
    for (std::size_t position = 0; position < 3; ++position) {
        const auto rms = metricInterval(rawA.rmsResolution[position],
                                        nominal[3].positions[position]
                                            .intrinsicSigmaEOverERms);
        const auto c68 = metricInterval(rawA.central68Resolution[position],
                                        nominal[3].positions[position]
                                            .intrinsicSigmaEOverECentral68);
        output << "      {\"x_mm\": " << xValues[position]
               << ", \"rms_central95\": [" << rms.low95 << ", " << rms.high95
               << "], \"central68_central95\": [" << c68.low95 << ", "
               << c68.high95 << "]}"
               << (position == 2 ? "\n" : ",\n");
    }
    output << "    ]\n  },\n"
           << "  \"pool_count_contract\": {\"seed2_and_seed3_equal_generated_statistics\": true, \"pooled_histograms_are_exact_binwise_sums\": true}\n"
           << "}\n";
}

AdjudicationSample syntheticAdjudicationSample(int seedIndex, double x,
                                                double energy) {
    AdjudicationSample sample;
    sample.spec.seedIndex = seedIndex;
    sample.spec.input = {energy, x, "synthetic_seed.root"};
    sample.generated = 100000;
    sample.contained = 99600;
    sample.excluded = 400;
    sample.finiteExcludedDeficits = 400;
    sample.accountingPass = true;
    sample.containedCounts.assign(256, 0);
    const int mean = static_cast<int>(std::llround(0.4 * energy + x / 400.0));
    sample.containedCounts[mean - 5] = 49800;
    sample.containedCounts[mean + 5] = 49800;
    return sample;
}

int adjudicationSelfTest(const std::string &outputPath, const std::string &rawPath,
                         const std::string &rawAPath) {
    if (!adjudicationContained(0.477334, 477.334) ||
        !adjudicationContained(0.478333, 477.334) ||
        adjudicationContained(0.478335, 477.334)) {
        std::cerr << "adjudication selection self-test failed\n";
        return 2;
    }
    std::vector<AdjudicationSample> samples;
    for (int seed = 1; seed <= 3; ++seed) {
        for (const double x : {-400.0, 0.0, 400.0}) {
            for (const double energy : {452.334, 477.334, 502.334}) {
                samples.push_back(syntheticAdjudicationSample(seed, x, energy));
            }
        }
    }
    const auto inputs = seedInputs(samples, 1);
    std::array<std::vector<std::vector<long long>>, 3> counts = {
        seedCounts(samples, 1), seedCounts(samples, 2), seedCounts(samples, 3)};
    std::vector<std::vector<long long>> pool;
    for (std::size_t index = 0; index < 9; ++index) {
        pool.push_back(addCounts(counts[1][index], counts[2][index]));
    }
    std::array<NominalResponseSet, 4> nominal = {
        responseSet("seed1", inputs, counts[0], 0.0),
        responseSet("seed2", inputs, counts[1], 0.0),
        responseSet("seed3", inputs, counts[2], 0.0),
        responseSet("seed2_seed3_pool", inputs, pool, 0.0),
    };
    const auto a011 = responseSet("pool_fixed_a_0p11", inputs, pool, 0.11);
    const auto bootstrap = runAdjudicationBootstrap(
        inputs, counts, kAdjBootstrapReplicates, 33082001, rawPath);
    std::vector<double> aDraws(500, 0.0);
    for (std::size_t index = 0; index < aDraws.size(); ++index) {
        aDraws[index] = 0.01 * static_cast<double>(index % 16);
    }
    const auto rawA = runRawAPropagation(inputs, counts[1], counts[2], aDraws,
                                         33082002, rawAPath);
    if (bootstrap.successful < 9990 || rawA.successful != 500) {
        std::cerr << "adjudication bootstrap convergence self-test failed\n";
        return 3;
    }
    for (std::size_t position = 0; position < 3; ++position) {
        const double low = sampleQuantile(
            bootstrap.series.deltaSignedCurvatureSeed3MinusSeed2[position],
            kBonferroniLower);
        const double high = sampleQuantile(
            bootstrap.series.deltaSignedCurvatureSeed3MinusSeed2[position],
            kBonferroniUpper);
        if (low > 0.0 || high < 0.0 ||
            sampleQuantile(bootstrap.series.pooledAbsoluteCurvature[position],
                           kBonferroniUpper) > 0.05) {
            std::cerr << "adjudication multiplicity self-test failed\n";
            return 4;
        }
    }
    if (!outputPath.empty()) {
        writeAdjudicationOutput(outputPath, samples, nominal, a011, bootstrap, rawA);
    }
    std::cout << "adjudicate_truth_contained_seed3 self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 5 && std::string(argv[1]) == "--self-test-output") {
            return adjudicationSelfTest(argv[2], argv[3], argv[4]);
        }
        std::string specsPath;
        std::string outputPath;
        std::string rawPath;
        std::string rawAPath;
        std::string aDrawsPath;
        int bootstrapReplicates = kAdjBootstrapReplicates;
        std::uint64_t bootstrapSeed = 33082001;
        std::uint64_t rawASeed = 33082002;
        for (int index = 1; index < argc; ++index) {
            const std::string argument = argv[index];
            if (argument == "--specs" && index + 1 < argc) specsPath = argv[++index];
            else if (argument == "--output" && index + 1 < argc) outputPath = argv[++index];
            else if (argument == "--raw-bootstrap" && index + 1 < argc) rawPath = argv[++index];
            else if (argument == "--raw-a" && index + 1 < argc) rawAPath = argv[++index];
            else if (argument == "--a-draws" && index + 1 < argc) aDrawsPath = argv[++index];
            else if (argument == "--bootstrap-replicates" && index + 1 < argc) {
                bootstrapReplicates = std::stoi(argv[++index]);
            } else if (argument == "--bootstrap-seed" && index + 1 < argc) {
                bootstrapSeed = std::stoull(argv[++index]);
            } else if (argument == "--raw-a-seed" && index + 1 < argc) {
                rawASeed = std::stoull(argv[++index]);
            } else {
                throw std::runtime_error("unknown or incomplete argument: " + argument);
            }
        }
        if (specsPath.empty() || outputPath.empty() || rawPath.empty() ||
            rawAPath.empty() || aDrawsPath.empty() ||
            bootstrapReplicates != kAdjBootstrapReplicates) {
            throw std::runtime_error(
                "usage: adjudicate_truth_contained_seed3 --specs TSV --output JSON "
                "--raw-bootstrap TSV --raw-a TSV --a-draws FILE "
                "--bootstrap-replicates 10000 [--bootstrap-seed N] [--raw-a-seed N]");
        }
        const auto specs = readAdjudicationSpecs(specsPath);
        std::vector<AdjudicationSample> samples;
        samples.reserve(specs.size());
        for (const auto &spec : specs) samples.push_back(analyzeAdjudicationSample(spec));
        const auto inputs = seedInputs(samples, 1);
        std::array<std::vector<std::vector<long long>>, 3> counts = {
            seedCounts(samples, 1), seedCounts(samples, 2), seedCounts(samples, 3)};
        std::vector<std::vector<long long>> pool;
        for (std::size_t index = 0; index < 9; ++index) {
            pool.push_back(addCounts(counts[1][index], counts[2][index]));
        }
        std::array<NominalResponseSet, 4> nominal = {
            responseSet("seed1", inputs, counts[0], 0.0),
            responseSet("seed2", inputs, counts[1], 0.0),
            responseSet("seed3", inputs, counts[2], 0.0),
            responseSet("seed2_seed3_pool", inputs, pool, 0.0),
        };
        const auto poolA011 =
            responseSet("pool_fixed_a_0p11", inputs, pool, 0.11);
        const auto bootstrap = runAdjudicationBootstrap(
            inputs, counts, bootstrapReplicates, bootstrapSeed, rawPath);
        const auto aDraws = readADraws(aDrawsPath);
        if (aDraws.size() != 500) {
            throw std::runtime_error("production fitted-a input must have exactly 500 draws");
        }
        const auto rawA = runRawAPropagation(inputs, counts[1], counts[2], aDraws,
                                             rawASeed, rawAPath);
        writeAdjudicationOutput(outputPath, samples, nominal, poolA011, bootstrap, rawA);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "adjudicate_truth_contained_seed3: " << error.what() << '\n';
        return 1;
    }
}
