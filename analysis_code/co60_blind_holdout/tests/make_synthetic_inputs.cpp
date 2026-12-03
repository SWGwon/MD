#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kNpePerCharge = 0.003047797883;
constexpr double kTrueResolution = 0.50;
// Places the two truth shoulders near 96 and 112 NPE, straddling the fixed
// 100.5-NPE transfer split so both diagnostic gain fits are identifiable.
constexpr double kNpePerMeV = 100.0;

double sampleDepositedEnergy(std::mt19937_64 &random) {
    std::uniform_real_distribution<double> uniform(0.0, 1.0);
    const double comptonEdge = uniform(random) < 0.50 ? 0.963 : 1.118;
    // Rising Compton-like continua with two frozen shoulders in the holdout window.
    return 0.06 + (comptonEdge - 0.06) * std::sqrt(uniform(random));
}

int sampleIntegerNpe(std::mt19937_64 &random, double energyMeV) {
    const double mean = kNpePerMeV * energyMeV;
    return std::poisson_distribution<int>(mean)(random);
}

double smearNpe(std::mt19937_64 &random, int npe) {
    if (npe <= 0) return 0.0;
    std::normal_distribution<double> gaussian(
        static_cast<double>(npe),
        kTrueResolution * std::sqrt(static_cast<double>(npe)));
    return std::max(0.0, gaussian(random));
}

double sampleBackground(std::mt19937_64 &random) {
    std::uniform_real_distribution<double> uniform(0.0, 1.0);
    if (uniform(random) < 0.08) {
        return std::uniform_real_distribution<double>(40.0, 190.0)(random);
    }
    return std::min(280.0, std::exponential_distribution<double>(1.0 / 24.0)(random));
}

void writeMc(const fs::path &path, std::uint64_t seed, int events) {
    std::mt19937_64 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("output", "output");
    int mcpecount = 0;
    double scintEdep = 0.0;
    tree.Branch("mcpecount", &mcpecount, "mcpecount/I");
    tree.Branch("scintEdep", &scintEdep, "scintEdep/D");
    for (int event = 0; event < events; ++event) {
        scintEdep = sampleDepositedEnergy(random);
        mcpecount = sampleIntegerNpe(random, scintEdep);
        tree.Fill();
    }
    tree.Write();
    file.Close();
}

void writeDataTree(const fs::path &path, std::vector<double> npe,
                   std::mt19937_64 &random) {
    std::shuffle(npe.begin(), npe.end(), random);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("phys_tree", "phys_tree");
    ULong64_t SyncTime_TTT = 0;
    double Charge_CH0 = 0.0;
    double Charge_CH1 = 0.0;
    tree.Branch("SyncTime_TTT", &SyncTime_TTT, "SyncTime_TTT/l");
    tree.Branch("Charge_CH0", &Charge_CH0, "Charge_CH0/D");
    tree.Branch("Charge_CH1", &Charge_CH1, "Charge_CH1/D");
    constexpr ULong64_t durationTicks = 125000000ULL * 3600ULL;
    for (std::size_t entry = 0; entry < npe.size(); ++entry) {
        SyncTime_TTT = static_cast<ULong64_t>(
            static_cast<long double>(durationTicks) * entry /
            std::max<std::size_t>(1, npe.size() - 1));
        Charge_CH0 = npe[entry] / kNpePerCharge;
        Charge_CH1 = 0.0;
        tree.Fill();
    }
    tree.Write();
    file.Close();
}

void writeOn(const fs::path &path, std::uint64_t seed,
             int sourceEvents, int backgroundEvents, bool distortEnergyResponse) {
    std::mt19937_64 random(seed);
    std::vector<double> npe;
    npe.reserve(sourceEvents + backgroundEvents);
    for (int event = 0; event < sourceEvents; ++event) {
        const double energyMeV = sampleDepositedEnergy(random);
        double response = smearNpe(random, sampleIntegerNpe(random, energyMeV));
        if (distortEnergyResponse) {
            // Deliberately violates a single transferred gain: the response below
            // and above the two-edge midpoint is shifted in opposite directions.
            response *= energyMeV < 1.040760 ? 0.94 : 1.06;
        }
        npe.push_back(response);
    }
    for (int event = 0; event < backgroundEvents; ++event) {
        npe.push_back(sampleBackground(random));
    }
    writeDataTree(path, std::move(npe), random);
}

void writeOff(const fs::path &path, std::uint64_t seed, int events) {
    std::mt19937_64 random(seed);
    std::vector<double> npe;
    npe.reserve(events);
    for (int event = 0; event < events; ++event) {
        npe.push_back(sampleBackground(random));
    }
    writeDataTree(path, std::move(npe), random);
}

int run(const fs::path &output) {
    fs::create_directories(output);
    writeMc(output / "Co60.root", 980001, 150000);
    writeOn(output / "Co60_data.root", 980002, 100000, 30000, false);
    writeOn(output / "Co60_data_distorted.root", 980006, 100000, 30000, true);
    writeOff(output / "background.root", 980003, 30000);
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 2) throw std::runtime_error("usage: make_synthetic_inputs OUTPUT_DIR");
        return run(fs::absolute(argv[1]));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
