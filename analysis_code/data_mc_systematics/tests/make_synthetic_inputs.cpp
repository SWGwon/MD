#include <TFile.h>
#include <TRandom3.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

namespace fs = std::filesystem;

constexpr double kNpePerCharge = 0.003047797883;
constexpr double kTruthP = 0.42;
constexpr double kTruthR = 0.30;

struct NpePair {
    int n0 = 0;
    int n1 = 0;
};

NpePair drawMc(TRandom3 &random, bool cobalt) {
    // Broad, non-Gaussian source shapes make the cross-source test meaningful.
    const double u = random.Uniform();
    const double mean = cobalt ? (u < 0.62 ? 205.0 : 315.0)
                                : (u < 0.68 ? 82.0 : 132.0);
    const int total = std::max(1, static_cast<int>(random.PoissonD(mean)));
    const int n0 = random.Binomial(total, 0.50);
    return {n0, total - n0};
}

void writeMc(const fs::path &path, bool cobalt, int events, int seed,
             double retainedFraction = 1.0) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("output", "synthetic MC output");
    int mcpecount = 0;
    auto ids = std::make_unique<std::vector<int>>();
    auto npes = std::make_unique<std::vector<int>>();
    std::vector<int> *idsPointer = ids.get();
    std::vector<int> *npesPointer = npes.get();
    tree.Branch("mcpecount", &mcpecount);
    tree.Branch("mcPMTID", &idsPointer);
    tree.Branch("mcPMTNPE", &npesPointer);
    for (int event = 0; event < events; ++event) {
        NpePair pair = drawMc(random, cobalt);
        pair.n0 = random.Binomial(pair.n0, retainedFraction);
        pair.n1 = random.Binomial(pair.n1, retainedFraction);
        mcpecount = pair.n0 + pair.n1;
        *ids = {0, 1};
        *npes = {pair.n0, pair.n1};
        tree.Fill();
    }
    tree.Write();
}

double measuredChannel(TRandom3 &random, int n, double channelScale) {
    const int kept = random.Binomial(n, std::min(1.0, kTruthP * channelScale));
    const double smeared = random.Gaus(kept, kTruthR * std::sqrt(static_cast<double>(kept)));
    return std::max(0.0, smeared);
}

void writeData(const fs::path &path, bool cobalt, bool backgroundOnly,
               int signalEvents, int backgroundEvents, int seed) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("phys_tree", "synthetic digitizer data");
    ULong64_t SyncTime_TTT = 0;
    double Charge_CH0 = 0.0;
    double Charge_CH1 = 0.0;
    tree.Branch("SyncTime_TTT", &SyncTime_TTT);
    tree.Branch("Charge_CH0", &Charge_CH0);
    tree.Branch("Charge_CH1", &Charge_CH1);
    const int totalEvents = backgroundOnly ? backgroundEvents : signalEvents + backgroundEvents;
    for (int event = 0; event < totalEvents; ++event) {
        const bool signal = !backgroundOnly && event < signalEvents;
        double npe0 = 0.0;
        double npe1 = 0.0;
        if (signal) {
            const NpePair pair = drawMc(random, cobalt);
            npe0 = measuredChannel(random, pair.n0, 1.0);
            npe1 = measuredChannel(random, pair.n1, 1.0);
        } else {
            npe0 = random.Exp(5.0);
            npe1 = random.Exp(4.0);
        }
        Charge_CH0 = npe0 / kNpePerCharge;
        Charge_CH1 = npe1 / kNpePerCharge;
        // Both source and background span exactly 100 s regardless of count.
        SyncTime_TTT = static_cast<ULong64_t>(
            std::llround((100.0 * 125.0e6) * event / std::max(1, totalEvents - 1)));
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
    writeMc(output / "cs.root", false, 30000, 101);
    writeMc(output / "co.root", true, 30000, 102);
    // This template is intentionally dimmer than the measured synthetic data;
    // it exercises the s>1 response-kernel branch.
    writeMc(output / "cs_dim.root", false, 30000, 103, 0.30);
    writeMc(output / "co_dim.root", true, 30000, 104, 0.30);
    writeData(output / "background.root", false, true, 0, 12000, 201);
    writeData(output / "cs_data.root", false, false, 70000, 12000, 202);
    writeData(output / "co_data.root", true, false, 70000, 12000, 203);
    return 0;
}
