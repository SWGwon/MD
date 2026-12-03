#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace fs = std::filesystem;

struct Key {
    int positionMm = 0;
    int reflectivityPercent = 0;

    bool operator<(const Key &other) const {
        return std::tie(positionMm, reflectivityPercent) <
               std::tie(other.positionMm, other.reflectivityPercent);
    }
};

struct Sample {
    fs::path path;
    long long generated = 0;
    long long nonzero = 0;
    std::vector<long long> counts;
};

struct ShapeMetrics {
    double jsDivergence = 0.0;
    double jsDistance = 0.0;
    double ksDistance = 0.0;
};

struct Options {
    fs::path seed1Grid;
    fs::path seed2Grid;
    fs::path outputDirectory;
};

Options parseOptions(int argc, char **argv) {
    Options options;
    for (int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if (index + 1 >= argc) {
            throw std::runtime_error("Missing value after " + argument);
        }
        const fs::path value = argv[++index];
        if (argument == "--seed1-grid") options.seed1Grid = value;
        else if (argument == "--seed2-grid") options.seed2Grid = value;
        else if (argument == "--output-dir") options.outputDirectory = value;
        else throw std::runtime_error("Unknown option: " + argument);
    }
    if (options.seed1Grid.empty() || options.seed2Grid.empty() ||
        options.outputDirectory.empty()) {
        throw std::runtime_error(
            "Usage: compare_mc_seed_closure --seed1-grid TSV "
            "--seed2-grid TSV --output-dir DIR");
    }
    return options;
}

std::map<Key, fs::path> readGrid(const fs::path &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot read grid: " + path.string());
    std::map<Key, fs::path> result;
    std::string line;
    std::getline(input, line);  // header
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        std::istringstream row(line);
        double position = 0.0;
        double reflectivity = 0.0;
        std::string rootPath;
        if (!(row >> position >> reflectivity >> rootPath)) {
            throw std::runtime_error("Malformed grid row: " + line);
        }
        const Key key{static_cast<int>(std::llround(position)),
                      static_cast<int>(std::llround(100.0 * reflectivity))};
        if (key.reflectivityPercent < 53 || key.reflectivityPercent > 55) continue;
        if (!result.emplace(key, fs::path(rootPath)).second) {
            throw std::runtime_error("Duplicate selected node in " + path.string());
        }
    }
    return result;
}

Sample readSample(const fs::path &path) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) {
        throw std::runtime_error("Cannot open ROOT file: " + path.string());
    }
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree || !tree->GetBranch("mcpecount")) {
        throw std::runtime_error("Missing output/mcpecount in " + path.string());
    }
    Sample sample;
    sample.path = fs::weakly_canonical(path);
    sample.generated = tree->GetEntries();
    int npe = 0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchAddress("mcpecount", &npe);
    for (long long entry = 0; entry < sample.generated; ++entry) {
        tree->GetEntry(entry);
        if (npe <= 0) continue;
        ++sample.nonzero;
        if (static_cast<std::size_t>(npe) >= sample.counts.size()) {
            sample.counts.resize(static_cast<std::size_t>(npe) + 1, 0);
        }
        ++sample.counts[static_cast<std::size_t>(npe)];
    }
    if (sample.generated != 300000 || sample.nonzero <= 0) {
        throw std::runtime_error("Expected exactly 300000 generated events in " +
                                 path.string());
    }
    return sample;
}

long long countRange(const Sample &sample, int low, int high) {
    long long result = 0;
    for (int npe = std::max(1, low);
         npe < high && static_cast<std::size_t>(npe) < sample.counts.size(); ++npe) {
        result += sample.counts[static_cast<std::size_t>(npe)];
    }
    return result;
}

double orderStatistic(const Sample &sample, long long rank) {
    long long cumulative = 0;
    for (std::size_t npe = 1; npe < sample.counts.size(); ++npe) {
        cumulative += sample.counts[npe];
        if (rank < cumulative) return static_cast<double>(npe);
    }
    throw std::runtime_error("Quantile rank exceeds the sample");
}

double type7Quantile(const Sample &sample, double probability) {
    const double h = (static_cast<double>(sample.nonzero) - 1.0) * probability;
    const long long lower = static_cast<long long>(std::floor(h));
    const long long upper = static_cast<long long>(std::ceil(h));
    const double fraction = h - static_cast<double>(lower);
    return (1.0 - fraction) * orderStatistic(sample, lower) +
           fraction * orderStatistic(sample, upper);
}

ShapeMetrics compareShape(const Sample &left, const Sample &right,
                          int low, int high) {
    const long long leftTotal = countRange(left, low, high);
    const long long rightTotal = countRange(right, low, high);
    if (leftTotal <= 0 || rightTotal <= 0) {
        throw std::runtime_error("Empty shape-comparison range");
    }
    const std::size_t bins = std::max(left.counts.size(), right.counts.size());
    double leftCdf = 0.0;
    double rightCdf = 0.0;
    ShapeMetrics result;
    for (int npe = std::max(1, low);
         npe < high && static_cast<std::size_t>(npe) < bins; ++npe) {
        const double p = static_cast<std::size_t>(npe) < left.counts.size()
                             ? static_cast<double>(left.counts[npe]) / leftTotal
                             : 0.0;
        const double q = static_cast<std::size_t>(npe) < right.counts.size()
                             ? static_cast<double>(right.counts[npe]) / rightTotal
                             : 0.0;
        const double mixture = 0.5 * (p + q);
        if (p > 0.0) result.jsDivergence += 0.5 * p * std::log(p / mixture);
        if (q > 0.0) result.jsDivergence += 0.5 * q * std::log(q / mixture);
        leftCdf += p;
        rightCdf += q;
        result.ksDistance = std::max(result.ksDistance,
                                     std::abs(leftCdf - rightCdf));
    }
    result.jsDistance = std::sqrt(std::max(0.0, result.jsDivergence));
    return result;
}

double twoProportionZ(long long success1, long long total1,
                      long long success2, long long total2) {
    const double pooled = static_cast<double>(success1 + success2) /
                          static_cast<double>(total1 + total2);
    const double variance = pooled * (1.0 - pooled) *
                            (1.0 / total1 + 1.0 / total2);
    if (!(variance > 0.0)) return 0.0;
    return (static_cast<double>(success2) / total2 -
            static_cast<double>(success1) / total1) / std::sqrt(variance);
}

std::pair<int, int> windowForPosition(int position) {
    if (position == -400) return {71, 118};
    if (position == 0) return {35, 58};
    if (position == 400) return {91, 151};
    throw std::runtime_error("Unexpected source position");
}

std::string jsonString(const std::string &value) {
    std::ostringstream output;
    output << '"';
    for (const char character : value) {
        if (character == '"' || character == '\\') output << '\\';
        output << character;
    }
    output << '"';
    return output.str();
}

int main(int argc, char **argv) {
    try {
        const Options options = parseOptions(argc, argv);
        fs::create_directories(options.outputDirectory);
        const auto grid1 = readGrid(options.seed1Grid);
        const auto grid2 = readGrid(options.seed2Grid);
        if (grid1.size() != 9 || grid2.size() != 9) {
            throw std::runtime_error("Each equal-stat grid must contain R=0.53/0.54/0.55 "
                                     "at -400/0/+400 mm");
        }

        std::ofstream tsv(options.outputDirectory / "seed_closure.tsv");
        std::ofstream json(options.outputDirectory / "seed_closure.json");
        if (!tsv || !json) throw std::runtime_error("Cannot create output files");
        tsv << "position_mm\treflectivity\tgenerated_seed1\tgenerated_seed2"
               "\tnonzero_seed1\tnonzero_seed2\tnonzero_fraction_z"
               "\tp50_seed1\tp50_seed2\tdelta_p50"
               "\tp75_seed1\tp75_seed2\tdelta_p75"
               "\tp90_seed1\tp90_seed2\tdelta_p90"
               "\tfull_js_divergence\tfull_js_distance\tfull_ks_distance"
               "\twindow_low\twindow_high\twindow_count_seed1\twindow_count_seed2"
               "\twindow_count_ratio_seed2_over_seed1\twindow_fraction_generated_seed1"
               "\twindow_fraction_generated_seed2\twindow_fraction_z"
               "\twindow_js_divergence\twindow_js_distance\twindow_ks_distance\n";

        json << std::setprecision(12)
             << "{\n  \"schema_version\": 1,\n"
             << "  \"selection\": \"mcpecount > 0\",\n"
             << "  \"quantile_definition\": \"Hyndman-Fan type 7 on nonzero raw integer NPE\",\n"
             << "  \"shape_metrics\": \"natural-log Jensen-Shannon divergence/distance and two-sample empirical CDF KS distance\",\n"
             << "  \"w0_windows_half_open_npe\": {\"-400\": [71, 118], \"0\": [35, 58], \"400\": [91, 151]},\n"
             << "  \"comparisons\": [\n";

        bool first = true;
        double maxFullJs = 0.0;
        double maxFullKs = 0.0;
        double maxWindowJs = 0.0;
        double maxWindowKs = 0.0;
        double maxAbsWindowZ = 0.0;
        for (const auto &[key, path1] : grid1) {
            const auto found = grid2.find(key);
            if (found == grid2.end()) throw std::runtime_error("Seed grids differ");
            const Sample seed1 = readSample(path1);
            const Sample seed2 = readSample(found->second);
            const auto [windowLow, windowHigh] = windowForPosition(key.positionMm);
            const int fullHigh = static_cast<int>(
                std::max(seed1.counts.size(), seed2.counts.size()));
            const ShapeMetrics full = compareShape(seed1, seed2, 1, fullHigh);
            const ShapeMetrics window = compareShape(seed1, seed2, windowLow, windowHigh);
            const long long window1 = countRange(seed1, windowLow, windowHigh);
            const long long window2 = countRange(seed2, windowLow, windowHigh);
            const double nonzeroZ = twoProportionZ(seed1.nonzero, seed1.generated,
                                                   seed2.nonzero, seed2.generated);
            const double windowZ = twoProportionZ(window1, seed1.generated,
                                                  window2, seed2.generated);
            const double p50_1 = type7Quantile(seed1, 0.50);
            const double p50_2 = type7Quantile(seed2, 0.50);
            const double p75_1 = type7Quantile(seed1, 0.75);
            const double p75_2 = type7Quantile(seed2, 0.75);
            const double p90_1 = type7Quantile(seed1, 0.90);
            const double p90_2 = type7Quantile(seed2, 0.90);
            const double reflectivity = key.reflectivityPercent / 100.0;
            tsv << std::setprecision(12)
                << key.positionMm << '\t' << reflectivity << '\t'
                << seed1.generated << '\t' << seed2.generated << '\t'
                << seed1.nonzero << '\t' << seed2.nonzero << '\t' << nonzeroZ << '\t'
                << p50_1 << '\t' << p50_2 << '\t' << p50_2 - p50_1 << '\t'
                << p75_1 << '\t' << p75_2 << '\t' << p75_2 - p75_1 << '\t'
                << p90_1 << '\t' << p90_2 << '\t' << p90_2 - p90_1 << '\t'
                << full.jsDivergence << '\t' << full.jsDistance << '\t'
                << full.ksDistance << '\t' << windowLow << '\t' << windowHigh << '\t'
                << window1 << '\t' << window2 << '\t'
                << static_cast<double>(window2) / window1 << '\t'
                << static_cast<double>(window1) / seed1.generated << '\t'
                << static_cast<double>(window2) / seed2.generated << '\t'
                << windowZ << '\t' << window.jsDivergence << '\t'
                << window.jsDistance << '\t' << window.ksDistance << '\n';

            if (!first) json << ",\n";
            first = false;
            json << "    {\n"
                 << "      \"position_mm\": " << key.positionMm << ",\n"
                 << "      \"reflectivity\": " << reflectivity << ",\n"
                 << "      \"seed1_root\": " << jsonString(seed1.path.string()) << ",\n"
                 << "      \"seed2_root\": " << jsonString(seed2.path.string()) << ",\n"
                 << "      \"generated\": [" << seed1.generated << ", "
                 << seed2.generated << "],\n"
                 << "      \"nonzero\": [" << seed1.nonzero << ", "
                 << seed2.nonzero << "],\n"
                 << "      \"nonzero_fraction_z\": " << nonzeroZ << ",\n"
                 << "      \"quantiles_seed1\": {\"p50\": " << p50_1
                 << ", \"p75\": " << p75_1 << ", \"p90\": " << p90_1 << "},\n"
                 << "      \"quantiles_seed2\": {\"p50\": " << p50_2
                 << ", \"p75\": " << p75_2 << ", \"p90\": " << p90_2 << "},\n"
                 << "      \"full_shape\": {\"js_divergence\": "
                 << full.jsDivergence << ", \"js_distance\": " << full.jsDistance
                 << ", \"ks_distance\": " << full.ksDistance << "},\n"
                 << "      \"w0_window\": {\"low\": " << windowLow
                 << ", \"high_exclusive\": " << windowHigh
                 << ", \"count_seed1\": " << window1
                 << ", \"count_seed2\": " << window2
                 << ", \"fraction_generated_seed1\": "
                 << static_cast<double>(window1) / seed1.generated
                 << ", \"fraction_generated_seed2\": "
                 << static_cast<double>(window2) / seed2.generated
                 << ", \"fraction_z\": " << windowZ
                 << ", \"js_divergence\": " << window.jsDivergence
                 << ", \"js_distance\": " << window.jsDistance
                 << ", \"ks_distance\": " << window.ksDistance << "}\n"
                 << "    }";
            maxFullJs = std::max(maxFullJs, full.jsDivergence);
            maxFullKs = std::max(maxFullKs, full.ksDistance);
            maxWindowJs = std::max(maxWindowJs, window.jsDivergence);
            maxWindowKs = std::max(maxWindowKs, window.ksDistance);
            maxAbsWindowZ = std::max(maxAbsWindowZ, std::abs(windowZ));
        }
        json << "\n  ],\n  \"summary\": {\n"
             << "    \"comparison_count\": 9,\n"
             << "    \"max_full_js_divergence\": " << maxFullJs << ",\n"
             << "    \"max_full_ks_distance\": " << maxFullKs << ",\n"
             << "    \"max_w0_js_divergence\": " << maxWindowJs << ",\n"
             << "    \"max_w0_ks_distance\": " << maxWindowKs << ",\n"
             << "    \"max_abs_w0_fraction_z\": " << maxAbsWindowZ << "\n"
             << "  }\n}\n";
        std::cout << "Wrote " << options.outputDirectory / "seed_closure.json" << '\n';
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "compare_mc_seed_closure: " << error.what() << '\n';
        return 1;
    }
}
