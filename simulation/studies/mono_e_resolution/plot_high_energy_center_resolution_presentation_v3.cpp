#include <TCanvas.h>
#include <TGraph.h>
#include <TGraphAsymmErrors.h>
#include <TH1.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TPad.h>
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

std::vector<Row> readRows(const std::string &path) {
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
            throw std::runtime_error("frozen v1 metadata differs from presentation contract");
        }
    }
    if (!std::getline(input, line) ||
        line != "kind,dataset,energy_mev,metric,point,event68_low,event68_high,raw95_low,raw95_high,quoted") {
        throw std::runtime_error("frozen v1 CSV header differs from contract");
    }

    std::vector<Row> rows;
    std::map<std::tuple<std::string, std::string, double, std::string>, int> seen;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = splitComma(line);
        if (fields.size() != 10 || fields[9] != "0") {
            throw std::runtime_error("v3 requires the exact all-unquoted v1 CSV");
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
        if (++seen[key] != 1) throw std::runtime_error("duplicate frozen v1 CSV row");
        rows.push_back(row);
    }
    if (rows.size() != 26 || seen.size() != 26) {
        throw std::runtime_error("frozen v1 CSV must contain exactly 26 rows");
    }
    return rows;
}

std::vector<Row> select(const std::vector<Row> &rows, const std::string &kind,
                        const std::string &dataset, const std::string &metric) {
    std::vector<Row> selected;
    for (const auto &row : rows) {
        if (row.kind == kind && row.dataset == dataset && row.metric == metric) {
            selected.push_back(row);
        }
    }
    std::sort(selected.begin(), selected.end(), [](const Row &a, const Row &b) {
        return a.energy < b.energy;
    });
    return selected;
}

TGraph *points(const std::vector<Row> &rows) {
    auto *graph = new TGraph(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        graph->SetPoint(static_cast<int>(i), rows[i].energy, rows[i].point);
    }
    return graph;
}

TGraphAsymmErrors *intervals(const std::vector<Row> &rows, bool outer) {
    auto *graph = new TGraphAsymmErrors(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        const double low = outer ? rows[i].rawLow : rows[i].eventLow;
        const double high = outer ? rows[i].rawHigh : rows[i].eventHigh;
        const double center = 0.5 * (low + high);
        graph->SetPoint(static_cast<int>(i), rows[i].energy, center);
        graph->SetPointError(static_cast<int>(i), 0.0, 0.0, center - low, high - center);
    }
    graph->SetFillStyle(0);
    return graph;
}

void styleGuide(TGraph *graph, int color, int marker) {
    graph->SetLineColor(color);
    graph->SetLineStyle(1);
    graph->SetLineWidth(2);
    graph->SetMarkerColor(color);
    graph->SetMarkerStyle(marker);
    graph->SetMarkerSize(1.35);
}

void styleErrors(TGraphAsymmErrors *graph, int color, int width) {
    graph->SetLineColor(color);
    graph->SetLineStyle(1);
    graph->SetLineWidth(width);
    graph->SetMarkerSize(0.0);
}

void drawPanel(TPad *pad, const std::vector<Row> &rows, const std::string &metric,
               const std::string &yTitle, bool bottom) {
    pad->cd();
    pad->SetLogx();
    pad->SetGrid(0, 0);
    pad->SetLeftMargin(0.14);
    pad->SetRightMargin(0.035);
    pad->SetTopMargin(bottom ? 0.025 : 0.075);
    pad->SetBottomMargin(bottom ? 0.20 : 0.055);

    const auto seed1 = select(rows, "new", "seed1", metric);
    const auto seed2 = select(rows, "new", "seed2", metric);
    const auto pool = select(rows, "new", "pool", metric);
    const auto diagnostic = select(rows, "diagnostic", "seed1", metric);
    if (seed1.size() != 4 || seed2.size() != 4 || pool.size() != 4 || diagnostic.size() != 1) {
        throw std::runtime_error("unexpected presentation row dimensions");
    }

    double maximum = 0.0;
    for (const auto &row : rows) {
        if (row.metric == metric) maximum = std::max(maximum, row.rawHigh);
    }
    auto *frame = pad->DrawFrame(0.40, 0.0, 9.25, std::max(0.01, 1.18 * maximum));
    frame->SetTitle("");
    frame->GetYaxis()->SetTitle(yTitle.c_str());
    frame->GetYaxis()->SetTitleOffset(1.12);
    frame->GetYaxis()->SetTitleSize(0.062);
    frame->GetYaxis()->SetLabelSize(0.052);
    frame->GetYaxis()->SetTickLength(0.020);
    frame->GetXaxis()->SetLimits(0.40, 9.25);
    frame->GetXaxis()->SetMoreLogLabels();
    frame->GetXaxis()->SetNoExponent();
    frame->GetXaxis()->SetLabelSize(bottom ? 0.058 : 0.0);
    frame->GetXaxis()->SetTitle(bottom ? "Electron kinetic energy [MeV]" : "");
    frame->GetXaxis()->SetTitleSize(bottom ? 0.064 : 0.0);
    frame->GetXaxis()->SetTitleOffset(1.18);

    auto *seed1Guide = points(seed1);
    auto *seed2Guide = points(seed2);
    styleGuide(seed1Guide, kAzure + 1, 20);
    styleGuide(seed2Guide, kRed + 1, 22);
    seed1Guide->Draw("LP SAME");
    seed2Guide->Draw("LP SAME");

    auto *seed1Inner = intervals(seed1, false);
    auto *seed2Inner = intervals(seed2, false);
    styleErrors(seed1Inner, kAzure + 1, 3);
    styleErrors(seed2Inner, kRed + 1, 3);
    seed1Inner->Draw("PZ SAME");
    seed2Inner->Draw("PZ SAME");
    seed1Guide->Draw("P SAME");
    seed2Guide->Draw("P SAME");

    auto *poolOuter = intervals(pool, true);
    auto *poolInner = intervals(pool, false);
    styleErrors(poolOuter, kGreen + 1, 2);
    styleErrors(poolInner, kGreen + 3, 3);
    poolOuter->Draw("PZ SAME");
    poolInner->Draw("PZ SAME");
    auto *poolPoints = points(pool);
    styleGuide(poolPoints, kGreen + 2, 32);
    poolPoints->SetLineWidth(0);
    poolPoints->Draw("P SAME");

    auto *diagnosticOuter = intervals(diagnostic, true);
    auto *diagnosticInner = intervals(diagnostic, false);
    styleErrors(diagnosticOuter, kGray + 2, 2);
    styleErrors(diagnosticInner, kGray + 3, 3);
    diagnosticOuter->Draw("PZ SAME");
    diagnosticInner->Draw("PZ SAME");
    auto *diagnosticPoint = points(diagnostic);
    styleGuide(diagnosticPoint, kGray + 3, 25);
    diagnosticPoint->SetLineWidth(0);
    diagnosticPoint->Draw("P SAME");

    auto *legend = new TLegend(0.50, bottom ? 0.57 : 0.60, 0.955,
                               bottom ? 0.88 : 0.91);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.038);
    legend->AddEntry(seed1Guide, "Seed 1 MC", "lp");
    legend->AddEntry(seed2Guide, "Seed 2 MC", "lp");
    legend->AddEntry(poolPoints, "Pooled diagnostic (unquoted)", "p");
    legend->AddEntry(diagnosticPoint, "0.477 MeV prior-fail diagnostic", "p");
    legend->Draw();
}

void makePlot(const std::string &csv, const std::string &png, const std::string &pdf) {
    const auto rows = readRows(csv);
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");
    TCanvas canvas("high_energy_resolution_presentation_v3", "", 1500, 1360);
    auto *top = new TPad("top_v3", "", 0.0, 0.51, 1.0, 0.91);
    auto *bottom = new TPad("bottom_v3", "", 0.0, 0.10, 1.0, 0.51);
    top->Draw();
    bottom->Draw();
    drawPanel(top, rows, "rms", "RMS #sigma_{E}/E", false);
    drawPanel(bottom, rows, "central68", "Central-68% half-width / E", true);

    canvas.cd();
    TLatex text;
    text.SetNDC();
    text.SetTextAlign(22);
    text.SetTextFont(42);
    text.SetTextSize(0.041);
    text.DrawLatex(0.53, 0.967, "Conditional MC prediction #font[122]{-} not measured Data");
    text.SetTextSize(0.029);
    text.DrawLatex(0.53, 0.930,
                   "x=0 | Lscale=2 | R_{eff}=0.56 | GM1 | truth-contained #pm1 keV");
    text.SetTextSize(0.026);
    text.DrawLatex(0.53, 0.046,
                   "Connected lines are visual guides; pooled values unquoted.");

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
