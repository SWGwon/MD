#include <TBox.h>
#include <TCanvas.h>
#include <TFile.h>
#include <TGraph.h>
#include <TGraphAsymmErrors.h>
#include <TH1D.h>
#include <TH2D.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TMarker.h>
#include <TStyle.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

struct HeatPoint {
    std::string id;
    double reflectivity = 0.0;
    double attenuation = 0.0;
    double response = 0.0;
    double coJs = 0.0;
    double coQuantileRmsPercent = 0.0;
    double coP90ResidualPercent = 0.0;
    std::string marker;
};

struct OverlayRow {
    std::string role;
    std::string label;
    std::string outputStem;
    fs::path diagnostics;
    std::string modelDirectory;
    double response = 0.0;
    double coJs = 0.0;
    double coQuantileRmsPercent = 0.0;
    double coP90ResidualPercent = 0.0;
};

struct CandidatePoint {
    std::string marker;
    std::string label;
    double response = 0.0;
    double rawRatio = 0.0;
    double rawLow = 0.0;
    double rawHigh = 0.0;
    bool absolutePass = false;
    std::array<double, 3> coResidualPercent{};
    double coQuantileRmsPercent = 0.0;
};

struct SpatialPoint {
    std::string modelId;
    int events = 0;
    bool sourceSeries = false;
    bool drySeries = false;
    double sourceX = 0.0;
    double dryReflectivity = 0.0;
    double response = 0.0;
    double rawCsDataOverMc = 0.0;
    double rawCoDataOverMc = 0.0;
    double rawCsMcP90 = 0.0;
    double rawCoMcP90 = 0.0;
    double mcCsPmtRatio = 0.0;
    double mcCoPmtRatio = 0.0;
    double dataCsChannelRatio = 0.0;
    double dataCoChannelRatio = 0.0;
    std::array<double, 3> coResidualPercent{};
};

std::vector<std::string> split(const std::string &line, char delimiter = '\t') {
    std::vector<std::string> fields;
    std::stringstream stream(line);
    std::string field;
    while (std::getline(stream, field, delimiter)) fields.push_back(field);
    if (!line.empty() && line.back() == delimiter) fields.emplace_back();
    return fields;
}

double number(const std::string &value, const std::string &field) {
    std::size_t used = 0;
    const double result = std::stod(value, &used);
    if (used != value.size() || !std::isfinite(result)) {
        throw std::runtime_error("Invalid " + field + " value: " + value);
    }
    return result;
}

std::vector<std::map<std::string, std::string>> readTsv(const fs::path &path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot open TSV: " + path.string());
    std::string line;
    if (!std::getline(input, line)) throw std::runtime_error("Empty TSV: " + path.string());
    const auto header = split(line);
    std::vector<std::map<std::string, std::string>> rows;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        const auto fields = split(line);
        if (fields.size() != header.size()) {
            throw std::runtime_error("TSV field-count mismatch: " + path.string());
        }
        std::map<std::string, std::string> row;
        for (std::size_t index = 0; index < header.size(); ++index) {
            row[header[index]] = fields[index];
        }
        rows.push_back(std::move(row));
    }
    return rows;
}

std::string required(const std::map<std::string, std::string> &row,
                     const std::string &field) {
    const auto found = row.find(field);
    if (found == row.end() || found->second.empty()) {
        throw std::runtime_error("Missing TSV field: " + field);
    }
    return found->second;
}

std::vector<HeatPoint> readHeatPoints(const fs::path &path) {
    std::vector<HeatPoint> points;
    for (const auto &row : readTsv(path)) {
        HeatPoint point;
        point.id = required(row, "model_id");
        point.reflectivity = number(required(row, "reflectivity"), "reflectivity");
        point.attenuation = number(required(row, "attenuation_scale"), "attenuation_scale");
        point.response = number(required(row, "response_factor"), "response_factor");
        point.coJs = number(required(row, "co_js"), "co_js");
        point.coQuantileRmsPercent = number(required(row, "co_quantile_rms_percent"),
                                                   "co_quantile_rms_percent");
        point.coP90ResidualPercent = number(required(row, "co_p90_residual_percent"),
                                                   "co_p90_residual_percent");
        const auto marker = row.find("marker");
        point.marker = marker == row.end() ? "" : marker->second;
        points.push_back(std::move(point));
    }
    if (points.empty()) throw std::runtime_error("Heatmap grid has no rows");
    return points;
}

std::vector<OverlayRow> readOverlayRows(const fs::path &path) {
    std::vector<OverlayRow> result;
    for (const auto &row : readTsv(path)) {
        OverlayRow entry;
        entry.role = required(row, "role");
        entry.label = required(row, "label");
        entry.outputStem = required(row, "output_stem");
        entry.diagnostics = required(row, "diagnostics_root");
        entry.modelDirectory = required(row, "model_directory");
        entry.response = number(required(row, "response_factor"), "response_factor");
        entry.coJs = number(required(row, "co_js"), "co_js");
        entry.coQuantileRmsPercent = number(required(row, "co_quantile_rms_percent"),
                                                   "co_quantile_rms_percent");
        entry.coP90ResidualPercent = number(required(row, "co_p90_residual_percent"),
                                                   "co_p90_residual_percent");
        if (!fs::is_regular_file(entry.diagnostics)) {
            throw std::runtime_error("Missing diagnostics ROOT: " + entry.diagnostics.string());
        }
        result.push_back(std::move(entry));
    }
    if (result.empty()) throw std::runtime_error("Overlay table has no rows");
    return result;
}

std::vector<CandidatePoint> readCandidatePoints(const fs::path &path) {
    std::vector<CandidatePoint> result;
    for (const auto &row : readTsv(path)) {
        CandidatePoint point;
        point.marker = required(row, "marker");
        point.label = required(row, "label");
        point.response = number(required(row, "response_factor"), "response_factor");
        point.rawRatio = number(required(row, "raw_p90_ratio"), "raw_p90_ratio");
        point.rawLow = number(required(row, "raw_p90_low95"), "raw_p90_low95");
        point.rawHigh = number(required(row, "raw_p90_high95"), "raw_p90_high95");
        point.absolutePass = required(row, "absolute_pass") == "1";
        point.coResidualPercent = {
            number(required(row, "co_q50_residual_percent"), "co_q50_residual_percent"),
            number(required(row, "co_q75_residual_percent"), "co_q75_residual_percent"),
            number(required(row, "co_q90_residual_percent"), "co_q90_residual_percent"),
        };
        point.coQuantileRmsPercent =
            number(required(row, "co_quantile_rms_percent"), "co_quantile_rms_percent");
        result.push_back(std::move(point));
    }
    if (result.empty()) throw std::runtime_error("Candidate table has no rows");
    return result;
}

std::vector<SpatialPoint> readSpatialPoints(const fs::path &path) {
    std::vector<SpatialPoint> result;
    for (const auto &row : readTsv(path)) {
        SpatialPoint point;
        point.modelId = required(row, "model_id");
        point.events = static_cast<int>(number(required(row, "events"), "events"));
        point.sourceSeries = required(row, "source_series") == "1";
        point.drySeries = required(row, "dry_series") == "1";
        point.sourceX = number(required(row, "source_x_mm"), "source_x_mm");
        point.dryReflectivity =
            number(required(row, "dry_reflectivity"), "dry_reflectivity");
        point.response = number(required(row, "response_factor"), "response_factor");
        point.rawCsDataOverMc =
            number(required(row, "raw_cs_data_over_mc"), "raw_cs_data_over_mc");
        point.rawCoDataOverMc =
            number(required(row, "raw_co_data_over_mc"), "raw_co_data_over_mc");
        point.rawCsMcP90 = number(required(row, "raw_cs_mc_p90"), "raw_cs_mc_p90");
        point.rawCoMcP90 = number(required(row, "raw_co_mc_p90"), "raw_co_mc_p90");
        point.mcCsPmtRatio =
            number(required(row, "mc_cs_pmt1_over_pmt0"), "mc_cs_pmt1_over_pmt0");
        point.mcCoPmtRatio =
            number(required(row, "mc_co_pmt1_over_pmt0"), "mc_co_pmt1_over_pmt0");
        point.dataCsChannelRatio =
            number(required(row, "data_cs_ch1_over_ch0"), "data_cs_ch1_over_ch0");
        point.dataCoChannelRatio =
            number(required(row, "data_co_ch1_over_ch0"), "data_co_ch1_over_ch0");
        point.coResidualPercent = {
            number(required(row, "co_q50_residual_percent"), "co_q50_residual_percent"),
            number(required(row, "co_q75_residual_percent"), "co_q75_residual_percent"),
            number(required(row, "co_q90_residual_percent"), "co_q90_residual_percent"),
        };
        result.push_back(std::move(point));
    }
    if (result.empty()) throw std::runtime_error("Spatial table has no rows");
    return result;
}

std::vector<double> uniqueSorted(const std::vector<HeatPoint> &points, bool reflectivity) {
    std::set<double> values;
    for (const auto &point : points) {
        values.insert(reflectivity ? point.reflectivity : point.attenuation);
    }
    return {values.begin(), values.end()};
}

int indexOf(const std::vector<double> &values, double target) {
    for (std::size_t index = 0; index < values.size(); ++index) {
        if (std::abs(values[index] - target) < 1e-9) return static_cast<int>(index);
    }
    throw std::runtime_error("Grid coordinate not found");
}

void save(TCanvas &canvas, const fs::path &output, const std::string &stem) {
    canvas.SaveAs((output / (stem + ".png")).c_str());
    canvas.SaveAs((output / (stem + ".pdf")).c_str());
}

using MetricAccessor = double HeatPoint::*;

void configureHeatmap(TH2D &hist, const std::vector<double> &reflectivities,
                      const std::vector<double> &attenuations, const std::string &title,
                      const std::string &zTitle) {
    hist.SetTitle(title.c_str());
    hist.GetXaxis()->SetTitle("PTFE flat reflectivity");
    hist.GetYaxis()->SetTitle("Gd-LS attenuation scale");
    hist.GetZaxis()->SetTitle(zTitle.c_str());
    hist.GetXaxis()->SetTitleOffset(1.15);
    hist.GetYaxis()->SetTitleOffset(1.25);
    hist.GetZaxis()->SetTitleOffset(1.30);
    hist.GetXaxis()->SetLabelSize(0.040);
    hist.GetYaxis()->SetLabelSize(0.040);
    hist.GetZaxis()->SetLabelSize(0.034);
    for (std::size_t index = 0; index < reflectivities.size(); ++index) {
        hist.GetXaxis()->SetBinLabel(index + 1, Form("%.2f", reflectivities[index]));
    }
    for (std::size_t index = 0; index < attenuations.size(); ++index) {
        hist.GetYaxis()->SetBinLabel(index + 1, Form("%g", attenuations[index]));
    }
}

std::unique_ptr<TH2D> makeHeatmap(const std::vector<HeatPoint> &points,
                                  const std::vector<double> &reflectivities,
                                  const std::vector<double> &attenuations,
                                  MetricAccessor accessor, const std::string &name,
                                  const std::string &title, const std::string &zTitle) {
    auto hist = std::make_unique<TH2D>(name.c_str(), "", reflectivities.size(), 0.0,
                                       reflectivities.size(), attenuations.size(), 0.0,
                                       attenuations.size());
    hist->SetDirectory(nullptr);
    configureHeatmap(*hist, reflectivities, attenuations, title, zTitle);
    for (const auto &point : points) {
        const int x = indexOf(reflectivities, point.reflectivity) + 1;
        const int y = indexOf(attenuations, point.attenuation) + 1;
        hist->SetBinContent(x, y, point.*accessor);
    }
    return hist;
}

void markAnchors(const std::vector<HeatPoint> &points,
                 const std::vector<double> &reflectivities,
                 const std::vector<double> &attenuations) {
    for (const auto &point : points) {
        if (point.marker.empty()) continue;
        const int x = indexOf(reflectivities, point.reflectivity);
        const int y = indexOf(attenuations, point.attenuation);
        TBox box(x + 0.025, y + 0.025, x + 0.975, y + 0.975);
        box.SetFillStyle(0);
        box.SetLineColor(kBlack);
        box.SetLineWidth(4);
        box.DrawClone();
        TLatex marker;
        marker.SetTextAlign(22);
        marker.SetTextFont(62);
        marker.SetTextSize(0.030);
        marker.DrawLatex(x + 0.14, y + 0.83, point.marker.c_str());
    }
}

void drawHeatmaps(const std::vector<HeatPoint> &points, const fs::path &output) {
    const auto reflectivities = uniqueSorted(points, true);
    const auto attenuations = uniqueSorted(points, false);
    if (points.size() != reflectivities.size() * attenuations.size()) {
        throw std::runtime_error("Heatmap grid is not rectangular");
    }
    gStyle->SetOptStat(0);
    gStyle->SetPalette(kViridis);

    struct Definition {
        MetricAccessor accessor;
        std::string stem;
        std::string title;
        std::string zTitle;
        std::string textFormat;
    };
    const std::vector<Definition> definitions{
        {&HeatPoint::response, "heatmap_response_factor", "Cs-calibrated response factor",
         "s", ".3f"},
        {&HeatPoint::coJs, "heatmap_co_js", "Frozen-Co shape divergence",
         "JS [nat]", ".4f"},
        {&HeatPoint::coQuantileRmsPercent, "heatmap_co_quantile_rms",
         "Frozen-Co q50/q75/q90 transfer", "RMS residual [%]", ".1f"},
        {&HeatPoint::coP90ResidualPercent, "heatmap_co_p90_residual",
         "Frozen-Co P90 transfer", "P90 residual [%]", "+.1f"},
    };

    TCanvas combined("phase2_heatmaps", "", 1650, 1250);
    combined.Divide(2, 2, 0.006, 0.006);
    for (std::size_t index = 0; index < definitions.size(); ++index) {
        const auto &definition = definitions[index];
        auto hist = makeHeatmap(points, reflectivities, attenuations, definition.accessor,
                                "combined_" + definition.stem, definition.title,
                                definition.zTitle);
        // The metric is already stated in each panel title.  Omitting the
        // vertical z-title here keeps it from colliding with color-bar labels
        // in the compact 2x2 overview; individual vector panels retain it.
        hist->GetZaxis()->SetTitle("");
        combined.cd(index + 1);
        gPad->SetLeftMargin(0.14);
        gPad->SetRightMargin(0.18);
        gPad->SetBottomMargin(0.14);
        gPad->SetTopMargin(0.10);
        gStyle->SetPaintTextFormat(definition.textFormat.c_str());
        hist->SetMarkerSize(1.35);
        // Paint-text formatting is a ROOT global and would be evaluated with
        // the final panel's format when this multi-pad canvas is repainted.
        // The combined overview therefore uses color only; the four individual
        // vector heatmaps below retain exact per-cell numbers.
        hist->DrawCopy("COLZ");
        markAnchors(points, reflectivities, attenuations);
    }
    save(combined, output, "phase2_heatmaps");

    for (const auto &definition : definitions) {
        TCanvas canvas(("canvas_" + definition.stem).c_str(), "", 1050, 760);
        canvas.SetLeftMargin(0.13);
        canvas.SetRightMargin(0.17);
        canvas.SetBottomMargin(0.13);
        canvas.SetTopMargin(0.10);
        auto hist = makeHeatmap(points, reflectivities, attenuations, definition.accessor,
                                definition.stem, definition.title, definition.zTitle);
        gStyle->SetPaintTextFormat(definition.textFormat.c_str());
        hist->SetMarkerSize(1.55);
        hist->DrawCopy("COLZ TEXT");
        markAnchors(points, reflectivities, attenuations);
        save(canvas, output, definition.stem);
    }
}

TH1D *getHistogram(TFile &file, const std::string &path) {
    auto *source = dynamic_cast<TH1D *>(file.Get(path.c_str()));
    if (!source) throw std::runtime_error("Missing histogram " + path + " in " + file.GetName());
    auto *clone = static_cast<TH1D *>(source->Clone());
    clone->SetDirectory(nullptr);
    return clone;
}

std::unique_ptr<TH1D> normalizedPositive(TH1D *source, const std::string &name,
                                        double low, double high) {
    std::unique_ptr<TH1D> hist(static_cast<TH1D *>(source->Clone(name.c_str())));
    hist->SetDirectory(nullptr);
    for (int bin = 0; bin <= hist->GetNbinsX() + 1; ++bin) {
        if (hist->GetBinContent(bin) < 0.0) hist->SetBinContent(bin, 0.0);
    }
    const int first = std::max(1, hist->FindFixBin(low));
    const int last = std::min(hist->GetNbinsX(),
                              hist->FindFixBin(std::nextafter(high, low)));
    const double integral = hist->Integral(first, last);
    if (!(integral > 0.0)) throw std::runtime_error("Empty overlay normalization window");
    hist->Scale(1.0 / integral);
    return hist;
}

double displayedMaximum(const TH1D &hist, double low, double high) {
    const int first = std::max(1, hist.FindFixBin(low));
    const int last = std::min(hist.GetNbinsX(), hist.FindFixBin(high));
    double maximum = 0.0;
    for (int bin = first; bin <= last; ++bin) maximum = std::max(maximum, hist.GetBinContent(bin));
    return maximum;
}

int overlayColor(const std::string &role) {
    if (role == "balanced") return kRed + 1;
    if (role == "nominal") return kOrange + 7;
    if (role == "shape") return kMagenta + 1;
    if (role == "short_high_r") return kCyan + 2;
    if (role == "baseline") return kBlue + 1;
    if (role == "control") return kGreen + 2;
    return kGray + 2;
}

void drawOverlayPanel(TCanvas &canvas, int padIndex, const OverlayRow &row,
                      int sourceIndex, double low, double high) {
    static unsigned long serial = 0;
    const std::array<std::string, 2> sources{"Cs137", "Co60"};
    const std::array<std::string, 2> sourceLabels{"Cs-137 calibration",
                                                  "Co-60 frozen validation"};
    const int color = overlayColor(row.role);
    canvas.cd(padIndex);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.13);
    gPad->SetTopMargin(0.12);
    std::unique_ptr<TFile> file(TFile::Open(row.diagnostics.c_str(), "READ"));
    if (!file || file->IsZombie()) {
        throw std::runtime_error("Cannot open diagnostics ROOT: " + row.diagnostics.string());
    }
    const std::string dataPath = "data/" + sources[sourceIndex] +
                                 "_bg_subtracted_signed_total";
    const std::string modelName = sourceIndex == 0
                                      ? "Cs137_response_morphed_total"
                                      : "Co60_frozen_prediction_total";
    const std::string modelPath = row.modelDirectory + "/" + modelName;
    std::unique_ptr<TH1D> rawData(getHistogram(*file, dataPath));
    std::unique_ptr<TH1D> rawModel(getHistogram(*file, modelPath));
    const std::string unique = row.role + "_" + std::to_string(sourceIndex) + "_" +
                               std::to_string(++serial);
    auto data = normalizedPositive(rawData.get(), "data_" + unique, low, high);
    auto model = normalizedPositive(rawModel.get(), "model_" + unique, low, high);
    data->SetLineColor(kBlack);
    data->SetMarkerColor(kBlack);
    data->SetMarkerStyle(20);
    data->SetMarkerSize(0.45);
    model->SetLineColor(color);
    model->SetLineWidth(3);
    const double displayLow = std::max(0.0, 0.72 * low);
    const double displayHigh = 1.05 * high;
    const double maximum = std::max(displayedMaximum(*data, displayLow, displayHigh),
                                    displayedMaximum(*model, displayLow, displayHigh));
    data->SetMinimum(0.0);
    data->SetMaximum(1.28 * maximum);
    data->GetXaxis()->SetRangeUser(displayLow, displayHigh);
    data->GetXaxis()->SetTitle("Total nominal NPE");
    data->GetYaxis()->SetTitle("Window-normalized events / bin");
    data->SetTitle("");
    data->DrawCopy("E1");
    model->DrawCopy("HIST SAME");
    TLine lowLine(low, 0.0, low, 0.88 * maximum);
    TLine highLine(high, 0.0, high, 0.88 * maximum);
    lowLine.SetLineStyle(2);
    highLine.SetLineStyle(2);
    lowLine.SetLineColor(kGray + 2);
    highLine.SetLineColor(kGray + 2);
    lowLine.DrawClone();
    highLine.DrawClone();
    TLegend legend(0.55, 0.68, 0.94, 0.88);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.SetTextSize(0.025);
    legend.AddEntry(data.get(), "Measured data", "lep");
    legend.AddEntry(model.get(), "Response-morphed MC", "l");
    legend.DrawClone();
    TLatex text;
    text.SetNDC();
    text.SetTextSize(0.027);
    text.DrawLatex(0.14, 0.945, row.label.c_str());
    text.SetTextAlign(31);
    text.DrawLatex(0.96, 0.945, sourceLabels[sourceIndex].c_str());
    text.SetTextAlign(11);
    text.SetTextSize(0.024);
    if (sourceIndex == 0) {
        text.DrawLatex(0.57, 0.61, Form("Cs response s = %.3f", row.response));
    } else {
        text.DrawLatex(0.57, 0.61,
                       Form("Co RMS = %.1f%%, P90 = %+.1f%%", row.coQuantileRmsPercent,
                            row.coP90ResidualPercent));
        text.DrawLatex(0.57, 0.565, Form("Co JS = %.4f", row.coJs));
    }
}

void drawOverlayGrid(const std::vector<OverlayRow> &rows, double csLow, double csHigh,
                     double coLow, double coHigh, const fs::path &output,
                     const std::string &stem) {
    gStyle->SetOptStat(0);
    const std::array<double, 2> lows{csLow, coLow};
    const std::array<double, 2> highs{csHigh, coHigh};
    const int height = std::max(1100, 370 * static_cast<int>(rows.size()) + 120);
    TCanvas canvas(("canvas_" + stem).c_str(), "", 1700, height);
    canvas.Divide(2, static_cast<int>(rows.size()), 0.004, 0.004);
    for (std::size_t rowIndex = 0; rowIndex < rows.size(); ++rowIndex) {
        const auto &row = rows[rowIndex];
        for (int sourceIndex = 0; sourceIndex < 2; ++sourceIndex) {
            const int padIndex = static_cast<int>(2 * rowIndex + sourceIndex + 1);
            drawOverlayPanel(canvas, padIndex, row, sourceIndex, lows[sourceIndex],
                             highs[sourceIndex]);
        }
    }
    save(canvas, output, stem);
}

void drawIndividualOverlays(const std::vector<OverlayRow> &rows, double csLow,
                            double csHigh, double coLow, double coHigh,
                            const fs::path &output) {
    const std::array<double, 2> lows{csLow, coLow};
    const std::array<double, 2> highs{csHigh, coHigh};
    std::set<std::string> rendered;
    for (const auto &row : rows) {
        if (!rendered.insert(row.outputStem).second) continue;
        TCanvas canvas(("canvas_" + row.outputStem).c_str(), "", 1500, 620);
        canvas.Divide(2, 1, 0.004, 0.004);
        for (int sourceIndex = 0; sourceIndex < 2; ++sourceIndex) {
            drawOverlayPanel(canvas, sourceIndex + 1, row, sourceIndex, lows[sourceIndex],
                             highs[sourceIndex]);
        }
        save(canvas, output, row.outputStem);
    }
}

void labelCandidateAxis(TH1D &frame, const std::vector<CandidatePoint> &points) {
    for (std::size_t index = 0; index < points.size(); ++index) {
        frame.GetXaxis()->SetBinLabel(static_cast<int>(index + 1), points[index].marker.c_str());
    }
    frame.GetXaxis()->SetLabelSize(0.060);
    frame.GetXaxis()->SetTitle("Candidate marker (full definition in caption/table)");
    frame.GetXaxis()->SetTitleOffset(1.18);
}

void drawCandidateSummary(const std::vector<CandidatePoint> &points, const fs::path &output) {
    gStyle->SetOptStat(0);
    const int count = static_cast<int>(points.size());
    TCanvas canvas("highstat_response_transfer_summary", "", 1650, 720);
    canvas.Divide(2, 1, 0.008, 0.008);

    canvas.cd(1);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.16);
    gPad->SetTopMargin(0.11);
    double responseMinimum = 0.88;
    double responseMaximum = 1.12;
    for (const auto &point : points) {
        responseMinimum = std::min({responseMinimum, point.response, point.rawLow});
        responseMaximum = std::max({responseMaximum, point.response, point.rawHigh});
    }
    const double responsePadding = 0.08 * (responseMaximum - responseMinimum);
    TH1D responseFrame("candidate_response_frame", "20k candidates: Cs absolute response",
                       count, 0.5, count + 0.5);
    responseFrame.SetDirectory(nullptr);
    responseFrame.SetMinimum(responseMinimum - responsePadding);
    responseFrame.SetMaximum(responseMaximum + 1.6 * responsePadding);
    responseFrame.GetYaxis()->SetTitle("Response ratio");
    labelCandidateAxis(responseFrame, points);
    responseFrame.DrawCopy("AXIS");
    TBox responseBand(0.5, 0.9, count + 0.5, 1.1);
    responseBand.SetFillColorAlpha(kGreen - 9, 0.30);
    responseBand.SetLineColor(kGreen + 2);
    responseBand.SetLineStyle(2);
    responseBand.DrawClone();
    responseFrame.DrawCopy("AXIS SAME");
    TLine unity(0.5, 1.0, count + 0.5, 1.0);
    unity.SetLineColor(kGray + 2);
    unity.SetLineStyle(2);
    unity.DrawClone();
    TGraph responseGraph(count);
    TGraphAsymmErrors rawGraph(count);
    for (int index = 0; index < count; ++index) {
        const auto &point = points[index];
        responseGraph.SetPoint(index, index + 1 - 0.09, point.response);
        rawGraph.SetPoint(index, index + 1 + 0.09, point.rawRatio);
        rawGraph.SetPointError(index, 0.0, 0.0, point.rawRatio - point.rawLow,
                               point.rawHigh - point.rawRatio);
    }
    responseGraph.SetMarkerStyle(21);
    responseGraph.SetMarkerSize(1.5);
    responseGraph.SetMarkerColor(kBlue + 1);
    responseGraph.SetLineColor(kBlue + 1);
    rawGraph.SetMarkerStyle(20);
    rawGraph.SetMarkerSize(1.4);
    rawGraph.SetMarkerColor(kRed + 1);
    rawGraph.SetLineColor(kRed + 1);
    responseGraph.DrawClone("P SAME");
    rawGraph.DrawClone("P SAME");
    TLegend responseLegend(0.16, 0.68, 0.62, 0.88);
    responseLegend.SetBorderSize(0);
    responseLegend.SetFillStyle(0);
    responseLegend.AddEntry(&responseGraph, "Cs shape-fit response s", "p");
    responseLegend.AddEntry(&rawGraph, "Raw Cs P90 data/MC (MC bootstrap)", "pe");
    responseLegend.AddEntry(&responseBand, "Joint target: both inside 1 #pm 10%", "f");
    responseLegend.DrawClone();
    TLatex responseTitle;
    responseTitle.SetNDC();
    responseTitle.SetTextSize(0.038);
    responseTitle.DrawLatex(0.14, 0.945, "Cs-137 absolute response (20k events/source)");

    canvas.cd(2);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.16);
    gPad->SetTopMargin(0.11);
    double residualMinimum = -10.0;
    double residualMaximum = 5.0;
    for (const auto &point : points) {
        for (double residual : point.coResidualPercent) {
            residualMinimum = std::min(residualMinimum, residual);
            residualMaximum = std::max(residualMaximum, residual);
        }
    }
    const double residualPadding = 0.10 * (residualMaximum - residualMinimum);
    TH1D residualFrame("candidate_residual_frame",
                       "Frozen Co-60 quantile transfer (Cs calibration fixed)", count,
                       0.5, count + 0.5);
    residualFrame.SetDirectory(nullptr);
    residualFrame.SetMinimum(residualMinimum - residualPadding);
    residualFrame.SetMaximum(residualMaximum + residualPadding);
    residualFrame.GetYaxis()->SetTitle("Prediction residual [%]");
    labelCandidateAxis(residualFrame, points);
    residualFrame.DrawCopy("AXIS");
    TLine zero(0.5, 0.0, count + 0.5, 0.0);
    zero.SetLineColor(kGray + 2);
    zero.SetLineStyle(2);
    zero.DrawClone();
    const std::array<int, 3> colors{kRed + 1, kBlue + 1, kGreen + 2};
    const std::array<int, 3> styles{20, 21, 22};
    const std::array<double, 3> offsets{-0.16, 0.0, 0.16};
    const std::array<const char *, 3> labels{"q50", "q75", "q90"};
    std::array<TGraph, 3> graphs{TGraph(count), TGraph(count), TGraph(count)};
    for (int quantile = 0; quantile < 3; ++quantile) {
        for (int index = 0; index < count; ++index) {
            graphs[quantile].SetPoint(index, index + 1 + offsets[quantile],
                                      points[index].coResidualPercent[quantile]);
        }
        graphs[quantile].SetMarkerStyle(styles[quantile]);
        graphs[quantile].SetMarkerSize(1.4);
        graphs[quantile].SetMarkerColor(colors[quantile]);
        graphs[quantile].SetLineColor(colors[quantile]);
        graphs[quantile].DrawClone("P SAME");
    }
    TLegend residualLegend(0.16, 0.75, 0.50, 0.88);
    residualLegend.SetNColumns(3);
    residualLegend.SetBorderSize(0);
    residualLegend.SetFillStyle(0);
    for (int quantile = 0; quantile < 3; ++quantile) {
        residualLegend.AddEntry(&graphs[quantile], labels[quantile], "p");
    }
    residualLegend.DrawClone();
    TLatex rmsText;
    rmsText.SetTextAlign(22);
    rmsText.SetTextSize(0.025);
    for (int index = 0; index < count; ++index) {
        rmsText.DrawLatex(index + 1, residualMinimum - 0.35 * residualPadding,
                          Form("RMS %.1f%%", points[index].coQuantileRmsPercent));
    }
    TLatex residualTitle;
    residualTitle.SetNDC();
    residualTitle.SetTextSize(0.038);
    residualTitle.DrawLatex(0.14, 0.945, "Co-60 frozen quantile transfer");
    save(canvas, output, "highstat_response_transfer_summary");
}

void styleGraph(TGraph &graph, int color, int marker, double size = 1.25) {
    graph.SetLineColor(color);
    graph.SetMarkerColor(color);
    graph.SetMarkerStyle(marker);
    graph.SetMarkerSize(size);
    graph.SetLineWidth(2);
}

void panelTitle(const std::string &text) {
    TLatex title;
    title.SetNDC();
    title.SetTextSize(0.037);
    title.DrawLatex(0.14, 0.945, text.c_str());
}

void drawSpatialSummary(const std::vector<SpatialPoint> &points, const fs::path &output) {
    gStyle->SetOptStat(0);
    std::vector<SpatialPoint> source6k;
    std::vector<SpatialPoint> sourceHigh;
    std::vector<SpatialPoint> dry6k;
    for (const auto &point : points) {
        if (point.sourceSeries) {
            (point.events >= 15000 ? sourceHigh : source6k).push_back(point);
        }
        if (point.drySeries && point.events < 15000) dry6k.push_back(point);
    }
    auto byX = [](const SpatialPoint &left, const SpatialPoint &right) {
        return left.sourceX < right.sourceX;
    };
    auto byDry = [](const SpatialPoint &left, const SpatialPoint &right) {
        return left.dryReflectivity < right.dryReflectivity;
    };
    std::sort(source6k.begin(), source6k.end(), byX);
    std::sort(sourceHigh.begin(), sourceHigh.end(), byX);
    std::sort(dry6k.begin(), dry6k.end(), byDry);
    if (source6k.empty() || dry6k.empty()) {
        throw std::runtime_error("Spatial report requires source-x and dry-reflectivity series");
    }
    const double xMinimum = source6k.front().sourceX - 40.0;
    const double xMaximum = source6k.back().sourceX + 40.0;
    const double dataCsRatio = source6k.front().dataCsChannelRatio;
    const double dataCoRatio = source6k.front().dataCoChannelRatio;

    TCanvas canvas("spatial_dry_response_summary", "", 1650, 1230);
    canvas.Divide(2, 2, 0.008, 0.008);

    canvas.cd(1);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.14);
    gPad->SetTopMargin(0.11);
    TH1D ratioFrame("spatial_ratio_frame", "", 100, xMinimum, xMaximum);
    ratioFrame.SetDirectory(nullptr);
    ratioFrame.SetMinimum(-1.15);
    ratioFrame.SetMaximum(1.15);
    ratioFrame.GetXaxis()->SetTitle("Source x [mm]");
    ratioFrame.GetYaxis()->SetTitle("log_{10}(PMT1 / PMT0 raw P90)");
    ratioFrame.DrawCopy("AXIS");
    const double targetLow = std::log10(std::min(dataCsRatio, dataCoRatio));
    const double targetHigh = std::log10(std::max(dataCsRatio, dataCoRatio));
    TBox targetBand(xMinimum, targetLow, xMaximum, targetHigh);
    targetBand.SetFillColorAlpha(kGray + 1, 0.28);
    targetBand.SetLineColor(kGray + 2);
    targetBand.DrawClone();
    ratioFrame.DrawCopy("AXIS SAME");
    TGraph csRatio(static_cast<int>(source6k.size()));
    TGraph coRatio(static_cast<int>(source6k.size()));
    for (std::size_t index = 0; index < source6k.size(); ++index) {
        csRatio.SetPoint(index, source6k[index].sourceX,
                         std::log10(source6k[index].mcCsPmtRatio));
        coRatio.SetPoint(index, source6k[index].sourceX,
                         std::log10(source6k[index].mcCoPmtRatio));
    }
    styleGraph(csRatio, kRed + 1, 20);
    styleGraph(coRatio, kBlue + 1, 21);
    csRatio.DrawClone("LP SAME");
    coRatio.DrawClone("LP SAME");
    TGraph highCs(static_cast<int>(sourceHigh.size()));
    TGraph highCo(static_cast<int>(sourceHigh.size()));
    for (std::size_t index = 0; index < sourceHigh.size(); ++index) {
        highCs.SetPoint(index, sourceHigh[index].sourceX,
                        std::log10(sourceHigh[index].mcCsPmtRatio));
        highCo.SetPoint(index, sourceHigh[index].sourceX,
                        std::log10(sourceHigh[index].mcCoPmtRatio));
    }
    styleGraph(highCs, kRed + 1, 29, 2.0);
    styleGraph(highCo, kBlue + 1, 30, 2.0);
    highCs.DrawClone("P SAME");
    highCo.DrawClone("P SAME");
    TLegend ratioLegend(0.16, 0.72, 0.52, 0.88);
    ratioLegend.SetBorderSize(0);
    ratioLegend.SetFillStyle(0);
    ratioLegend.AddEntry(&csRatio, "Cs-137, 6k", "lp");
    ratioLegend.AddEntry(&coRatio, "Co-60, 6k", "lp");
    ratioLegend.AddEntry(&highCs, "x=+50 mm, 20k", "p");
    ratioLegend.AddEntry(&targetBand, "Measured CH1/CH0 target", "f");
    ratioLegend.DrawClone();
    panelTitle("Source-position control of PMT asymmetry");

    canvas.cd(2);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.14);
    gPad->SetTopMargin(0.11);
    TH1D totalFrame("spatial_total_frame", "", 100, xMinimum, xMaximum);
    totalFrame.SetDirectory(nullptr);
    totalFrame.SetMinimum(0.40);
    totalFrame.SetMaximum(1.35);
    totalFrame.GetXaxis()->SetTitle("Source x [mm]");
    totalFrame.GetYaxis()->SetTitle("Raw total P90 data / MC");
    totalFrame.DrawCopy("AXIS");
    TLine totalUnity(xMinimum, 1.0, xMaximum, 1.0);
    totalUnity.SetLineStyle(2);
    totalUnity.SetLineColor(kGray + 2);
    totalUnity.DrawClone();
    TGraph csTotal(static_cast<int>(source6k.size()));
    TGraph coTotal(static_cast<int>(source6k.size()));
    for (std::size_t index = 0; index < source6k.size(); ++index) {
        csTotal.SetPoint(index, source6k[index].sourceX, source6k[index].rawCsDataOverMc);
        coTotal.SetPoint(index, source6k[index].sourceX, source6k[index].rawCoDataOverMc);
    }
    styleGraph(csTotal, kRed + 1, 20);
    styleGraph(coTotal, kBlue + 1, 21);
    csTotal.DrawClone("LP SAME");
    coTotal.DrawClone("LP SAME");
    TGraph highCsTotal(static_cast<int>(sourceHigh.size()));
    TGraph highCoTotal(static_cast<int>(sourceHigh.size()));
    for (std::size_t index = 0; index < sourceHigh.size(); ++index) {
        highCsTotal.SetPoint(index, sourceHigh[index].sourceX,
                             sourceHigh[index].rawCsDataOverMc);
        highCoTotal.SetPoint(index, sourceHigh[index].sourceX,
                             sourceHigh[index].rawCoDataOverMc);
    }
    styleGraph(highCsTotal, kRed + 1, 29, 2.0);
    styleGraph(highCoTotal, kBlue + 1, 30, 2.0);
    highCsTotal.DrawClone("P SAME");
    highCoTotal.DrawClone("P SAME");
    TLegend totalLegend(0.16, 0.74, 0.46, 0.88);
    totalLegend.SetBorderSize(0);
    totalLegend.SetFillStyle(0);
    totalLegend.AddEntry(&csTotal, "Cs-137, 6k", "lp");
    totalLegend.AddEntry(&coTotal, "Co-60, 6k", "lp");
    totalLegend.AddEntry(&highCsTotal, "x=+50 mm, 20k", "p");
    totalLegend.DrawClone();
    panelTitle("Source-position control of total response");

    canvas.cd(3);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.14);
    gPad->SetTopMargin(0.11);
    const double dryMin = dry6k.front().dryReflectivity - 0.05;
    const double dryMax = dry6k.back().dryReflectivity + 0.05;
    TH1D dryFrame("dry_response_frame", "", 100, dryMin, dryMax);
    dryFrame.SetDirectory(nullptr);
    dryFrame.SetMinimum(0.70);
    dryFrame.SetMaximum(1.30);
    dryFrame.GetXaxis()->SetTitle("Dry PTFE reflectivity (wet R fixed at 0.60)");
    dryFrame.GetYaxis()->SetTitle("Raw total P90 MC / data");
    dryFrame.DrawCopy("AXIS");
    TLine dryUnity(dryMin, 1.0, dryMax, 1.0);
    dryUnity.SetLineStyle(2);
    dryUnity.SetLineColor(kGray + 2);
    dryUnity.DrawClone();
    TGraph dryCs(static_cast<int>(dry6k.size()));
    TGraph dryCo(static_cast<int>(dry6k.size()));
    for (std::size_t index = 0; index < dry6k.size(); ++index) {
        dryCs.SetPoint(index, dry6k[index].dryReflectivity,
                       1.0 / dry6k[index].rawCsDataOverMc);
        dryCo.SetPoint(index, dry6k[index].dryReflectivity,
                       1.0 / dry6k[index].rawCoDataOverMc);
    }
    styleGraph(dryCs, kRed + 1, 20);
    styleGraph(dryCo, kBlue + 1, 21);
    dryCs.DrawClone("LP SAME");
    dryCo.DrawClone("LP SAME");
    TLegend dryLegend(0.16, 0.77, 0.47, 0.88);
    dryLegend.SetBorderSize(0);
    dryLegend.SetFillStyle(0);
    dryLegend.AddEntry(&dryCs, "Cs-137", "lp");
    dryLegend.AddEntry(&dryCo, "Co-60", "lp");
    dryLegend.DrawClone();
    panelTitle("Wet/dry PTFE boundary split");

    canvas.cd(4);
    gPad->SetLeftMargin(0.13);
    gPad->SetRightMargin(0.04);
    gPad->SetBottomMargin(0.14);
    gPad->SetTopMargin(0.11);
    double qMin = -10.0;
    double qMax = 5.0;
    for (const auto &point : dry6k) {
        for (double value : point.coResidualPercent) {
            qMin = std::min(qMin, value);
            qMax = std::max(qMax, value);
        }
    }
    TH1D dryQuantileFrame("dry_quantile_frame", "", 100, dryMin, dryMax);
    dryQuantileFrame.SetDirectory(nullptr);
    dryQuantileFrame.SetMinimum(qMin - 2.0);
    dryQuantileFrame.SetMaximum(qMax + 2.0);
    dryQuantileFrame.GetXaxis()->SetTitle("Dry PTFE reflectivity (wet R fixed at 0.60)");
    dryQuantileFrame.GetYaxis()->SetTitle("Frozen-Co prediction residual [%]");
    dryQuantileFrame.DrawCopy("AXIS");
    TLine qZero(dryMin, 0.0, dryMax, 0.0);
    qZero.SetLineStyle(2);
    qZero.SetLineColor(kGray + 2);
    qZero.DrawClone();
    std::array<TGraph, 3> dryQuantiles{
        TGraph(static_cast<int>(dry6k.size())), TGraph(static_cast<int>(dry6k.size())),
        TGraph(static_cast<int>(dry6k.size()))};
    const std::array<int, 3> qColors{kRed + 1, kBlue + 1, kGreen + 2};
    const std::array<int, 3> qMarkers{20, 21, 22};
    const std::array<const char *, 3> qLabels{"q50", "q75", "q90"};
    for (int quantile = 0; quantile < 3; ++quantile) {
        for (std::size_t index = 0; index < dry6k.size(); ++index) {
            dryQuantiles[quantile].SetPoint(index, dry6k[index].dryReflectivity,
                                            dry6k[index].coResidualPercent[quantile]);
        }
        styleGraph(dryQuantiles[quantile], qColors[quantile], qMarkers[quantile]);
        dryQuantiles[quantile].DrawClone("LP SAME");
    }
    TLegend qLegend(0.16, 0.78, 0.50, 0.88);
    qLegend.SetNColumns(3);
    qLegend.SetBorderSize(0);
    qLegend.SetFillStyle(0);
    for (int quantile = 0; quantile < 3; ++quantile) {
        qLegend.AddEntry(&dryQuantiles[quantile], qLabels[quantile], "lp");
    }
    qLegend.DrawClone();
    panelTitle("Dry-surface effect after Cs calibration");
    save(canvas, output, "spatial_dry_response_summary");
}

} // namespace

int main(int argc, char **argv) {
    try {
        if (argc >= 2 && std::string(argv[1]) == "--spatial-report") {
            if (argc != 5) {
                std::cerr << "Usage: " << argv[0]
                          << " --spatial-report SPATIAL.tsv OUTPUT_DIR TAG\n";
                return 2;
            }
            const fs::path spatialPath = argv[2];
            const fs::path output = fs::absolute(argv[3]);
            (void)argv[4];
            fs::create_directories(output);
            drawSpatialSummary(readSpatialPoints(spatialPath), output);
            return 0;
        }
        if (argc >= 2 && std::string(argv[1]) == "--candidate-report") {
            if (argc != 9) {
                std::cerr << "Usage: " << argv[0]
                          << " --candidate-report CANDIDATES.tsv OUTPUT_DIR CS_LOW CS_HIGH "
                             "CO_LOW CO_HIGH TAG\n";
                return 2;
            }
            const fs::path candidatePath = argv[2];
            const fs::path output = fs::absolute(argv[3]);
            const double csLow = number(argv[4], "CS_LOW");
            const double csHigh = number(argv[5], "CS_HIGH");
            const double coLow = number(argv[6], "CO_LOW");
            const double coHigh = number(argv[7], "CO_HIGH");
            (void)argv[8];
            fs::create_directories(output);
            const auto overlays = readOverlayRows(candidatePath);
            const auto candidates = readCandidatePoints(candidatePath);
            if (overlays.size() != candidates.size()) {
                throw std::runtime_error("Candidate metric/overlay row mismatch");
            }
            drawOverlayGrid(overlays, csLow, csHigh, coLow, coHigh, output,
                            "highstat_candidate_overlays");
            drawIndividualOverlays(overlays, csLow, csHigh, coLow, coHigh, output);
            drawCandidateSummary(candidates, output);
            return 0;
        }
        if (argc != 10) {
            std::cerr << "Usage: " << argv[0]
                      << " GRID.tsv COMPARISONS.tsv RIDGE.tsv OUTPUT_DIR CS_LOW CS_HIGH "
                         "CO_LOW CO_HIGH TAG\n";
            return 2;
        }
        const fs::path gridPath = argv[1];
        const fs::path comparisonPath = argv[2];
        const fs::path ridgePath = argv[3];
        const fs::path output = fs::absolute(argv[4]);
        const double csLow = number(argv[5], "CS_LOW");
        const double csHigh = number(argv[6], "CS_HIGH");
        const double coLow = number(argv[7], "CO_LOW");
        const double coHigh = number(argv[8], "CO_HIGH");
        (void)argv[9]; // human-readable run tag is recorded by the Python manifest.
        fs::create_directories(output);
        const auto points = readHeatPoints(gridPath);
        const auto comparisons = readOverlayRows(comparisonPath);
        const auto ridge = readOverlayRows(ridgePath);
        if (comparisons.size() != 3 || ridge.size() != 4) {
            throw std::runtime_error("Expected three control-comparison rows and four ridge rows");
        }
        drawHeatmaps(points, output);
        drawOverlayGrid(comparisons, csLow, csHigh, coLow, coHigh, output,
                        "balanced_control_overlays");
        drawOverlayGrid(ridge, csLow, csHigh, coLow, coHigh, output,
                        "ridge_candidate_overlays");
        std::vector<OverlayRow> all = comparisons;
        all.insert(all.end(), ridge.begin(), ridge.end());
        drawIndividualOverlays(all, csLow, csHigh, coLow, coHigh, output);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << "ERROR: " << error.what() << std::endl;
        return 1;
    }
}
