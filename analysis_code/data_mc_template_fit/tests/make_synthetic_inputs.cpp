#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kNpePerCharge = 0.003047797883;
constexpr double kEndpointMeV = 0.477334;
constexpr double kTrueReflectivity = 0.55;
constexpr double kTrueResolution = 0.45;

double responseAtEndpoint(double xMm, double reflectivity) {
    const double atR055 = xMm < -1.0 ? 100.0 : (xMm > 1.0 ? 130.0 : 50.0);
    return atR055 * (1.0 + 1.8 * (reflectivity - 0.55));
}

double sampleEnergy(std::mt19937_64 &random) {
    std::uniform_real_distribution<double> uniform(0.0, 1.0);
    if (uniform(random) < 0.08) {
        return kEndpointMeV + (0.55 - kEndpointMeV) * uniform(random);
    }
    return 0.04 + (kEndpointMeV - 0.04) * std::sqrt(uniform(random));
}

int sampleMcNpe(std::mt19937_64 &random, double xMm, double reflectivity,
                double energyMeV) {
    const double mean = std::max(0.01, responseAtEndpoint(xMm, reflectivity) *
                                      energyMeV / kEndpointMeV);
    return std::poisson_distribution<int>(mean)(random);
}

double smearNpe(std::mt19937_64 &random, int npe, double resolution) {
    if (npe <= 0) return 0.0;
    std::normal_distribution<double> gaussian(
        static_cast<double>(npe),
        resolution * std::sqrt(static_cast<double>(npe)));
    return std::max(0.0, gaussian(random));
}

double sampleBackground(std::mt19937_64 &random) {
    return std::min(350.0, std::exponential_distribution<double>(1.0 / 22.0)(random));
}

void writeMc(const fs::path &path, double xMm, double reflectivity,
             std::uint64_t seed, int events) {
    std::mt19937_64 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("output", "output");
    int mcpecount = 0;
    double scintEdep = 0.0;
    tree.Branch("mcpecount", &mcpecount, "mcpecount/I");
    tree.Branch("scintEdep", &scintEdep, "scintEdep/D");
    for (int event = 0; event < events; ++event) {
        scintEdep = sampleEnergy(random);
        mcpecount = sampleMcNpe(random, xMm, reflectivity, scintEdep);
        tree.Fill();
    }
    tree.Write();
    file.Close();
}

void writeData(const fs::path &path, double xMm, double reflectivity,
               std::uint64_t seed, int sourceEvents, int backgroundEvents) {
    std::mt19937_64 random(seed);
    std::vector<double> npe;
    npe.reserve(sourceEvents + backgroundEvents);
    for (int event = 0; event < sourceEvents; ++event) {
        const double energy = sampleEnergy(random);
        const int integerNpe = sampleMcNpe(random, xMm, reflectivity, energy);
        npe.push_back(smearNpe(random, integerNpe, kTrueResolution));
    }
    for (int event = 0; event < backgroundEvents; ++event) {
        npe.push_back(sampleBackground(random));
    }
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

void writeBackground(const fs::path &path, std::uint64_t seed, int events) {
    std::mt19937_64 random(seed);
    TFile file(path.c_str(), "RECREATE");
    TTree tree("phys_tree", "phys_tree");
    ULong64_t SyncTime_TTT = 0;
    double Charge_CH0 = 0.0;
    double Charge_CH1 = 0.0;
    tree.Branch("SyncTime_TTT", &SyncTime_TTT, "SyncTime_TTT/l");
    tree.Branch("Charge_CH0", &Charge_CH0, "Charge_CH0/D");
    tree.Branch("Charge_CH1", &Charge_CH1, "Charge_CH1/D");
    constexpr ULong64_t durationTicks = 125000000ULL * 3600ULL;
    for (int entry = 0; entry < events; ++entry) {
        SyncTime_TTT = static_cast<ULong64_t>(
            static_cast<long double>(durationTicks) * entry /
            std::max(1, events - 1));
        Charge_CH0 = sampleBackground(random) / kNpePerCharge;
        Charge_CH1 = 0.0;
        tree.Fill();
    }
    tree.Write();
    file.Close();
}

std::string slug(double value) {
    std::ostringstream out;
    out << std::fixed << std::setprecision(2) << value;
    std::string result = out.str();
    std::replace(result.begin(), result.end(), '.', 'p');
    std::replace(result.begin(), result.end(), '-', 'm');
    return result;
}

int run(const fs::path &output) {
    fs::create_directories(output);
    const std::array<double, 3> positions{-400.0, 0.0, 400.0};
    const std::array<double, 6> reflectivities{0.40, 0.45, 0.50, 0.55, 0.60, 0.65};
    auto generateGrid = [&](const std::string &gridName,
                            const std::string &fileSuffix,
                            std::uint64_t seed) {
        std::ofstream grid(output / gridName);
        grid << "position_mm\treflectivity\tmc_root\n";
        for (const double x : positions) {
            for (const double reflectivity : reflectivities) {
                const fs::path path = output / ("mc_x" + slug(x) + "_r" +
                    slug(reflectivity) + fileSuffix + ".root");
                writeMc(path, x, reflectivity, seed++, 300000);
                grid << x << '\t' << reflectivity << '\t'
                     << fs::absolute(path).string() << '\n';
            }
        }
    };
    generateGrid("grid.tsv", "", 730000);
    generateGrid("grid_seed2.tsv", "_seed2", 830000);
    // Five-node subset used by the nested common-vs-position-specific R test.
    // It reuses the same independently generated ROOT auxiliaries as grid.tsv.
    const std::array<double, 5> positionTestReflectivities{
        0.45, 0.50, 0.55, 0.60, 0.65};
    std::ofstream positionGrid(output / "grid_position_r.tsv");
    positionGrid << "position_mm\treflectivity\tmc_root\n";
    for (const double x : positions) {
        for (const double reflectivity : positionTestReflectivities) {
            const fs::path path = output / ("mc_x" + slug(x) + "_r" +
                slug(reflectivity) + ".root");
            positionGrid << x << '\t' << reflectivity << '\t'
                         << fs::absolute(path).string() << '\n';
        }
    }
    writeBackground(output / "background.root", 740000, 150000);
    writeData(output / "data_m400.root", -400.0, kTrueReflectivity,
              740001, 540000, 150000);
    writeData(output / "data_0.root", 0.0, kTrueReflectivity,
              740002, 540000, 150000);
    writeData(output / "data_p400.root", 400.0, kTrueReflectivity,
              740003, 540000, 150000);
    writeData(output / "data_separate_m400.root", -400.0, 0.50,
              750001, 540000, 150000);
    writeData(output / "data_separate_0.root", 0.0, 0.55,
              750002, 540000, 150000);
    writeData(output / "data_separate_p400.root", 400.0, 0.60,
              750003, 540000, 150000);
    std::ofstream truth(output / "truth.txt");
    truth << std::setprecision(12)
          << "R_eff " << kTrueReflectivity << '\n'
          << "r_extra " << kTrueResolution << '\n'
          << "separate_R_eff_m400 0.50\n"
          << "separate_R_eff_0 0.55\n"
          << "separate_R_eff_p400 0.60\n";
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
