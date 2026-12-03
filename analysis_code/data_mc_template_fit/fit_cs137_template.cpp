#include <TCanvas.h>
#include <TDirectory.h>
#include <TFile.h>
#include <TGraph.h>
#include <TH1D.h>
#include <TKey.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TStyle.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kTttClockHz = 125.0e6;

struct Options {
    fs::path grid;
    fs::path dataMinus;
    fs::path dataCenter;
    fs::path dataPlus;
    fs::path background;
    fs::path output;
    double npePerCharge = 0.003047797883;
    double binWidth = 1.0;
    double xMax = 400.0;
    double backgroundAlphaScale = 1.0;
    double fitQlo = 0.20;
    double fitQhi = 0.995;
    double backgroundPriorFraction = 0.05;
    double rMax = 2.0;
    double coarseRStep = 0.005;
    double coarseResolutionStep = 0.05;
    double fineRStep = 0.0005;
    double fineResolutionStep = 0.005;
    bool directNodesOnly = false;
    bool poolIdenticalNodes = false;
    bool allowPositionTilt = false;
    bool finiteMcLikelihood = true;
    std::array<double, 3> windowLow{61.0, 30.0, 78.0};
    std::array<double, 3> windowHigh{128.0, 62.0, 163.0};
    int bootstrapReplicates = 0;
    std::uint64_t bootstrapSeed = 2026082001ULL;
    bool bootstrapFixedROnly = false;
    double bootstrapFixedREff = std::numeric_limits<double>::quiet_NaN();
};

struct Spectrum {
    double binWidth = 1.0;
    double xMin = -0.5;
    double xMax = 0.0;
    std::vector<double> value;
    std::vector<double> variance;
    // Delta-method variance of value_i / sum_window(value), including the
    // event-weight covariance with the fluctuating window normalization.
    std::vector<double> normalizedVariance;
    double normalizationLow = std::numeric_limits<double>::quiet_NaN();
    double normalizationHigh = std::numeric_limits<double>::quiet_NaN();

    int bins() const { return static_cast<int>(value.size()); }
    double center(int bin) const {
        return xMin + (static_cast<double>(bin) + 0.5) * binWidth;
    }
};

struct RawData {
    fs::path path;
    Long64_t entries = 0;
    int treeCycle = 0;
    ULong64_t minTtt = 0;
    ULong64_t maxTtt = 0;
    double durationSeconds = 0.0;
    Spectrum total;
};

struct DataPosition {
    std::string label;
    double xMm = 0.0;
    RawData source;
    double backgroundScale = 0.0;
    Spectrum backgroundExpected;
    Spectrum subtracted;
    double fitLow = 0.0;
    double fitHigh = 0.0;
};

struct McNode {
    double xMm = 0.0;
    double reflectivity = 0.0;
    fs::path path;
    Long64_t generated = 0;
    Long64_t nonzero = 0;
    Long64_t truthEndpointSelected = 0;
    std::vector<double> integerCounts;
    std::vector<double> truthEndpointCounts;
    std::array<Long64_t, 18> truthEnergySelected{};
    std::array<std::vector<double>, 18> truthEnergyCounts;
};

struct PositionNuisance {
    double sourceArea = 0.0;
    double sourceExposureScale = 0.0;
    double backgroundMultiplier = 1.0;
    double exponentialTilt = 0.0;
    double deviance = 0.0;
    int binsUsed = 0;
    Spectrum sourcePrediction;
    Spectrum backgroundPrediction;
    Spectrum totalPrediction;
};

struct Evaluation {
    double reflectivity = 0.0;
    double resolution = 0.0;
    double deviance = std::numeric_limits<double>::infinity();
    std::array<PositionNuisance, 3> positions;
    bool latentProfilerConverged = true;
    int latentProfilerIterations = 0;
    double latentProfilerMaxScaledScore = 0.0;
    double latentProfilerRelativeDevianceChange = 0.0;
};

struct SurfacePoint {
    double reflectivity = 0.0;
    double resolution = 0.0;
    double deviance = 0.0;
};

void usage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --grid normalized_grid.tsv --data-minus FILE --data-center FILE"
        << " --data-plus FILE --background FILE --output DIR\n"
        << "Options: --npe-per-charge X --bin-width X --xmax X --fit-qlo X"
        << " --background-alpha-scale X"
        << " --fit-qhi X --background-prior-fraction X --rmax X"
        << " --coarse-r-step X --coarse-resolution-step X"
        << " --fine-r-step X --fine-resolution-step X --direct-nodes-only"
        << " --pool-identical-nodes"
        << " --allow-position-tilt --conditional-template-likelihood"
        << " --window-m400-low X --window-m400-high X --window-center-low X"
        << " --window-center-high X --window-p400-low X --window-p400-high X"
        << " --bootstrap-replicates N --bootstrap-seed N"
        << " --bootstrap-fixed-r-only --bootstrap-fixed-r-eff X\n";
}

double parseDouble(const std::string &text, const std::string &name) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("Invalid value for " + name + ": " + text);
    }
    return value;
}

Options parseOptions(int argc, char **argv) {
    Options options;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--help" || arg == "-h") {
            usage(argv[0]);
            std::exit(0);
        }
        if (arg == "--direct-nodes-only") {
            options.directNodesOnly = true;
            continue;
        }
        if (arg == "--pool-identical-nodes") {
            options.poolIdenticalNodes = true;
            continue;
        }
        if (arg == "--allow-position-tilt") {
            options.allowPositionTilt = true;
            continue;
        }
        if (arg == "--bootstrap-fixed-r-only") {
            options.bootstrapFixedROnly = true;
            continue;
        }
        if (arg == "--conditional-template-likelihood") {
            options.finiteMcLikelihood = false;
            continue;
        }
        if (i + 1 >= argc) throw std::runtime_error("Missing value after " + arg);
        const std::string value = argv[++i];
        if (arg == "--grid") options.grid = value;
        else if (arg == "--data-minus") options.dataMinus = value;
        else if (arg == "--data-center") options.dataCenter = value;
        else if (arg == "--data-plus") options.dataPlus = value;
        else if (arg == "--background") options.background = value;
        else if (arg == "--output") options.output = value;
        else if (arg == "--npe-per-charge") options.npePerCharge = parseDouble(value, arg);
        else if (arg == "--bin-width") options.binWidth = parseDouble(value, arg);
        else if (arg == "--xmax") options.xMax = parseDouble(value, arg);
        else if (arg == "--background-alpha-scale") {
            options.backgroundAlphaScale = parseDouble(value, arg);
        }
        else if (arg == "--fit-qlo") options.fitQlo = parseDouble(value, arg);
        else if (arg == "--fit-qhi") options.fitQhi = parseDouble(value, arg);
        else if (arg == "--background-prior-fraction") {
            options.backgroundPriorFraction = parseDouble(value, arg);
        } else if (arg == "--rmax") options.rMax = parseDouble(value, arg);
        else if (arg == "--coarse-r-step") options.coarseRStep = parseDouble(value, arg);
        else if (arg == "--coarse-resolution-step") {
            options.coarseResolutionStep = parseDouble(value, arg);
        } else if (arg == "--fine-r-step") options.fineRStep = parseDouble(value, arg);
        else if (arg == "--fine-resolution-step") {
            options.fineResolutionStep = parseDouble(value, arg);
        } else if (arg == "--window-m400-low") options.windowLow[0] = parseDouble(value, arg);
        else if (arg == "--window-m400-high") options.windowHigh[0] = parseDouble(value, arg);
        else if (arg == "--window-center-low") options.windowLow[1] = parseDouble(value, arg);
        else if (arg == "--window-center-high") options.windowHigh[1] = parseDouble(value, arg);
        else if (arg == "--window-p400-low") options.windowLow[2] = parseDouble(value, arg);
        else if (arg == "--window-p400-high") options.windowHigh[2] = parseDouble(value, arg);
        else if (arg == "--bootstrap-replicates") {
            options.bootstrapReplicates = static_cast<int>(parseDouble(value, arg));
        } else if (arg == "--bootstrap-seed") {
            options.bootstrapSeed = static_cast<std::uint64_t>(parseDouble(value, arg));
        } else if (arg == "--bootstrap-fixed-r-eff") {
            options.bootstrapFixedREff = parseDouble(value, arg);
        }
        else {
            throw std::runtime_error("Unknown option: " + arg);
        }
    }
    for (const auto &path : {options.grid, options.dataMinus, options.dataCenter,
                             options.dataPlus, options.background, options.output}) {
        if (path.empty()) {
            usage(argv[0]);
            throw std::runtime_error("All input and output paths are required");
        }
    }
    if (!(options.npePerCharge > 0.0 && options.binWidth > 0.0 && options.xMax > 0.0 &&
          options.backgroundAlphaScale > 0.0 &&
          options.fitQlo >= 0.0 && options.fitQlo < options.fitQhi &&
          options.fitQhi < 1.0 && options.backgroundPriorFraction > 0.0 &&
          options.rMax > 0.0 && options.coarseRStep > 0.0 &&
          options.coarseResolutionStep > 0.0 && options.fineRStep > 0.0 &&
          options.fineResolutionStep > 0.0)) {
        throw std::runtime_error("Invalid fit configuration");
    }
    if (options.bootstrapReplicates < 0) {
        throw std::runtime_error("bootstrap replicates must be non-negative");
    }
    if (options.bootstrapFixedROnly) {
        if (options.bootstrapReplicates <= 0) {
            throw std::runtime_error(
                "--bootstrap-fixed-r-only requires --bootstrap-replicates > 0");
        }
        if (!std::isfinite(options.bootstrapFixedREff)) {
            throw std::runtime_error(
                "--bootstrap-fixed-r-only requires --bootstrap-fixed-r-eff");
        }
    } else if (std::isfinite(options.bootstrapFixedREff)) {
        throw std::runtime_error(
            "--bootstrap-fixed-r-eff is only valid with --bootstrap-fixed-r-only");
    }
    if (options.finiteMcLikelihood && !options.directNodesOnly) {
        throw std::runtime_error(
            "The full latent integer-NPE likelihood requires --direct-nodes-only; "
            "use --conditional-template-likelihood for interpolation diagnostics");
    }
    if (options.finiteMcLikelihood && options.allowPositionTilt) {
        throw std::runtime_error(
            "Finite-MC constrained likelihood is the no-tilt primary; run the "
            "empirical tilt diagnostic with --conditional-template-likelihood");
    }
    for (std::size_t index = 0; index < options.windowLow.size(); ++index) {
        if (!(options.windowLow[index] >= 0.0 &&
              options.windowHigh[index] > options.windowLow[index] + 5.0 * options.binWidth &&
              options.windowHigh[index] <= options.xMax)) {
            throw std::runtime_error("Invalid fixed fit window at position index " +
                                     std::to_string(index));
        }
    }
    return options;
}

fs::path requireFile(const fs::path &input) {
    const fs::path path = fs::weakly_canonical(input);
    if (!fs::is_regular_file(path) || fs::file_size(path) == 0) {
        throw std::runtime_error("Missing or empty input: " + path.string());
    }
    return path;
}

Spectrum emptySpectrum(double binWidth, double xMax) {
    Spectrum result;
    result.binWidth = binWidth;
    result.xMin = -0.5 * binWidth;
    // Centers are fixed physical charge coordinates 0, binWidth, 2*binWidth, ... .
    // This construction is idempotent when an existing upper edge is passed.
    const int bins = static_cast<int>(std::floor(xMax / binWidth + 1e-12)) + 1;
    result.xMax = result.xMin + bins * binWidth;
    result.value.assign(bins, 0.0);
    result.variance.assign(bins, 0.0);
    return result;
}

void fill(Spectrum &spectrum, double x, double weight = 1.0) {
    if (!(x >= spectrum.xMin && x < spectrum.xMax)) return;
    const int bin = static_cast<int>(std::floor((x - spectrum.xMin) /
                                                spectrum.binWidth));
    spectrum.value[bin] += weight;
    spectrum.variance[bin] += weight * weight;
}

void requireBranch(TTree *tree, const char *branch, const fs::path &path) {
    if (!tree->GetBranch(branch)) {
        throw std::runtime_error("Missing branch '" + std::string(branch) + "' in " +
                                 path.string());
    }
}

RawData readData(const fs::path &input, double binWidth, double xMax,
                 double npePerCharge) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    auto *key = file->GetKey("phys_tree");
    if (!tree) throw std::runtime_error("phys_tree missing in " + path.string());
    for (const char *branch : {"SyncTime_TTT", "Charge_CH0", "Charge_CH1"}) {
        requireBranch(tree, branch, path);
    }

    RawData result;
    result.path = path;
    result.entries = tree->GetEntries();
    result.treeCycle = key ? key->GetCycle() : 0;
    result.total = emptySpectrum(binWidth, xMax);

    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("SyncTime_TTT", 1);
    tree->SetBranchStatus("Charge_CH0", 1);
    tree->SetBranchStatus("Charge_CH1", 1);
    tree->SetBranchAddress("SyncTime_TTT", &ttt);
    tree->SetBranchAddress("Charge_CH0", &charge0);
    tree->SetBranchAddress("Charge_CH1", &charge1);
    ULong64_t minimum = std::numeric_limits<ULong64_t>::max();
    ULong64_t maximum = 0;
    for (Long64_t entry = 0; entry < result.entries; ++entry) {
        tree->GetEntry(entry);
        minimum = std::min(minimum, ttt);
        maximum = std::max(maximum, ttt);
        fill(result.total, (charge0 + charge1) * npePerCharge);
    }
    if (result.entries > 0) {
        result.minTtt = minimum;
        result.maxTtt = maximum;
        result.durationSeconds = static_cast<double>(maximum - minimum) / kTttClockHz;
    }
    if (!(result.durationSeconds > 0.0)) {
        throw std::runtime_error("Non-positive TTT duration in " + path.string());
    }
    return result;
}

Spectrum scaleSpectrum(const Spectrum &input, double scale) {
    Spectrum result = emptySpectrum(input.binWidth, input.xMax);
    for (int bin = 0; bin < input.bins(); ++bin) {
        result.value[bin] = scale * input.value[bin];
        result.variance[bin] = scale * scale * input.variance[bin];
    }
    return result;
}

Spectrum subtract(const Spectrum &left, const Spectrum &right) {
    if (left.bins() != right.bins() || left.binWidth != right.binWidth) {
        throw std::runtime_error("Spectrum binning mismatch");
    }
    Spectrum result = emptySpectrum(left.binWidth, left.xMax);
    for (int bin = 0; bin < left.bins(); ++bin) {
        result.value[bin] = left.value[bin] - right.value[bin];
        result.variance[bin] = left.variance[bin] + right.variance[bin];
    }
    return result;
}

DataPosition buildDataPosition(const std::string &label, double xMm,
                               const fs::path &sourcePath, const RawData &background,
                               const Options &options) {
    DataPosition result;
    result.label = label;
    result.xMm = xMm;
    result.source = readData(sourcePath, options.binWidth, options.xMax,
                             options.npePerCharge);
    result.backgroundScale = result.source.durationSeconds /
                             background.durationSeconds * options.backgroundAlphaScale;
    result.backgroundExpected = scaleSpectrum(background.total, result.backgroundScale);
    result.subtracted = subtract(result.source.total, result.backgroundExpected);
    // Fixed, pre-declared edge-sensitive windows.  These are intentionally not
    // re-derived from each spectrum, which would make the selected data depend
    // on a fluctuating empirical edge estimator.
    if (xMm == -400.0) {
        result.fitLow = options.windowLow[0];
        result.fitHigh = options.windowHigh[0];
    } else if (xMm == 0.0) {
        result.fitLow = options.windowLow[1];
        result.fitHigh = options.windowHigh[1];
    } else if (xMm == 400.0) {
        result.fitLow = options.windowLow[2];
        result.fitHigh = options.windowHigh[2];
    } else {
        throw std::runtime_error("No fixed fit window declared for x=" +
                                 std::to_string(xMm));
    }
    if (!(result.fitHigh > result.fitLow + 8.0 * options.binWidth)) {
        throw std::runtime_error("Too few fit bins at " + label);
    }
    return result;
}

std::vector<std::string> split(const std::string &line, char delimiter) {
    std::vector<std::string> result;
    std::stringstream stream(line);
    std::string token;
    while (std::getline(stream, token, delimiter)) result.push_back(token);
    if (!line.empty() && line.back() == delimiter) result.emplace_back();
    return result;
}

McNode readMcNode(double xMm, double reflectivity, const fs::path &input) {
    const fs::path path = requireFile(input);
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path.string());
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree missing in " + path.string());
    requireBranch(tree, "mcpecount", path);
    requireBranch(tree, "scintEdep", path);
    McNode result;
    result.xMm = xMm;
    result.reflectivity = reflectivity;
    result.path = path;
    result.generated = tree->GetEntries();
    int npe = 0;
    double scintEdep = 0.0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchStatus("scintEdep", 1);
    tree->SetBranchAddress("mcpecount", &npe);
    tree->SetBranchAddress("scintEdep", &scintEdep);
    for (Long64_t entry = 0; entry < result.generated; ++entry) {
        tree->GetEntry(entry);
        constexpr double endpointMeV = 0.477334;
        constexpr double halfTruthBinMeV = 0.0025;
        if (std::abs(scintEdep - endpointMeV) < halfTruthBinMeV && npe >= 0) {
            ++result.truthEndpointSelected;
            if (static_cast<std::size_t>(npe) >= result.truthEndpointCounts.size()) {
                result.truthEndpointCounts.resize(static_cast<std::size_t>(npe) + 1, 0.0);
            }
            result.truthEndpointCounts[npe] += 1.0;
        }
        constexpr double truthEnergyLowMeV = 0.430;
        constexpr double truthEnergyHighMeV = 0.520;
        constexpr double truthEnergyBinMeV = 0.005;
        if (scintEdep >= truthEnergyLowMeV && scintEdep < truthEnergyHighMeV && npe >= 0) {
            const int energyBin = static_cast<int>((scintEdep - truthEnergyLowMeV) /
                                                   truthEnergyBinMeV);
            ++result.truthEnergySelected[energyBin];
            auto &counts = result.truthEnergyCounts[energyBin];
            if (static_cast<std::size_t>(npe) >= counts.size()) {
                counts.resize(static_cast<std::size_t>(npe) + 1, 0.0);
            }
            counts[npe] += 1.0;
        }
        if (npe <= 0) continue;
        ++result.nonzero;
        if (static_cast<std::size_t>(npe) >= result.integerCounts.size()) {
            result.integerCounts.resize(static_cast<std::size_t>(npe) + 1, 0.0);
        }
        result.integerCounts[npe] += 1.0;
    }
    if (result.nonzero == 0) throw std::runtime_error("No nonzero MC PE in " + path.string());
    return result;
}

void mergeMcNode(McNode &target, const McNode &addition) {
    if (target.xMm != addition.xMm ||
        std::abs(target.reflectivity - addition.reflectivity) > 1e-12) {
        throw std::runtime_error("Cannot pool different MC nodes");
    }
    target.generated += addition.generated;
    target.nonzero += addition.nonzero;
    target.truthEndpointSelected += addition.truthEndpointSelected;
    if (addition.integerCounts.size() > target.integerCounts.size()) {
        target.integerCounts.resize(addition.integerCounts.size(), 0.0);
    }
    for (std::size_t index = 0; index < addition.integerCounts.size(); ++index) {
        target.integerCounts[index] += addition.integerCounts[index];
    }
    if (addition.truthEndpointCounts.size() > target.truthEndpointCounts.size()) {
        target.truthEndpointCounts.resize(addition.truthEndpointCounts.size(), 0.0);
    }
    for (std::size_t index = 0; index < addition.truthEndpointCounts.size(); ++index) {
        target.truthEndpointCounts[index] += addition.truthEndpointCounts[index];
    }
    for (std::size_t energyBin = 0; energyBin < target.truthEnergySelected.size();
         ++energyBin) {
        target.truthEnergySelected[energyBin] +=
            addition.truthEnergySelected[energyBin];
        if (addition.truthEnergyCounts[energyBin].size() >
            target.truthEnergyCounts[energyBin].size()) {
            target.truthEnergyCounts[energyBin].resize(
                addition.truthEnergyCounts[energyBin].size(), 0.0);
        }
        for (std::size_t index = 0;
             index < addition.truthEnergyCounts[energyBin].size(); ++index) {
            target.truthEnergyCounts[energyBin][index] +=
                addition.truthEnergyCounts[energyBin][index];
        }
    }
}

std::map<double, std::vector<McNode>> readGrid(const fs::path &input,
                                               bool poolIdenticalNodes) {
    const fs::path path = requireFile(input);
    std::ifstream stream(path);
    if (!stream) throw std::runtime_error("Cannot read " + path.string());
    std::string line;
    if (!std::getline(stream, line)) throw std::runtime_error("Empty grid TSV");
    const auto header = split(line, '\t');
    std::map<std::string, std::size_t> column;
    for (std::size_t index = 0; index < header.size(); ++index) column[header[index]] = index;
    for (const char *required : {"position_mm", "reflectivity", "mc_root"}) {
        if (!column.count(required)) throw std::runtime_error("Grid lacks column " + std::string(required));
    }
    std::map<double, std::vector<McNode>> result;
    int lineNumber = 1;
    while (std::getline(stream, line)) {
        ++lineNumber;
        if (line.empty() || line[0] == '#') continue;
        const auto fields = split(line, '\t');
        if (fields.size() != header.size()) {
            throw std::runtime_error("Malformed grid TSV line " + std::to_string(lineNumber));
        }
        const double x = parseDouble(fields[column["position_mm"]], "position_mm");
        const double reflectivity = parseDouble(fields[column["reflectivity"]], "reflectivity");
        fs::path rootPath = fields[column["mc_root"]];
        if (rootPath.is_relative()) rootPath = path.parent_path() / rootPath;
        result[x].push_back(readMcNode(x, reflectivity, rootPath));
    }
    const std::array<double, 3> requiredPositions{-400.0, 0.0, 400.0};
    std::vector<double> reference;
    for (const double x : requiredPositions) {
        if (!result.count(x)) throw std::runtime_error("Grid lacks position " + std::to_string(x));
        auto &nodes = result[x];
        std::sort(nodes.begin(), nodes.end(), [](const McNode &a, const McNode &b) {
            return a.reflectivity < b.reflectivity;
        });
        std::vector<McNode> uniqueNodes;
        for (const auto &node : nodes) {
            if (uniqueNodes.empty() ||
                std::abs(uniqueNodes.back().reflectivity - node.reflectivity) > 1e-12) {
                uniqueNodes.push_back(node);
            } else {
                if (!poolIdenticalNodes) {
                    throw std::runtime_error(
                        "Duplicate reflectivity at position " + std::to_string(x) +
                        "; pass --pool-identical-nodes only for independently seeded, "
                        "provenance-validated samples");
                }
                mergeMcNode(uniqueNodes.back(), node);
            }
        }
        nodes = std::move(uniqueNodes);
        std::vector<double> values;
        for (const auto &node : nodes) values.push_back(node.reflectivity);
        if (values.size() < 2) throw std::runtime_error("At least two reflectivity nodes are required");
        if (reference.empty()) reference = values;
        else if (reference != values) throw std::runtime_error("Reflectivity nodes differ by position");
    }
    if (result.size() != requiredPositions.size()) {
        throw std::runtime_error("Grid must contain exactly x=-400,0,+400 mm");
    }
    return result;
}

double normalCdf(double x) {
    return 0.5 * std::erfc(-x / std::sqrt(2.0));
}

Spectrum smearCounts(const McNode &node, double resolution, double binWidth, double xMax,
                     double normalizationLow =
                         std::numeric_limits<double>::quiet_NaN(),
                     double normalizationHigh =
                         std::numeric_limits<double>::quiet_NaN()) {
    Spectrum result = emptySpectrum(binWidth, xMax);
    auto visitKernel = [&](std::size_t n, auto &&visitor) {
        const double sigma = resolution * std::sqrt(static_cast<double>(n));
        const double coordinate = static_cast<double>(n);
        if (sigma < 1.0e-10) {
            const double edgeCoordinate = (coordinate - result.xMin) / binWidth;
            const double nearestEdge = std::round(edgeCoordinate);
            if (std::abs(edgeCoordinate - nearestEdge) < 1e-12) {
                // A delta exactly on an analysis-bin edge is split symmetrically,
                // matching the r->0+ Gaussian limit (relevant for odd n at width 2).
                visitor(static_cast<int>(nearestEdge) - 1, 0.5);
                visitor(static_cast<int>(nearestEdge), 0.5);
            } else {
                visitor(static_cast<int>(std::floor(edgeCoordinate)), 1.0);
            }
            return;
        }
        const int first = std::max(0, static_cast<int>(std::floor(
            (coordinate - 7.0 * sigma - result.xMin) / binWidth)));
        const int last = std::min(result.bins() - 1,
                                  static_cast<int>(std::floor(
                                      (coordinate + 7.0 * sigma - result.xMin) /
                                      binWidth)));
        for (int bin = first; bin <= last; ++bin) {
            const double low = result.xMin + bin * binWidth;
            const double high = low + binWidth;
            const double probability = normalCdf((high - coordinate) / sigma) -
                                       normalCdf((low - coordinate) / sigma);
            visitor(bin, probability);
        }
    };
    for (std::size_t n = 0; n < node.integerCounts.size(); ++n) {
        const double events = node.integerCounts[n];
        if (!(events > 0.0)) continue;
        visitKernel(n, [&](int bin, double probability) {
            if (bin < 0 || bin >= result.bins() || !(probability > 0.0)) return;
            result.value[bin] += events * probability;
            // One MC event contributes probability p to this deterministically
            // integrated kernel bin, hence the event-Poisson sumw2 is N*p^2.
            result.variance[bin] += events * probability * probability;
        });
    }

    if (std::isfinite(normalizationLow) && std::isfinite(normalizationHigh)) {
        if (!(normalizationHigh > normalizationLow)) {
            throw std::runtime_error("Invalid template normalization window");
        }
        result.normalizationLow = normalizationLow;
        result.normalizationHigh = normalizationHigh;
        result.normalizedVariance.assign(result.bins(), 0.0);
        double total = 0.0;
        for (int bin = 0; bin < result.bins(); ++bin) {
            const double x = result.center(bin);
            if (x >= normalizationLow && x < normalizationHigh) {
                total += result.value[bin];
            }
        }
        if (!(total > 0.0)) {
            throw std::runtime_error("Empty MC template normalization window");
        }
        std::vector<double> covarianceWithTotal(result.bins(), 0.0);
        double totalVariance = 0.0;
        std::vector<std::pair<int, double>> kernel;
        for (std::size_t n = 0; n < node.integerCounts.size(); ++n) {
            const double events = node.integerCounts[n];
            if (!(events > 0.0)) continue;
            kernel.clear();
            double windowProbability = 0.0;
            visitKernel(n, [&](int bin, double probability) {
                if (bin < 0 || bin >= result.bins() || !(probability > 0.0)) return;
                kernel.emplace_back(bin, probability);
                const double x = result.center(bin);
                if (x >= normalizationLow && x < normalizationHigh) {
                    windowProbability += probability;
                }
            });
            totalVariance += events * windowProbability * windowProbability;
            for (const auto &[bin, probability] : kernel) {
                covarianceWithTotal[bin] +=
                    events * probability * windowProbability;
            }
        }
        const double totalSquared = total * total;
        const double totalFourth = totalSquared * totalSquared;
        for (int bin = 0; bin < result.bins(); ++bin) {
            const double numerator =
                totalSquared * result.variance[bin] -
                2.0 * total * result.value[bin] * covarianceWithTotal[bin] +
                result.value[bin] * result.value[bin] * totalVariance;
            result.normalizedVariance[bin] = std::max(0.0, numerator / totalFourth);
        }
    }
    return result;
}

using SmearedBank = std::map<double, std::vector<Spectrum>>;

SmearedBank smearBank(const std::map<double, std::vector<McNode>> &grid,
                      double resolution, const Options &options) {
    SmearedBank result;
    for (const auto &[x, nodes] : grid) {
        std::size_t positionIndex = 0;
        if (x == -400.0) positionIndex = 0;
        else if (x == 0.0) positionIndex = 1;
        else if (x == 400.0) positionIndex = 2;
        else throw std::runtime_error("Unknown MC position in smearBank");
        auto &spectra = result[x];
        spectra.reserve(nodes.size());
        for (const auto &node : nodes) {
            spectra.push_back(smearCounts(
                node, resolution, options.binWidth, options.xMax,
                options.windowLow[positionIndex], options.windowHigh[positionIndex]));
        }
    }
    return result;
}

void verifyZeroWidthContinuity(const std::map<double, std::vector<McNode>> &grid,
                               const Options &options) {
    double maximumFractionalL1 = 0.0;
    double maximumMeanError = 0.0;
    std::vector<double> widths{0.5, 1.0, 2.0, options.binWidth};
    std::sort(widths.begin(), widths.end());
    widths.erase(std::unique(widths.begin(), widths.end()), widths.end());
    for (const double width : widths) {
        for (const auto &[x, nodes] : grid) {
            (void)x;
            for (const auto &node : nodes) {
                McNode interiorNode = node;
                for (std::size_t n = 0; n < interiorNode.integerCounts.size(); ++n) {
                    if (static_cast<double>(n) < 4.0 ||
                        static_cast<double>(n) > options.xMax - 4.0) {
                        interiorNode.integerCounts[n] = 0.0;
                    }
                }
                const Spectrum zero = smearCounts(interiorNode, 0.0, width,
                                                  options.xMax);
                const Spectrum tiny = smearCounts(interiorNode, 1e-6, width,
                                                  options.xMax);
                double normalization = 0.0;
                double difference = 0.0;
                double zeroMoment = 0.0;
                double tinyMoment = 0.0;
                for (int bin = 0; bin < zero.bins(); ++bin) {
                    normalization += zero.value[bin];
                    difference += std::abs(zero.value[bin] - tiny.value[bin]);
                    zeroMoment += zero.value[bin] * zero.center(bin);
                    tinyMoment += tiny.value[bin] * tiny.center(bin);
                }
                double latentEvents = 0.0;
                double latentMoment = 0.0;
                for (std::size_t n = 0; n < interiorNode.integerCounts.size(); ++n) {
                    latentEvents += interiorNode.integerCounts[n];
                    latentMoment += interiorNode.integerCounts[n] *
                                    static_cast<double>(n);
                }
                if (!(normalization > 0.0) ||
                    std::abs(normalization - latentEvents) > 1e-9 * latentEvents) {
                    throw std::runtime_error("Kernel self-test lost MC normalization");
                }
                const double latentMean = latentMoment / latentEvents;
                maximumMeanError = std::max({maximumMeanError,
                    std::abs(zeroMoment / normalization - latentMean),
                    std::abs(tinyMoment / normalization - latentMean)});
                maximumFractionalL1 = std::max(maximumFractionalL1,
                                               difference / normalization);
            }
        }
    }
    if (maximumFractionalL1 > 1e-10) {
        throw std::runtime_error("Resolution kernel is discontinuous at r=0: fractional L1=" +
                                 std::to_string(maximumFractionalL1));
    }
    if (maximumMeanError > 1e-10) {
        throw std::runtime_error("Physical PE kernel mean depends on binning: max error=" +
                                 std::to_string(maximumMeanError));
    }
}

Spectrum interpolateTemplate(const std::vector<McNode> &nodes,
                             const std::vector<Spectrum> &spectra,
                             double reflectivity) {
    if (nodes.size() != spectra.size() || nodes.empty()) {
        throw std::runtime_error("Invalid template bank");
    }
    if (reflectivity < nodes.front().reflectivity - 1e-12 ||
        reflectivity > nodes.back().reflectivity + 1e-12) {
        throw std::runtime_error("Reflectivity lies outside simulated grid");
    }
    auto upper = std::upper_bound(nodes.begin(), nodes.end(), reflectivity,
                                  [](double value, const McNode &node) {
                                      return value < node.reflectivity;
                                  });
    if (upper == nodes.begin()) return spectra.front();
    if (upper == nodes.end()) return spectra.back();
    const std::size_t highIndex = static_cast<std::size_t>(upper - nodes.begin());
    const std::size_t lowIndex = highIndex - 1;
    const double lowR = nodes[lowIndex].reflectivity;
    const double highR = nodes[highIndex].reflectivity;
    const double weight = (reflectivity - lowR) / (highR - lowR);
    if (weight < 1e-12) return spectra[lowIndex];
    if (1.0 - weight < 1e-12) return spectra[highIndex];

    // One-dimensional quantile (CDF-transport) morph.  A vertical mixture of
    // adjacent PE spectra creates a physically false two-population broadening
    // and biases both R_eff and the fitted resolution.  Treating each input bin
    // as uniform density makes both quantile functions piecewise linear.  The
    // merged CDF breakpoints below integrate every piece exactly, avoiding the
    // sawtooth objective produced by finite quantile sampling.
    Spectrum result = emptySpectrum(spectra.front().binWidth, spectra.front().xMax);
    const double lowTotal = std::accumulate(spectra[lowIndex].value.begin(),
                                            spectra[lowIndex].value.end(), 0.0);
    const double highTotal = std::accumulate(spectra[highIndex].value.begin(),
                                             spectra[highIndex].value.end(), 0.0);
    if (!(lowTotal > 0.0 && highTotal > 0.0)) {
        throw std::runtime_error("Empty adjacent template for CDF transport");
    }
    const auto &lowSpectrum = spectra[lowIndex];
    const auto &highSpectrum = spectra[highIndex];
    int lowBin = 0;
    int highBin = 0;
    while (lowBin < lowSpectrum.bins() && lowSpectrum.value[lowBin] <= 0.0) ++lowBin;
    while (highBin < highSpectrum.bins() && highSpectrum.value[highBin] <= 0.0) ++highBin;
    if (lowBin == lowSpectrum.bins() || highBin == highSpectrum.bins()) {
        throw std::runtime_error("Empty adjacent transport spectrum");
    }
    double lowCdfBefore = 0.0;
    double highCdfBefore = 0.0;
    double lowCdfAfter = lowSpectrum.value[lowBin] / lowTotal;
    double highCdfAfter = highSpectrum.value[highBin] / highTotal;
    double probability = 0.0;
    auto quantileCoordinate = [&](int bin, double before, double after, double u) {
        const double fraction = std::clamp((u - before) /
                                           std::max(1e-300, after - before), 0.0, 1.0);
        return result.xMin + (bin + fraction) * result.binWidth;
    };
    auto depositUniform = [&](double first, double last, double mass) {
        if (!(mass > 0.0)) return;
        if (last < first) std::swap(first, last);
        if (last - first < 1e-12 * result.binWidth) {
            fill(result, 0.5 * (first + last), mass);
            return;
        }
        const int firstBin = std::max(0, static_cast<int>(std::floor(
            (first - result.xMin) / result.binWidth)));
        const int lastBin = std::min(result.bins() - 1,
                                     static_cast<int>(std::floor(
                                         (std::nextafter(
                                              last,
                                              -std::numeric_limits<double>::infinity()) -
                                          result.xMin) / result.binWidth)));
        for (int bin = firstBin; bin <= lastBin; ++bin) {
            const double binLow = result.xMin + bin * result.binWidth;
            const double binHigh = binLow + result.binWidth;
            const double overlap = std::max(0.0, std::min(last, binHigh) -
                                                  std::max(first, binLow));
            if (overlap > 0.0) {
                const double binMass = mass * overlap / (last - first);
                result.value[bin] += binMass;
                result.variance[bin] += binMass * binMass;
            }
        }
    };
    while (probability < 1.0 - 1e-13) {
        const double nextProbability = std::min({1.0, lowCdfAfter, highCdfAfter});
        if (!(nextProbability > probability + 1e-15)) {
            if (lowCdfAfter <= probability + 1e-13) {
                lowCdfBefore = lowCdfAfter;
                do {
                    ++lowBin;
                } while (lowBin < lowSpectrum.bins() && lowSpectrum.value[lowBin] <= 0.0);
                if (lowBin < lowSpectrum.bins()) {
                    lowCdfAfter += lowSpectrum.value[lowBin] / lowTotal;
                } else {
                    lowCdfAfter = 1.0;
                }
            }
            if (highCdfAfter <= probability + 1e-13) {
                highCdfBefore = highCdfAfter;
                do {
                    ++highBin;
                } while (highBin < highSpectrum.bins() && highSpectrum.value[highBin] <= 0.0);
                if (highBin < highSpectrum.bins()) {
                    highCdfAfter += highSpectrum.value[highBin] / highTotal;
                } else {
                    highCdfAfter = 1.0;
                }
            }
            continue;
        }
        const double lowFirst = quantileCoordinate(lowBin, lowCdfBefore, lowCdfAfter,
                                                   probability);
        const double lowLast = quantileCoordinate(lowBin, lowCdfBefore, lowCdfAfter,
                                                  nextProbability);
        const double highFirst = quantileCoordinate(highBin, highCdfBefore, highCdfAfter,
                                                    probability);
        const double highLast = quantileCoordinate(highBin, highCdfBefore, highCdfAfter,
                                                   nextProbability);
        depositUniform((1.0 - weight) * lowFirst + weight * highFirst,
                       (1.0 - weight) * lowLast + weight * highLast,
                       nextProbability - probability);
        probability = nextProbability;
    }
    return result;
}

struct EndpointResolution {
    double meanNpe = 0.0;
    double sigmaNpe = 0.0;
    double central68HalfWidthNpe = 0.0;
    double localSlopeNpePerMeV = 0.0;
    double fractional = 0.0;
    double fractionalCentral68 = 0.0;
    double intrinsicFractional = 0.0;
    double intrinsicFractionalCentral68 = 0.0;
    double addedFractionalQuadrature = 0.0;
    double interpolatedSelectedEvents = 0.0;
};

struct TruthResponse {
    double mean = 0.0;
    double sigma = 0.0;
    double q16 = 0.0;
    double q84 = 0.0;
    double selected = 0.0;
};

TruthResponse truthResponse(const std::vector<McNode> &nodes, int energyBin,
                            double reflectivity, double resolution,
                            const Options &options) {
    std::vector<Spectrum> spectra;
    spectra.reserve(nodes.size());
    for (const auto &node : nodes) {
        if (node.truthEnergySelected[energyBin] < 20 ||
            node.truthEnergyCounts[energyBin].empty()) {
            throw std::runtime_error("Too few events in truth-energy bin " +
                                     std::to_string(energyBin) + " in " + node.path.string());
        }
        McNode endpointNode = node;
        endpointNode.integerCounts = node.truthEnergyCounts[energyBin];
        Spectrum spectrum = smearCounts(endpointNode, resolution, options.binWidth,
                                        options.xMax);
        const double integral = std::accumulate(spectrum.value.begin(), spectrum.value.end(), 0.0);
        if (!(integral > 0.0)) {
            throw std::runtime_error("Empty truth-endpoint response in " + node.path.string());
        }
        for (int bin = 0; bin < spectrum.bins(); ++bin) {
            spectrum.value[bin] /= integral;
            spectrum.variance[bin] /= integral * integral;
        }
        spectra.push_back(std::move(spectrum));
    }
    const Spectrum interpolated = interpolateTemplate(nodes, spectra, reflectivity);
    TruthResponse result;
    double probability = 0.0;
    double secondMoment = 0.0;
    for (int bin = 0; bin < interpolated.bins(); ++bin) {
        const double weight = interpolated.value[bin];
        const double x = interpolated.center(bin);
        probability += weight;
        result.mean += weight * x;
        secondMoment += weight * x * x;
    }
    if (!(probability > 0.0)) throw std::runtime_error("Empty interpolated endpoint response");
    result.mean /= probability;
    secondMoment /= probability;
    result.sigma = std::sqrt(std::max(0.0, secondMoment - result.mean * result.mean));
    auto quantile = [&](double targetProbability) {
        double cumulative = 0.0;
        for (int bin = 0; bin < interpolated.bins(); ++bin) {
            const double mass = interpolated.value[bin] / probability;
            if (mass > 0.0 && cumulative + mass >= targetProbability) {
                const double fraction = std::clamp((targetProbability - cumulative) / mass,
                                                   0.0, 1.0);
                return interpolated.xMin + (bin + fraction) * interpolated.binWidth;
            }
            cumulative += mass;
        }
        return interpolated.xMax;
    };
    result.q16 = quantile(0.16);
    result.q84 = quantile(0.84);
    auto upper = std::upper_bound(nodes.begin(), nodes.end(), reflectivity,
                                  [](double value, const McNode &node) {
                                      return value < node.reflectivity;
                                  });
    if (upper == nodes.begin()) {
        result.selected = nodes.front().truthEnergySelected[energyBin];
    } else if (upper == nodes.end()) {
        result.selected = nodes.back().truthEnergySelected[energyBin];
    } else {
        const std::size_t hi = static_cast<std::size_t>(upper - nodes.begin());
        const std::size_t lo = hi - 1;
        const double weight = (reflectivity - nodes[lo].reflectivity) /
                              (nodes[hi].reflectivity - nodes[lo].reflectivity);
        result.selected = (1.0 - weight) * nodes[lo].truthEnergySelected[energyBin] +
                          weight * nodes[hi].truthEnergySelected[energyBin];
    }
    return result;
}

EndpointResolution endpointResolution(const std::vector<McNode> &nodes,
                                      double reflectivity, double resolution,
                                      const Options &options) {
    // 430--520 keV in 5-keV truth bins.  Bin 9 is [475,480) keV and brackets
    // the 477.334-keV Cs Compton endpoint.  The neighboring-bin central
    // derivative converts charge width to energy width without assuming that
    // mean NPE is exactly proportional to deposited energy.
    constexpr int endpointBin = 9;
    constexpr double endpointEnergyMeV = 0.477334;
    std::array<TruthResponse, 18> total;
    std::array<TruthResponse, 18> intrinsic;
    for (int energyBin = 0; energyBin < 18; ++energyBin) {
        total[energyBin] = truthResponse(nodes, energyBin, reflectivity, resolution, options);
        intrinsic[energyBin] = truthResponse(nodes, energyBin, reflectivity, 0.0, options);
    }
    EndpointResolution result;
    result.meanNpe = total[endpointBin].mean;
    result.sigmaNpe = total[endpointBin].sigma;
    result.central68HalfWidthNpe = 0.5 * (total[endpointBin].q84 -
                                          total[endpointBin].q16);
    auto weightedSlope = [&](const std::array<TruthResponse, 18> &responses) {
        double sumWeight = 0.0;
        double sumX = 0.0;
        double sumY = 0.0;
        double sumXX = 0.0;
        double sumXY = 0.0;
        for (int energyBin = 0; energyBin < 18; ++energyBin) {
            const double energy = 0.4325 + 0.005 * energyBin;
            const double x = energy - endpointEnergyMeV;
            const double weight = responses[energyBin].selected;
            sumWeight += weight;
            sumX += weight * x;
            sumY += weight * responses[energyBin].mean;
            sumXX += weight * x * x;
            sumXY += weight * x * responses[energyBin].mean;
        }
        const double denominator = sumWeight * sumXX - sumX * sumX;
        return (sumWeight * sumXY - sumX * sumY) / denominator;
    };
    result.localSlopeNpePerMeV = weightedSlope(total);
    const double intrinsicSlope = weightedSlope(intrinsic);
    if (!(result.localSlopeNpePerMeV > 0.0 && intrinsicSlope > 0.0)) {
        throw std::runtime_error("Non-positive local NPE-vs-energy slope");
    }
    result.fractional = result.sigmaNpe /
                        (endpointEnergyMeV * result.localSlopeNpePerMeV);
    result.fractionalCentral68 = result.central68HalfWidthNpe /
                                 (endpointEnergyMeV * result.localSlopeNpePerMeV);
    result.intrinsicFractional = intrinsic[endpointBin].sigma /
                                 (endpointEnergyMeV * intrinsicSlope);
    result.intrinsicFractionalCentral68 =
        0.5 * (intrinsic[endpointBin].q84 - intrinsic[endpointBin].q16) /
        (endpointEnergyMeV * intrinsicSlope);
    result.addedFractionalQuadrature = std::sqrt(std::max(
        0.0, result.fractional * result.fractional -
             result.intrinsicFractional * result.intrinsicFractional));
    result.interpolatedSelectedEvents = total[endpointBin].selected;
    return result;
}

double poissonDevianceTerm(double observed, double expected) {
    if (!(expected > 0.0)) return std::numeric_limits<double>::infinity();
    if (!(observed > 0.0)) return 2.0 * expected;
    return 2.0 * (expected - observed + observed * std::log(observed / expected));
}

double profileSharedOffMean(int bin, const std::array<DataPosition, 3> &data,
                            const std::array<Spectrum, 3> &probability,
                            const std::array<double, 3> &areas) {
    // The same measured off spectrum is shared by all three source runs.  Its
    // latent mean b_i therefore appears once, while each active on spectrum has
    // its own alpha_p=T_on/T_off and signal A_p*T_pi.
    const double observedOff = data[0].backgroundExpected.value[bin] /
                               data[0].backgroundScale;
    auto derivativeAndCurvature = [&](double offMean) {
        double value = 1.0 - observedOff / offMean;
        double curvature = observedOff / (offMean * offMean);
        for (std::size_t position = 0; position < data.size(); ++position) {
            const double x = data[position].source.total.center(bin);
            if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
            const double alpha = data[position].backgroundScale;
            const double signal = areas[position] * probability[position].value[bin];
            const double expected = std::max(1e-15, signal + alpha * offMean);
            const double observed = data[position].source.total.value[bin];
            value += alpha * (1.0 - observed / expected);
            curvature += alpha * alpha * observed / (expected * expected);
        }
        return std::pair<double, double>{value, curvature};
    };
    double offMean = std::max(1e-6, observedOff + 0.5);
    for (int iteration = 0; iteration < 20; ++iteration) {
        const auto [gradient, curvature] = derivativeAndCurvature(offMean);
        if (!(curvature > 0.0)) break;
        double candidate = offMean - gradient / curvature;
        if (!(candidate > 0.0) || !std::isfinite(candidate)) candidate = 0.5 * offMean;
        if (std::abs(candidate - offMean) < 1e-11 * std::max(1.0, offMean)) {
            offMean = candidate;
            break;
        }
        offMean = candidate;
    }
    return std::max(1e-15, offMean);
}

struct ProfiledFiniteMcBin {
    double offMean = 0.0;
    std::array<double, 3> templateProbability{};
    std::array<bool, 3> constrained{};
    double deviance = std::numeric_limits<double>::infinity();
};

bool positionActiveInBin(std::size_t position, int bin,
                         const std::array<DataPosition, 3> &data) {
    const double x = data[position].source.total.center(bin);
    return x >= data[position].fitLow && x < data[position].fitHigh;
}

double kernelBinProbability(std::size_t n, double resolution,
                            const Spectrum &axis, int bin) {
    if (bin < 0 || bin >= axis.bins()) return 0.0;
    const double coordinate = static_cast<double>(n);
    const double sigma = resolution * std::sqrt(coordinate);
    const double low = axis.xMin + static_cast<double>(bin) * axis.binWidth;
    const double high = low + axis.binWidth;
    if (sigma < 1.0e-10) {
        const double edgeCoordinate = (coordinate - axis.xMin) / axis.binWidth;
        const double nearestEdge = std::round(edgeCoordinate);
        if (std::abs(edgeCoordinate - nearestEdge) < 1e-12) {
            return (bin == static_cast<int>(nearestEdge) - 1 ||
                    bin == static_cast<int>(nearestEdge)) ? 0.5 : 0.0;
        }
        return bin == static_cast<int>(std::floor(edgeCoordinate)) ? 1.0 : 0.0;
    }
    return std::max(0.0,
                    normalCdf((high - coordinate) / sigma) -
                    normalCdf((low - coordinate) / sigma));
}

// Full finite-MC likelihood at a direct optical node.  The latent variables are
// the unsmeared integer-PE expectations lambda_n, not independent output-bin
// template heights.  Consequently a fluctuation of lambda_n is propagated to
// every charge bin through the same K_i(n,a), retaining the off-diagonal MC
// covariance that an output-bin BB-lite construction discards.
struct LatentPositionModel {
    const McNode *node = nullptr;
    double alpha = 0.0;
    std::vector<int> bins;
    std::vector<int> binToLocal;
    std::vector<double> observed;
    std::vector<std::size_t> integerNpe;
    std::vector<double> mcObserved;
    std::vector<double> lambda;
    std::vector<double> kernelMass;
    std::vector<std::vector<double>> kernel;
    std::vector<double> basePrediction;
    double exposureScale = 1.0;
};

void updateLatentBase(LatentPositionModel &model) {
    std::fill(model.basePrediction.begin(), model.basePrediction.end(), 0.0);
    for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
        const double expectation = model.lambda[latent];
        if (!(expectation > 0.0)) continue;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            model.basePrediction[local] += expectation * model.kernel[latent][local];
        }
    }
}

LatentPositionModel buildLatentPosition(const DataPosition &data,
                                        const McNode &node, double resolution,
                                        double binWidth, double xMax) {
    LatentPositionModel model;
    model.node = &node;
    model.alpha = data.backgroundScale;
    const Spectrum axis = emptySpectrum(binWidth, xMax);
    model.binToLocal.assign(axis.bins(), -1);
    for (int bin = 0; bin < axis.bins(); ++bin) {
        const double x = axis.center(bin);
        if (!(x >= data.fitLow && x < data.fitHigh)) continue;
        model.binToLocal[bin] = static_cast<int>(model.bins.size());
        model.bins.push_back(bin);
        model.observed.push_back(data.source.total.value[bin]);
    }
    model.basePrediction.assign(model.bins.size(), 0.0);

    const std::size_t observedMaximum = node.integerCounts.empty()
        ? 0 : node.integerCounts.size() - 1;
    // Beyond the largest observed MC count, retain every zero-count latent n
    // that can enter the fit window at >~1e-12 Gaussian probability.  This
    // avoids conditioning on the sampled endpoint of the integer-NPE support.
    const double zTail = 7.5;
    const double y = 0.5 * (zTail * resolution +
        std::sqrt(zTail * zTail * resolution * resolution + 4.0 * data.fitHigh));
    const std::size_t tailMaximum = static_cast<std::size_t>(
        std::ceil(y * y + 2.0 * std::max(1.0, resolution)));
    const std::size_t maximumNpe = std::max(observedMaximum, tailMaximum);
    for (std::size_t n = 1; n <= maximumNpe; ++n) {
        std::vector<double> row(model.bins.size(), 0.0);
        double mass = 0.0;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            row[local] = kernelBinProbability(n, resolution, axis, model.bins[local]);
            mass += row[local];
        }
        if (!(mass > 1.0e-14)) continue;
        const double observed = n < node.integerCounts.size()
            ? node.integerCounts[n] : 0.0;
        model.integerNpe.push_back(n);
        model.mcObserved.push_back(observed);
        model.lambda.push_back(observed > 0.0 ? observed : 1.0e-12);
        model.kernelMass.push_back(mass);
        model.kernel.push_back(std::move(row));
    }
    if (model.lambda.empty()) {
        throw std::runtime_error("No latent integer-NPE support in fit window at " +
                                 data.label);
    }
    updateLatentBase(model);
    double simulatedWindow = std::accumulate(model.basePrediction.begin(),
                                             model.basePrediction.end(), 0.0);
    double observedWindow = std::accumulate(model.observed.begin(),
                                            model.observed.end(), 0.0);
    double expectedBackground = 0.0;
    for (const int bin : model.bins) {
        expectedBackground += data.backgroundExpected.value[bin];
    }
    model.exposureScale = std::max(1.0, observedWindow - expectedBackground) /
                          std::max(1.0e-12, simulatedWindow);
    return model;
}

double latentPositionDeviance(const LatentPositionModel &model,
                              const std::vector<double> &offMean) {
    double value = 0.0;
    for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
        value += poissonDevianceTerm(model.mcObserved[latent],
                                     std::max(1.0e-300, model.lambda[latent]));
    }
    for (std::size_t local = 0; local < model.bins.size(); ++local) {
        const int bin = model.bins[local];
        const double expected = model.exposureScale * model.basePrediction[local] +
                                model.alpha * offMean[bin];
        value += poissonDevianceTerm(model.observed[local],
                                     std::max(1.0e-300, expected));
    }
    return value;
}

double fullLatentDeviance(const std::array<LatentPositionModel, 3> &models,
                          const Spectrum &rawOff,
                          const std::vector<double> &offMean,
                          const std::vector<bool> &activeBin) {
    double value = 0.0;
    for (int bin = 0; bin < rawOff.bins(); ++bin) {
        if (activeBin[bin]) {
            value += poissonDevianceTerm(rawOff.value[bin],
                                         std::max(1.0e-300, offMean[bin]));
        }
    }
    for (const auto &model : models) value += latentPositionDeviance(model, offMean);
    return value;
}

void profileLatentBackground(const std::array<LatentPositionModel, 3> &models,
                             const Spectrum &rawOff,
                             const std::vector<bool> &activeBin,
                             std::vector<double> &offMean) {
    for (int bin = 0; bin < rawOff.bins(); ++bin) {
        if (!activeBin[bin]) continue;
        const double observedOff = rawOff.value[bin];
        double value = std::max(1.0e-9, offMean[bin]);
        for (int iteration = 0; iteration < 60; ++iteration) {
            double gradient = 1.0 - observedOff / value;
            double curvature = observedOff / (value * value);
            for (const auto &model : models) {
                const int local = model.binToLocal[bin];
                if (local < 0) continue;
                const double signal = model.exposureScale *
                                      model.basePrediction[local];
                const double expected = std::max(1.0e-300,
                    signal + model.alpha * value);
                gradient += model.alpha *
                            (1.0 - model.observed[local] / expected);
                curvature += model.alpha * model.alpha * model.observed[local] /
                             (expected * expected);
            }
            if (!(curvature > 0.0 && std::isfinite(curvature))) break;
            double step = gradient / curvature;
            if (!std::isfinite(step) || value - step <= 0.0) step = 0.5 * value;
            const double candidate = std::max(1.0e-12, value - step);
            if (std::abs(candidate - value) <=
                2.0e-12 * std::max(1.0, value)) {
                value = candidate;
                break;
            }
            value = candidate;
        }
        offMean[bin] = value;
    }
}

void profileLatentExposure(LatentPositionModel &model,
                           const std::vector<double> &offMean) {
    auto objective = [&](double scale) {
        double value = 0.0;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            const double expected = scale * model.basePrediction[local] +
                                    model.alpha * offMean[model.bins[local]];
            value += poissonDevianceTerm(model.observed[local],
                                         std::max(1.0e-300, expected));
        }
        return value;
    };
    double scale = std::max(1.0e-15, model.exposureScale);
    double current = objective(scale);
    for (int iteration = 0; iteration < 50; ++iteration) {
        double gradient = 0.0;
        double curvature = 0.0;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            const double base = model.basePrediction[local];
            const double expected = std::max(1.0e-300,
                scale * base + model.alpha * offMean[model.bins[local]]);
            gradient += base * (1.0 - model.observed[local] / expected);
            curvature += model.observed[local] * base * base /
                         (expected * expected);
        }
        if (!(curvature > 0.0 && std::isfinite(curvature))) break;
        const double newton = gradient / curvature;
        double multiplier = 1.0;
        bool accepted = false;
        for (int line = 0; line < 50; ++line) {
            const double candidate = scale - multiplier * newton;
            if (candidate > 0.0 && std::isfinite(candidate)) {
                const double candidateValue = objective(candidate);
                if (candidateValue <= current + 1.0e-10) {
                    scale = candidate;
                    current = candidateValue;
                    accepted = true;
                    break;
                }
            }
            multiplier *= 0.5;
        }
        if (!accepted || std::abs(multiplier * newton) <=
                         2.0e-12 * std::max(1.0, scale)) break;
    }
    model.exposureScale = scale;
}

void profileLatentScaleGauge(LatentPositionModel &model) {
    // The on prediction is invariant under lambda_n -> c*lambda_n and
    // exposure -> exposure/c.  Alternating those two blocks without treating
    // this exact gauge direction converges very slowly when the data/MC common
    // normalization differs. Along the invariant direction the MC auxiliary
    // likelihood has the analytic minimum c=sum(m_n)/sum(lambda_n).
    const double observed = std::accumulate(model.mcObserved.begin(),
                                            model.mcObserved.end(), 0.0);
    const double fitted = std::accumulate(model.lambda.begin(),
                                          model.lambda.end(), 0.0);
    if (!(observed > 0.0 && fitted > 0.0)) return;
    const double factor = observed / fitted;
    if (!(factor > 0.0 && std::isfinite(factor))) return;
    for (double &value : model.lambda) value *= factor;
    for (double &value : model.basePrediction) value *= factor;
    model.exposureScale /= factor;
}

double latentLambdaObjective(const LatentPositionModel &model,
                             const std::vector<double> &candidate,
                             const std::vector<double> &offMean,
                             std::vector<double> *candidateBase = nullptr) {
    std::vector<double> base(model.bins.size(), 0.0);
    double value = 0.0;
    for (std::size_t latent = 0; latent < candidate.size(); ++latent) {
        value += poissonDevianceTerm(model.mcObserved[latent],
                                     std::max(1.0e-300, candidate[latent]));
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            base[local] += candidate[latent] * model.kernel[latent][local];
        }
    }
    for (std::size_t local = 0; local < model.bins.size(); ++local) {
        const double expected = model.exposureScale * base[local] +
                                model.alpha * offMean[model.bins[local]];
        value += poissonDevianceTerm(model.observed[local],
                                     std::max(1.0e-300, expected));
    }
    if (candidateBase) *candidateBase = std::move(base);
    return value;
}

void profileLatentLambda(LatentPositionModel &model,
                         const std::vector<double> &offMean) {
    const std::size_t count = model.lambda.size();
    double current = latentLambdaObjective(model, model.lambda, offMean);
    for (int iteration = 0; iteration < 35; ++iteration) {
        std::vector<double> expected(model.bins.size(), 0.0);
        std::vector<double> weight(model.bins.size(), 0.0);
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            expected[local] = std::max(1.0e-300,
                model.exposureScale * model.basePrediction[local] +
                model.alpha * offMean[model.bins[local]]);
            weight[local] = model.observed[local] /
                            (expected[local] * expected[local]);
        }
        std::vector<double> gradient(count, 0.0);
        std::vector<double> diagonal(count, 0.0);
        std::vector<std::size_t> active;
        active.reserve(count);
        for (std::size_t latent = 0; latent < count; ++latent) {
            const double lambda = std::max(1.0e-300, model.lambda[latent]);
            gradient[latent] = 1.0 - model.mcObserved[latent] / lambda;
            diagonal[latent] = model.mcObserved[latent] / (lambda * lambda);
            for (std::size_t local = 0; local < model.bins.size(); ++local) {
                const double kernel = model.kernel[latent][local];
                gradient[latent] += model.exposureScale * kernel *
                    (1.0 - model.observed[local] / expected[local]);
                diagonal[latent] += model.exposureScale * model.exposureScale *
                    kernel * kernel * weight[local];
            }
            // Positive-count MC components form the well-conditioned Newton
            // block. Zero-count support points are handled by the projected
            // coordinate polish below, which enforces their KKT boundary
            // exactly instead of contaminating the PCG solve with singular
            // directions.
            if (model.mcObserved[latent] > 0.0) active.push_back(latent);
        }
        if (active.empty()) break;

        const std::size_t dimension = active.size();
        std::vector<double> right(dimension, 0.0);
        std::vector<double> preconditioner(dimension, 0.0);
        for (std::size_t index = 0; index < dimension; ++index) {
            right[index] = gradient[active[index]];
            preconditioner[index] = 1.0 /
                std::max(1.0e-16, diagonal[active[index]]);
        }
        auto multiply = [&](const std::vector<double> &input,
                            std::vector<double> &output) {
            output.assign(dimension, 0.0);
            std::vector<double> projected(model.bins.size(), 0.0);
            for (std::size_t index = 0; index < dimension; ++index) {
                const std::size_t latent = active[index];
                output[index] = model.mcObserved[latent] /
                    std::pow(std::max(1.0e-300, model.lambda[latent]), 2) *
                    input[index];
                for (std::size_t local = 0; local < model.bins.size(); ++local) {
                    projected[local] += model.kernel[latent][local] * input[index];
                }
            }
            for (std::size_t index = 0; index < dimension; ++index) {
                const std::size_t latent = active[index];
                for (std::size_t local = 0; local < model.bins.size(); ++local) {
                    output[index] += model.exposureScale * model.exposureScale *
                        model.kernel[latent][local] * weight[local] * projected[local];
                }
                // Only affects numerically singular zero-count directions.
                output[index] += 1.0e-14 * input[index];
            }
        };

        // Preconditioned conjugate gradients solve H delta = gradient without
        // materializing the dense K^T W K covariance block.
        std::vector<double> delta(dimension, 0.0);
        std::vector<double> residual = right;
        std::vector<double> z(dimension, 0.0);
        std::vector<double> direction(dimension, 0.0);
        for (std::size_t index = 0; index < dimension; ++index) {
            z[index] = preconditioner[index] * residual[index];
            direction[index] = z[index];
        }
        double rz = std::inner_product(residual.begin(), residual.end(), z.begin(), 0.0);
        const double initialNorm = std::sqrt(std::inner_product(
            residual.begin(), residual.end(), residual.begin(), 0.0));
        bool solved = initialNorm == 0.0;
        for (std::size_t cg = 0; !solved && cg < 4 * dimension + 20; ++cg) {
            std::vector<double> product;
            multiply(direction, product);
            const double denominator = std::inner_product(
                direction.begin(), direction.end(), product.begin(), 0.0);
            if (!(denominator > 0.0 && std::isfinite(denominator))) break;
            const double coefficient = rz / denominator;
            for (std::size_t index = 0; index < dimension; ++index) {
                delta[index] += coefficient * direction[index];
                residual[index] -= coefficient * product[index];
            }
            const double norm = std::sqrt(std::inner_product(
                residual.begin(), residual.end(), residual.begin(), 0.0));
            if (norm <= 1.0e-9 * std::max(1.0, initialNorm)) {
                solved = true;
                break;
            }
            for (std::size_t index = 0; index < dimension; ++index) {
                z[index] = preconditioner[index] * residual[index];
            }
            const double nextRz = std::inner_product(
                residual.begin(), residual.end(), z.begin(), 0.0);
            if (!(rz > 0.0 && std::isfinite(nextRz))) break;
            const double beta = nextRz / rz;
            for (std::size_t index = 0; index < dimension; ++index) {
                direction[index] = z[index] + beta * direction[index];
            }
            rz = nextRz;
        }

        const double descent = std::inner_product(
            right.begin(), right.end(), delta.begin(), 0.0);
        if (!(descent > 0.0 && std::isfinite(descent))) break;
        double multiplier = 1.0;
        bool accepted = false;
        std::vector<double> candidate = model.lambda;
        std::vector<double> candidateBase;
        double maximumRelativeStep = 0.0;
        for (int line = 0; line < 60; ++line) {
            candidate = model.lambda;
            bool positive = true;
            maximumRelativeStep = 0.0;
            for (std::size_t index = 0; index < dimension; ++index) {
                const std::size_t latent = active[index];
                const double change = multiplier * delta[index];
                candidate[latent] -= change;
                if (!(candidate[latent] > 0.0 && std::isfinite(candidate[latent]))) {
                    if (model.mcObserved[latent] == 0.0 &&
                        std::isfinite(candidate[latent])) {
                        candidate[latent] = 1.0e-12;
                    } else {
                        positive = false;
                        break;
                    }
                }
                maximumRelativeStep = std::max(maximumRelativeStep,
                    std::abs(change) / std::max(1.0, model.lambda[latent]));
            }
            if (positive) {
                const double value = latentLambdaObjective(
                    model, candidate, offMean, &candidateBase);
                if (value <= current + 1.0e-9) {
                    current = value;
                    accepted = true;
                    break;
                }
            }
            multiplier *= 0.5;
        }
        if (!accepted) break;
        model.lambda = std::move(candidate);
        model.basePrediction = std::move(candidateBase);
        if (maximumRelativeStep < 2.0e-10) break;
    }

    // Projected coordinate-Newton polish.  It is particularly important for
    // zero-observation Poisson components: their optimum may be lambda=0, and a
    // dense unconstrained Newton direction need not be feasible at that face.
    for (int sweep = 0; sweep < 100; ++sweep) {
        double maximumRelativeChange = 0.0;
        for (std::size_t latent = 0; latent < count; ++latent) {
            const double old = model.lambda[latent];
            std::vector<double> expected(model.bins.size(), 0.0);
            double gradient = 1.0 - model.mcObserved[latent] /
                                      std::max(1.0e-300, old);
            double curvature = model.mcObserved[latent] /
                               std::pow(std::max(1.0e-300, old), 2);
            for (std::size_t local = 0; local < model.bins.size(); ++local) {
                expected[local] = std::max(1.0e-300,
                    model.exposureScale * model.basePrediction[local] +
                    model.alpha * offMean[model.bins[local]]);
                const double derivative = model.exposureScale *
                                          model.kernel[latent][local];
                gradient += derivative *
                    (1.0 - model.observed[local] / expected[local]);
                curvature += model.observed[local] * derivative * derivative /
                             (expected[local] * expected[local]);
            }
            if (model.mcObserved[latent] == 0.0 && old <= 2.0e-12 &&
                gradient >= 0.0) continue;
            if (!(curvature > 0.0 && std::isfinite(curvature))) continue;
            double change = gradient / curvature;
            auto coordinateObjective = [&](double candidate) {
                double value = poissonDevianceTerm(
                    model.mcObserved[latent], std::max(1.0e-300, candidate));
                const double shift = candidate - old;
                for (std::size_t local = 0; local < model.bins.size(); ++local) {
                    const double candidateExpected = expected[local] +
                        model.exposureScale * shift * model.kernel[latent][local];
                    value += poissonDevianceTerm(model.observed[local],
                        std::max(1.0e-300, candidateExpected));
                }
                return value;
            };
            const double currentCoordinate = coordinateObjective(old);
            double multiplier = 1.0;
            double accepted = old;
            for (int line = 0; line < 60; ++line) {
                double candidate = old - multiplier * change;
                if (model.mcObserved[latent] == 0.0) {
                    candidate = std::max(1.0e-12, candidate);
                }
                if (candidate > 0.0 && std::isfinite(candidate) &&
                    coordinateObjective(candidate) <= currentCoordinate + 1.0e-11) {
                    accepted = candidate;
                    break;
                }
                multiplier *= 0.5;
            }
            if (accepted == old) continue;
            const double shift = accepted - old;
            model.lambda[latent] = accepted;
            for (std::size_t local = 0; local < model.bins.size(); ++local) {
                model.basePrediction[local] += shift * model.kernel[latent][local];
            }
            maximumRelativeChange = std::max(maximumRelativeChange,
                std::abs(shift) / std::max(1.0, old));
        }
        if (maximumRelativeChange < 2.0e-9) break;
    }
}

double latentMaximumScaledScore(const std::array<LatentPositionModel, 3> &models,
                                const Spectrum &rawOff,
                                const std::vector<double> &offMean,
                                const std::vector<bool> &activeBin,
                                bool verbose = false) {
    double maximum = 0.0;
    double maximumScale = 0.0;
    double maximumLambda = 0.0;
    double maximumBackground = 0.0;
    std::string maximumLambdaLabel;
    for (std::size_t position = 0; position < models.size(); ++position) {
        const auto &model = models[position];
        std::vector<double> expected(model.bins.size(), 0.0);
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            expected[local] = std::max(1.0e-300,
                model.exposureScale * model.basePrediction[local] +
                model.alpha * offMean[model.bins[local]]);
        }
        double scaleGradient = 0.0;
        double scaleDenominator = 0.0;
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            const double base = model.basePrediction[local];
            scaleGradient += base * (1.0 - model.observed[local] / expected[local]);
            scaleDenominator += base * (1.0 + model.observed[local] / expected[local]);
        }
        maximumScale = std::max(maximumScale, std::abs(scaleGradient) /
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
            const double scaled = violation / std::max(1.0e-300, denominator);
            if (scaled > maximumLambda) {
                maximumLambda = scaled;
                std::ostringstream label;
                label << "p=" << position << ", n=" << model.integerNpe[latent]
                      << ", m=" << model.mcObserved[latent]
                      << ", lambda=" << model.lambda[latent]
                      << ", gradient=" << gradient;
                maximumLambdaLabel = label.str();
            }
        }
    }
    for (int bin = 0; bin < rawOff.bins(); ++bin) {
        if (!activeBin[bin]) continue;
        const double b = std::max(1.0e-300, offMean[bin]);
        double gradient = 1.0 - rawOff.value[bin] / b;
        double denominator = 1.0 + rawOff.value[bin] / b;
        for (const auto &model : models) {
            const int local = model.binToLocal[bin];
            if (local < 0) continue;
            const double expected = std::max(1.0e-300,
                model.exposureScale * model.basePrediction[local] + model.alpha * b);
            gradient += model.alpha * (1.0 - model.observed[local] / expected);
            denominator += model.alpha * (1.0 + model.observed[local] / expected);
        }
        const double violation = (b <= 2.0e-12 && gradient >= 0.0)
            ? 0.0 : std::abs(gradient);
        maximumBackground = std::max(maximumBackground, violation /
            std::max(1.0e-300, denominator));
    }
    maximum = std::max({maximumScale, maximumLambda, maximumBackground});
    if (verbose) {
        std::cerr << "latent score breakdown: exposure=" << maximumScale
                  << ", lambda=" << maximumLambda
                  << " (" << maximumLambdaLabel << ")"
                  << ", background=" << maximumBackground << std::endl;
    }
    return maximum;
}

Evaluation profileJointLatent(const std::array<DataPosition, 3> &data,
                              const std::array<const McNode *, 3> &nodes,
                              double resolution, const Options &options) {
    std::array<LatentPositionModel, 3> models;
    for (std::size_t position = 0; position < data.size(); ++position) {
        models[position] = buildLatentPosition(data[position], *nodes[position],
                                              resolution, options.binWidth,
                                              options.xMax);
    }
    const Spectrum &rawOff = data[0].backgroundExpected;
    std::vector<bool> activeBin(rawOff.bins(), false);
    for (const auto &model : models) {
        for (const int bin : model.bins) activeBin[bin] = true;
    }
    std::vector<double> offMean(rawOff.bins(), 1.0);
    for (int bin = 0; bin < rawOff.bins(); ++bin) {
        offMean[bin] = data[0].backgroundExpected.value[bin] /
                       data[0].backgroundScale + 0.5;
    }
    // backgroundExpected is alpha_0 times the single measured off histogram.
    Spectrum measuredOff = emptySpectrum(options.binWidth, options.xMax);
    for (int bin = 0; bin < measuredOff.bins(); ++bin) {
        measuredOff.value[bin] = data[0].backgroundExpected.value[bin] /
                                 data[0].backgroundScale;
    }

    double previous = fullLatentDeviance(models, measuredOff, offMean, activeBin);
    double relativeChange = std::numeric_limits<double>::infinity();
    double maximumScore = std::numeric_limits<double>::infinity();
    int completedIterations = 0;
    bool converged = false;
    for (int outer = 0; outer < 200; ++outer) {
        profileLatentBackground(models, measuredOff, activeBin, offMean);
        for (auto &model : models) profileLatentExposure(model, offMean);
        for (auto &model : models) profileLatentLambda(model, offMean);
        for (auto &model : models) profileLatentScaleGauge(model);
        profileLatentBackground(models, measuredOff, activeBin, offMean);
        for (auto &model : models) profileLatentExposure(model, offMean);
        for (auto &model : models) profileLatentScaleGauge(model);
        const double current = fullLatentDeviance(models, measuredOff,
                                                 offMean, activeBin);
        if (current > previous + 1.0e-6 * std::max(1.0, std::abs(previous))) {
            throw std::runtime_error("Full latent profiler lost monotonicity");
        }
        relativeChange = std::abs(current - previous) /
                         std::max(1.0, std::abs(current));
        maximumScore = latentMaximumScaledScore(models, measuredOff,
                                                offMean, activeBin);
        previous = current;
        completedIterations = outer + 1;
        if (relativeChange < 2.0e-9 && maximumScore < 1.0e-5) {
            converged = true;
            break;
        }
    }
    if (!converged) {
        latentMaximumScaledScore(models, measuredOff, offMean, activeBin, true);
        std::ostringstream message;
        message << "Full latent profiler failed convergence gate: iterations="
                << completedIterations << ", relative deviance change="
                << relativeChange << ", max scaled score=" << maximumScore;
        throw std::runtime_error(message.str());
    }

    Evaluation result;
    result.deviance = previous;
    result.latentProfilerConverged = true;
    result.latentProfilerIterations = completedIterations;
    result.latentProfilerMaxScaledScore = maximumScore;
    result.latentProfilerRelativeDevianceChange = relativeChange;
    for (std::size_t position = 0; position < data.size(); ++position) {
        auto &nuisance = result.positions[position];
        const auto &model = models[position];
        nuisance.backgroundMultiplier = 1.0;
        nuisance.sourceExposureScale = model.exposureScale;
        nuisance.sourcePrediction = emptySpectrum(options.binWidth, options.xMax);
        nuisance.backgroundPrediction = emptySpectrum(options.binWidth, options.xMax);
        nuisance.totalPrediction = emptySpectrum(options.binWidth, options.xMax);
        for (std::size_t local = 0; local < model.bins.size(); ++local) {
            const int bin = model.bins[local];
            const double source = model.exposureScale * model.basePrediction[local];
            const double background = model.alpha * offMean[bin];
            nuisance.sourcePrediction.value[bin] = source;
            nuisance.backgroundPrediction.value[bin] = background;
            nuisance.totalPrediction.value[bin] = source + background;
            nuisance.sourceArea += source;
            ++nuisance.binsUsed;
            nuisance.deviance += poissonDevianceTerm(
                model.observed[local], source + background);
            // Conditional event-sumw2 is for plotting only; the primary
            // likelihood above profiles the full shared lambda_n covariance.
            for (std::size_t latent = 0; latent < model.lambda.size(); ++latent) {
                const double contribution = model.exposureScale *
                    model.kernel[latent][local];
                nuisance.sourcePrediction.variance[bin] +=
                    model.mcObserved[latent] * contribution * contribution;
            }
        }
    }
    return result;
}

double profileTemplateProbability(double area, double observedOn,
                                  double backgroundExpectation,
                                  double nominalProbability,
                                  double nominalVariance) {
    if (!(nominalProbability > 0.0 && nominalVariance > 0.0)) {
        return std::max(0.0, nominalProbability);
    }
    if (!(area > 0.0)) return nominalProbability;
    const double effectiveCount = nominalProbability * nominalProbability /
                                  nominalVariance;
    const double effectiveWeight = nominalVariance / nominalProbability;
    const double inverseWeight = 1.0 / effectiveWeight;
    // The stationary equation for the latent bin probability theta is a
    // quadratic after fixing the shared off mean:
    // A(1-n/(A theta+c)) + 1/w - k/theta = 0.
    const double coefficient2 = area * (area + inverseWeight);
    const double coefficient1 = backgroundExpectation * (area + inverseWeight) -
                                area * (observedOn + effectiveCount);
    const double coefficient0 = -effectiveCount * backgroundExpectation;
    const double discriminant = std::max(
        0.0, coefficient1 * coefficient1 -
             4.0 * coefficient2 * coefficient0);
    const double root = std::sqrt(discriminant);
    double theta = 0.0;
    if (coefficient1 >= 0.0) {
        const double denominator = coefficient1 + root;
        theta = denominator > 0.0 ? -2.0 * coefficient0 / denominator : 0.0;
    } else {
        theta = (-coefficient1 + root) / (2.0 * coefficient2);
    }
    return std::max(1e-300, theta);
}

ProfiledFiniteMcBin profileFiniteMcBin(
    int bin, const std::array<DataPosition, 3> &data,
    const std::array<Spectrum, 3> &probability,
    const std::array<double, 3> &areas) {
    const double observedOff = data[0].backgroundExpected.value[bin] /
                               data[0].backgroundScale;
    auto atOffMean = [&](double offMean) {
        ProfiledFiniteMcBin result;
        result.offMean = std::max(1e-300, offMean);
        result.deviance = poissonDevianceTerm(observedOff, result.offMean);
        for (std::size_t position = 0; position < data.size(); ++position) {
            if (!positionActiveInBin(position, bin, data)) continue;
            const double nominal = probability[position].value[bin];
            const double variance = probability[position].variance[bin];
            result.constrained[position] = nominal > 0.0 && variance > 0.0;
            const double background = data[position].backgroundScale * result.offMean;
            result.templateProbability[position] = result.constrained[position]
                ? profileTemplateProbability(
                      areas[position], data[position].source.total.value[bin],
                      background, nominal, variance)
                : std::max(0.0, nominal);
            const double expected = std::max(
                1e-300, areas[position] * result.templateProbability[position] +
                            background);
            result.deviance += poissonDevianceTerm(
                data[position].source.total.value[bin], expected);
            if (result.constrained[position]) {
                const double effectiveCount = nominal * nominal / variance;
                const double effectiveWeight = variance / nominal;
                result.deviance += poissonDevianceTerm(
                    effectiveCount,
                    result.templateProbability[position] / effectiveWeight);
            }
        }
        return result;
    };

    double offMean = std::max(1e-6, observedOff + 0.5);
    ProfiledFiniteMcBin current = atOffMean(offMean);
    for (int iteration = 0; iteration < 50; ++iteration) {
        double gradient = 1.0 - observedOff / offMean;
        double curvature = observedOff / (offMean * offMean);
        for (std::size_t position = 0; position < data.size(); ++position) {
            if (!positionActiveInBin(position, bin, data)) continue;
            const double alpha = data[position].backgroundScale;
            const double area = areas[position];
            const double theta = current.templateProbability[position];
            const double observed = data[position].source.total.value[bin];
            const double expected = std::max(1e-300, area * theta + alpha * offMean);
            gradient += alpha * (1.0 - observed / expected);
            curvature += observed * alpha * alpha / (expected * expected);
            if (current.constrained[position]) {
                const double nominal = probability[position].value[bin];
                const double variance = probability[position].variance[bin];
                const double effectiveCount = nominal * nominal / variance;
                const double cross = observed * alpha * area /
                                     (expected * expected);
                const double thetaCurvature = observed * area * area /
                                                  (expected * expected) +
                                              effectiveCount / (theta * theta);
                if (thetaCurvature > 0.0) {
                    curvature -= cross * cross / thetaCurvature;
                }
            }
        }
        if (!(curvature > 0.0 && std::isfinite(curvature))) break;
        double step = -gradient / curvature;
        if (offMean + step <= 0.0 || !std::isfinite(step)) step = -0.5 * offMean;
        bool accepted = false;
        double multiplier = 1.0;
        for (int line = 0; line < 40; ++line) {
            const double candidateOff = offMean + multiplier * step;
            if (candidateOff > 0.0) {
                ProfiledFiniteMcBin candidate = atOffMean(candidateOff);
                if (candidate.deviance <= current.deviance + 1e-12) {
                    offMean = candidateOff;
                    current = std::move(candidate);
                    accepted = true;
                    break;
                }
            }
            multiplier *= 0.5;
        }
        if (!accepted || std::abs(multiplier * step) <
                             1e-10 * std::max(1.0, offMean)) {
            break;
        }
    }
    return current;
}

bool solveDense(std::array<std::array<double, 4>, 4> matrix,
                std::array<double, 4> right, int dimension,
                std::array<double, 4> &solution) {
    solution.fill(0.0);
    for (int pivot = 0; pivot < dimension; ++pivot) {
        int best = pivot;
        for (int row = pivot + 1; row < dimension; ++row) {
            if (std::abs(matrix[row][pivot]) > std::abs(matrix[best][pivot])) best = row;
        }
        if (!(std::abs(matrix[best][pivot]) > 1e-24)) return false;
        if (best != pivot) {
            std::swap(matrix[best], matrix[pivot]);
            std::swap(right[best], right[pivot]);
        }
        const double diagonal = matrix[pivot][pivot];
        for (int column = pivot; column < dimension; ++column) {
            matrix[pivot][column] /= diagonal;
        }
        right[pivot] /= diagonal;
        for (int row = 0; row < dimension; ++row) {
            if (row == pivot) continue;
            const double factor = matrix[row][pivot];
            for (int column = pivot; column < dimension; ++column) {
                matrix[row][column] -= factor * matrix[pivot][column];
            }
            right[row] -= factor * right[pivot];
        }
    }
    solution = right;
    return true;
}

std::array<double, 3> solveThreeByThree(std::array<std::array<double, 3>, 3> matrix,
                                       std::array<double, 3> right) {
    for (int pivot = 0; pivot < 3; ++pivot) {
        int best = pivot;
        for (int row = pivot + 1; row < 3; ++row) {
            if (std::abs(matrix[row][pivot]) > std::abs(matrix[best][pivot])) best = row;
        }
        if (std::abs(matrix[best][pivot]) < 1e-20) return {0.0, 0.0, 0.0};
        if (best != pivot) {
            std::swap(matrix[best], matrix[pivot]);
            std::swap(right[best], right[pivot]);
        }
        const double diagonal = matrix[pivot][pivot];
        for (int column = pivot; column < 3; ++column) matrix[pivot][column] /= diagonal;
        right[pivot] /= diagonal;
        for (int row = 0; row < 3; ++row) {
            if (row == pivot) continue;
            const double factor = matrix[row][pivot];
            for (int column = pivot; column < 3; ++column) {
                matrix[row][column] -= factor * matrix[pivot][column];
            }
            right[row] -= factor * right[pivot];
        }
    }
    return right;
}

Evaluation profileJoint(const std::array<DataPosition, 3> &data,
                        const std::array<Spectrum, 3> &templates,
                        bool finiteMcLikelihood) {
    std::array<Spectrum, 3> probability;
    std::array<double, 3> areas{};
    for (std::size_t position = 0; position < data.size(); ++position) {
        probability[position] = emptySpectrum(templates[position].binWidth,
                                              templates[position].xMax);
        double integral = 0.0;
        double observed = 0.0;
        double background = 0.0;
        for (int bin = 0; bin < templates[position].bins(); ++bin) {
            const double x = templates[position].center(bin);
            if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
            integral += templates[position].value[bin];
            observed += data[position].source.total.value[bin];
            background += data[position].backgroundExpected.value[bin];
        }
        if (!(integral > 0.0)) throw std::runtime_error("Empty MC template in fit window");
        for (int bin = 0; bin < templates[position].bins(); ++bin) {
            probability[position].value[bin] = templates[position].value[bin] / integral;
            if (finiteMcLikelihood) {
                if (templates[position].normalizedVariance.size() !=
                        templates[position].value.size() ||
                    std::abs(templates[position].normalizationLow -
                             data[position].fitLow) > 1e-12 ||
                    std::abs(templates[position].normalizationHigh -
                             data[position].fitHigh) > 1e-12) {
                    throw std::runtime_error(
                        "Missing exact normalization covariance for legacy output-bin path");
                }
                probability[position].variance[bin] =
                    templates[position].normalizedVariance[bin];
            } else {
                probability[position].variance[bin] =
                    templates[position].variance[bin] / (integral * integral);
            }
        }
        areas[position] = std::max(1.0, observed - background);
    }

    auto objective = [&](const std::array<double, 3> &candidateAreas) {
        if (std::any_of(candidateAreas.begin(), candidateAreas.end(),
                        [](double value) { return value < 0.0; })) {
            return std::numeric_limits<double>::infinity();
        }
        double value = 0.0;
        for (int bin = 0; bin < templates[0].bins(); ++bin) {
            bool active = false;
            for (std::size_t position = 0; position < data.size(); ++position) {
                const double x = data[position].source.total.center(bin);
                active = active || (x >= data[position].fitLow && x < data[position].fitHigh);
            }
            if (!active) continue;
            if (finiteMcLikelihood) {
                value += profileFiniteMcBin(bin, data, probability,
                                            candidateAreas).deviance;
                continue;
            }
            const double offMean = profileSharedOffMean(bin, data, probability, candidateAreas);
            const double observedOff = data[0].backgroundExpected.value[bin] /
                                       data[0].backgroundScale;
            value += poissonDevianceTerm(observedOff, offMean);
            for (std::size_t position = 0; position < data.size(); ++position) {
                const double x = data[position].source.total.center(bin);
                if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
                const double signal = candidateAreas[position] * probability[position].value[bin];
                const double expected = signal + data[position].backgroundScale * offMean;
                value += poissonDevianceTerm(data[position].source.total.value[bin], expected);
            }
        }
        return value;
    };

    double current = objective(areas);
    for (int iteration = 0; iteration < 30; ++iteration) {
        std::array<double, 3> gradient{};
        std::array<std::array<double, 3>, 3> hessian{};
        for (int bin = 0; bin < templates[0].bins(); ++bin) {
            bool active = false;
            for (std::size_t position = 0; position < data.size(); ++position) {
                const double x = data[position].source.total.center(bin);
                active = active || (x >= data[position].fitLow && x < data[position].fitHigh);
            }
            if (!active) continue;
            if (finiteMcLikelihood) {
                const ProfiledFiniteMcBin profiled = profileFiniteMcBin(
                    bin, data, probability, areas);
                const double observedOff = data[0].backgroundExpected.value[bin] /
                                           data[0].backgroundScale;
                std::array<int, 3> thetaIndex{-1, -1, -1};
                int nuisanceDimension = 1;
                for (std::size_t position = 0; position < data.size(); ++position) {
                    if (positionActiveInBin(position, bin, data) &&
                        profiled.constrained[position]) {
                        thetaIndex[position] = nuisanceDimension++;
                    }
                }
                std::array<std::array<double, 4>, 4> nuisanceHessian{};
                std::array<std::array<double, 4>, 3> areaNuisanceCross{};
                nuisanceHessian[0][0] =
                    2.0 * observedOff / (profiled.offMean * profiled.offMean);
                for (std::size_t position = 0; position < data.size(); ++position) {
                    if (!positionActiveInBin(position, bin, data)) continue;
                    const double alpha = data[position].backgroundScale;
                    const double area = areas[position];
                    const double theta = profiled.templateProbability[position];
                    const double observed = data[position].source.total.value[bin];
                    const double expected = std::max(
                        1e-300, area * theta + alpha * profiled.offMean);
                    const double inverseExpectedSquared = 1.0 / (expected * expected);
                    gradient[position] += 2.0 * theta *
                                          (1.0 - observed / expected);
                    hessian[position][position] +=
                        2.0 * observed * theta * theta * inverseExpectedSquared;
                    nuisanceHessian[0][0] +=
                        2.0 * observed * alpha * alpha * inverseExpectedSquared;
                    areaNuisanceCross[position][0] =
                        2.0 * observed * theta * alpha * inverseExpectedSquared;
                    const int index = thetaIndex[position];
                    if (index >= 0) {
                        const double nominal = probability[position].value[bin];
                        const double variance = probability[position].variance[bin];
                        const double effectiveCount = nominal * nominal / variance;
                        const double backgroundTemplateCross =
                            2.0 * observed * alpha * area * inverseExpectedSquared;
                        nuisanceHessian[0][index] = backgroundTemplateCross;
                        nuisanceHessian[index][0] = backgroundTemplateCross;
                        nuisanceHessian[index][index] =
                            2.0 * (observed * area * area * inverseExpectedSquared +
                                   effectiveCount / (theta * theta));
                        areaNuisanceCross[position][index] =
                            2.0 * ((1.0 - observed / expected) +
                                   observed * area * theta * inverseExpectedSquared);
                    }
                }
                for (int column = 0; column < 3; ++column) {
                    std::array<double, 4> right{};
                    for (int index = 0; index < nuisanceDimension; ++index) {
                        right[index] = areaNuisanceCross[column][index];
                    }
                    std::array<double, 4> solution{};
                    if (!solveDense(nuisanceHessian, right, nuisanceDimension,
                                    solution)) {
                        continue;
                    }
                    for (int row = 0; row < 3; ++row) {
                        double correction = 0.0;
                        for (int index = 0; index < nuisanceDimension; ++index) {
                            correction += areaNuisanceCross[row][index] *
                                          solution[index];
                        }
                        hessian[row][column] -= correction;
                    }
                }
                continue;
            }
            const double offMean = profileSharedOffMean(bin, data, probability, areas);
            const double observedOff = data[0].backgroundExpected.value[bin] /
                                       data[0].backgroundScale;
            double hessianBackground = observedOff / (offMean * offMean);
            std::array<double, 3> cross{};
            for (std::size_t position = 0; position < data.size(); ++position) {
                const double x = data[position].source.total.center(bin);
                if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
                const double alpha = data[position].backgroundScale;
                const double p = probability[position].value[bin];
                const double observed = data[position].source.total.value[bin];
                const double expected = std::max(1e-15, areas[position] * p +
                                                        alpha * offMean);
                gradient[position] += 2.0 * p * (1.0 - observed / expected);
                hessian[position][position] += 2.0 * observed * p * p /
                                               (expected * expected);
                cross[position] = 2.0 * observed * p * alpha /
                                  (expected * expected);
                hessianBackground += observed * alpha * alpha /
                                     (expected * expected);
            }
            hessianBackground *= 2.0;
            if (hessianBackground > 0.0) {
                for (int row = 0; row < 3; ++row) {
                    for (int column = 0; column < 3; ++column) {
                        hessian[row][column] -= cross[row] * cross[column] /
                                               hessianBackground;
                    }
                }
            }
        }
        const auto step = solveThreeByThree(hessian, gradient);
        double multiplier = 1.0;
        bool accepted = false;
        for (int line = 0; line < 30; ++line) {
            std::array<double, 3> candidate{};
            for (int position = 0; position < 3; ++position) {
                candidate[position] = areas[position] - multiplier * step[position];
            }
            const double value = objective(candidate);
            if (value <= current) {
                areas = candidate;
                current = value;
                accepted = true;
                break;
            }
            multiplier *= 0.5;
        }
        double relativeStep = 0.0;
        for (int position = 0; position < 3; ++position) {
            relativeStep = std::max(relativeStep,
                                    std::abs(multiplier * step[position]) /
                                    std::max(1.0, areas[position]));
        }
        if (!accepted || relativeStep < 1e-9) break;
    }

    Evaluation result;
    result.deviance = current;
    for (std::size_t position = 0; position < data.size(); ++position) {
        auto &nuisance = result.positions[position];
        nuisance.sourceArea = areas[position];
        nuisance.backgroundMultiplier = 1.0;
        nuisance.sourcePrediction = emptySpectrum(templates[position].binWidth,
                                                  templates[position].xMax);
        nuisance.backgroundPrediction = emptySpectrum(templates[position].binWidth,
                                                      templates[position].xMax);
        nuisance.totalPrediction = emptySpectrum(templates[position].binWidth,
                                                 templates[position].xMax);
    }
    for (int bin = 0; bin < templates[0].bins(); ++bin) {
        bool active = false;
        for (std::size_t position = 0; position < data.size(); ++position) {
            const double x = data[position].source.total.center(bin);
            active = active || (x >= data[position].fitLow && x < data[position].fitHigh);
        }
        if (!active) continue;
        ProfiledFiniteMcBin finiteProfile;
        const double offMean = finiteMcLikelihood
            ? (finiteProfile = profileFiniteMcBin(bin, data, probability, areas),
               finiteProfile.offMean)
            : profileSharedOffMean(bin, data, probability, areas);
        for (std::size_t position = 0; position < data.size(); ++position) {
            const double x = data[position].source.total.center(bin);
            if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
            auto &nuisance = result.positions[position];
            ++nuisance.binsUsed;
            const double templateProbability = finiteMcLikelihood
                ? finiteProfile.templateProbability[position]
                : probability[position].value[bin];
            nuisance.sourcePrediction.value[bin] = areas[position] *
                                                   templateProbability;
            nuisance.sourcePrediction.variance[bin] = areas[position] * areas[position] *
                                                      probability[position].variance[bin];
            nuisance.backgroundPrediction.value[bin] = data[position].backgroundScale * offMean;
            nuisance.totalPrediction.value[bin] = nuisance.sourcePrediction.value[bin] +
                                                  nuisance.backgroundPrediction.value[bin];
            nuisance.deviance += poissonDevianceTerm(
                data[position].source.total.value[bin], nuisance.totalPrediction.value[bin]);
        }
    }
    return result;
}

std::array<Spectrum, 3> applyPositionTilts(
    const std::array<DataPosition, 3> &data,
    const std::array<Spectrum, 3> &templates,
    const std::array<double, 3> &tilts) {
    std::array<Spectrum, 3> result = templates;
    for (std::size_t position = 0; position < data.size(); ++position) {
        const double midpoint = 0.5 * (data[position].fitLow + data[position].fitHigh);
        const double halfWidth = 0.5 * (data[position].fitHigh - data[position].fitLow);
        for (int bin = 0; bin < result[position].bins(); ++bin) {
            const double x = result[position].center(bin);
            if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
            const double z = (x - midpoint) / halfWidth;
            const double factor = std::exp(tilts[position] * z);
            result[position].value[bin] *= factor;
            result[position].variance[bin] *= factor * factor;
        }
    }
    return result;
}

Evaluation profileJointWithTilt(const std::array<DataPosition, 3> &data,
                                const std::array<Spectrum, 3> &templates,
                                bool finiteMcLikelihood) {
    std::array<double, 3> tilts{};
    Evaluation best = profileJoint(data, templates, finiteMcLikelihood);
    const std::array<std::pair<double, double>, 3> stages{{
        {1.50, 0.25}, {0.30, 0.05}, {0.06, 0.01}}};
    for (const auto &[halfSpan, step] : stages) {
        for (std::size_t position = 0; position < data.size(); ++position) {
            const double center = tilts[position];
            Evaluation coordinateBest = best;
            double bestTilt = center;
            for (double candidateTilt = std::max(-2.0, center - halfSpan);
                 candidateTilt <= std::min(2.0, center + halfSpan) + 1e-12;
                 candidateTilt += step) {
                auto candidateTilts = tilts;
                candidateTilts[position] = candidateTilt;
                Evaluation candidate = profileJoint(
                    data, applyPositionTilts(data, templates, candidateTilts),
                    finiteMcLikelihood);
                if (candidate.deviance < coordinateBest.deviance) {
                    coordinateBest = std::move(candidate);
                    bestTilt = candidateTilt;
                }
            }
            tilts[position] = bestTilt;
            best = std::move(coordinateBest);
        }
    }
    for (std::size_t position = 0; position < data.size(); ++position) {
        best.positions[position].exponentialTilt = tilts[position];
    }
    return best;
}

Evaluation evaluate(double reflectivity, double resolution,
                    const std::array<DataPosition, 3> &data,
                    const std::map<double, std::vector<McNode>> &grid,
                    const SmearedBank &smeared,
                    double backgroundPriorFraction,
                    bool allowPositionTilt,
                    bool finiteMcLikelihood) {
    Evaluation result;
    result.reflectivity = reflectivity;
    result.resolution = resolution;
    if (finiteMcLikelihood) {
        if (allowPositionTilt) {
            throw std::runtime_error(
                "Full latent integer-NPE likelihood does not admit empirical tilts");
        }
        std::array<const McNode *, 3> directNodes{};
        for (std::size_t index = 0; index < data.size(); ++index) {
            const auto &nodes = grid.at(data[index].xMm);
            const auto found = std::find_if(
                nodes.begin(), nodes.end(), [&](const McNode &node) {
                    return std::abs(node.reflectivity - reflectivity) < 1.0e-10;
                });
            if (found == nodes.end()) {
                throw std::runtime_error(
                    "Full latent likelihood received an interpolated R_eff point");
            }
            directNodes[index] = &*found;
        }
        Options latentOptions;
        latentOptions.binWidth = smeared.begin()->second.front().binWidth;
        latentOptions.xMax = smeared.begin()->second.front().xMax;
        result = profileJointLatent(data, directNodes, resolution, latentOptions);
        result.reflectivity = reflectivity;
        result.resolution = resolution;
        (void)backgroundPriorFraction;
        return result;
    }
    std::array<Spectrum, 3> templates;
    for (std::size_t index = 0; index < data.size(); ++index) {
        const auto &nodes = grid.at(data[index].xMm);
        templates[index] = interpolateTemplate(nodes, smeared.at(data[index].xMm),
                                               reflectivity);
    }
    result = allowPositionTilt
        ? profileJointWithTilt(data, templates, false)
        : profileJoint(data, templates, false);
    result.reflectivity = reflectivity;
    result.resolution = resolution;
    (void)backgroundPriorFraction;
    return result;
}

bool better(const Evaluation &candidate, const Evaluation &current) {
    return candidate.deviance < current.deviance;
}

std::vector<double> inclusiveRange(double low, double high, double step) {
    std::vector<double> values;
    if (!(high >= low && step > 0.0)) return values;
    const int count = static_cast<int>(std::floor((high - low) / step + 1e-9));
    values.reserve(count + 2);
    for (int index = 0; index <= count; ++index) values.push_back(low + index * step);
    if (values.empty() || high - values.back() > 0.25 * step) values.push_back(high);
    return values;
}

Evaluation scanRectangle(const std::vector<double> &reflectivities,
                         const std::vector<double> &resolutions,
                         const std::array<DataPosition, 3> &data,
                         const std::map<double, std::vector<McNode>> &grid,
                         const Options &options,
                         std::vector<SurfacePoint> *surface = nullptr) {
    Evaluation best;
    for (const double resolution : resolutions) {
        const SmearedBank smeared = smearBank(grid, resolution, options);
        for (const double reflectivity : reflectivities) {
            const Evaluation candidate = evaluate(reflectivity, resolution, data, grid,
                                                  smeared,
                                                  options.backgroundPriorFraction,
                                                  options.allowPositionTilt,
                                                  options.finiteMcLikelihood);
            if (surface) surface->push_back({reflectivity, resolution, candidate.deviance});
            if (better(candidate, best)) best = candidate;
        }
    }
    return best;
}

std::string jsonEscape(const std::string &value) {
    std::ostringstream out;
    for (const unsigned char character : value) {
        switch (character) {
            case '\\': out << "\\\\"; break;
            case '"': out << "\\\""; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default: out << character;
        }
    }
    return out.str();
}

void writeSpectrum(TDirectory *directory, const Spectrum &spectrum,
                   const std::string &name) {
    directory->cd();
    TH1D histogram(name.c_str(), "", spectrum.bins(), spectrum.xMin, spectrum.xMax);
    for (int bin = 0; bin < spectrum.bins(); ++bin) {
        histogram.SetBinContent(bin + 1, spectrum.value[bin]);
        histogram.SetBinError(bin + 1, std::sqrt(std::max(0.0, spectrum.variance[bin])));
    }
    histogram.Write();
}

void writeDiagnostics(const fs::path &path, const std::array<DataPosition, 3> &data,
                      const Evaluation &best) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "RECREATE"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot create " + path.string());
    for (std::size_t index = 0; index < data.size(); ++index) {
        TDirectory *directory = file->mkdir(("x_" + data[index].label).c_str());
        writeSpectrum(directory, data[index].source.total, "source_run_raw");
        writeSpectrum(directory, data[index].backgroundExpected, "background_ttt_expected");
        writeSpectrum(directory, data[index].subtracted, "background_subtracted_signed");
        writeSpectrum(directory, best.positions[index].sourcePrediction,
                      "fit_source_template");
        writeSpectrum(directory, best.positions[index].backgroundPrediction,
                      "fit_background");
        writeSpectrum(directory, best.positions[index].totalPrediction,
                      "fit_total_prediction");
    }
    file->Write();
}

void drawOverlays(const fs::path &output, const std::array<DataPosition, 3> &data,
                  const Evaluation &best) {
    gStyle->SetOptStat(0);
    TCanvas canvas("template_fit_overlays", "", 1500, 500);
    canvas.Divide(3, 1, 0.003, 0.003);
    std::vector<std::unique_ptr<TH1D>> owned;
    for (std::size_t index = 0; index < data.size(); ++index) {
        canvas.cd(static_cast<int>(index + 1));
        gPad->SetLeftMargin(0.14);
        gPad->SetRightMargin(0.03);
        gPad->SetBottomMargin(0.13);
        auto make = [&](const Spectrum &spectrum, const std::string &name) {
            auto histogram = std::make_unique<TH1D>(name.c_str(), "", spectrum.bins(),
                                                    spectrum.xMin, spectrum.xMax);
            histogram->SetDirectory(nullptr);
            for (int bin = 0; bin < spectrum.bins(); ++bin) {
                histogram->SetBinContent(bin + 1, spectrum.value[bin]);
            }
            return histogram;
        };
        auto raw = make(data[index].source.total, "raw_" + std::to_string(index));
        auto total = make(best.positions[index].totalPrediction,
                          "total_" + std::to_string(index));
        auto source = make(best.positions[index].sourcePrediction,
                           "source_" + std::to_string(index));
        auto background = make(best.positions[index].backgroundPrediction,
                               "background_" + std::to_string(index));
        raw->SetMarkerStyle(20);
        raw->SetMarkerSize(0.55);
        raw->SetLineColor(kBlack);
        raw->SetTitle("");
        raw->GetXaxis()->SetTitle("Total nominal NPE");
        raw->GetYaxis()->SetTitle("Events / bin");
        raw->GetXaxis()->SetRangeUser(data[index].fitLow, data[index].fitHigh);
        raw->SetMinimum(0.0);
        total->SetLineColor(kRed + 1);
        total->SetLineWidth(3);
        source->SetLineColor(kBlue + 1);
        source->SetLineWidth(2);
        background->SetLineColor(kGreen + 2);
        background->SetLineStyle(2);
        background->SetLineWidth(2);
        raw->Draw("E");
        total->Draw("HIST SAME");
        source->Draw("HIST SAME");
        background->Draw("HIST SAME");
        raw->Draw("E SAME");
        TLegend legend(0.45, 0.66, 0.95, 0.89);
        legend.SetBorderSize(0);
        legend.SetFillStyle(0);
        legend.SetTextSize(0.031);
        legend.AddEntry(raw.get(), "Source-run data", "lep");
        legend.AddEntry(total.get(), "Template + background", "l");
        legend.AddEntry(source.get(), "Cs-137 template", "l");
        legend.AddEntry(background.get(), "Profiled background", "l");
        legend.DrawClone();
        TLatex label;
        label.SetNDC();
        label.SetTextSize(0.042);
        label.DrawLatex(0.16, 0.93,
                        Form("x = %.0f mm", data[index].xMm));
        label.SetTextSize(0.030);
        label.DrawLatex(0.17, 0.84,
                        Form("A = %.0f; t = %+.3f; shared BG",
                             best.positions[index].sourceArea,
                             best.positions[index].exponentialTilt));
        owned.push_back(std::move(raw));
        owned.push_back(std::move(total));
        owned.push_back(std::move(source));
        owned.push_back(std::move(background));
    }
    canvas.SaveAs((output / "template_fit_overlays.png").c_str());
    canvas.SaveAs((output / "template_fit_overlays.pdf").c_str());
}

void writeSurface(const fs::path &path, const std::vector<SurfacePoint> &surface,
                  double minimum) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << "reflectivity\tresolution_r\tdeviance\tdelta_deviance\n";
    out << std::setprecision(12);
    for (const auto &point : surface) {
        out << point.reflectivity << '\t' << point.resolution << '\t'
            << point.deviance << '\t' << point.deviance - minimum << '\n';
    }
}

std::pair<double, double> profileInterval(const std::vector<SurfacePoint> &surface,
                                         double minimum, bool reflectivityAxis) {
    std::map<double, double> profile;
    for (const auto &point : surface) {
        const double coordinate = reflectivityAxis ? point.reflectivity : point.resolution;
        auto found = profile.find(coordinate);
        if (found == profile.end() || point.deviance < found->second) {
            profile[coordinate] = point.deviance;
        }
    }
    double low = std::numeric_limits<double>::infinity();
    double high = -std::numeric_limits<double>::infinity();
    for (const auto &[coordinate, value] : profile) {
        if (value - minimum <= 1.0 + 1e-9) {
            low = std::min(low, coordinate);
            high = std::max(high, coordinate);
        }
    }
    return {low, high};
}

std::pair<double, int> finiteMcPearson(const std::array<DataPosition, 3> &data,
                                      const Evaluation &best) {
    double chi2 = 0.0;
    int bins = 0;
    for (std::size_t position = 0; position < data.size(); ++position) {
        for (int bin = 0; bin < data[position].source.total.bins(); ++bin) {
            const double x = data[position].source.total.center(bin);
            if (!(x >= data[position].fitLow && x < data[position].fitHigh)) continue;
            const double observedSignal = data[position].source.total.value[bin] -
                                          data[position].backgroundExpected.value[bin];
            const double predictedSignal = best.positions[position].sourcePrediction.value[bin];
            const double variance = data[position].source.total.variance[bin] +
                                    data[position].backgroundExpected.variance[bin] +
                                    best.positions[position].sourcePrediction.variance[bin];
            if (!(variance > 0.0)) continue;
            const double residual = observedSignal - predictedSignal;
            chi2 += residual * residual / variance;
            ++bins;
        }
    }
    return {chi2, bins};
}

void writeJson(const fs::path &path, const Options &options,
               const std::array<DataPosition, 3> &data,
               const std::map<double, std::vector<McNode>> &grid,
               const Evaluation &best,
               const std::pair<double, double> &rInterval,
               const std::pair<double, double> &resolutionInterval,
               int binsUsed, int ndf) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    out << std::setprecision(12);
    const auto &nodes = grid.begin()->second;
    const auto [finiteMcChi2, finiteMcBins] = finiteMcPearson(data, best);
    const int finiteMcNdf = std::max(0, finiteMcBins - 3 - 2 -
                                       (options.allowPositionTilt ? 3 : 0));
    out << "{\n  \"schema_version\": 2,\n"
        << "  \"fit_contract\": {\n"
        << "    \"statistic\": \""
        << (options.finiteMcLikelihood
                ? "joint Poisson likelihood: integer-NPE MC auxiliaries, raw on spectra, and one shared raw off spectrum; lambda_pn, source exposures, and shared off means profiled"
                : "exact Poisson on/off W-stat deviance conditional on fixed MC templates")
        << "\",\n"
        << "    \"finite_mc_likelihood_enabled\": "
        << (options.finiteMcLikelihood ? "true" : "false") << ",\n"
        << "    \"finite_mc_constraint\": \"At each position and direct R_eff node, observed unsmeared integer-NPE counts m_pn follow Pois(lambda_pn). Data signal bin i is t_p*sum_n K_i(n,r_extra)*lambda_pn. A single lambda_pn therefore moves every output bin through the common Gaussian kernel and preserves all kernel-induced off-diagonal covariance.\",\n"
        << "    \"shared_parameters\": [\"R_eff\", \"r_extra\"],\n"
        << "    \"resolution_kernel\": \"Q|n ~ Normal(mean=n PE, sigma=r_extra*sqrt(n)); physical mean independent of analysis bin width\",\n"
        << "    \"histogram_axis\": \"origin=-bin_width/2 with centers at integer multiples of bin_width; an r=0 delta exactly on a bin edge is split symmetrically to match r->0+\",\n"
        << "    \"R_eff_evaluation_mode\": \""
        << (options.directNodesOnly ? "direct simulated nodes only; no interpolation"
                                    : "continuous exact quantile/CDF transport interpolation")
        << "\",\n"
        << "    \"identical_node_pooling_enabled\": "
        << (options.poolIdenticalNodes ? "true" : "false") << ",\n"
        << "    \"R_eff_interpretation\": \"conditional effective optical calibration under every fixed geometry, material, light-yield, PDE, and per-PMT efficiency convention embedded in the supplied MC grid; it is not an intrinsic PTFE material reflectivity\",\n"
        << "    \"template_morph\": \"one-dimensional exact piecewise-linear quantile/CDF transport when interpolation mode is enabled; direct-node mode bypasses morphing\",\n"
        << "    \"position_nuisances\": [\"source_exposure_scale\"],\n"
        << "    \"position_exponential_tilt_variant_enabled\": "
        << (options.allowPositionTilt ? "true" : "false") << ",\n"
        << "    \"tilt_definition\": \"T_p(NPE)*exp(t_p*z_p), z_p=(NPE-window_mid)/(window_half_width); t_p unconstrained in [-2,2]\",\n"
        << "    \"background_nuisances\": \"one shared off-region Poisson mean per NPE bin, jointly profiled across all active positions; alpha_p=(T_source,p/T_background)*background_alpha_scale is fixed\",\n"
        << "    \"deviance_accounting\": \"best_fit.deviance includes MC auxiliary, shared raw-off, and all raw-on Poisson terms. positions[].deviance contains only that position's raw-on contribution and therefore does not sum to the total.\",\n"
        << "    \"latent_profiler_gate\": \"maximum 200 block iterations; require relative deviance change <2e-9 and maximum scaled KKT violation <1e-5 at every evaluated scan point\",\n"
        << "    \"fixed_fit_windows_npe_by_position\": {\"-400\": ["
        << options.windowLow[0] << ", " << options.windowHigh[0]
        << "], \"0\": [" << options.windowLow[1] << ", " << options.windowHigh[1]
        << "], \"400\": [" << options.windowLow[2] << ", "
        << options.windowHigh[2] << "]},\n"
        << "    \"npe_per_charge_unit\": " << options.npePerCharge << ",\n"
        << "    \"background_alpha_scale\": " << options.backgroundAlphaScale << ",\n"
        << "    \"bin_width_nominal_npe\": " << options.binWidth << "\n  },\n"
        << "  \"best_fit\": {\n"
        << "    \"R_eff\": " << best.reflectivity << ",\n"
        << "    \"R_eff_profile_68_interval_grid\": [" << rInterval.first << ", "
        << rInterval.second << "],\n"
        << "    \"r_extra\": " << best.resolution << ",\n"
        << "    \"r_extra_profile_68_interval_grid\": [" << resolutionInterval.first
        << ", " << resolutionInterval.second << "],\n"
        << "    \"deviance\": " << best.deviance << ",\n"
        << "    \"bins_used\": " << binsUsed << ",\n"
        << "    \"ndf_nominal\": " << ndf << ",\n"
        << "    \"deviance_over_ndf\": " << (ndf > 0 ? best.deviance / ndf : 0.0)
        << ",\n    \"latent_profiler_converged\": "
        << (best.latentProfilerConverged ? "true" : "false")
        << ",\n    \"latent_profiler_iterations\": "
        << best.latentProfilerIterations
        << ",\n    \"latent_profiler_max_scaled_kkt_score\": "
        << best.latentProfilerMaxScaledScore
        << ",\n    \"latent_profiler_relative_deviance_change\": "
        << best.latentProfilerRelativeDevianceChange
        << ",\n    \"finite_mc_pearson_chi2\": " << finiteMcChi2
        << ",\n    \"finite_mc_pearson_ndf_nominal\": " << finiteMcNdf
        << ",\n    \"finite_mc_pearson_chi2_over_ndf\": "
        << (finiteMcNdf > 0 ? finiteMcChi2 / finiteMcNdf : 0.0)
        << "\n  },\n"
        << "  \"grid\": {\n    \"R_eff_nodes\": [";
    for (std::size_t index = 0; index < nodes.size(); ++index) {
        if (index) out << ", ";
        out << nodes[index].reflectivity;
    }
    out << "],\n    \"positions_mm\": [-400, 0, 400],\n"
        << "    \"mc_generated_per_node_position\": {\n";
    bool firstPosition = true;
    for (const auto &[x, positionNodes] : grid) {
        if (!firstPosition) out << ",\n";
        firstPosition = false;
        out << "      \"" << x << "\": [";
        for (std::size_t index = 0; index < positionNodes.size(); ++index) {
            if (index) out << ", ";
            out << positionNodes[index].generated;
        }
        out << "]";
    }
    out << "\n    }\n  },\n  \"positions\": [\n";
    for (std::size_t index = 0; index < data.size(); ++index) {
        const EndpointResolution endpoint = endpointResolution(
            grid.at(data[index].xMm), best.reflectivity, best.resolution, options);
        out << "    {\n      \"x_mm\": " << data[index].xMm << ",\n"
            << "      \"data_path\": \"" << jsonEscape(data[index].source.path.string())
            << "\",\n      \"source_duration_seconds\": "
            << data[index].source.durationSeconds << ",\n"
            << "      \"background_ttt_ratio\": "
            << data[index].backgroundScale / options.backgroundAlphaScale << ",\n"
            << "      \"background_alpha_effective\": "
            << data[index].backgroundScale << ",\n"
            << "      \"fit_window_npe\": [" << data[index].fitLow << ", "
            << data[index].fitHigh << "],\n"
            << "      \"fitted_source_events_in_window\": "
            << best.positions[index].sourceArea << ",\n"
            << "      \"source_exposure_scale_nuisance\": ";
        if (options.finiteMcLikelihood) out << best.positions[index].sourceExposureScale;
        else out << "null";
        out << ",\n"
            << "      \"exponential_tilt_nuisance\": "
            << best.positions[index].exponentialTilt << ",\n"
            << "      \"deviance\": " << best.positions[index].deviance << ",\n"
            << "      \"cs137_truth_conditioned_resolution_diagnostic_not_final\": {\n"
            << "        \"truth_condition\": \"scintEdep in [0.475,0.480) MeV; zero-PE events retained\",\n"
            << "        \"energy_axis_calibration\": \"selected-event-weighted linear mean-NPE regression over 0.430--0.520 MeV in 5-keV bins; derivative evaluated at 0.477334 MeV\",\n"
            << "        \"mean_npe\": " << endpoint.meanNpe << ",\n"
            << "        \"sigma_npe\": " << endpoint.sigmaNpe << ",\n"
            << "        \"central68_half_width_npe\": "
            << endpoint.central68HalfWidthNpe << ",\n"
            << "        \"local_dmean_npe_dE_MeV\": "
            << endpoint.localSlopeNpePerMeV << ",\n"
            << "        \"sigma_E_over_E\": " << endpoint.fractional << ",\n"
            << "        \"central68_E_over_E\": "
            << endpoint.fractionalCentral68 << ",\n"
            << "        \"intrinsic_mc_sigma_E_over_E\": "
            << endpoint.intrinsicFractional << ",\n"
            << "        \"intrinsic_mc_central68_E_over_E\": "
            << endpoint.intrinsicFractionalCentral68 << ",\n"
            << "        \"added_sigma_E_over_E_quadrature\": "
            << endpoint.addedFractionalQuadrature << ",\n"
            << "        \"interpolated_selected_mc_events\": "
            << endpoint.interpolatedSelectedEvents << "\n      }\n    }"
            << (index + 1 == data.size() ? "" : ",") << "\n";
    }
    out << "  ],\n  \"cautions\": [\n"
        << "    \"The asymptotic profile intervals are data-only conditional grid intervals and are not final. Use bootstrap_summary.json when bootstrap replicates were requested; optical-model and charge-calibration systematics remain separate.\",\n"
        << "    \"finite_mc_pearson_chi2 is a plotting diagnostic based on conditional event sumw2. The primary result is the full latent integer-NPE Poisson likelihood; do not attach a calibrated p-value to the Pearson diagnostic.\",\n"
        << "    \"The Cs-137 truth-conditioned 477.334-keV width is explicitly diagnostic_not_final: a gamma sample mixes interaction topology and position. Final energy resolution must come from the dedicated monoenergetic-electron study with the fitted r_extra propagated.\",\n"
        << "    \"R_eff is conditional on the fixed per-PMT correction convention embedded in the MC grid. A correction pair whose common normalization was calibrated from these Cs data is not independently identifiable from R_eff and must be audited before physical finalization.\",\n"
        << "    \"A fit minimum or 68% interval touching the simulated R_eff boundary invalidates finalization and requires an extended MC grid.\"\n"
        << "  ]\n}\n";
}

void writeMarkdown(const fs::path &path, const Evaluation &best,
                   const std::pair<double, double> &rInterval,
                   const std::pair<double, double> &resolutionInterval,
                   int ndf, double gridLow, double gridHigh) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot write " + path.string());
    const bool boundary = rInterval.first <= gridLow + 1e-9 ||
                          rInterval.second >= gridHigh - 1e-9;
    out << "# Cs-137 공통 template fit\n\n"
        << "세 위치의 raw source-run histogram을 하나의 Cs-137 template model로 동시에"
        << " 맞췄다. 독립적인 erfc edge fit이나 P90을 calibration statistic으로 사용하지"
        << " 않았다.\n\n"
        << "- `R_eff = " << std::fixed << std::setprecision(4) << best.reflectivity
        << "` (profile 68% grid interval " << rInterval.first << "--" << rInterval.second
        << ")\n"
        << "- `r_extra = " << best.resolution << "` in"
        << " `sigma_add(NPE)=r_extra*sqrt(NPE)` (profile interval "
        << resolutionInterval.first << "--" << resolutionInterval.second << ")\n"
        << "- Poisson deviance/nominal ndf = " << std::setprecision(2)
        << best.deviance << "/" << ndf << " = "
        << (ndf > 0 ? best.deviance / ndf : 0.0) << "\n\n";
    out << "`R_eff`는 입력 MC grid에 고정된 geometry, optical material,"
        << " light-yield/PDE, PMT efficiency correction convention에 조건부인 effective"
        << " calibration이다. PTFE 물성 고유의 반사율로 해석하면 안 된다.\n\n";
    if (boundary) {
        out << "**결론 보류:** 68% interval이 simulated R_eff grid 경계에 닿았다."
            << " grid를 확장하기 전에는 R_eff를 확정하면 안 된다.\n\n";
    }
    out << "`r_extra`는 MC에 추가로 필요한 charge-response 폭이다. 이것만을 전체"
        << " 에너지 분해능이라고 부르면 안 된다. 최종 total energy resolution은 같은"
        << " best-fit kernel을 고정 에너지 전자 MC에 적용해 intrinsic MC 폭과 함께"
        << " 계산해야 한다.\n";
}

struct BootstrapRow {
    int replicate = 0;
    double reflectivity = 0.0;
    double resolution = 0.0;
    double deviance = 0.0;
    double resolutionFixedReflectivity = 0.0;
    double devianceFixedReflectivity = 0.0;
};

double samplePoisson(double mean, std::mt19937_64 &random) {
    if (!(mean > 0.0)) return 0.0;
    return static_cast<double>(std::poisson_distribution<long long>(mean)(random));
}

constexpr double kBootstrapResolutionHalfWidth = 0.35;
constexpr double kBootstrapResolutionStep = 0.01;
constexpr double kBootstrapResolutionMinimumUpper = 1.0;

std::vector<double> bootstrapResolutionGrid(double nominal, double maximum) {
    std::vector<double> values;
    const double requestedUpper = std::max(
        kBootstrapResolutionMinimumUpper,
        nominal + kBootstrapResolutionHalfWidth);
    const double upper = std::min(maximum, requestedUpper);
    const int regularSteps = static_cast<int>(std::floor(
        upper / kBootstrapResolutionStep + 1e-12));
    for (int step = 0; step <= regularSteps; ++step) {
        values.push_back(step * kBootstrapResolutionStep);
    }
    if (values.empty() || values.back() < upper - 1e-12) values.push_back(upper);
    // The regular 0.01 grid covers at least [0,1] for the production rMax=2.
    // Insert the nominal point separately so an off-grid value such as 0.215 is
    // never phase-shifted to 0.21/0.22 in the pseudo-experiments.
    if (nominal >= -1e-12 && nominal <= maximum + 1e-12) {
        values.push_back(std::clamp(nominal, 0.0, maximum));
    }
    std::sort(values.begin(), values.end());
    values.erase(std::unique(values.begin(), values.end(), [](double left, double right) {
        return std::abs(left - right) < 1e-12;
    }), values.end());
    if (values.empty()) throw std::runtime_error("Empty bootstrap resolution grid");
    if (maximum + 1e-12 >= kBootstrapResolutionMinimumUpper &&
        values.back() + 1e-12 < kBootstrapResolutionMinimumUpper) {
        throw std::runtime_error("Bootstrap resolution grid failed to cover a=1.0");
    }
    return values;
}

std::vector<BootstrapRow> runBootstrap(
    const Options &options, const std::array<DataPosition, 3> &data,
    const std::map<double, std::vector<McNode>> &grid,
    const Evaluation &nominal) {
    std::vector<BootstrapRow> rows;
    rows.reserve(options.bootstrapReplicates);
    std::mt19937_64 random(options.bootstrapSeed);
    std::vector<double> reflectivities;
    for (const auto &node : grid.begin()->second) reflectivities.push_back(node.reflectivity);
    const double fixedReflectivity = options.bootstrapFixedROnly
        ? options.bootstrapFixedREff : nominal.reflectivity;
    if (std::none_of(reflectivities.begin(), reflectivities.end(), [&](double value) {
            return std::abs(value - fixedReflectivity) < 1e-12;
        })) {
        throw std::runtime_error(
            "Fixed-R bootstrap draws require R_eff to be a direct MC node");
    }
    const auto resolutions = bootstrapResolutionGrid(nominal.resolution, options.rMax);
    Options bootstrapOptions = options;
    bootstrapOptions.allowPositionTilt = false;
    bootstrapOptions.directNodesOnly = true;
    bootstrapOptions.bootstrapReplicates = 0;

    for (int replicate = 0; replicate < options.bootstrapReplicates; ++replicate) {
        auto sampledData = data;
        for (std::size_t position = 0; position < data.size(); ++position) {
            for (int bin = 0; bin < data[position].source.total.bins(); ++bin) {
                const double count = samplePoisson(data[position].source.total.value[bin], random);
                sampledData[position].source.total.value[bin] = count;
                sampledData[position].source.total.variance[bin] = count;
            }
        }
        // One resampled off histogram is shared across all positions, retaining
        // the real cross-position background covariance.
        for (int bin = 0; bin < data[0].backgroundExpected.bins(); ++bin) {
            const double rawOff = data[0].backgroundExpected.value[bin] /
                                  data[0].backgroundScale;
            const double sampledOff = samplePoisson(rawOff, random);
            for (std::size_t position = 0; position < data.size(); ++position) {
                const double alpha = data[position].backgroundScale;
                sampledData[position].backgroundExpected.value[bin] = alpha * sampledOff;
                sampledData[position].backgroundExpected.variance[bin] =
                    alpha * alpha * sampledOff;
            }
        }
        auto sampledGrid = grid;
        for (auto &[x, nodes] : sampledGrid) {
            (void)x;
            for (auto &node : nodes) {
                for (double &count : node.integerCounts) {
                    count = samplePoisson(count, random);
                }
            }
        }
        Evaluation fit;
        if (!options.bootstrapFixedROnly) {
            fit = scanRectangle(reflectivities, resolutions, sampledData,
                                sampledGrid, bootstrapOptions);
        }
        const Evaluation fixedReflectivityFit = scanRectangle(
            std::vector<double>{fixedReflectivity}, resolutions, sampledData,
            sampledGrid, bootstrapOptions);
        rows.push_back({replicate, fit.reflectivity, fit.resolution, fit.deviance,
                        fixedReflectivityFit.resolution,
                        fixedReflectivityFit.deviance});
        if ((replicate + 1) % 25 == 0 || replicate + 1 == options.bootstrapReplicates) {
            std::cout << "Bootstrap " << replicate + 1 << "/"
                      << options.bootstrapReplicates << std::endl;
        }
    }
    return rows;
}

double percentile(std::vector<double> values, double probability) {
    if (values.empty()) return std::numeric_limits<double>::quiet_NaN();
    std::sort(values.begin(), values.end());
    const double coordinate = probability * (values.size() - 1.0);
    const std::size_t low = static_cast<std::size_t>(std::floor(coordinate));
    const std::size_t high = static_cast<std::size_t>(std::ceil(coordinate));
    const double fraction = coordinate - low;
    return values[low] + fraction * (values[high] - values[low]);
}

void writeBootstrap(const fs::path &output, const std::vector<BootstrapRow> &rows,
                    double gridLow, double gridHigh, double resolutionLow,
                    double resolutionHigh, double nominalReflectivity,
                    double nominalResolution, bool fixedROnly,
                    double fixedReflectivity) {
    std::ofstream table(output / "bootstrap.tsv");
    if (!table) throw std::runtime_error("Cannot write bootstrap.tsv");
    if (fixedROnly) {
        table << "replicate\tr_extra_fixed_R_eff\tdeviance_fixed_R_eff\n";
    } else {
        table << "replicate\tR_eff\tr_extra\tdeviance\tr_extra_fixed_R_eff"
              << "\tdeviance_fixed_R_eff\n";
    }
    table << std::setprecision(12);
    std::ofstream fixedDraws(output / "bootstrap_r_extra_fixed_R_eff.txt");
    if (!fixedDraws) {
        throw std::runtime_error("Cannot write bootstrap_r_extra_fixed_R_eff.txt");
    }
    fixedDraws << "# raw replicate-level a draws with R_eff fixed to the selected direct node\n"
               << std::setprecision(12);
    std::vector<double> reflectivities;
    std::vector<double> resolutions;
    std::vector<double> fixedReflectivityResolutions;
    int rBoundary = 0;
    int jointResolutionBoundary = 0;
    int fixedReflectivityResolutionBoundary = 0;
    for (const auto &row : rows) {
        if (fixedROnly) {
            table << row.replicate << '\t' << row.resolutionFixedReflectivity
                  << '\t' << row.devianceFixedReflectivity << '\n';
        } else {
            table << row.replicate << '\t' << row.reflectivity << '\t'
                  << row.resolution << '\t' << row.deviance << '\t'
                  << row.resolutionFixedReflectivity << '\t'
                  << row.devianceFixedReflectivity << '\n';
        }
        fixedDraws << row.resolutionFixedReflectivity << '\n';
        if (!fixedROnly) {
            reflectivities.push_back(row.reflectivity);
            resolutions.push_back(row.resolution);
        }
        fixedReflectivityResolutions.push_back(row.resolutionFixedReflectivity);
        if (!fixedROnly && (row.reflectivity <= gridLow + 1e-12 ||
                           row.reflectivity >= gridHigh - 1e-12)) {
            ++rBoundary;
        }
        if (!fixedROnly &&
            (row.resolution <= resolutionLow + 1e-12 ||
             row.resolution >= resolutionHigh - 1e-12)) {
            ++jointResolutionBoundary;
        }
        if (row.resolutionFixedReflectivity <= resolutionLow + 1e-12 ||
            row.resolutionFixedReflectivity >= resolutionHigh - 1e-12) {
            ++fixedReflectivityResolutionBoundary;
        }
    }
    std::ofstream summary(output / "bootstrap_summary.json");
    if (!summary) throw std::runtime_error("Cannot write bootstrap_summary.json");
    summary << std::setprecision(12)
            << "{\n  \"schema_version\": 1,\n"
            << "  \"replicates\": " << rows.size() << ",\n"
            << "  \"bootstrap_mode\": \""
            << (fixedROnly ? "fixed-R replay only" : "joint plus fixed-R conditional")
            << "\",\n"
            << "  \"resampling\": \"independent Poisson on-data bins; one shared Poisson off-background histogram; independent Pois(1) MC-event weights aggregated by integer NPE before applying the common smearing kernel at every direct R node\",\n"
            << "  \"interpretation\": \"nonparametric Poisson-around-observed propagation, not a coverage-calibrated confidence construction; direct-node R_eff percentiles are quantized\",\n"
            << "  \"R_eff_scan_mode\": \"direct simulated nodes; bootstrap estimates and percentiles are node-quantized\",\n"
            << "  \"nominal_joint_fit_R_eff\": " << nominalReflectivity << ",\n"
            << "  \"R_eff_fixed_for_conditional_a_draws\": "
            << fixedReflectivity << ",\n"
            << "  \"r_extra_scan_center\": " << nominalResolution << ",\n"
            << "  \"r_extra_scan_step\": " << kBootstrapResolutionStep << ",\n"
            << "  \"r_extra_scan_range\": [" << resolutionLow << ", "
            << resolutionHigh << "],\n"
            << "  \"r_extra_nominal_exactly_in_scan\": true,\n"
            << "  \"joint_R_eff_and_r_extra_fields_present\": "
            << (fixedROnly ? "false" : "true") << ",\n";
    if (fixedROnly) {
        summary << "  \"R_eff_percentiles_2p5_16_50_84_97p5\": null,\n"
                << "  \"r_extra_percentiles_2p5_16_50_84_97p5\": null,\n";
    } else {
        summary << "  \"R_eff_percentiles_2p5_16_50_84_97p5\": ["
                << percentile(reflectivities, 0.025) << ", "
                << percentile(reflectivities, 0.16) << ", "
                << percentile(reflectivities, 0.50) << ", "
                << percentile(reflectivities, 0.84) << ", "
                << percentile(reflectivities, 0.975) << "],\n"
                << "  \"r_extra_percentiles_2p5_16_50_84_97p5\": ["
                << percentile(resolutions, 0.025) << ", "
                << percentile(resolutions, 0.16) << ", "
                << percentile(resolutions, 0.50) << ", "
                << percentile(resolutions, 0.84) << ", "
                << percentile(resolutions, 0.975) << "],\n";
    }
    summary << "  \"r_extra_fixed_R_eff_percentiles_2p5_16_50_84_97p5\": ["
            << percentile(fixedReflectivityResolutions, 0.025) << ", "
            << percentile(fixedReflectivityResolutions, 0.16) << ", "
            << percentile(fixedReflectivityResolutions, 0.50) << ", "
            << percentile(fixedReflectivityResolutions, 0.84) << ", "
            << percentile(fixedReflectivityResolutions, 0.975) << "],\n"
            << "  \"fixed_R_eff_draw_file\": \"bootstrap_r_extra_fixed_R_eff.txt\",\n"
            << "  \"fixed_R_eff_draw_contract\": \"raw one-column replicate-level a draws; each pseudo-dataset refit with R_eff fixed to the selected direct node; suitable for mono-e --fitted-a-draws when count>=500\",\n"
            << "  \"R_eff_grid_boundary_fraction\": "
            << (fixedROnly || rows.empty()
                    ? 0.0 : static_cast<double>(rBoundary) / rows.size()) << ",\n"
            << "  \"r_extra_joint_scan_boundary_fraction\": ";
    if (fixedROnly) summary << "null,\n";
    else summary << (rows.empty()
            ? 0.0 : static_cast<double>(jointResolutionBoundary) / rows.size())
        << ",\n";
    summary << "  \"r_extra_fixed_R_eff_scan_boundary_fraction\": "
            << (rows.empty()
                    ? 0.0
                    : static_cast<double>(fixedReflectivityResolutionBoundary) /
                          rows.size())
            << "\n}\n";
}

int run(const Options &inputOptions) {
    Options options = inputOptions;
    options.grid = requireFile(options.grid);
    options.dataMinus = requireFile(options.dataMinus);
    options.dataCenter = requireFile(options.dataCenter);
    options.dataPlus = requireFile(options.dataPlus);
    options.background = requireFile(options.background);
    options.output = fs::absolute(options.output);
    fs::create_directories(options.output);

    std::cout << "Reading common background and three data positions..." << std::endl;
    const RawData background = readData(options.background, options.binWidth,
                                        options.xMax, options.npePerCharge);
    const std::array<DataPosition, 3> data{
        buildDataPosition("m400", -400.0, options.dataMinus, background, options),
        buildDataPosition("0", 0.0, options.dataCenter, background, options),
        buildDataPosition("p400", 400.0, options.dataPlus, background, options)};
    std::cout << "Reading MC reflectivity grid..." << std::endl;
    const auto grid = readGrid(options.grid, options.poolIdenticalNodes);
    verifyZeroWidthContinuity(grid, options);
    const double gridLow = grid.begin()->second.front().reflectivity;
    const double gridHigh = grid.begin()->second.back().reflectivity;

    std::cout << "Coarse common fit scan..." << std::endl;
    std::vector<double> directNodes;
    for (const auto &node : grid.begin()->second) directNodes.push_back(node.reflectivity);
    const auto coarseR = options.directNodesOnly
        ? directNodes : inclusiveRange(gridLow, gridHigh, options.coarseRStep);
    const auto coarseResolution = inclusiveRange(0.0, options.rMax,
                                                 options.coarseResolutionStep);
    std::vector<SurfacePoint> surface;
    Evaluation best = scanRectangle(coarseR, coarseResolution, data, grid, options,
                                    &surface);

    const double fineRLow = std::max(gridLow, best.reflectivity - 2.0 * options.coarseRStep);
    const double fineRHigh = std::min(gridHigh, best.reflectivity + 2.0 * options.coarseRStep);
    const double fineResolutionLow = std::max(0.0, best.resolution -
                                                   2.5 * options.coarseResolutionStep);
    const double fineResolutionHigh = std::min(options.rMax, best.resolution +
                                                            2.5 * options.coarseResolutionStep);
    std::cout << "Fine profile scan..." << std::endl;
    std::vector<double> fineDirectNodes;
    if (options.directNodesOnly) {
        std::copy_if(directNodes.begin(), directNodes.end(),
                     std::back_inserter(fineDirectNodes), [&](double value) {
                         return value >= fineRLow - 1.0e-12 &&
                                value <= fineRHigh + 1.0e-12;
                     });
        if (fineDirectNodes.empty()) fineDirectNodes.push_back(best.reflectivity);
    }
    const Evaluation fineBest = scanRectangle(
        options.directNodesOnly
            ? fineDirectNodes : inclusiveRange(fineRLow, fineRHigh, options.fineRStep),
        inclusiveRange(fineResolutionLow, fineResolutionHigh,
                       options.fineResolutionStep),
        data, grid, options, &surface);
    if (better(fineBest, best)) best = fineBest;

    // Recompute nuisances at the exact retained minimum.  This also makes the
    // diagnostics independent of which scan stage found the minimum.
    const SmearedBank bestBank = smearBank(grid, best.resolution, options);
    best = evaluate(best.reflectivity, best.resolution, data, grid, bestBank,
                    options.backgroundPriorFraction, options.allowPositionTilt,
                    options.finiteMcLikelihood);
    const auto reflectivityInterval = profileInterval(surface, best.deviance, true);
    const auto resolutionInterval = profileInterval(surface, best.deviance, false);
    int binsUsed = 0;
    for (const auto &position : best.positions) binsUsed += position.binsUsed;
    // Each used on bin is accompanied by the shared off bin and one profiled
    // shared background mean; those two cancel in the nominal dimension count.
    // Remaining fitted parameters are three source areas plus R_eff and a.
    const int ndf = std::max(0, binsUsed - static_cast<int>(data.size()) - 2 -
                               (options.allowPositionTilt ?
                                    static_cast<int>(data.size()) : 0));

    writeSurface(options.output / "profile_surface.tsv", surface, best.deviance);
    writeJson(options.output / "fit_result.json", options, data, grid, best,
              reflectivityInterval, resolutionInterval, binsUsed, ndf);
    writeMarkdown(options.output / "RESULTS.md", best, reflectivityInterval,
                  resolutionInterval, ndf, gridLow, gridHigh);
    writeDiagnostics(options.output / "diagnostics.root", data, best);
    drawOverlays(options.output, data, best);
    if (options.bootstrapReplicates > 0) {
        if (options.allowPositionTilt) {
            throw std::runtime_error(
                "Finite-MC bootstrap is defined for the no-tilt primary only; rerun without tilt");
        }
        const auto bootstrap = runBootstrap(options, data, grid, best);
        const auto bootstrapResolutions = bootstrapResolutionGrid(best.resolution,
                                                                   options.rMax);
        writeBootstrap(options.output, bootstrap, gridLow, gridHigh,
                       bootstrapResolutions.front(), bootstrapResolutions.back(),
                       best.reflectivity, best.resolution,
                       options.bootstrapFixedROnly,
                       options.bootstrapFixedROnly
                           ? options.bootstrapFixedREff : best.reflectivity);
    }
    std::cout << std::setprecision(8)
              << "Best fit: R_eff=" << best.reflectivity
              << ", r_extra=" << best.resolution
              << ", deviance/ndf=" << best.deviance << "/" << ndf << std::endl;
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        return run(parseOptions(argc, argv));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
