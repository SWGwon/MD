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
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

namespace {

struct PlotRow {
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

struct PlotInput {
    std::vector<PlotRow> rows;
    bool eligible = false;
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
        throw std::runtime_error("plot CSV contains a non-canonical numeric field");
    }
    return value;
}

PlotInput readRows(const std::string &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open plot CSV: " + path);
    std::string line;
    const std::array<std::string, 4> fixedMetadata = {
        "# experimental_data_used=false",
        "# measured_points=0",
        "# prediction_label=conditional MC prediction, not measured Data",
        "# benchmark=conditional Lscale=2,R_eff=0.56,GM1,x=0,truth-contained abs1keV",
    };
    for (const auto &expected : fixedMetadata) {
        if (!std::getline(input, line) || line != expected) {
            throw std::runtime_error("plot CSV fixed metadata differs from contract");
        }
    }
    if (!std::getline(input, line) ||
        (line != "# global_pool_eligible=true" &&
         line != "# global_pool_eligible=false")) {
        throw std::runtime_error("plot CSV lacks the frozen global eligibility flag");
    }
    PlotInput result;
    result.eligible = line == "# global_pool_eligible=true";
    if (!std::getline(input, line) ||
        line != "kind,dataset,energy_mev,metric,point,event68_low,event68_high,raw95_low,raw95_high,quoted") {
        throw std::runtime_error("plot CSV header differs from contract");
    }
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = splitComma(line);
        if (fields.size() != 10) throw std::runtime_error("malformed plot CSV row");
        PlotRow row;
        row.kind = fields[0];
        row.dataset = fields[1];
        row.energy = strictDouble(fields[2]);
        row.metric = fields[3];
        row.point = strictDouble(fields[4]);
        row.eventLow = strictDouble(fields[5]);
        row.eventHigh = strictDouble(fields[6]);
        row.rawLow = strictDouble(fields[7]);
        row.rawHigh = strictDouble(fields[8]);
        if (fields[9] != "0" && fields[9] != "1") {
            throw std::runtime_error("plot CSV quoted field must be exactly 0 or 1");
        }
        row.quoted = fields[9] == "1";
        if (!(std::isfinite(row.energy) && row.energy > 0.0 &&
              std::isfinite(row.point) && std::isfinite(row.eventLow) &&
              std::isfinite(row.eventHigh) && std::isfinite(row.rawLow) &&
              std::isfinite(row.rawHigh) && row.eventLow <= row.eventHigh &&
              row.rawLow <= row.rawHigh)) {
            throw std::runtime_error("invalid plot CSV value");
        }
        result.rows.push_back(row);
    }
    if (result.rows.empty()) throw std::runtime_error("empty plot CSV");
    if (result.rows.size() != 26) {
        throw std::runtime_error("plot CSV must contain exactly 26 fixed rows");
    }
    std::map<std::tuple<std::string, std::string, double, std::string>, int> universe;
    for (const auto &row : result.rows) {
        if (row.point < 0.0 || row.eventLow < 0.0 || row.eventHigh < 0.0 ||
            row.rawLow < 0.0 || row.rawHigh < 0.0) {
            throw std::runtime_error("resolution plot values must be non-negative");
        }
        const bool metricOk = row.metric == "rms" || row.metric == "central68";
        const bool newRow = row.kind == "new" &&
            (row.dataset == "seed1" || row.dataset == "seed2" ||
             row.dataset == "pool") &&
            (row.energy == 1.0 || row.energy == 2.0 || row.energy == 4.0 ||
             row.energy == 8.0);
        const bool diagnosticRow = row.kind == "diagnostic" &&
            row.dataset == "seed1" && row.energy == 0.477334;
        if (!metricOk || (!newRow && !diagnosticRow)) {
            throw std::runtime_error("plot CSV contains an unauthorized row");
        }
        const auto key = std::make_tuple(row.kind, row.dataset, row.energy, row.metric);
        if (++universe[key] != 1) {
            throw std::runtime_error("plot CSV contains a duplicate row");
        }
        const bool expectedQuoted = result.eligible && newRow && row.dataset == "pool";
        if (row.quoted != expectedQuoted) {
            throw std::runtime_error("plot quoted rows disagree with global eligibility");
        }
    }
    return result;
}

std::vector<PlotRow> select(const std::vector<PlotRow> &rows,
                            const std::string &kind, const std::string &dataset,
                            const std::string &metric) {
    std::vector<PlotRow> result;
    for (const auto &row : rows) {
        if (row.kind == kind && row.dataset == dataset && row.metric == metric) {
            result.push_back(row);
        }
    }
    std::sort(result.begin(), result.end(),
              [](const PlotRow &left, const PlotRow &right) {
                  return left.energy < right.energy;
              });
    return result;
}

TGraphAsymmErrors *intervalGraphFor(const std::vector<PlotRow> &rows, bool outer,
                                    double xScale = 1.0) {
    auto *graph = new TGraphAsymmErrors(static_cast<int>(rows.size()));
    for (std::size_t index = 0; index < rows.size(); ++index) {
        const double low = outer ? rows[index].rawLow : rows[index].eventLow;
        const double high = outer ? rows[index].rawHigh : rows[index].eventHigh;
        const double center = 0.5 * (low + high);
        graph->SetPoint(static_cast<int>(index), rows[index].energy * xScale,
                        center);
        graph->SetPointError(static_cast<int>(index), 0.0, 0.0,
                             center - low, high - center);
    }
    return graph;
}

TGraph *pointGraphFor(const std::vector<PlotRow> &rows, double xScale = 1.0) {
    auto *graph = new TGraph(static_cast<int>(rows.size()));
    for (std::size_t index = 0; index < rows.size(); ++index) {
        graph->SetPoint(static_cast<int>(index), rows[index].energy * xScale,
                        rows[index].point);
    }
    return graph;
}

void styleGraph(TGraphAsymmErrors *graph, int color, int marker,
                bool filled, int width, double size) {
    graph->SetLineColor(color);
    graph->SetMarkerColor(color);
    graph->SetMarkerStyle(marker);
    graph->SetMarkerSize(size);
    graph->SetLineWidth(width);
    graph->SetFillStyle(0);
    if (!filled && marker == 20) graph->SetMarkerStyle(24);
    if (!filled && marker == 21) graph->SetMarkerStyle(25);
    if (!filled && marker == 22) graph->SetMarkerStyle(26);
    if (!filled && marker == 23) graph->SetMarkerStyle(32);
}

void stylePoints(TGraph *graph, int color, int marker, bool filled,
                 int width, double size) {
    graph->SetLineColor(color);
    graph->SetMarkerColor(color);
    graph->SetMarkerStyle(marker);
    graph->SetMarkerSize(size);
    graph->SetLineWidth(width);
    if (!filled && marker == 20) graph->SetMarkerStyle(24);
    if (!filled && marker == 21) graph->SetMarkerStyle(25);
    if (!filled && marker == 22) graph->SetMarkerStyle(26);
    if (!filled && marker == 23) graph->SetMarkerStyle(32);
}

void drawPanel(TPad *pad, const std::vector<PlotRow> &rows,
               const std::string &metric, const std::string &yTitle,
               bool eligible, bool bottom) {
    pad->cd();
    pad->SetLogx();
    pad->SetGridx();
    pad->SetGridy();
    pad->SetLeftMargin(0.12);
    pad->SetRightMargin(0.035);
    pad->SetTopMargin(bottom ? 0.035 : 0.075);
    pad->SetBottomMargin(bottom ? 0.19 : 0.055);
    const auto pool = select(rows, "new", "pool", metric);
    const auto seed1 = select(rows, "new", "seed1", metric);
    const auto seed2 = select(rows, "new", "seed2", metric);
    const auto diagnostic = select(rows, "diagnostic", "seed1", metric);
    if (pool.size() != 4 || seed1.size() != 4 || seed2.size() != 4 ||
        diagnostic.size() != 1) {
        throw std::runtime_error("plot CSV fixed row dimensions differ");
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

    auto *legend = new TLegend(0.44, bottom ? 0.58 : 0.61, 0.955,
                               bottom ? 0.87 : 0.91);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.028);
    if (eligible) {
        auto *outer = intervalGraphFor(pool, true);
        styleGraph(outer, kGreen + 2, 20, true, 1, 0.0);
        outer->SetMarkerSize(0.0);
        outer->Draw("PZ SAME");
        auto *inner = intervalGraphFor(pool, false);
        styleGraph(inner, kGreen + 2, 20, true, 2, 0.0);
        inner->SetMarkerSize(0.0);
        inner->Draw("PZ SAME");
        auto *points = pointGraphFor(pool);
        stylePoints(points, kGreen + 2, 20, true, 2, 1.05);
        points->Draw("P SAME");
        legend->AddEntry(points, "pooled new MC (eligible; markers only)", "p");
        auto *guide = new TGraph(4);
        for (int index = 0; index < 4; ++index) {
            guide->SetPoint(index, pool[index].energy,
                            pool[0].point / std::sqrt(pool[index].energy));
        }
        guide->SetLineColor(kGray + 2);
        guide->SetLineStyle(2);
        guide->SetLineWidth(1);
        guide->Draw("L SAME");
        legend->AddEntry(guide, "visual 1/#sqrt{E} guide (anchored; not fit)", "l");
    } else {
        auto *firstErrors = intervalGraphFor(seed1, false, 0.985);
        auto *secondErrors = intervalGraphFor(seed2, false, 1.015);
        styleGraph(firstErrors, kAzure + 1, 20, false, 1, 0.0);
        styleGraph(secondErrors, kRed + 1, 22, false, 1, 0.0);
        firstErrors->SetMarkerSize(0.0);
        secondErrors->SetMarkerSize(0.0);
        firstErrors->Draw("PZ SAME");
        secondErrors->Draw("PZ SAME");
        auto *first = pointGraphFor(seed1, 0.985);
        auto *second = pointGraphFor(seed2, 1.015);
        auto *pooled = pointGraphFor(pool);
        stylePoints(first, kAzure + 1, 20, false, 1, 1.0);
        stylePoints(second, kRed + 1, 22, false, 1, 1.0);
        stylePoints(pooled, kGreen + 2, 23, false, 1, 0.9);
        first->Draw("P SAME");
        second->Draw("P SAME");
        pooled->Draw("P SAME");
        legend->AddEntry(first, "seed1 new MC (unpooled)", "p");
        legend->AddEntry(second, "seed2 new MC (unpooled)", "p");
        legend->AddEntry(pooled, "pooled diagnostic (ineligible/unquoted)", "p");
    }
    auto *diagnosticOuter = intervalGraphFor(diagnostic, true);
    auto *diagnosticInner = intervalGraphFor(diagnostic, false);
    styleGraph(diagnosticOuter, kGray + 2, 21, false, 1, 0.0);
    diagnosticOuter->SetMarkerSize(0.0);
    diagnosticOuter->Draw("PZ SAME");
    styleGraph(diagnosticInner, kGray + 3, 21, false, 2, 0.0);
    diagnosticInner->SetMarkerSize(0.0);
    diagnosticInner->Draw("PZ SAME");
    auto *diagnosticPoint = pointGraphFor(diagnostic);
    stylePoints(diagnosticPoint, kGray + 3, 21, false, 2, 1.0);
    diagnosticPoint->Draw("P SAME");
    legend->AddEntry(diagnosticPoint,
                     "0.477334 MeV prior-gate-FAIL diagnostic (open; excluded from gates/fit)",
                     "p");
    legend->Draw();
}

void makePlot(const std::string &csv, const std::string &png,
              const std::string &pdf) {
    const auto input = readRows(csv);
    const auto &rows = input.rows;
    const bool eligible = input.eligible;
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");
    TCanvas canvas("high_energy_resolution", "", 1120, 1100);
    auto *top = new TPad("top", "", 0.0, 0.50, 1.0, 0.93);
    auto *bottom = new TPad("bottom", "", 0.0, 0.07, 1.0, 0.50);
    top->Draw();
    bottom->Draw();
    drawPanel(top, rows, "rms", "RMS #sigma_{E}/E", eligible, false);
    drawPanel(bottom, rows, "central68", "Central-68% half-width / E", eligible,
              true);
    canvas.cd();
    TLatex text;
    text.SetNDC();
    text.SetTextAlign(22);
    text.SetTextFont(42);
    text.SetTextSize(0.028);
    text.DrawLatex(0.52, 0.972, "Conditional MC prediction, not measured Data");
    text.SetTextSize(0.021);
    text.DrawLatex(0.52, 0.942,
                   "Truth-contained center response | conditional benchmark Lscale=2, R_{eff}=0.56, GM1");
    text.SetTextSize(0.017);
    const std::string status = eligible
        ? "Global pooling gates PASS. Filled pooled markers are quoted; no interpolation line."
        : "Global pooling gates FAIL. No filled pooled markers or pooled curve are quoted.";
    text.DrawLatex(0.52, 0.040, status.c_str());
    text.DrawLatex(0.52, 0.020,
                   "Inner: event-bootstrap 68%; outer: raw-a+MC 95%. Propagation intervals, not calibrated CI.");
    canvas.SaveAs(png.c_str());
    canvas.SaveAs(pdf.c_str());
}

int selfTest(const std::string &csv, const std::string &png,
             const std::string &pdf) {
    makePlot(csv, png, pdf);
    std::ifstream pngInput(png, std::ios::binary | std::ios::ate);
    std::ifstream pdfInput(pdf, std::ios::binary | std::ios::ate);
    if (!pngInput || !pdfInput || pngInput.tellg() < 1000 || pdfInput.tellg() < 1000) {
        std::cerr << "plot output self-test failed\n";
        return 2;
    }
    std::cout << "plot_high_energy_center_resolution self-test PASS\n";
    return 0;
}

}  // namespace

int main(int argc, char **argv) {
    try {
        if (argc == 5 && std::string(argv[1]) == "--self-test") {
            return selfTest(argv[2], argv[3], argv[4]);
        }
        if (argc != 7) {
            std::cerr << "usage: " << argv[0]
                      << " --csv FILE --png FILE --pdf FILE\n";
            return 1;
        }
        std::map<std::string, std::string> options;
        for (int index = 1; index + 1 < argc; index += 2) {
            options[argv[index]] = argv[index + 1];
        }
        for (const char *key : {"--csv", "--png", "--pdf"}) {
            if (!options.count(key)) throw std::runtime_error(std::string("missing ") + key);
        }
        makePlot(options["--csv"], options["--png"], options["--pdf"]);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
