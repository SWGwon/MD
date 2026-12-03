#include <TFile.h>
#include <TRandom3.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <string>

namespace fs = std::filesystem;

constexpr double kNpePerCharge = 0.003047797883;

void writeData(const fs::path &path, double signalMean, int seed, bool backgroundOnly) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("phys_tree", "synthetic spatial validation data");
    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    tree.Branch("SyncTime_TTT", &ttt);
    tree.Branch("Charge_CH0", &charge0);
    tree.Branch("Charge_CH1", &charge1);
    const int signalEvents = backgroundOnly ? 0 : 12000;
    const int backgroundEvents = 3000;
    const int totalEvents = signalEvents + backgroundEvents;
    for (int event = 0; event < totalEvents; ++event) {
        double total = 0.0;
        if (event < signalEvents) {
            total = random.PoissonD(signalMean);
        } else {
            total = random.Exp(8.0);
        }
        const double fraction = std::clamp(random.Gaus(0.46, 0.03), 0.05, 0.95);
        charge0 = total * (1.0 - fraction) / kNpePerCharge;
        charge1 = total * fraction / kNpePerCharge;
        ttt = static_cast<ULong64_t>(std::llround(
            125.0e6 * 100.0 * event / std::max(1, totalEvents - 1)));
        tree.Fill();
    }
    tree.Write();
}

void writeMc(const fs::path &path, double mean, int seed) {
    TRandom3 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("output", "synthetic spatial validation MC");
    int npe = 0;
    double scintEdep = 0.477334;
    tree.Branch("mcpecount", &npe);
    tree.Branch("scintEdep", &scintEdep);
    constexpr int events = 5000;
    for (int event = 0; event < events; ++event) {
        npe = static_cast<int>(random.PoissonD(mean));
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
    writeData(output / "background.root", 0.0, 1000, true);
    struct Position { const char *label; double mean; int seed; };
    const Position positions[] = {
        {"p200", 82.0, 1100},
        {"m400", 94.0, 1200},
        {"center", 46.0, 1300},
        {"p400", 119.0, 1400},
        {"m200", 68.0, 1500},
    };
    for (const auto &position : positions) {
        writeData(output / (std::string(position.label) + "_data.root"),
                  position.mean, position.seed, false);
        writeMc(output / (std::string(position.label) + "_mc.root"),
                position.mean, position.seed + 1);
    }
    return 0;
}
