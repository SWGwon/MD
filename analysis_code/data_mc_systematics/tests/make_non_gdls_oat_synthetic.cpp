#include <TFile.h>
#include <TRandom3.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>
#include <tuple>
#include <vector>

namespace fs = std::filesystem;

constexpr double kNpePerCharge = 0.003047797883;

struct Node {
    const char *id;
    const char *role;
    const char *family;
    const char *direction;
    double scale;
    double pmt1Fraction;
};

const std::vector<Node> kNodes{
    {"baseline", "primary", "baseline", "reference", 1.00, 0.45},
    {"global_pmt_pde_0p90", "primary", "pde", "low", 0.90, 0.45},
    {"global_pmt_pde_1p10", "primary", "pde", "high", 1.10, 0.45},
    {"pmt_rho_0p65_gm1", "primary", "pmt_rho", "low", 1.00, 0.39},
    {"pmt_rho_0p85_gm1", "primary", "pmt_rho", "high", 1.00, 0.49},
    {"dry_r0p30_wet_r0p57", "primary", "dry_reflectivity", "low", 0.96, 0.45},
    {"dry_r0p90_wet_r0p57", "primary", "dry_reflectivity", "high", 1.04, 0.45},
    {"tied_ptfe_coverage_0p75", "primary", "tied_coverage", "low", 0.94, 0.45},
    {"tied_ptfe_coverage_0p90", "primary", "tied_coverage", "high", 0.98, 0.45},
    {"rtv_abs_length_10mm", "primary", "rtv_abs_length", "low", 0.92, 0.45},
    {"rtv_abs_length_50mm", "primary", "rtv_abs_length", "high", 0.99, 0.45},
    {"source_x_m10mm", "primary", "source_x", "low", 0.97, 0.44},
    {"source_x_p10mm", "primary", "source_x", "high", 1.03, 0.46},
    {"baseline_seed2", "replicate", "baseline", "replicate", 1.00, 0.45},
};

std::pair<int, int> drawSignal(TRandom3 &random, bool cobalt, double scale,
                               double pmt1Fraction) {
    const double mixture = random.Uniform();
    const double mean = scale * (cobalt ? (mixture < 0.60 ? 84.0 : 126.0)
                                         : (mixture < 0.67 ? 40.0 : 53.0));
    const int total = std::max(0, static_cast<int>(random.PoissonD(mean)));
    const int pmt1 = random.Binomial(total, pmt1Fraction);
    return {total - pmt1, pmt1};
}

void writeMc(const fs::path &path, bool cobalt, int events, int seed,
             double scale, double pmt1Fraction) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("output", "synthetic non-GdLS OAT MC");
    int total = 0;
    auto ids = std::make_unique<std::vector<int>>();
    auto npes = std::make_unique<std::vector<int>>();
    std::vector<int> *idPointer = ids.get();
    std::vector<int> *npePointer = npes.get();
    tree.Branch("mcpecount", &total);
    tree.Branch("mcPMTID", &idPointer);
    tree.Branch("mcPMTNPE", &npePointer);
    for (int event = 0; event < events; ++event) {
        const auto [pmt0, pmt1] = drawSignal(random, cobalt, scale, pmt1Fraction);
        total = pmt0 + pmt1;
        *ids = {0, 1};
        *npes = {pmt0, pmt1};
        tree.Fill();
    }
    tree.Write();
}

void writeData(const fs::path &path, bool cobalt, bool offOnly,
               int signalEvents, int backgroundEvents, int seed) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("phys_tree", "synthetic non-GdLS OAT data");
    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    tree.Branch("SyncTime_TTT", &ttt);
    tree.Branch("Charge_CH0", &charge0);
    tree.Branch("Charge_CH1", &charge1);
    const int events = offOnly ? backgroundEvents : signalEvents + backgroundEvents;
    for (int event = 0; event < events; ++event) {
        double pmt0 = 0.0;
        double pmt1 = 0.0;
        if (!offOnly && event < signalEvents) {
            const auto pair = drawSignal(random, cobalt, 1.0, 0.45);
            pmt0 = pair.first;
            pmt1 = pair.second;
        } else {
            pmt0 = random.Exp(5.0);
            pmt1 = random.Exp(4.0);
        }
        charge0 = pmt0 / kNpePerCharge;
        charge1 = pmt1 / kNpePerCharge;
        ttt = static_cast<ULong64_t>(std::llround(
            125.0e6 * 100.0 * event / std::max(1, events - 1)));
        tree.Fill();
    }
    tree.Write();
}

int main(int argc, char **argv) {
    if (argc != 2) {
        std::cerr << "Usage: " << argv[0] << " OUTPUT_DIR\n";
        return 2;
    }
    const fs::path output = fs::absolute(argv[1]);
    fs::create_directories(output);
    constexpr int mcEvents = 2000;
    writeData(output / "background.root", false, true, 0, 4000, 1001);
    writeData(output / "cs_data.root", false, false, 16000, 4000, 1002);
    writeData(output / "co_data.root", true, false, 16000, 4000, 1003);
    std::ofstream specs(output / "specs.tsv");
    specs << "node\trole\tfamily\tdirection\tcs_root\tco_root\texpected_events\n";
    int index = 0;
    for (const auto &node : kNodes) {
        const fs::path directory = output / node.id;
        fs::create_directories(directory);
        const fs::path cs = directory / "Cs137.root";
        const fs::path co = directory / "Co60.root";
        writeMc(cs, false, mcEvents, 2000 + 2 * index, node.scale, node.pmt1Fraction);
        writeMc(co, true, mcEvents, 2001 + 2 * index, node.scale, node.pmt1Fraction);
        specs << node.id << '\t' << node.role << '\t' << node.family << '\t'
              << node.direction << '\t' << cs.string() << '\t' << co.string() << '\t'
              << mcEvents << '\n';
        ++index;
    }
    return 0;
}
