#include <TCanvas.h>
#include <TGraph.h>
#include <TGraphAsymmErrors.h>
#include <TH1.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TStyle.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

struct ApproxPlotRow {
    double energyMev = 0.0;
    double rms = 0.0;
    double eventLow = 0.0;
    double eventHigh = 0.0;
};

std::vector<std::string> splitApproxComma(const std::string &line) {
    std::vector<std::string> fields;
    std::size_t start = 0;
    while (true) {
        const std::size_t comma = line.find(',', start);
        if (comma == std::string::npos) {
            fields.push_back(line.substr(start));
            return fields;
        }
        fields.push_back(line.substr(start, comma - start));
        start = comma + 1;
    }
}

double strictApproxPlotDouble(const std::string &text) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("invalid numeric field in approximate plot CSV");
    }
    return value;
}

std::vector<ApproxPlotRow> readApproxRows(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open approximate plot CSV: " + path);
    std::string line;
    const std::array<std::string, 5> metadata = {
        "# experimental_data_used=false",
        "# status=approximate_unvalidated_single_seed",
        "# benchmark=Lscale=1,R_eff=0.57,GM1,x=0,a=0",
        "# selection=truth-contained abs(scintEdep-Ekin/1000)<=0.001MeV",
        "# uncertainty=event-multinomial-bootstrap type7 q16/q84 only",
    };
    for (const auto &expected : metadata) {
        if (!std::getline(input, line) || line != expected) {
            throw std::runtime_error("approximate plot metadata contract mismatch");
        }
    }
    if (!std::getline(input, line) ||
        line != "energy_mev,rms_sigma_e_over_e,event68_low,event68_high") {
        throw std::runtime_error("approximate plot CSV header mismatch");
    }
    std::vector<ApproxPlotRow> rows;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = splitApproxComma(line);
        if (fields.size() != 4) {
            throw std::runtime_error("approximate plot CSV row width mismatch");
        }
        ApproxPlotRow row;
        row.energyMev = strictApproxPlotDouble(fields[0]);
        row.rms = strictApproxPlotDouble(fields[1]);
        row.eventLow = strictApproxPlotDouble(fields[2]);
        row.eventHigh = strictApproxPlotDouble(fields[3]);
        if (row.rms < 0.0 || row.eventLow < 0.0 ||
            row.eventHigh < row.eventLow) {
            throw std::runtime_error("invalid approximate plot interval");
        }
        rows.push_back(row);
    }
    const std::array<double, 4> expectedEnergy = {1.0, 2.0, 4.0, 8.0};
    if (rows.size() != expectedEnergy.size()) {
        throw std::runtime_error("approximate plot requires exactly four rows");
    }
    for (std::size_t index = 0; index < rows.size(); ++index) {
        if (rows[index].energyMev != expectedEnergy[index]) {
            throw std::runtime_error("approximate plot energy/order mismatch");
        }
    }
    return rows;
}

TGraphAsymmErrors *approxEventBars(const std::vector<ApproxPlotRow> &rows) {
    auto *graph = new TGraphAsymmErrors(static_cast<int>(rows.size()));
    for (std::size_t index = 0; index < rows.size(); ++index) {
        const double center = 0.5 * (rows[index].eventLow + rows[index].eventHigh);
        graph->SetPoint(static_cast<int>(index), rows[index].energyMev, center);
        graph->SetPointError(static_cast<int>(index), 0.0, 0.0,
                             center - rows[index].eventLow,
                             rows[index].eventHigh - center);
    }
    graph->SetLineColor(kAzure + 2);
    graph->SetLineStyle(1);
    graph->SetLineWidth(3);
    graph->SetMarkerSize(0.0);
    graph->SetFillStyle(0);
    return graph;
}

TGraph *approxCurve(const std::vector<ApproxPlotRow> &rows) {
    auto *graph = new TGraph(static_cast<int>(rows.size()));
    for (std::size_t index = 0; index < rows.size(); ++index) {
        graph->SetPoint(static_cast<int>(index), rows[index].energyMev, rows[index].rms);
    }
    graph->SetLineColor(kAzure + 1);
    graph->SetLineStyle(1);
    graph->SetLineWidth(4);
    graph->SetMarkerColor(kAzure + 1);
    graph->SetMarkerStyle(24);
    graph->SetMarkerSize(1.8);
    return graph;
}

void makeApproxPlot(const std::string &csv, const std::string &png,
                    const std::string &pdf) {
    const auto rows = readApproxRows(csv);
    double yMaximum = 0.0;
    for (const auto &row : rows) yMaximum = std::max(yMaximum, row.eventHigh);
    yMaximum = std::max(0.02, 1.28 * yMaximum);

    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");
    TCanvas canvas("approx_l1_r057_high_energy", "", 1600, 1050);
    canvas.SetLogx();
    canvas.SetGrid(0, 0);
    canvas.SetLeftMargin(0.145);
    canvas.SetRightMargin(0.035);
    canvas.SetTopMargin(0.17);
    canvas.SetBottomMargin(0.22);

    auto *frame = canvas.DrawFrame(0.75, 0.0, 9.25, yMaximum);
    frame->SetTitle("");
    frame->GetXaxis()->SetTitle("Electron kinetic energy [MeV]");
    frame->GetYaxis()->SetTitle("RMS energy resolution  #sigma_{E}/E");
    frame->GetXaxis()->SetMoreLogLabels();
    frame->GetXaxis()->SetNoExponent();
    frame->GetXaxis()->SetLimits(0.75, 9.25);
    frame->GetXaxis()->SetTitleSize(0.060);
    frame->GetYaxis()->SetTitleSize(0.060);
    frame->GetXaxis()->SetLabelSize(0.050);
    frame->GetYaxis()->SetLabelSize(0.050);
    frame->GetXaxis()->SetTitleOffset(1.00);
    frame->GetYaxis()->SetTitleOffset(1.02);

    auto *bars = approxEventBars(rows);
    bars->Draw("PZ SAME");
    auto *curve = approxCurve(rows);
    curve->Draw("LP SAME");

    auto *legend = new TLegend(0.49, 0.73, 0.91, 0.84);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.037);
    legend->AddEntry(curve, "Truth-contained RMS (single-seed pilot)", "lp");
    legend->AddEntry(bars, "Event-bootstrap 68% interval", "l");
    legend->Draw();

    TLatex text;
    text.SetNDC();
    text.SetTextAlign(22);
    text.SetTextFont(42);
    text.SetTextSize(0.047);
    text.DrawLatex(0.54, 0.955, "Approximate conditional MC energy resolution");
    text.SetTextSize(0.031);
    text.DrawLatex(0.54, 0.905,
                   "x=0 | Lscale=1 | R_{eff}=0.57 | GM1 | a=0");
    text.SetTextSize(0.025);
    text.DrawLatex(
        0.54, 0.024,
        "Single-seed approximate MC only #font[122]{-} not measured Data or a final detector resolution.");

    canvas.SaveAs(png.c_str());
    canvas.SaveAs(pdf.c_str());
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 7) {
            std::cerr << "usage: " << argv[0]
                      << " --csv FILE --png FILE --pdf FILE\n";
            return 1;
        }
        std::string csv;
        std::string png;
        std::string pdf;
        for (int index = 1; index + 1 < argc; index += 2) {
            const std::string key = argv[index];
            if (key == "--csv") csv = argv[index + 1];
            else if (key == "--png") png = argv[index + 1];
            else if (key == "--pdf") pdf = argv[index + 1];
            else throw std::runtime_error("unknown plot option: " + key);
        }
        if (csv.empty() || png.empty() || pdf.empty()) {
            throw std::runtime_error("missing approximate plot option");
        }
        makeApproxPlot(csv, png, pdf);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
