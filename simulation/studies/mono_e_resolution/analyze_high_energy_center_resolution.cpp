#define main frozen_all_event_analyzer_main
#include "analyze_mono_e_response.cpp"
#undef main

// Isolated high-energy center analysis.  The included frozen implementation
// supplies the validated integer-PE response, Gaussian a-smearing, type-7
// quantiles, and multinomial bootstrap primitives.  The event reader below
// uses the identical frozen 1-keV truth-containment predicate while requiring
// mcke integrity.  No frozen symbol or artifact is modified.

namespace {

constexpr int kHighEventBootstrap = 10000;
constexpr int kHighRawBootstrap = 500;
constexpr std::uint64_t kHighEventSeed = 2026082401ULL;
constexpr std::uint64_t kHighRawSeed = 2026082402ULL;
constexpr double kHighSensitivityA = 0.11;
constexpr double kHighContainmentHalfWidthMev = 0.001;
constexpr std::array<double, 4> kHighNominalKev = {1000.0, 2000.0, 4000.0,
                                                   8000.0};

struct HighSpec {
    int seedId = 0;
    double nominalKev = 0.0;
    std::string role;
    InputSpec input;
};

struct HighMetric {
    double slopeNpePerMev = 0.0;
    double signedCurvatureRatio = 0.0;
    double sigmaEOverERms = 0.0;
    double sigmaEOverECentral68 = 0.0;
};

struct HighDeficitStats {
    bool available = false;
    double meanKev = 0.0;
    double minimumKev = 0.0;
    double q50Kev = 0.0;
    double q90Kev = 0.0;
    double q99Kev = 0.0;
    double maximumKev = 0.0;
};

struct HighContainedSample {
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
    HighDeficitStats excludedDeficit;
    ResponseStats containedIntrinsic;
    bool excludedResponseAvailable = false;
    ResponseStats excludedIntrinsic;
};

bool isHighTruthContained(double scintEdepMev, double kineticEnergyKev) {
    return std::isfinite(scintEdepMev) &&
           std::abs(scintEdepMev - kineticEnergyKev / 1000.0) <=
               kHighContainmentHalfWidthMev;
}

void incrementHighCount(std::vector<long long> &counts, int npe) {
    if (npe < 0) return;
    if (static_cast<std::size_t>(npe) >= counts.size()) {
        counts.resize(static_cast<std::size_t>(npe) + 1, 0);
    }
    ++counts[static_cast<std::size_t>(npe)];
}

HighDeficitStats calculateHighDeficitStats(std::vector<double> values) {
    HighDeficitStats result;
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

HighContainedSample analyzeHighContained(const InputSpec &spec) {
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
    HighContainedSample result;
    result.input = spec;
    result.generatedEntries = tree->GetEntries();
    if (result.generatedEntries <= 0) throw std::runtime_error("empty ROOT tree");
    result.allCounts.assign(1, 0);
    result.containedCounts.assign(1, 0);
    result.excludedCounts.assign(1, 0);
    std::vector<double> deficits;
    for (long long entry = 0; entry < result.generatedEntries; ++entry) {
        tree->GetEntry(entry);
        const bool finiteEdep = std::isfinite(scintEdep);
        const bool contained = isHighTruthContained(scintEdep, spec.energyKev);
        if (contained) ++result.containedEntries;
        else ++result.excludedEntries;
        if (!finiteEdep) ++result.nonfiniteEdepEntries;
        if (!std::isfinite(mcke)) ++result.nonfiniteMckeEntries;
        else if (std::abs(1000.0 * mcke - spec.energyKev) > 1e-6) {
            ++result.mckeMismatchEntries;
        }
        if (totalNpe < 0) ++result.qa.negativeNpe;
        else {
            incrementHighCount(result.allCounts, totalNpe);
            incrementHighCount(contained ? result.containedCounts : result.excludedCounts,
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
            const double deficit = spec.energyKev - 1000.0 * scintEdep;
            deficits.push_back(deficit);
            if (deficit < -1.0) ++result.negativeDeficitBeyond1KevEntries;
        }
    }
    result.eventAccountingPass =
        result.containedEntries + result.excludedEntries == result.generatedEntries &&
        totalCount(result.allCounts) == result.generatedEntries &&
        totalCount(result.containedCounts) == result.containedEntries &&
        totalCount(result.excludedCounts) == result.excludedEntries &&
        static_cast<long long>(deficits.size()) == result.excludedEntries;
    if (totalCount(result.containedCounts) <= 0) {
        throw std::runtime_error("empty truth-contained sample");
    }
    result.excludedDeficit = calculateHighDeficitStats(deficits);
    result.containedIntrinsic = intrinsicStats(result.containedCounts);
    if (totalCount(result.excludedCounts) > 0) {
        result.excludedResponseAvailable = true;
        result.excludedIntrinsic = intrinsicStats(result.excludedCounts);
    }
    return result;
}

std::vector<HighSpec> readHighSpecs(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open high-energy specs: " + path);
    std::vector<HighSpec> result;
    std::string line;
    int lineNumber = 0;
    while (std::getline(input, line)) {
        ++lineNumber;
        if (line.empty() || line.front() == '#') continue;
        const auto fields = splitTabs(line);
        if (fields.size() != 5) {
            throw std::runtime_error("high-energy specs require five fields at line " +
                                     std::to_string(lineNumber));
        }
        HighSpec spec;
        try {
            spec.seedId = std::stoi(fields[0]);
            spec.nominalKev = std::stod(fields[1]);
            spec.input.energyKev = std::stod(fields[3]);
        } catch (const std::exception &) {
            throw std::runtime_error("non-numeric high-energy spec at line " +
                                     std::to_string(lineNumber));
        }
        spec.role = fields[2];
        spec.input.xMm = 0.0;
        spec.input.rootPath = fields[4];
        result.push_back(spec);
    }
    if (result.size() != 24) {
        throw std::runtime_error("high-energy specs must contain exactly 24 rows");
    }
    for (std::size_t index = 0; index < result.size(); ++index) {
        const int expectedSeed = index < 12 ? 1 : 2;
        const std::size_t within = index % 12;
        const double nominal = kHighNominalKev[within / 3];
        const double factor = std::array<double, 3>{0.95, 1.0, 1.05}[within % 3];
        const std::string role = std::array<std::string, 3>{"low", "center", "high"}[within % 3];
        const auto &row = result[index];
        if (row.seedId != expectedSeed || row.nominalKev != nominal ||
            row.input.energyKev != nominal * factor || row.role != role ||
            row.input.rootPath.empty()) {
            throw std::runtime_error("high-energy spec order/contract mismatch at row " +
                                     std::to_string(index));
        }
    }
    return result;
}

std::vector<double> readHighADraws(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open raw-a draws: " + path);
    std::vector<double> values;
    std::string line;
    while (std::getline(input, line)) {
        if (line.empty() || line.front() == '#') continue;
        std::size_t used = 0;
        const double value = std::stod(line, &used);
        if (used != line.size() || !std::isfinite(value) || value < 0.0) {
            throw std::runtime_error("invalid raw-a draw");
        }
        values.push_back(value);
    }
    if (values.size() != kHighRawBootstrap) {
        throw std::runtime_error("raw-a file must contain exactly 500 draws");
    }
    return values;
}

std::vector<long long> addHighCounts(const std::vector<long long> &left,
                                     const std::vector<long long> &right) {
    std::vector<long long> result(std::max(left.size(), right.size()), 0);
    for (std::size_t index = 0; index < left.size(); ++index) result[index] += left[index];
    for (std::size_t index = 0; index < right.size(); ++index) result[index] += right[index];
    if (totalCount(result) != totalCount(left) + totalCount(right)) {
        throw std::runtime_error("pooled histogram count mismatch");
    }
    return result;
}

const std::vector<long long> &findHighCounts(
    const std::vector<std::vector<long long>> &counts, int seedId,
    std::size_t energyIndex, std::size_t roleIndex) {
    const std::size_t index = static_cast<std::size_t>(seedId - 1) * 12 +
                              energyIndex * 3 + roleIndex;
    if (index >= counts.size()) throw std::runtime_error("high-energy count index overflow");
    return counts[index];
}

HighMetric calculateHighMetric(const std::array<std::vector<long long>, 3> &counts,
                               double nominalKev, double fittedA) {
    std::array<ResponseStats, 3> stats;
    for (std::size_t index = 0; index < 3; ++index) {
        const auto intrinsic = intrinsicStats(counts[index]);
        stats[index] = totalStats(counts[index], fittedA, intrinsic, false);
    }
    const double spanMev = 0.1 * nominalKev / 1000.0;
    const double nominalMev = nominalKev / 1000.0;
    const double responseSpan = stats[2].mean - stats[0].mean;
    HighMetric result;
    result.slopeNpePerMev = responseSpan / spanMev;
    if (!(result.slopeNpePerMev > 0.0) || !(responseSpan > 0.0)) {
        throw std::runtime_error("non-positive high-energy response slope");
    }
    result.signedCurvatureRatio =
        (stats[2].mean - 2.0 * stats[1].mean + stats[0].mean) / responseSpan;
    result.sigmaEOverERms = stats[1].rms / (nominalMev * result.slopeNpePerMev);
    result.sigmaEOverECentral68 =
        stats[1].central68HalfWidth / (nominalMev * result.slopeNpePerMev);
    if (!std::isfinite(result.signedCurvatureRatio) ||
        !std::isfinite(result.sigmaEOverERms) ||
        !std::isfinite(result.sigmaEOverECentral68) ||
        result.sigmaEOverERms < 0.0 || result.sigmaEOverECentral68 < 0.0) {
        throw std::runtime_error("invalid high-energy response metric");
    }
    return result;
}

HighMetric metricForHighDataset(const std::vector<std::vector<long long>> &counts,
                                int dataset, std::size_t energyIndex,
                                double fittedA) {
    std::array<std::vector<long long>, 3> triple;
    for (std::size_t role = 0; role < 3; ++role) {
        if (dataset == 1 || dataset == 2) {
            triple[role] = findHighCounts(counts, dataset, energyIndex, role);
        } else if (dataset == 3) {
            triple[role] = addHighCounts(
                findHighCounts(counts, 1, energyIndex, role),
                findHighCounts(counts, 2, energyIndex, role));
        } else {
            throw std::runtime_error("unknown high-energy dataset id");
        }
    }
    return calculateHighMetric(triple, kHighNominalKev[energyIndex], fittedA);
}

void writeHighMetricRow(std::ostream &output, int replicate,
                        const std::string &dataset, double nominalKev,
                        double fittedA, const HighMetric &metric) {
    output << replicate << '\t' << dataset << '\t' << nominalKev / 1000.0 << '\t'
           << fittedA << '\t' << metric.slopeNpePerMev << '\t'
           << metric.signedCurvatureRatio << '\t' << metric.sigmaEOverERms << '\t'
           << metric.sigmaEOverECentral68 << '\n';
}

void writeHighSampleRows(const std::string &path,
                         const std::vector<HighSpec> &specs,
                         const std::vector<HighContainedSample> &samples) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create sample TSV: " + path);
    output << std::setprecision(17)
           << "seed\tnominal_energy_mev\trole\tkinetic_energy_mev\ttotal"
              "\tcontained\texcluded\tcontainment_fraction\tnonfinite_edep"
              "\tnonfinite_mcke\tmcke_mismatch\tnegative_npe\tmalformed_vector"
              "\tsum_mismatch\tunknown_pmt\tdeficit_below_minus1kev"
              "\tevent_accounting_pass\texcluded_deficit_mean_kev"
              "\texcluded_deficit_min_kev\texcluded_deficit_q50_kev"
              "\texcluded_deficit_q90_kev\texcluded_deficit_q99_kev"
              "\texcluded_deficit_max_kev\tcontained_mean_npe\texcluded_mean_npe\n";
    for (std::size_t index = 0; index < samples.size(); ++index) {
        const auto &spec = specs[index];
        const auto &sample = samples[index];
        const auto deficit = [&](double value) {
            if (sample.excludedDeficit.available) output << value;
            else output << "null";
        };
        output << spec.seedId << '\t' << spec.nominalKev / 1000.0 << '\t'
               << spec.role << '\t' << spec.input.energyKev / 1000.0 << '\t'
               << sample.generatedEntries << '\t' << sample.containedEntries << '\t'
               << sample.excludedEntries << '\t'
               << static_cast<double>(sample.containedEntries) / sample.generatedEntries
               << '\t' << sample.nonfiniteEdepEntries << '\t'
               << sample.nonfiniteMckeEntries << '\t' << sample.mckeMismatchEntries
               << '\t' << sample.qa.negativeNpe << '\t' << sample.qa.malformedVector
               << '\t' << sample.qa.sumMismatch << '\t' << sample.qa.unknownPmt
               << '\t' << sample.negativeDeficitBeyond1KevEntries << '\t'
               << (sample.eventAccountingPass ? 1 : 0) << '\t';
        deficit(sample.excludedDeficit.meanKev); output << '\t';
        deficit(sample.excludedDeficit.minimumKev); output << '\t';
        deficit(sample.excludedDeficit.q50Kev); output << '\t';
        deficit(sample.excludedDeficit.q90Kev); output << '\t';
        deficit(sample.excludedDeficit.q99Kev); output << '\t';
        deficit(sample.excludedDeficit.maximumKev); output << '\t'
               << sample.containedIntrinsic.mean << '\t';
        if (sample.excludedResponseAvailable) output << sample.excludedIntrinsic.mean;
        else output << "null";
        output << '\n';
    }
}

struct HighRunStatus {
    int eventSuccess = 0;
    int rawSuccess = 0;
};

HighRunStatus runHighBootstrap(
    const std::vector<std::vector<long long>> &originalCounts,
    const std::vector<double> &aDraws, const std::string &nominalPath,
    const std::string &eventPath, const std::string &rawPath) {
    std::ofstream nominal(nominalPath);
    std::ofstream event(eventPath);
    std::ofstream raw(rawPath);
    if (!nominal || !event || !raw) {
        throw std::runtime_error("cannot create high-energy metric output");
    }
    nominal << std::setprecision(17)
            << "dataset\tnominal_energy_mev\tfitted_a\tslope_npe_per_mev"
               "\tsigned_curvature_ratio\tsigma_e_over_e_rms"
               "\tsigma_e_over_e_central68\n";
    event << std::setprecision(17)
          << "replicate\tdataset\tnominal_energy_mev\tfitted_a"
             "\tslope_npe_per_mev\tsigned_curvature_ratio"
             "\tsigma_e_over_e_rms\tsigma_e_over_e_central68\n";
    raw << std::setprecision(17)
        << "replicate\tdataset\tnominal_energy_mev\tfitted_a"
           "\tslope_npe_per_mev\tsigned_curvature_ratio"
           "\tsigma_e_over_e_rms\tsigma_e_over_e_central68\n";
    for (const auto &[label, dataset, fittedA] :
         std::array<std::tuple<const char *, int, double>, 6>{
             std::make_tuple("seed1", 1, 0.0),
             std::make_tuple("seed2", 2, 0.0),
             std::make_tuple("pool", 3, 0.0),
             std::make_tuple("seed1_a011_sensitivity", 1, kHighSensitivityA),
             std::make_tuple("seed2_a011_sensitivity", 2, kHighSensitivityA),
             std::make_tuple("pool_a011_sensitivity", 3, kHighSensitivityA)}) {
        for (std::size_t energy = 0; energy < kHighNominalKev.size(); ++energy) {
            const auto metric = metricForHighDataset(
                originalCounts, dataset, energy, fittedA);
            nominal << label << '\t' << kHighNominalKev[energy] / 1000.0 << '\t'
                    << fittedA << '\t' << metric.slopeNpePerMev << '\t'
                    << metric.signedCurvatureRatio << '\t' << metric.sigmaEOverERms
                    << '\t' << metric.sigmaEOverECentral68 << '\n';
        }
    }

    HighRunStatus status;
    std::mt19937_64 eventGenerator(kHighEventSeed);
    for (int replicate = 0; replicate < kHighEventBootstrap; ++replicate) {
        std::vector<std::vector<long long>> sampled;
        sampled.reserve(originalCounts.size());
        for (const auto &counts : originalCounts) {
            sampled.push_back(multinomialResample(counts, eventGenerator));
        }
        try {
            std::array<std::array<HighMetric, 4>, 3> metrics;
            for (int dataset = 1; dataset <= 3; ++dataset) {
                for (std::size_t energy = 0; energy < 4; ++energy) {
                    metrics[dataset - 1][energy] =
                        metricForHighDataset(sampled, dataset, energy, 0.0);
                }
            }
            for (int dataset = 1; dataset <= 3; ++dataset) {
                const std::string label = dataset == 1 ? "seed1" :
                                          dataset == 2 ? "seed2" : "pool";
                for (std::size_t energy = 0; energy < 4; ++energy) {
                    writeHighMetricRow(event, replicate, label,
                                       kHighNominalKev[energy], 0.0,
                                       metrics[dataset - 1][energy]);
                }
            }
            ++status.eventSuccess;
        } catch (const std::runtime_error &) {
            // Successful-replicate count is an explicit quality gate.
        }
    }

    std::mt19937_64 rawGenerator(kHighRawSeed);
    for (int replicate = 0; replicate < kHighRawBootstrap; ++replicate) {
        std::vector<std::vector<long long>> sampled;
        sampled.reserve(originalCounts.size());
        for (const auto &counts : originalCounts) {
            sampled.push_back(multinomialResample(counts, rawGenerator));
        }
        try {
            std::array<HighMetric, 4> metrics;
            for (std::size_t energy = 0; energy < 4; ++energy) {
                metrics[energy] = metricForHighDataset(
                    sampled, 3, energy, aDraws[replicate]);
            }
            for (std::size_t energy = 0; energy < 4; ++energy) {
                writeHighMetricRow(raw, replicate, "pool", kHighNominalKev[energy],
                                   aDraws[replicate], metrics[energy]);
            }
            ++status.rawSuccess;
        } catch (const std::runtime_error &) {
        }
    }
    return status;
}

void writeHighStatus(const std::string &path, const HighRunStatus &status) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("cannot create backend status: " + path);
    output << std::setprecision(17)
           << "{\n"
           << "  \"schema_version\": 1,\n"
           << "  \"selection\": \"abs(scintEdep - Ekin/1000) <= 0.001 MeV\",\n"
           << "  \"population_rms\": true,\n"
           << "  \"central68_type7_probabilities\": [" << kQ16 << ", " << kQ84
           << "],\n"
           << "  \"event_bootstrap_requested\": " << kHighEventBootstrap << ",\n"
           << "  \"event_bootstrap_seed\": " << kHighEventSeed << ",\n"
           << "  \"event_bootstrap_successful\": " << status.eventSuccess << ",\n"
           << "  \"raw_a_bootstrap_requested\": " << kHighRawBootstrap << ",\n"
           << "  \"raw_a_bootstrap_seed\": " << kHighRawSeed << ",\n"
           << "  \"raw_a_bootstrap_successful\": " << status.rawSuccess << "\n"
           << "}\n";
}

HighContainedSample syntheticHighSample(int seedId, double nominalKev,
                                        std::size_t role) {
    const double energyKev = nominalKev * std::array<double, 3>{0.95, 1.0, 1.05}[role];
    HighContainedSample sample;
    sample.input = {energyKev, 0.0, "synthetic.root"};
    sample.generatedEntries = 2000;
    sample.containedEntries = 1990 + seedId;
    sample.excludedEntries = sample.generatedEntries - sample.containedEntries;
    const int center = static_cast<int>(std::llround(0.2 * energyKev + seedId));
    const int width = std::max(3, static_cast<int>(std::sqrt(center)));
    sample.containedCounts.assign(static_cast<std::size_t>(center + width + 2), 0);
    sample.containedCounts[center - width] = sample.containedEntries / 4;
    sample.containedCounts[center] = sample.containedEntries / 2;
    sample.containedCounts[center + width] =
        sample.containedEntries - 3 * (sample.containedEntries / 4);
    sample.excludedCounts.assign(sample.containedCounts.size(), 0);
    for (long long index = 0; index < sample.excludedEntries; ++index) {
        ++sample.excludedCounts[std::max(0, center - 4 * width)];
    }
    sample.allCounts = addHighCounts(sample.containedCounts, sample.excludedCounts);
    sample.eventAccountingPass = true;
    sample.excludedDeficit = calculateHighDeficitStats(
        std::vector<double>(static_cast<std::size_t>(sample.excludedEntries), 50.0));
    sample.containedIntrinsic = intrinsicStats(sample.containedCounts);
    sample.excludedResponseAvailable = true;
    sample.excludedIntrinsic = intrinsicStats(sample.excludedCounts);
    return sample;
}

int highSelfTest() {
    if (!isHighTruthContained(1.0, 1000.0) ||
        !isHighTruthContained(1.000999, 1000.0) ||
        !isHighTruthContained(0.999001, 1000.0) ||
        isHighTruthContained(1.001001, 1000.0) ||
        isHighTruthContained(0.998999, 1000.0)) {
        std::cerr << "high-energy truth-containment boundary self-test failed\n";
        return 1;
    }
    std::vector<std::vector<long long>> counts;
    for (int seed = 1; seed <= 2; ++seed) {
        for (const double nominal : kHighNominalKev) {
            for (std::size_t role = 0; role < 3; ++role) {
                counts.push_back(syntheticHighSample(seed, nominal, role).containedCounts);
            }
        }
    }
    for (int dataset = 1; dataset <= 3; ++dataset) {
        for (std::size_t energy = 0; energy < 4; ++energy) {
            const auto metric = metricForHighDataset(counts, dataset, energy, 0.0);
            if (!(metric.slopeNpePerMev > 0.0) ||
                std::abs(metric.signedCurvatureRatio) > 0.02 ||
                !(metric.sigmaEOverERms > 0.0)) {
                std::cerr << "high-energy metric self-test failed\n";
                return 2;
            }
        }
    }
    const auto pooled = addHighCounts(counts[0], counts[12]);
    if (totalCount(pooled) != totalCount(counts[0]) + totalCount(counts[12])) {
        std::cerr << "high-energy exact-pool self-test failed\n";
        return 3;
    }
    std::mt19937_64 generator(20260824);
    const auto first = multinomialResample(counts[0], generator);
    std::mt19937_64 replay(20260824);
    const auto second = multinomialResample(counts[0], replay);
    if (first != second) {
        std::cerr << "high-energy bootstrap replay self-test failed\n";
        return 4;
    }
    std::cout << "analyze_high_energy_center_resolution self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--self-test") {
            return highSelfTest();
        }
        if (argc != 15) {
            std::cerr << "usage: " << argv[0]
                      << " --specs FILE --raw-a FILE --sample-out FILE"
                         " --nominal-out FILE --event-bootstrap-out FILE"
                         " --raw-a-bootstrap-out FILE --status-out FILE\n";
            return 1;
        }
        std::map<std::string, std::string> options;
        for (int index = 1; index + 1 < argc; index += 2) {
            options[argv[index]] = argv[index + 1];
        }
        for (const char *key : {"--specs", "--raw-a", "--sample-out",
                                "--nominal-out", "--event-bootstrap-out",
                                "--raw-a-bootstrap-out", "--status-out"}) {
            if (!options.count(key)) throw std::runtime_error(std::string("missing ") + key);
        }
        const auto specs = readHighSpecs(options["--specs"]);
        const auto aDraws = readHighADraws(options["--raw-a"]);
        std::vector<HighContainedSample> samples;
        std::vector<std::vector<long long>> counts;
        samples.reserve(specs.size());
        counts.reserve(specs.size());
        for (const auto &spec : specs) {
            samples.push_back(analyzeHighContained(spec.input));
            counts.push_back(samples.back().containedCounts);
        }
        writeHighSampleRows(options["--sample-out"], specs, samples);
        const auto status = runHighBootstrap(
            counts, aDraws, options["--nominal-out"],
            options["--event-bootstrap-out"], options["--raw-a-bootstrap-out"]);
        writeHighStatus(options["--status-out"], status);
        if (status.rawSuccess != kHighRawBootstrap) return 5;
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
