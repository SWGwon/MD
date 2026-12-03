#define main frozen_mono_e_response_main
#include "analyze_mono_e_response.cpp"
#undef main

// Fast, isolated single-seed pilot at fixed Lscale=1, R_eff=.57, GM1, a=0.
// The included frozen source supplies the already validated integer-PE
// population moments, type-7 quantiles, and multinomial resampling primitive.
// This file deliberately does not implement pooling, cross-seed closure,
// raw-a propagation, or any detector-Data inference.

namespace {

constexpr int kApproxBootstrap = 1000;
constexpr std::uint64_t kApproxBootstrapSeed = 2026082501ULL;
constexpr double kApproxContainmentHalfWidthMev = 0.001;
constexpr long long kApproxExpectedEvents = 5000;
constexpr long long kApproxMinimumContained = 1000;
constexpr std::array<double, 4> kApproxNominalKev = {
    1000.0, 2000.0, 4000.0, 8000.0};

struct ApproxSpec {
    double nominalKev = 0.0;
    std::string role;
    InputSpec input;
    long long expectedEntries = 0;
};

struct ApproxMetric {
    double slopeNpePerMev = 0.0;
    double signedCurvatureRatio = 0.0;
    double sigmaEOverERms = 0.0;
    double sigmaEOverECentral68 = 0.0;
};

struct ApproxDeficitStats {
    bool available = false;
    double meanKev = 0.0;
    double minimumKev = 0.0;
    double q50Kev = 0.0;
    double q90Kev = 0.0;
    double q99Kev = 0.0;
    double maximumKev = 0.0;
};

struct ApproxSample {
    InputSpec input;
    long long generatedEntries = 0;
    long long containedEntries = 0;
    long long excludedEntries = 0;
    long long nonfiniteEdepEntries = 0;
    long long nonfiniteMckeEntries = 0;
    long long mckeMismatchEntries = 0;
    long long deficitBelowMinus1KevEntries = 0;
    QA qa;
    bool eventAccountingPass = false;
    std::vector<long long> allCounts;
    std::vector<long long> containedCounts;
    std::vector<long long> excludedCounts;
    ApproxDeficitStats excludedDeficit;
    ResponseStats allIntrinsic;
    ResponseStats containedIntrinsic;
    bool excludedResponseAvailable = false;
    ResponseStats excludedIntrinsic;
};

bool approxTruthContained(double scintEdepMev, double kineticEnergyKev) {
    return std::isfinite(scintEdepMev) &&
           std::abs(scintEdepMev - kineticEnergyKev / 1000.0) <=
               kApproxContainmentHalfWidthMev;
}

void incrementApproxCount(std::vector<long long> &counts, int npe) {
    if (npe < 0) return;
    if (static_cast<std::size_t>(npe) >= counts.size()) {
        counts.resize(static_cast<std::size_t>(npe) + 1, 0);
    }
    ++counts[static_cast<std::size_t>(npe)];
}

ApproxDeficitStats approxDeficitStats(std::vector<double> values) {
    ApproxDeficitStats result;
    if (values.empty()) return result;
    for (const double value : values) {
        if (!std::isfinite(value)) {
            throw std::runtime_error("non-finite excluded-event deficit");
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

ApproxSample analyzeApproxSample(const ApproxSpec &spec) {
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

    ApproxSample result;
    result.input = spec.input;
    result.generatedEntries = tree->GetEntries();
    if (result.generatedEntries != spec.expectedEntries) {
        throw std::runtime_error("ROOT entry count differs from exact pilot contract");
    }
    result.allCounts.assign(1, 0);
    result.containedCounts.assign(1, 0);
    result.excludedCounts.assign(1, 0);
    std::vector<double> deficits;
    for (long long entry = 0; entry < result.generatedEntries; ++entry) {
        tree->GetEntry(entry);
        const bool finiteEdep = std::isfinite(scintEdep);
        const bool contained = approxTruthContained(scintEdep, spec.input.energyKev);
        if (contained) ++result.containedEntries;
        else ++result.excludedEntries;
        if (!finiteEdep) ++result.nonfiniteEdepEntries;
        if (!std::isfinite(mcke)) ++result.nonfiniteMckeEntries;
        else if (std::abs(1000.0 * mcke - spec.input.energyKev) > 1e-6) {
            ++result.mckeMismatchEntries;
        }

        if (totalNpe < 0) {
            ++result.qa.negativeNpe;
        } else {
            incrementApproxCount(result.allCounts, totalNpe);
            incrementApproxCount(
                contained ? result.containedCounts : result.excludedCounts, totalNpe);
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
            const double deficit = spec.input.energyKev - 1000.0 * scintEdep;
            deficits.push_back(deficit);
            if (deficit < -1.0) ++result.deficitBelowMinus1KevEntries;
        }
    }

    result.eventAccountingPass =
        result.containedEntries + result.excludedEntries == result.generatedEntries &&
        totalCount(result.allCounts) == result.generatedEntries &&
        totalCount(result.containedCounts) == result.containedEntries &&
        totalCount(result.excludedCounts) == result.excludedEntries &&
        static_cast<long long>(deficits.size()) == result.excludedEntries;
    if (result.containedEntries < kApproxMinimumContained) {
        throw std::runtime_error("truth-contained sample has fewer than 1000 events");
    }
    result.excludedDeficit = approxDeficitStats(deficits);
    result.allIntrinsic = intrinsicStats(result.allCounts);
    result.containedIntrinsic = intrinsicStats(result.containedCounts);
    if (result.excludedEntries > 0) {
        result.excludedResponseAvailable = true;
        result.excludedIntrinsic = intrinsicStats(result.excludedCounts);
    }
    return result;
}

double strictApproxDouble(const std::string &text, const std::string &field) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("invalid numeric " + field);
    }
    return value;
}

long long strictApproxInteger(const std::string &text, const std::string &field) {
    std::size_t used = 0;
    const long long value = std::stoll(text, &used);
    if (used != text.size()) throw std::runtime_error("invalid integer " + field);
    return value;
}

std::vector<ApproxSpec> readApproxSpecs(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open approximate specs: " + path);
    std::vector<ApproxSpec> result;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        if (line.empty() || line.front() == '#') continue;
        const auto fields = splitTabs(line);
        if (fields.size() != 5) {
            throw std::runtime_error("approximate specs require five fields at line " +
                                     std::to_string(lineNumber));
        }
        ApproxSpec spec;
        spec.nominalKev = strictApproxDouble(fields[0], "nominal energy");
        spec.role = fields[1];
        spec.input.energyKev = strictApproxDouble(fields[2], "kinetic energy");
        spec.input.xMm = 0.0;
        spec.input.rootPath = fields[3];
        spec.expectedEntries = strictApproxInteger(fields[4], "expected entries");
        result.push_back(spec);
    }
    if (result.size() != 12) {
        throw std::runtime_error("approximate specs must contain exactly 12 rows");
    }
    const std::array<double, 3> factors = {0.95, 1.0, 1.05};
    const std::array<std::string, 3> roles = {"low", "center", "high"};
    for (std::size_t index = 0; index < result.size(); ++index) {
        const std::size_t energy = index / 3;
        const std::size_t role = index % 3;
        const auto &row = result[index];
        if (row.nominalKev != kApproxNominalKev[energy] ||
            row.role != roles[role] ||
            row.input.energyKev != row.nominalKev * factors[role] ||
            row.input.rootPath.empty() || row.expectedEntries != kApproxExpectedEvents) {
            throw std::runtime_error("approximate spec order/contract mismatch at row " +
                                     std::to_string(index));
        }
    }
    return result;
}

ApproxMetric calculateApproxMetric(
    const std::array<std::vector<long long>, 3> &counts, double nominalKev) {
    std::array<ResponseStats, 3> stats;
    for (std::size_t index = 0; index < 3; ++index) {
        stats[index] = intrinsicStats(counts[index]);
    }
    const double responseSpan = stats[2].mean - stats[0].mean;
    const double spanMev = 0.1 * nominalKev / 1000.0;
    const double nominalMev = nominalKev / 1000.0;
    ApproxMetric result;
    result.slopeNpePerMev = responseSpan / spanMev;
    if (!(responseSpan > 0.0) || !(result.slopeNpePerMev > 0.0)) {
        throw std::runtime_error("non-positive approximate response slope");
    }
    result.signedCurvatureRatio =
        (stats[2].mean - 2.0 * stats[1].mean + stats[0].mean) / responseSpan;
    result.sigmaEOverERms =
        stats[1].rms / (nominalMev * result.slopeNpePerMev);
    result.sigmaEOverECentral68 =
        stats[1].central68HalfWidth / (nominalMev * result.slopeNpePerMev);
    if (!std::isfinite(result.signedCurvatureRatio) ||
        !std::isfinite(result.sigmaEOverERms) ||
        !std::isfinite(result.sigmaEOverECentral68) ||
        result.sigmaEOverERms < 0.0 || result.sigmaEOverECentral68 < 0.0) {
        throw std::runtime_error("invalid approximate response metric");
    }
    return result;
}

ApproxMetric metricFromCounts(const std::vector<std::vector<long long>> &counts,
                              std::size_t energyIndex) {
    std::array<std::vector<long long>, 3> triple;
    for (std::size_t role = 0; role < 3; ++role) {
        triple[role] = counts[energyIndex * 3 + role];
    }
    return calculateApproxMetric(triple, kApproxNominalKev[energyIndex]);
}

void writeApproxMetricRow(std::ostream &output, const std::string &kind,
                          int replicate, std::size_t energy,
                          const ApproxMetric &metric) {
    output << kind << '\t' << replicate << '\t'
           << kApproxNominalKev[energy] / 1000.0 << '\t'
           << metric.slopeNpePerMev << '\t' << metric.signedCurvatureRatio << '\t'
           << metric.sigmaEOverERms << '\t'
           << metric.sigmaEOverECentral68 << '\n';
}

void writeApproxSamples(const std::string &path,
                        const std::vector<ApproxSpec> &specs,
                        const std::vector<ApproxSample> &samples) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create sample TSV: " + path);
    output << std::setprecision(17)
           << "nominal_energy_mev\trole\tkinetic_energy_mev\ttotal\tcontained"
              "\texcluded\tcontainment_fraction\tnonfinite_edep\tnonfinite_mcke"
              "\tmcke_mismatch\tnegative_npe\tmalformed_vector\tsum_mismatch"
              "\tunknown_pmt\tdeficit_below_minus1kev\tevent_accounting_pass"
              "\texcluded_deficit_mean_kev\texcluded_deficit_min_kev"
              "\texcluded_deficit_q50_kev\texcluded_deficit_q90_kev"
              "\texcluded_deficit_q99_kev\texcluded_deficit_max_kev"
              "\tall_mean_npe\tall_rms_npe\tcontained_mean_npe\tcontained_rms_npe"
              "\texcluded_mean_npe\texcluded_rms_npe\n";
    for (std::size_t index = 0; index < samples.size(); ++index) {
        const auto &spec = specs[index];
        const auto &sample = samples[index];
        const auto deficit = [&](double value) {
            if (sample.excludedDeficit.available) output << value;
            else output << "null";
        };
        output << spec.nominalKev / 1000.0 << '\t' << spec.role << '\t'
               << spec.input.energyKev / 1000.0 << '\t'
               << sample.generatedEntries << '\t' << sample.containedEntries << '\t'
               << sample.excludedEntries << '\t'
               << static_cast<double>(sample.containedEntries) /
                      static_cast<double>(sample.generatedEntries)
               << '\t' << sample.nonfiniteEdepEntries << '\t'
               << sample.nonfiniteMckeEntries << '\t' << sample.mckeMismatchEntries
               << '\t' << sample.qa.negativeNpe << '\t' << sample.qa.malformedVector
               << '\t' << sample.qa.sumMismatch << '\t' << sample.qa.unknownPmt
               << '\t' << sample.deficitBelowMinus1KevEntries << '\t'
               << (sample.eventAccountingPass ? 1 : 0) << '\t';
        deficit(sample.excludedDeficit.meanKev); output << '\t';
        deficit(sample.excludedDeficit.minimumKev); output << '\t';
        deficit(sample.excludedDeficit.q50Kev); output << '\t';
        deficit(sample.excludedDeficit.q90Kev); output << '\t';
        deficit(sample.excludedDeficit.q99Kev); output << '\t';
        deficit(sample.excludedDeficit.maximumKev); output << '\t'
               << sample.allIntrinsic.mean << '\t' << sample.allIntrinsic.rms << '\t'
               << sample.containedIntrinsic.mean << '\t'
               << sample.containedIntrinsic.rms << '\t';
        if (sample.excludedResponseAvailable) {
            output << sample.excludedIntrinsic.mean << '\t'
                   << sample.excludedIntrinsic.rms;
        } else {
            output << "null\tnull";
        }
        output << '\n';
    }
}

int runApproxBootstrap(const std::vector<std::vector<long long>> &containedCounts,
                       const std::vector<std::vector<long long>> &allCounts,
                       const std::string &nominalPath,
                       const std::string &bootstrapPath) {
    std::ofstream nominal(nominalPath);
    std::ofstream bootstrap(bootstrapPath);
    if (!nominal || !bootstrap) {
        throw std::runtime_error("cannot create approximate metric output");
    }
    nominal << std::setprecision(17)
            << "kind\treplicate\tnominal_energy_mev\tslope_npe_per_mev"
               "\tsigned_curvature_ratio\tsigma_e_over_e_rms"
               "\tsigma_e_over_e_central68\n";
    bootstrap << std::setprecision(17)
              << "kind\treplicate\tnominal_energy_mev\tslope_npe_per_mev"
                 "\tsigned_curvature_ratio\tsigma_e_over_e_rms"
                 "\tsigma_e_over_e_central68\n";
    for (std::size_t energy = 0; energy < 4; ++energy) {
        writeApproxMetricRow(
            nominal, "truth_contained", -1, energy,
            metricFromCounts(containedCounts, energy));
        writeApproxMetricRow(
            nominal, "all_event_diagnostic", -1, energy,
            metricFromCounts(allCounts, energy));
    }

    int successful = 0;
    std::mt19937_64 generator(kApproxBootstrapSeed);
    for (int replicate = 0; replicate < kApproxBootstrap; ++replicate) {
        std::vector<std::vector<long long>> sampled;
        sampled.reserve(containedCounts.size());
        for (const auto &counts : containedCounts) {
            sampled.push_back(multinomialResample(counts, generator));
        }
        try {
            std::array<ApproxMetric, 4> metrics;
            for (std::size_t energy = 0; energy < 4; ++energy) {
                metrics[energy] = metricFromCounts(sampled, energy);
            }
            for (std::size_t energy = 0; energy < 4; ++energy) {
                writeApproxMetricRow(
                    bootstrap, "truth_contained", replicate, energy,
                    metrics[energy]);
            }
            ++successful;
        } catch (const std::runtime_error &) {
            // The wrapper requires exactly 1000 successful replicates.
        }
    }
    return successful;
}

void writeApproxStatus(const std::string &path, int successful) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create backend status: " + path);
    output << std::setprecision(17)
           << "{\n"
           << "  \"schema_version\": 1,\n"
           << "  \"estimand\": \"approximate_unvalidated_single_seed\",\n"
           << "  \"selection\": \"finite scintEdep and abs(scintEdep - Ekin/1000) <= 0.001 MeV\",\n"
           << "  \"zero_pe_retained\": true,\n"
           << "  \"population_rms\": true,\n"
           << "  \"response_transfer_a\": 0.0,\n"
           << "  \"central68_type7_probabilities\": [" << kQ16 << ", " << kQ84
           << "],\n"
           << "  \"event_bootstrap_requested\": " << kApproxBootstrap << ",\n"
           << "  \"event_bootstrap_seed\": " << kApproxBootstrapSeed << ",\n"
           << "  \"event_bootstrap_successful\": " << successful << "\n"
           << "}\n";
}

std::vector<long long> syntheticApproxCounts(double mean, long long entries) {
    const int center = static_cast<int>(std::llround(mean));
    const int width = std::max(2, static_cast<int>(std::sqrt(mean)));
    std::vector<long long> result(static_cast<std::size_t>(center + width + 2), 0);
    result[static_cast<std::size_t>(center - width)] = entries / 4;
    result[static_cast<std::size_t>(center)] = entries / 2;
    result[static_cast<std::size_t>(center + width)] = entries - 3 * (entries / 4);
    return result;
}

int approxSelfTest() {
    if (!approxTruthContained(1.0, 1000.0) ||
        !approxTruthContained(1.000999, 1000.0) ||
        !approxTruthContained(0.999001, 1000.0) ||
        approxTruthContained(1.001001, 1000.0) ||
        approxTruthContained(0.998999, 1000.0) ||
        approxTruthContained(std::numeric_limits<double>::quiet_NaN(), 1000.0)) {
        std::cerr << "approximate truth-containment boundary self-test failed\n";
        return 1;
    }
    std::vector<std::vector<long long>> counts;
    for (const double nominal : kApproxNominalKev) {
        for (const double factor : std::array<double, 3>{0.95, 1.0, 1.05}) {
            counts.push_back(syntheticApproxCounts(0.20 * nominal * factor, 2000));
        }
    }
    for (std::size_t energy = 0; energy < 4; ++energy) {
        const auto metric = metricFromCounts(counts, energy);
        if (!(metric.slopeNpePerMev > 0.0) ||
            !(metric.sigmaEOverERms > 0.0) ||
            std::abs(metric.signedCurvatureRatio) > 1e-12) {
            std::cerr << "approximate metric self-test failed\n";
            return 2;
        }
    }
    std::mt19937_64 firstGenerator(kApproxBootstrapSeed);
    std::mt19937_64 secondGenerator(kApproxBootstrapSeed);
    if (multinomialResample(counts.front(), firstGenerator) !=
        multinomialResample(counts.front(), secondGenerator)) {
        std::cerr << "approximate bootstrap replay self-test failed\n";
        return 3;
    }
    std::cout << "analyze_approx_l1_r057_high_energy self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--self-test") {
            return approxSelfTest();
        }
        if (argc != 11) {
            std::cerr << "usage: " << argv[0]
                      << " --specs FILE --samples-out FILE --nominal-out FILE"
                         " --bootstrap-out FILE --status-out FILE\n";
            return 1;
        }
        std::map<std::string, std::string> options;
        for (int index = 1; index + 1 < argc; index += 2) {
            options[argv[index]] = argv[index + 1];
        }
        for (const char *key : {"--specs", "--samples-out", "--nominal-out",
                                "--bootstrap-out", "--status-out"}) {
            if (!options.count(key)) {
                throw std::runtime_error(std::string("missing ") + key);
            }
        }
        const auto specs = readApproxSpecs(options["--specs"]);
        std::vector<ApproxSample> samples;
        std::vector<std::vector<long long>> containedCounts;
        std::vector<std::vector<long long>> allCounts;
        samples.reserve(specs.size());
        containedCounts.reserve(specs.size());
        allCounts.reserve(specs.size());
        for (const auto &spec : specs) {
            samples.push_back(analyzeApproxSample(spec));
            containedCounts.push_back(samples.back().containedCounts);
            allCounts.push_back(samples.back().allCounts);
        }
        writeApproxSamples(options["--samples-out"], specs, samples);
        const int successful = runApproxBootstrap(
            containedCounts, allCounts, options["--nominal-out"],
            options["--bootstrap-out"]);
        writeApproxStatus(options["--status-out"], successful);
        return successful == kApproxBootstrap ? 0 : 5;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
