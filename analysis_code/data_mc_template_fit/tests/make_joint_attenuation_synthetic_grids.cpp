#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;

namespace {

std::string slug(double value) {
    std::ostringstream out;
    out << std::fixed << std::setprecision(2) << value;
    std::string result = out.str();
    std::replace(result.begin(), result.end(), '.', 'p');
    std::replace(result.begin(), result.end(), '-', 'm');
    return result;
}

std::string scaleSlug(double value) {
    std::ostringstream out;
    out << std::setprecision(3) << value;
    std::string result = out.str();
    std::replace(result.begin(), result.end(), '.', 'p');
    return result;
}

int run(const fs::path &input, const fs::path &output) {
    fs::create_directories(output);
    const std::array<double, 3> positions{-400.0, 0.0, 400.0};
    const std::array<double, 3> labels{0.50, 0.55, 0.60};
    // Scale 1 is the injected truth family.  The other discrete families are
    // deliberately misspecified, but their least-wrong shape is assigned to
    // the interior R label.  This isolates the strict aggregate R-endpoint gate
    // from the separate artificial-a-upper gate: all conditional R minima must
    // be interior even when a badly misspecified family is correctly rejected
    // for preferring the artificial a=1 ceiling.
    const std::map<double, double> centerRootR{
        {0.25, 0.45}, {0.50, 0.50}, {2.00, 0.60}, {4.00, 0.45}};
    const std::map<double, double> edgeRootR{
        {0.25, 0.40}, {0.50, 0.40}, {2.00, 0.65}, {4.00, 0.40}};
    const std::array<double, 5> scales{0.25, 0.50, 1.00, 2.00, 4.00};
    for (const double scale : scales) {
        const fs::path grid = output / ("grid_scale_" + scaleSlug(scale) + ".tsv");
        std::ofstream out(grid);
        if (!out) throw std::runtime_error("Cannot write " + grid.string());
        out << "position_mm\treflectivity\tmc_root\n"
            << std::setprecision(17);
        for (const double position : positions) {
            for (const double label : labels) {
                const double rootR = scale == 1.0 ? label :
                    (label == 0.55 ? centerRootR.at(scale) : edgeRootR.at(scale));
                const fs::path root = input / (
                    "mc_x" + slug(position) + "_r" + slug(rootR) + ".root");
                if (!fs::is_regular_file(root)) {
                    throw std::runtime_error("Missing synthetic MC ROOT file " +
                                             root.string());
                }
                out << position << '\t' << label << '\t'
                    << fs::absolute(root).string() << '\n';
            }
        }
    }
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 3) {
            throw std::runtime_error(
                "usage: make_joint_attenuation_synthetic_grids INPUT OUTPUT");
        }
        return run(fs::absolute(argv[1]), fs::absolute(argv[2]));
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
