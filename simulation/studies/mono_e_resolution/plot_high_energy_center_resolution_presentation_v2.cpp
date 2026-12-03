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
    bool quoted = false;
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

std::vector<Row> readFrozenRows(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open frozen CSV: " + path);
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
            throw std::runtime_error("frozen CSV metadata differs from failed-v1 contract");
        }
    }
    if (!std::getline(input, line) ||
        line != "kind,dataset,energy_mev,metric,point,event68_low,event68_high,raw95_low,raw95_high,quoted") {
        throw std::runtime_error("frozen CSV header differs from contract");
    }

    std::vector<Row> rows;
    std::map<std::tuple<std::string, std::string, double, std::string>, int> seen;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = splitComma(line);
        if (fields.size() != 10) throw std::runtime_error("malformed frozen CSV row");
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
        if (fields[9] != "0") {
            throw std::runtime_error("failed-v1 presentation must contain no quoted row");
        }
        row.quoted = false;
        const bool metricOk = row.metric == "rms" || row.metric == "central68";
        const bool newOk = row.kind == "new" &&
            (row.dataset == "seed1" || row.dataset == "seed2" || row.dataset == "pool") &&
            (row.energy == 1.0 || row.energy == 2.0 || row.energy == 4.0 || row.energy == 8.0);
        const bool diagnosticOk = row.kind == "diagnostic" && row.dataset == "seed1" &&
            row.energy == 0.477334;
        if (!metricOk || (!newOk && !diagnosticOk) || row.point < 0.0 ||
            row.eventLow < 0.0 || row.eventHigh < row.eventLow || row.rawLow < 0.0 ||
            row.rawHigh < row.rawLow) {
            throw std::runtime_error("unauthorized or invalid frozen CSV row");
        }
        const auto key = std::make_tuple(row.kind, row.dataset, row.energy, row.metric);
        if (++seen[key] != 1) throw std::runtime_error("duplicate frozen CSV row");
        rows.push_back(row);
    }
    if (rows.size() != 26 || seen.size() != 26) {
        throw std::runtime_error("frozen CSV must contain the exact 26-row universe");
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

TGraph *pointGraph(const std::vector<Row> &rows) {
    auto *graph = new TGraph(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        graph->SetPoint(static_cast<int>(i), rows[i].energy, rows[i].point);
    }
    return graph;
}

TGraphAsymmErrors *intervalGraph(const std::vector<Row> &rows, bool rawOuter) {
    auto *graph = new TGraphAsymmErrors(static_cast<int>(rows.size()));
    for (std::size_t i = 0; i < rows.size(); ++i) {
        const double low = rawOuter ? rows[i].rawLow : rows[i].eventLow;
        const double high = rawOuter ? rows[i].rawHigh : rows[i].eventHigh;
        const double center = 0.5 * (low + high);
        graph->SetPoint(static_cast<int>(i), rows[i].energy, center);
        graph->SetPointError(static_cast<int>(i), 0.0, 0.0, center - low, high - center);
    }
    graph->SetFillStyle(0);
    return graph;
}

void stylePoints(TGraph *graph, int color, int marker, int lineStyle) {
    graph->SetLineColor(color);
    graph->SetLineWidth(1);
    graph->SetLineStyle(lineStyle);
    graph->SetMarkerColor(color);
    graph->SetMarkerStyle(marker);
    graph->SetMarkerSize(1.0);
}

void styleErrors(TGraphAsymmErrors *graph, int color, int width) {
    graph->SetLineColor(color);
    graph->SetLineWidth(width);
    graph->SetMarkerSize(0.0);
}

void drawPanel(TPad *pad, const std::vector<Row> &rows, const std::string &metric,
               const std::string &yTitle, bool bottom) {
    pad->cd();
    pad->SetLogx();
    pad->SetGridx();
    pad->SetGridy();
    pad->SetLeftMargin(0.12);
    pad->SetRightMargin(0.035);
    pad->SetTopMargin(bottom ? 0.035 : 0.075);
    pad->SetBottomMargin(bottom ? 0.19 : 0.055);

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
    frame->GetYaxis()->SetTitleOffset(1.25);
    frame->GetXaxis()->SetLimits(0.40, 9.25);
    frame->GetXaxis()->SetMoreLogLabels();
    frame->GetXaxis()->SetNoExponent();
    frame->GetXaxis()->SetLabelSize(bottom ? 0.045 : 0.0);
    frame->GetXaxis()->SetTitle(bottom ? "Electron kinetic energy [MeV]" : "");
    frame->GetXaxis()->SetTitleSize(bottom ? 0.05 : 0.0);

    // These straight segments are deliberately only visual guides.  They do not
    // define a fit or interpolation, and no value is read from between markers.
    auto *seed1Guide = pointGraph(seed1);
    auto *seed2Guide = pointGraph(seed2);
    stylePoints(seed1Guide, kAzure + 1, 24, 1);
    stylePoints(seed2Guide, kRed + 1, 26, 2);
    seed1Guide->Draw("LP SAME");
    seed2Guide->Draw("LP SAME");

    auto *seed1Inner = intervalGraph(seed1, false);
    auto *seed2Inner = intervalGraph(seed2, false);
    styleErrors(seed1Inner, kAzure + 1, 2);
    styleErrors(seed2Inner, kRed + 1, 2);
    seed1Inner->Draw("PZ SAME");
    seed2Inner->Draw("PZ SAME");
    seed1Guide->Draw("P SAME");
    seed2Guide->Draw("P SAME");

    // The failed pooled diagnostic remains disconnected and open.  Both the
    // event-only inner and raw-a+MC outer propagation intervals are shown.
    auto *poolOuter = intervalGraph(pool, true);
    auto *poolInner = intervalGraph(pool, false);
    styleErrors(poolOuter, kGreen + 1, 1);
    styleErrors(poolInner, kGreen + 3, 2);
    poolOuter->Draw("PZ SAME");
    poolInner->Draw("PZ SAME");
    auto *poolPoints = pointGraph(pool);
    stylePoints(poolPoints, kGreen + 2, 32, 1);
    poolPoints->SetLineWidth(0);
    poolPoints->Draw("P SAME");

    // The previous 477.334-keV quality-gate failure is isolated from every line.
    auto *diagnosticOuter = intervalGraph(diagnostic, true);
    auto *diagnosticInner = intervalGraph(diagnostic, false);
    styleErrors(diagnosticOuter, kGray + 2, 1);
    styleErrors(diagnosticInner, kGray + 3, 2);
    diagnosticOuter->Draw("PZ SAME");
    diagnosticInner->Draw("PZ SAME");
    auto *diagnosticPoint = pointGraph(diagnostic);
    stylePoints(diagnosticPoint, kGray + 3, 25, 1);
    diagnosticPoint->SetLineWidth(0);
    diagnosticPoint->Draw("P SAME");

    auto *legend = new TLegend(0.43, bottom ? 0.56 : 0.59, 0.955,
                               bottom ? 0.87 : 0.90);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.026);
    legend->AddEntry(seed1Guide, "seed1 MC + thin solid eye-guide", "lp");
    legend->AddEntry(seed2Guide, "seed2 MC + thin dashed eye-guide", "lp");
    legend->AddEntry(poolPoints, "pooled diagnostic (open, unquoted; no line)", "p");
    legend->AddEntry(diagnosticPoint,
                     "0.477334 MeV prior-gate-FAIL (open, isolated)", "p");
    legend->Draw();
}

void makePlot(const std::string &csv, const std::string &png, const std::string &pdf) {
    const auto rows = readFrozenRows(csv);
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");

    TCanvas canvas("high_energy_resolution_presentation_v2", "", 1200, 1180);
    auto *top = new TPad("top_v2", "", 0.0, 0.51, 1.0, 0.92);
    auto *bottom = new TPad("bottom_v2", "", 0.0, 0.11, 1.0, 0.51);
    top->Draw();
    bottom->Draw();
    drawPanel(top, rows, "rms", "RMS #sigma_{E}/E", false);
    drawPanel(bottom, rows, "central68", "Central-68% half-width / E", true);

    canvas.cd();
    TLatex text;
    text.SetNDC();
    text.SetTextAlign(22);
    text.SetTextFont(42);
    text.SetTextSize(0.027);
    text.DrawLatex(0.52, 0.970, "Conditional MC prediction, not measured Data");
    text.SetTextSize(0.019);
    text.DrawLatex(0.52, 0.942,
                   "x=0 center | Lscale=2, R_{eff}=0.56, GM1 | truth-contained |E_{dep}-E_{kin}| #leq 1 keV");
    text.SetTextSize(0.0155);
    text.DrawLatex(0.52, 0.080,
                   "Lines connect seed markers only as guides to the eye; they are not a fit, interpolation, or measured Data.");
    text.DrawLatex(0.52, 0.060,
                   "Bars: seed1/seed2 and pooled inner = event-bootstrap 68%; pooled outer = conditional raw-a+MC 95%.");
    text.DrawLatex(0.52, 0.040,
                   "Global pooling FAIL: 1 MeV center containment 19733/20000 vs 19802/20000; Holm p=0.0179.");
    text.DrawLatex(0.52, 0.020,
                   "#Delta=0.00345 > 3SE=0.00322. Pooled values remain disconnected, open, diagnostic, and unquoted.");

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
