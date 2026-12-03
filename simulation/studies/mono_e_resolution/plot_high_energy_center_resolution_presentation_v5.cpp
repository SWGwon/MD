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
#include <map>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace {

struct Row {
    std::string kind;
    std::string dataset;
    double energy = 0.0;
    std::string metric;
    double point = 0.0;
    double eventLow = 0.0;
    double eventHigh = 0.0;
    double rawLow = 0.0;
    double rawHigh = 0.0;
};

std::vector<std::string> splitComma(const std::string &line) {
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

double strictDouble(const std::string &text) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(value)) {
        throw std::runtime_error("non-canonical numeric field in frozen CSV");
    }
    return value;
}

std::vector<Row> readExactPooledRms(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open frozen v1 CSV: " + path);
    std::string line;
    const std::array<std::string, 5> metadata = {
        "# experimental_data_used=false",
        "# measured_points=0",
        "# prediction_label=conditional MC prediction, not measured Data",
        "# benchmark=conditional Lscale=2,R_eff=0.56,GM1,x=0,truth-contained abs1keV",
        "# global_pool_eligible=false",
    };
    for (const auto &expected : metadata) {
        if (!std::getline(input, line) || line != expected) {
            throw std::runtime_error("frozen v1 metadata differs from v5 contract");
        }
    }
    if (!std::getline(input, line) ||
        line != "kind,dataset,energy_mev,metric,point,event68_low,event68_high,raw95_low,raw95_high,quoted") {
        throw std::runtime_error("frozen v1 CSV header differs from contract");
    }

    int rowCount = 0;
    std::map<std::tuple<std::string, std::string, double, std::string>, int> universe;
    std::vector<Row> pooledRms;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = splitComma(line);
        if (fields.size() != 10 || fields[9] != "0") {
            throw std::runtime_error("v5 requires the exact all-unquoted v1 CSV");
        }
        Row row;
        row.kind = fields[0];
        row.dataset = fields[1];
        row.energy = strictDouble(fields[2]);
        row.metric = fields[3];
        row.point = strictDouble(fields[4]);
        row.eventLow = strictDouble(fields[5]);
        row.eventHigh = strictDouble(fields[6]);
        row.rawLow = strictDouble(fields[7]);
        row.rawHigh = strictDouble(fields[8]);

        const bool metricOk = row.metric == "rms" || row.metric == "central68";
        const bool newOk = row.kind == "new" &&
            (row.dataset == "seed1" || row.dataset == "seed2" || row.dataset == "pool") &&
            (row.energy == 1.0 || row.energy == 2.0 || row.energy == 4.0 || row.energy == 8.0);
        const bool diagnosticOk = row.kind == "diagnostic" && row.dataset == "seed1" &&
            row.energy == 0.477334;
        if (!metricOk || (!newOk && !diagnosticOk) || row.point < 0.0 ||
            row.eventLow < 0.0 || row.eventHigh < row.eventLow || row.rawLow < 0.0 ||
            row.rawHigh < row.rawLow) {
            throw std::runtime_error("unauthorized or invalid frozen v1 CSV row");
        }
        const auto key = std::make_tuple(row.kind, row.dataset, row.energy, row.metric);
        if (++universe[key] != 1) throw std::runtime_error("duplicate frozen v1 CSV row");
        ++rowCount;
        if (row.kind == "new" && row.dataset == "pool" && row.metric == "rms") {
            pooledRms.push_back(row);
        }
    }
    if (rowCount != 26 || universe.size() != 26 || pooledRms.size() != 4) {
        throw std::runtime_error("frozen v1 CSV universe differs from v5 contract");
    }
    std::sort(pooledRms.begin(), pooledRms.end(), [](const Row &a, const Row &b) {
        return a.energy < b.energy;
    });
    return pooledRms;
}

TGraphAsymmErrors *eventBars(const std::vector<Row> &rows) {
    auto *graph = new TGraphAsymmErrors(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        const double center = 0.5 * (rows[i].eventLow + rows[i].eventHigh);
        graph->SetPoint(static_cast<int>(i), rows[i].energy, center);
        graph->SetPointError(static_cast<int>(i), 0.0, 0.0,
                             center - rows[i].eventLow, rows[i].eventHigh - center);
    }
    graph->SetLineColor(kAzure + 2);
    graph->SetLineStyle(1);
    graph->SetLineWidth(4);
    graph->SetMarkerSize(0.0);
    graph->SetFillStyle(0);
    return graph;
}

TGraph *combinedCurve(const std::vector<Row> &rows) {
    auto *graph = new TGraph(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        graph->SetPoint(static_cast<int>(i), rows[i].energy, rows[i].point);
    }
    graph->SetLineColor(kAzure + 1);
    graph->SetLineStyle(1);
    graph->SetLineWidth(3);
    graph->SetMarkerColor(kAzure + 1);
    graph->SetMarkerStyle(20);
    graph->SetMarkerSize(1.55);
    return graph;
}

void makePlot(const std::string &csv, const std::string &png, const std::string &pdf) {
    const auto rows = readExactPooledRms(csv);
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");

    TCanvas canvas("high_energy_resolution_presentation_v5", "", 1600, 1050);
    canvas.SetLogx();
    canvas.SetGrid(0, 0);
    canvas.SetLeftMargin(0.145);
    canvas.SetRightMargin(0.035);
    canvas.SetTopMargin(0.17);
    canvas.SetBottomMargin(0.22);

    auto *frame = canvas.DrawFrame(0.75, 0.0, 9.25, 0.125);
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
    frame->GetXaxis()->SetTickLength(0.020);
    frame->GetYaxis()->SetTickLength(0.020);

    auto *bars = eventBars(rows);
    bars->Draw("PZ SAME");
    auto *curve = combinedCurve(rows);
    curve->Draw("LP SAME");

    auto *legend = new TLegend(0.57, 0.74, 0.90, 0.83);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.038);
    legend->AddEntry(curve, "Combined MC (unquoted)", "lp");
    legend->Draw();

    TLatex text;
    text.SetNDC();
    text.SetTextAlign(22);
    text.SetTextFont(42);
    text.SetTextSize(0.047);
    text.DrawLatex(0.54, 0.955, "Conditional MC energy-resolution prediction");
    text.SetTextSize(0.031);
    text.DrawLatex(0.54, 0.905, "x=0 | Lscale=2 | R_{eff}=0.56 | GM1");
    text.SetTextSize(0.025);
    text.DrawLatex(0.54, 0.024,
                   "MC only #font[122]{-} not a measured detector resolution; combined result is diagnostic/unquoted.");

    canvas.SaveAs(png.c_str());
    canvas.SaveAs(pdf.c_str());
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 7) {
            std::cerr << "usage: " << argv[0] << " --csv FILE --png FILE --pdf FILE\n";
            return 1;
        }
        std::map<std::string, std::string> options;
        for (int i = 1; i + 1 < argc; i += 2) options[argv[i]] = argv[i + 1];
        for (const char *key : {"--csv", "--png", "--pdf"}) {
            if (!options.count(key)) throw std::runtime_error(std::string("missing ") + key);
        }
        makePlot(options["--csv"], options["--png"], options["--pdf"]);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 2;
    }
}
