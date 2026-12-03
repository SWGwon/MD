#include <TCanvas.h>
#include <TDirectory.h>
#include <TFile.h>
#include <TH1D.h>
#include <TKey.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TLine.h>
#include <TPad.h>
#include <TStyle.h>
#include <TSystem.h>
#include <TTree.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace md_data_mc {

constexpr double kNominalNpePerChargeUnit = 0.003047797883;
constexpr double kTttClockHz = 125.0e6;

struct Quantiles {
    double p50 = 0.0;
    double p75 = 0.0;
    double p90 = 0.0;
};

struct TttSpan {
    ULong64_t minimum = 0;
    ULong64_t maximum = 0;
    double seconds = 0.0;
};

struct HistSet {
    std::unique_ptr<TH1D> total;
    std::unique_ptr<TH1D> pmt0;
    std::unique_ptr<TH1D> pmt1;
};

struct DataSample {
    std::string path;
    Long64_t entries = 0;
    int treeCycle = 0;
    TttSpan ttt;
    HistSet hist;
};

struct McSample {
    std::string path;
    Long64_t generatedEntries = 0;
    Long64_t selectedNonzeroEntries = 0;
    Long64_t pmtSumMismatchEntries = 0;
    Long64_t malformedPmtVectorEntries = 0;
    Long64_t unknownPmtIdEntries = 0;
    HistSet hist;
};

struct SourceResult {
    std::string key;
    std::string label;
    double xMax = 0.0;
    int nBins = 0;
    DataSample source;
    DataSample background;
    McSample mc;
    McSample mcFullFill;
    double backgroundScale = 0.0;
    HistSet dataSigned;
    HistSet dataPositive;
    HistSet dataUnit;
    HistSet mcUnit;
    HistSet mcFullFillUnit;
    HistSet mcResponseScaledUnit;
    Quantiles dataTotal;
    Quantiles dataPmt0;
    Quantiles dataPmt1;
    Quantiles mcTotal;
    Quantiles mcPmt0;
    Quantiles mcPmt1;
    Quantiles mcFullFillTotal;
    Quantiles mcFullFillPmt0;
    Quantiles mcFullFillPmt1;
    double responseScaleP90 = 0.0;
    double fullFillResponseScaleP90 = 0.0;
};

std::string join_path(const std::string &left, const std::string &right) {
    if (left.empty()) return right;
    if (left.back() == '/') return left + right;
    return left + "/" + right;
}

std::string json_escape(const std::string &value) {
    std::ostringstream out;
    for (unsigned char c : value) {
        switch (c) {
            case '\"': out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\b': out << "\\b"; break;
            case '\f': out << "\\f"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            default:
                if (c < 0x20) {
                    out << "\\u" << std::hex << std::setw(4) << std::setfill('0')
                        << static_cast<int>(c) << std::dec << std::setfill(' ');
                } else {
                    out << c;
                }
        }
    }
    return out.str();
}

void require_branch(TTree *tree, const char *name, const std::string &path) {
    if (!tree->GetBranch(name)) {
        throw std::runtime_error("Missing branch '" + std::string(name) + "' in " + path);
    }
}

std::unique_ptr<TH1D> make_hist(const std::string &name, int nBins, double xMax) {
    auto hist = std::make_unique<TH1D>(name.c_str(), "", nBins, 0.0, xMax);
    hist->SetDirectory(nullptr);
    hist->Sumw2();
    return hist;
}

HistSet make_hist_set(const std::string &prefix, int nBins, double xMax) {
    HistSet result;
    result.total = make_hist(prefix + "_total", nBins, xMax);
    result.pmt0 = make_hist(prefix + "_pmt0", nBins, xMax);
    result.pmt1 = make_hist(prefix + "_pmt1", nBins, xMax);
    return result;
}

std::unique_ptr<TH1D> clone_hist(const TH1D &source, const std::string &name) {
    auto *raw = static_cast<TH1D *>(source.Clone(name.c_str()));
    raw->SetDirectory(nullptr);
    return std::unique_ptr<TH1D>(raw);
}

DataSample read_data_sample(const std::string &path,
                            const std::string &prefix,
                            int nBins,
                            double xMax) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open data ROOT file: " + path);

    TKey *treeKey = file->GetKey("phys_tree");
    auto *tree = dynamic_cast<TTree *>(file->Get("phys_tree"));
    if (!tree) throw std::runtime_error("Latest phys_tree not found in " + path);
    require_branch(tree, "SyncTime_TTT", path);
    require_branch(tree, "Charge_CH0", path);
    require_branch(tree, "Charge_CH1", path);

    DataSample result;
    result.path = path;
    result.entries = tree->GetEntries();
    result.treeCycle = treeKey ? treeKey->GetCycle() : 0;
    result.hist = make_hist_set(prefix, nBins, xMax);

    ULong64_t ttt = 0;
    double charge0 = 0.0;
    double charge1 = 0.0;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("SyncTime_TTT", 1);
    tree->SetBranchStatus("Charge_CH0", 1);
    tree->SetBranchStatus("Charge_CH1", 1);
    tree->SetBranchAddress("SyncTime_TTT", &ttt);
    tree->SetBranchAddress("Charge_CH0", &charge0);
    tree->SetBranchAddress("Charge_CH1", &charge1);

    ULong64_t minimum = std::numeric_limits<ULong64_t>::max();
    ULong64_t maximum = 0;
    for (Long64_t entry = 0; entry < result.entries; ++entry) {
        tree->GetEntry(entry);
        minimum = std::min(minimum, ttt);
        maximum = std::max(maximum, ttt);
        const double npe0 = charge0 * kNominalNpePerChargeUnit;
        const double npe1 = charge1 * kNominalNpePerChargeUnit;
        result.hist.total->Fill(npe0 + npe1);
        result.hist.pmt0->Fill(npe0);
        result.hist.pmt1->Fill(npe1);
    }

    if (result.entries > 0) {
        result.ttt.minimum = minimum;
        result.ttt.maximum = maximum;
        result.ttt.seconds = static_cast<double>(maximum - minimum) / kTttClockHz;
    }
    return result;
}

McSample read_mc_sample(const std::string &path,
                        const std::string &prefix,
                        int nBins,
                        double xMax) {
    std::unique_ptr<TFile> file(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) throw std::runtime_error("Cannot open MC ROOT file: " + path);
    auto *tree = dynamic_cast<TTree *>(file->Get("output"));
    if (!tree) throw std::runtime_error("output tree not found in " + path);
    require_branch(tree, "mcpecount", path);
    require_branch(tree, "mcPMTID", path);
    require_branch(tree, "mcPMTNPE", path);

    McSample result;
    result.path = path;
    result.generatedEntries = tree->GetEntries();
    result.hist = make_hist_set(prefix, nBins, xMax);

    int totalNpe = 0;
    std::vector<int> *pmtIds = nullptr;
    std::vector<int> *pmtNpes = nullptr;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcpecount", 1);
    tree->SetBranchStatus("mcPMTID", 1);
    tree->SetBranchStatus("mcPMTNPE", 1);
    tree->SetBranchAddress("mcpecount", &totalNpe);
    tree->SetBranchAddress("mcPMTID", &pmtIds);
    tree->SetBranchAddress("mcPMTNPE", &pmtNpes);

    for (Long64_t entry = 0; entry < result.generatedEntries; ++entry) {
        tree->GetEntry(entry);
        if (totalNpe <= 0) continue;
        ++result.selectedNonzeroEntries;
        int pmt0 = 0;
        int pmt1 = 0;
        int pmtSum = 0;
        bool unknownId = false;
        if (!pmtIds || !pmtNpes || pmtIds->size() != pmtNpes->size()) {
            ++result.malformedPmtVectorEntries;
        } else {
            for (std::size_t i = 0; i < pmtIds->size(); ++i) {
                const int id = pmtIds->at(i);
                const int npe = pmtNpes->at(i);
                pmtSum += npe;
                if (id == 0) pmt0 += npe;
                else if (id == 1) pmt1 += npe;
                else unknownId = true;
            }
        }
        if (unknownId) ++result.unknownPmtIdEntries;
        if (pmtSum != totalNpe) ++result.pmtSumMismatchEntries;
        result.hist.total->Fill(totalNpe);
        result.hist.pmt0->Fill(pmt0);
        result.hist.pmt1->Fill(pmt1);
    }
    return result;
}

HistSet subtract_background(const HistSet &source,
                            const HistSet &background,
                            double scale,
                            const std::string &prefix) {
    HistSet result;
    result.total = clone_hist(*source.total, prefix + "_total");
    result.pmt0 = clone_hist(*source.pmt0, prefix + "_pmt0");
    result.pmt1 = clone_hist(*source.pmt1, prefix + "_pmt1");
    result.total->Add(background.total.get(), -scale);
    result.pmt0->Add(background.pmt0.get(), -scale);
    result.pmt1->Add(background.pmt1.get(), -scale);
    return result;
}

std::unique_ptr<TH1D> positive_clone(const TH1D &source, const std::string &name) {
    auto result = clone_hist(source, name);
    for (int bin = 0; bin <= result->GetNbinsX() + 1; ++bin) {
        if (result->GetBinContent(bin) < 0.0) result->SetBinContent(bin, 0.0);
    }
    return result;
}

HistSet positive_hist_set(const HistSet &source, const std::string &prefix) {
    HistSet result;
    result.total = positive_clone(*source.total, prefix + "_total");
    result.pmt0 = positive_clone(*source.pmt0, prefix + "_pmt0");
    result.pmt1 = positive_clone(*source.pmt1, prefix + "_pmt1");
    return result;
}

std::unique_ptr<TH1D> normalized_clone(const TH1D &source, const std::string &name) {
    auto result = clone_hist(source, name);
    const double integral = result->Integral(1, result->GetNbinsX());
    if (integral <= 0.0) throw std::runtime_error("Non-positive histogram integral: " + name);
    result->Scale(1.0 / integral);
    return result;
}

HistSet normalized_hist_set(const HistSet &source, const std::string &prefix) {
    HistSet result;
    result.total = normalized_clone(*source.total, prefix + "_total");
    result.pmt0 = normalized_clone(*source.pmt0, prefix + "_pmt0");
    result.pmt1 = normalized_clone(*source.pmt1, prefix + "_pmt1");
    return result;
}

Quantiles quantiles(const TH1D &hist) {
    Quantiles result;
    double probabilities[3] = {0.50, 0.75, 0.90};
    double values[3] = {0.0, 0.0, 0.0};
    const_cast<TH1D &>(hist).GetQuantiles(3, values, probabilities);
    result.p50 = values[0];
    result.p75 = values[1];
    result.p90 = values[2];
    return result;
}

std::unique_ptr<TH1D> response_scaled_hist(const TH1D &source,
                                           double scale,
                                           const std::string &name) {
    auto result = make_hist(name, source.GetNbinsX(), source.GetXaxis()->GetXmax());
    for (int bin = 1; bin <= source.GetNbinsX(); ++bin) {
        const double content = source.GetBinContent(bin);
        if (content == 0.0) continue;
        const double x = scale * source.GetBinCenter(bin);
        const int targetBin = result->FindFixBin(x);
        if (targetBin < 1 || targetBin > result->GetNbinsX()) continue;
        const double oldContent = result->GetBinContent(targetBin);
        const double oldError = result->GetBinError(targetBin);
        const double addError = source.GetBinError(bin);
        result->SetBinContent(targetBin, oldContent + content);
        result->SetBinError(targetBin, std::hypot(oldError, addError));
    }
    const double integral = result->Integral(1, result->GetNbinsX());
    if (integral > 0.0) result->Scale(1.0 / integral);
    return result;
}

SourceResult build_source_result(const std::string &key,
                                 const std::string &label,
                                 const std::string &sourcePath,
                                 const std::string &backgroundPath,
                                 const std::string &underfillMcPath,
                                 const std::string &fullFillMcPath,
                                 int nBins,
                                 double xMax) {
    SourceResult result;
    result.key = key;
    result.label = label;
    result.nBins = nBins;
    result.xMax = xMax;
    result.source = read_data_sample(sourcePath, key + "_data_source", nBins, xMax);
    result.background = read_data_sample(backgroundPath, key + "_data_background", nBins, xMax);
    if (result.source.ttt.seconds <= 0.0 || result.background.ttt.seconds <= 0.0) {
        throw std::runtime_error("Non-positive TTT span for " + key);
    }
    result.backgroundScale = result.source.ttt.seconds / result.background.ttt.seconds;
    result.dataSigned = subtract_background(result.source.hist, result.background.hist,
                                            result.backgroundScale, key + "_data_bg_subtracted_signed");
    result.dataPositive = positive_hist_set(result.dataSigned, key + "_data_bg_subtracted_positive");
    result.dataUnit = normalized_hist_set(result.dataPositive, key + "_data_unit_area");
    result.mc = read_mc_sample(underfillMcPath, key + "_mc_underfill_2L_nonzero", nBins, xMax);
    result.mcUnit = normalized_hist_set(result.mc.hist, key + "_mc_unit_area");
    result.mcFullFill = read_mc_sample(fullFillMcPath, key + "_mc_full_fill_nonzero", nBins, xMax);
    result.mcFullFillUnit = normalized_hist_set(result.mcFullFill.hist,
                                                key + "_mc_full_fill_unit_area");

    result.dataTotal = quantiles(*result.dataPositive.total);
    result.dataPmt0 = quantiles(*result.dataPositive.pmt0);
    result.dataPmt1 = quantiles(*result.dataPositive.pmt1);
    result.mcTotal = quantiles(*result.mc.hist.total);
    result.mcPmt0 = quantiles(*result.mc.hist.pmt0);
    result.mcPmt1 = quantiles(*result.mc.hist.pmt1);
    result.mcFullFillTotal = quantiles(*result.mcFullFill.hist.total);
    result.mcFullFillPmt0 = quantiles(*result.mcFullFill.hist.pmt0);
    result.mcFullFillPmt1 = quantiles(*result.mcFullFill.hist.pmt1);
    result.responseScaleP90 = result.mcTotal.p90 > 0.0
                                 ? result.dataTotal.p90 / result.mcTotal.p90
                                 : 0.0;
    result.fullFillResponseScaleP90 = result.mcFullFillTotal.p90 > 0.0
                                         ? result.dataTotal.p90 / result.mcFullFillTotal.p90
                                         : 0.0;
    return result;
}

double regular_integral(const TH1D &hist) {
    return hist.Integral(1, hist.GetNbinsX());
}

double overflow(const TH1D &hist) {
    return hist.GetBinContent(hist.GetNbinsX() + 1);
}

double pmt_ratio(const Quantiles &pmt0, const Quantiles &pmt1) {
    return pmt0.p90 > 0.0 ? pmt1.p90 / pmt0.p90 : 0.0;
}

void style_data(TH1D &hist) {
    hist.SetLineColor(kBlack);
    hist.SetMarkerColor(kBlack);
    hist.SetMarkerStyle(20);
    hist.SetMarkerSize(0.55);
    hist.SetLineWidth(1);
}

void style_mc(TH1D &hist) {
    hist.SetLineColor(kRed + 1);
    hist.SetLineWidth(3);
    hist.SetFillStyle(0);
}

void style_mc_full_fill(TH1D &hist) {
    hist.SetLineColor(kBlue + 1);
    hist.SetLineWidth(2);
    hist.SetLineStyle(7);
    hist.SetFillStyle(0);
}

std::string shell_quote(const std::string &value) {
    std::string quoted("'");
    for (const char character : value) {
        if (character == '\'') quoted += "'\\''";
        else quoted += character;
    }
    quoted += '\'';
    return quoted;
}

void save_canvas(TCanvas &canvas, const std::string &outDir, const std::string &stem) {
    const std::string pngPath = join_path(outDir, stem + ".png");
    const std::string pdfPath = join_path(outDir, stem + ".pdf");
    const std::string epsPath = join_path(outDir, "." + stem + ".tmp.eps");
    const std::string temporaryPdfPath = pdfPath + ".tmp";
    canvas.SaveAs(pngPath.c_str());
    canvas.SaveAs(epsPath.c_str());

    // ROOT's direct PDF backend places the canvas on a larger printer page.
    // Converting ROOT's vector EPS with EPSCrop preserves vector content and
    // gives the PDF a tight canvas-sized MediaBox suitable for manuscripts.
    const std::string command = "ps2pdf -dEPSCrop " + shell_quote(epsPath) + " " +
                                shell_quote(temporaryPdfPath);
    if (gSystem->Exec(command.c_str()) != 0 ||
        gSystem->Rename(temporaryPdfPath.c_str(), pdfPath.c_str()) != 0) {
        gSystem->Unlink(temporaryPdfPath.c_str());
        gSystem->Unlink(epsPath.c_str());
        throw std::runtime_error("Failed to create tightly cropped vector PDF: " + pdfPath);
    }
    gSystem->Unlink(epsPath.c_str());
}

void draw_overlay(const SourceResult &source, const std::string &outDir) {
    auto data = clone_hist(*source.dataUnit.total, source.key + "_plot_data");
    auto mc = clone_hist(*source.mcUnit.total, source.key + "_plot_mc");
    auto mcFull = clone_hist(*source.mcFullFillUnit.total, source.key + "_plot_mc_full_fill");
    const int plotRebin = source.key == "Cs137" ? 4 : 8;
    data->Rebin(plotRebin);
    mc->Rebin(plotRebin);
    mcFull->Rebin(plotRebin);
    style_data(*data);
    style_mc(*mc);
    style_mc_full_fill(*mcFull);
    const double maximum = std::max({data->GetMaximum(), mc->GetMaximum(), mcFull->GetMaximum()});
    data->SetMaximum(maximum * 1.32);
    data->SetMinimum(0.0);
    data->SetTitle("");
    data->GetXaxis()->SetRangeUser(0.0, source.key == "Cs137" ? 400.0 : 800.0);
    data->GetXaxis()->SetTitle("Total nominal NPE / simulated PE count");
    data->GetYaxis()->SetTitle("Area-normalized events / bin");

    TCanvas canvas((source.key + "_absolute_canvas").c_str(), "", 1050, 760);
    canvas.SetLeftMargin(0.12);
    canvas.SetRightMargin(0.04);
    canvas.SetBottomMargin(0.12);
    data->Draw("E1");
    mc->Draw("HIST SAME");
    mcFull->Draw("HIST SAME");

    TLine dataP90(source.dataTotal.p90, 0.0, source.dataTotal.p90, maximum * 0.82);
    dataP90.SetLineColor(kBlack);
    dataP90.SetLineStyle(2);
    dataP90.SetLineWidth(2);
    dataP90.Draw();
    TLine mcP90(source.mcTotal.p90, 0.0, source.mcTotal.p90, maximum * 0.82);
    mcP90.SetLineColor(kRed + 1);
    mcP90.SetLineStyle(2);
    mcP90.SetLineWidth(2);
    mcP90.Draw();

    TLegend legend(0.46, 0.64, 0.94, 0.88);
    legend.SetBorderSize(0);
    legend.SetFillStyle(0);
    legend.AddEntry(data.get(), "Data: TTT-scaled BG subtracted", "lep");
    legend.AddEntry(mc.get(), "MC: exact 2 L underfill (primary)", "l");
    legend.AddEntry(mcFull.get(), "MC: full fill (systematic)", "l");
    legend.AddEntry(&dataP90, Form("Data P90 = %.2f nominal NPE", source.dataTotal.p90), "l");
    legend.AddEntry(&mcP90, Form("Underfill MC P90 = %.2f PE", source.mcTotal.p90), "l");
    legend.Draw();

    TLatex note;
    note.SetNDC();
    note.SetTextSize(0.030);
    note.SetTextSize(0.038);
    note.DrawLatex(0.14, 0.94, (source.label + ": measured data vs current-geometry MC").c_str());
    note.SetTextSize(0.028);
    note.DrawLatex(0.53, 0.57, "Unit-area shapes; no absolute-rate comparison");
    note.DrawLatex(0.53, 0.525, "Data: gain set to 10^{7} (nominal NPE)");
    note.DrawLatex(0.53, 0.48, "MC: 15 mV trigger not applied");

    canvas.RedrawAxis();
    save_canvas(canvas, outDir, source.key + "_absolute_npe_overlay");
}

void draw_scaled_panel(SourceResult &source,
                       double responseScale,
                       bool calibrationSource,
                       TPad *pad) {
    pad->cd();
    pad->SetLeftMargin(0.13);
    pad->SetRightMargin(0.04);
    pad->SetBottomMargin(0.13);
    pad->SetTopMargin(0.11);
    auto data = clone_hist(*source.dataUnit.total, source.key + "_scaled_plot_data");
    auto mc = response_scaled_hist(*source.mcUnit.total, responseScale,
                                   source.key + "_scaled_plot_mc");
    auto mcFull = response_scaled_hist(*source.mcFullFillUnit.total, responseScale,
                                       source.key + "_scaled_plot_mc_full_fill");
    const int plotRebin = source.key == "Cs137" ? 4 : 8;
    data->Rebin(plotRebin);
    mc->Rebin(plotRebin);
    mcFull->Rebin(plotRebin);
    style_data(*data);
    style_mc(*mc);
    style_mc_full_fill(*mcFull);
    const double maximum = std::max({data->GetMaximum(), mc->GetMaximum(), mcFull->GetMaximum()});
    data->SetMaximum(maximum * 1.35);
    data->SetMinimum(0.0);
    data->SetTitle((source.label + ";Nominal data NPE;Area-normalized events / bin").c_str());
    data->GetXaxis()->SetRangeUser(0.0, source.key == "Cs137" ? 400.0 : 800.0);
    TH1 *drawnData = data->DrawCopy("E1");
    TH1 *drawnMc = mc->DrawCopy("HIST SAME");
    TH1 *drawnMcFull = mcFull->DrawCopy("HIST SAME");

    auto *legend = new TLegend(0.39, 0.65, 0.94, 0.88);
    legend->SetBorderSize(0);
    legend->SetFillStyle(0);
    legend->SetTextSize(0.032);
    legend->AddEntry(drawnData, "Measured (BG subtracted)", "lep");
    legend->AddEntry(drawnMc, Form("2 L underfill MC #times %.4f", responseScale), "l");
    legend->AddEntry(drawnMcFull, "Full-fill MC, same scale", "l");
    legend->Draw();

    TLatex note;
    note.SetNDC();
    note.SetTextSize(0.030);
    if (calibrationSource) {
        note.DrawLatex(0.48, 0.57, "Cs P90 defines the diagnostic scale");
    } else {
        const double prediction = responseScale * source.mcTotal.p90;
        const double residual = source.dataTotal.p90 > 0.0
                                    ? 100.0 * (prediction - source.dataTotal.p90) / source.dataTotal.p90
                                    : 0.0;
        note.DrawLatex(0.48, 0.57,
                       Form("Co P90: predicted %.2f, data %.2f (%+.1f%%)",
                            prediction, source.dataTotal.p90, residual));
    }
    note.DrawLatex(0.48, 0.515, "Diagnostic only; not a precision calibration");
    pad->RedrawAxis();
}

void draw_response_scale_diagnostic(SourceResult &cs,
                                    SourceResult &co,
                                    double responseScale,
                                    const std::string &outDir) {
    TCanvas canvas("response_scale_canvas", "", 1500, 650);
    canvas.Divide(2, 1, 0.005, 0.005);
    auto *left = static_cast<TPad *>(canvas.cd(1));
    draw_scaled_panel(cs, responseScale, true, left);
    auto *right = static_cast<TPad *>(canvas.cd(2));
    draw_scaled_panel(co, responseScale, false, right);
    save_canvas(canvas, outDir, "Cs_calibrated_Co_prediction");
}

void write_hist_set(TDirectory *directory, const HistSet &hist, const std::string &prefix) {
    directory->cd();
    hist.total->Write((prefix + "_total").c_str());
    hist.pmt0->Write((prefix + "_pmt0").c_str());
    hist.pmt1->Write((prefix + "_pmt1").c_str());
}

void write_root_output(const std::string &path,
                       SourceResult &cs,
                       SourceResult &co,
                       double responseScale) {
    std::unique_ptr<TFile> output(TFile::Open(path.c_str(), "RECREATE"));
    if (!output || output->IsZombie()) throw std::runtime_error("Cannot create ROOT output: " + path);
    for (SourceResult *source : std::vector<SourceResult *>{&cs, &co}) {
        TDirectory *directory = output->mkdir(source->key.c_str());
        write_hist_set(directory, source->source.hist, "data_source_counts");
        write_hist_set(directory, source->background.hist, "data_background_counts");
        write_hist_set(directory, source->dataSigned, "data_bg_subtracted_signed_counts");
        write_hist_set(directory, source->dataPositive, "data_bg_subtracted_positive_counts");
        write_hist_set(directory, source->dataUnit, "data_bg_subtracted_unit_area");
        write_hist_set(directory, source->mc.hist, "mc_underfill_2L_nonzero_counts");
        write_hist_set(directory, source->mcUnit, "mc_underfill_2L_nonzero_unit_area");
        write_hist_set(directory, source->mcFullFill.hist, "mc_full_fill_nonzero_counts");
        write_hist_set(directory, source->mcFullFillUnit, "mc_full_fill_nonzero_unit_area");
        source->mcResponseScaledUnit.total = response_scaled_hist(
            *source->mcUnit.total, responseScale, source->key + "_mc_response_scaled_unit_total");
        source->mcResponseScaledUnit.pmt0 = response_scaled_hist(
            *source->mcUnit.pmt0, responseScale, source->key + "_mc_response_scaled_unit_pmt0");
        source->mcResponseScaledUnit.pmt1 = response_scaled_hist(
            *source->mcUnit.pmt1, responseScale, source->key + "_mc_response_scaled_unit_pmt1");
        write_hist_set(directory, source->mcResponseScaledUnit, "mc_cs_p90_response_scaled_unit_area");
    }
    output->Write();
    output->Close();
}

void write_quantiles_json(std::ostream &out, const Quantiles &q) {
    out << "{\"p50\": " << q.p50
        << ", \"p75\": " << q.p75
        << ", \"p90\": " << q.p90 << "}";
}

void write_ttt_json(std::ostream &out, const TttSpan &ttt) {
    out << "{\"minimum_ticks\": " << ttt.minimum
        << ", \"maximum_ticks\": " << ttt.maximum
        << ", \"span_ticks\": " << (ttt.maximum - ttt.minimum)
        << ", \"span_seconds\": " << ttt.seconds << "}";
}

void write_source_json(std::ostream &out, const SourceResult &source, bool trailingComma) {
    const double sourceRate = source.source.ttt.seconds > 0.0
                                  ? source.source.entries / source.source.ttt.seconds : 0.0;
    const double backgroundRate = source.background.ttt.seconds > 0.0
                                      ? source.background.entries / source.background.ttt.seconds : 0.0;
    const double excessRate = sourceRate - backgroundRate;
    out << "    \"" << source.key << "\": {\n";
    out << "      \"data\": {\n";
    out << "        \"path\": \"" << json_escape(source.source.path) << "\",\n";
    out << "        \"phys_tree_cycle\": " << source.source.treeCycle << ",\n";
    out << "        \"entries\": " << source.source.entries << ",\n";
    out << "        \"ttt\": "; write_ttt_json(out, source.source.ttt); out << ",\n";
    out << "        \"background_path\": \"" << json_escape(source.background.path) << "\",\n";
    out << "        \"background_phys_tree_cycle\": " << source.background.treeCycle << ",\n";
    out << "        \"background_entries\": " << source.background.entries << ",\n";
    out << "        \"background_ttt\": "; write_ttt_json(out, source.background.ttt); out << ",\n";
    out << "        \"background_count_scale_source_over_background_ttt_span\": " << source.backgroundScale << ",\n";
    out << "        \"source_trigger_rate_hz\": " << sourceRate << ",\n";
    out << "        \"background_trigger_rate_hz\": " << backgroundRate << ",\n";
    out << "        \"background_subtracted_trigger_rate_hz\": " << excessRate << ",\n";
    out << "        \"source_total_regular_bin_entries\": " << regular_integral(*source.source.hist.total) << ",\n";
    out << "        \"source_total_overflow_entries\": " << overflow(*source.source.hist.total) << ",\n";
    out << "        \"background_total_overflow_entries\": " << overflow(*source.background.hist.total) << ",\n";
    out << "        \"positive_clipped_subtracted_integral\": " << regular_integral(*source.dataPositive.total) << ",\n";
    out << "        \"total_quantiles_nominal_npe\": "; write_quantiles_json(out, source.dataTotal); out << ",\n";
    out << "        \"pmt0_quantiles_nominal_npe\": "; write_quantiles_json(out, source.dataPmt0); out << ",\n";
    out << "        \"pmt1_quantiles_nominal_npe\": "; write_quantiles_json(out, source.dataPmt1); out << ",\n";
    out << "        \"pmt1_over_pmt0_p90_ratio\": " << pmt_ratio(source.dataPmt0, source.dataPmt1) << "\n";
    out << "      },\n";
    out << "      \"mc_underfill_2L_primary\": {\n";
    out << "        \"path\": \"" << json_escape(source.mc.path) << "\",\n";
    out << "        \"generated_entries\": " << source.mc.generatedEntries << ",\n";
    out << "        \"selected_mcpecount_gt_zero_entries\": " << source.mc.selectedNonzeroEntries << ",\n";
    out << "        \"selected_fraction\": "
        << (source.mc.generatedEntries > 0
                ? static_cast<double>(source.mc.selectedNonzeroEntries) / source.mc.generatedEntries : 0.0) << ",\n";
    out << "        \"pmt_sum_mismatch_entries\": " << source.mc.pmtSumMismatchEntries << ",\n";
    out << "        \"malformed_pmt_vector_entries\": " << source.mc.malformedPmtVectorEntries << ",\n";
    out << "        \"unknown_pmt_id_entries\": " << source.mc.unknownPmtIdEntries << ",\n";
    out << "        \"total_overflow_entries\": " << overflow(*source.mc.hist.total) << ",\n";
    out << "        \"total_quantiles_pe\": "; write_quantiles_json(out, source.mcTotal); out << ",\n";
    out << "        \"pmt0_quantiles_pe\": "; write_quantiles_json(out, source.mcPmt0); out << ",\n";
    out << "        \"pmt1_quantiles_pe\": "; write_quantiles_json(out, source.mcPmt1); out << ",\n";
    out << "        \"pmt1_over_pmt0_p90_ratio\": " << pmt_ratio(source.mcPmt0, source.mcPmt1) << "\n";
    out << "      },\n";
    out << "      \"mc_full_fill_systematic\": {\n";
    out << "        \"path\": \"" << json_escape(source.mcFullFill.path) << "\",\n";
    out << "        \"generated_entries\": " << source.mcFullFill.generatedEntries << ",\n";
    out << "        \"selected_mcpecount_gt_zero_entries\": " << source.mcFullFill.selectedNonzeroEntries << ",\n";
    out << "        \"selected_fraction\": "
        << (source.mcFullFill.generatedEntries > 0
                ? static_cast<double>(source.mcFullFill.selectedNonzeroEntries) / source.mcFullFill.generatedEntries : 0.0) << ",\n";
    out << "        \"pmt_sum_mismatch_entries\": " << source.mcFullFill.pmtSumMismatchEntries << ",\n";
    out << "        \"malformed_pmt_vector_entries\": " << source.mcFullFill.malformedPmtVectorEntries << ",\n";
    out << "        \"unknown_pmt_id_entries\": " << source.mcFullFill.unknownPmtIdEntries << ",\n";
    out << "        \"total_overflow_entries\": " << overflow(*source.mcFullFill.hist.total) << ",\n";
    out << "        \"total_quantiles_pe\": "; write_quantiles_json(out, source.mcFullFillTotal); out << ",\n";
    out << "        \"pmt0_quantiles_pe\": "; write_quantiles_json(out, source.mcFullFillPmt0); out << ",\n";
    out << "        \"pmt1_quantiles_pe\": "; write_quantiles_json(out, source.mcFullFillPmt1); out << ",\n";
    out << "        \"pmt1_over_pmt0_p90_ratio\": " << pmt_ratio(source.mcFullFillPmt0, source.mcFullFillPmt1) << "\n";
    out << "      },\n";
    out << "      \"source_specific_p90_response_scale_data_over_underfill_mc\": " << source.responseScaleP90 << ",\n";
    out << "      \"source_specific_p90_response_scale_data_over_full_fill_mc\": " << source.fullFillResponseScaleP90 << ",\n";
    out << "      \"full_fill_minus_underfill_p90_fraction_over_underfill\": "
        << (source.mcTotal.p90 > 0.0
                ? (source.mcFullFillTotal.p90 - source.mcTotal.p90) / source.mcTotal.p90 : 0.0) << "\n";
    out << "    }" << (trailingComma ? "," : "") << "\n";
}

void write_metrics_json(const std::string &path,
                        const SourceResult &cs,
                        const SourceResult &co,
                        double commonScale) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot create JSON output: " + path);
    out << std::setprecision(17);
    const double coPrediction = commonScale * co.mcTotal.p90;
    const double coResidual = co.dataTotal.p90 > 0.0
                                  ? (coPrediction - co.dataTotal.p90) / co.dataTotal.p90 : 0.0;
    const double fullFillScale = cs.fullFillResponseScaleP90;
    const double fullFillCoPrediction = fullFillScale * co.mcFullFillTotal.p90;
    const double fullFillCoResidual = co.dataTotal.p90 > 0.0
                                          ? (fullFillCoPrediction - co.dataTotal.p90) / co.dataTotal.p90 : 0.0;
    out << "{\n";
    out << "  \"schema_version\": 1,\n";
    out << "  \"analysis\": {\n";
    out << "    \"nominal_npe_per_charge_unit\": " << kNominalNpePerChargeUnit << ",\n";
    out << "    \"measurement_target_gain\": 10000000.0,\n";
    out << "    \"measurement_target_gain_status\": \"HV adjusted to gain 1e7; user-supplied measurement condition\",\n";
    out << "    \"hardware_trigger_threshold_mV\": 15.0,\n";
    out << "    \"hardware_trigger_logic\": \"negative-polarity CH0 OR CH1 self-trigger; established from local DAQ implementation\",\n";
    out << "    \"hardware_trigger_forward_model_applied\": false,\n";
    out << "    \"hardware_trigger_forward_model_note\": \"The current H6527 simulation falls back to a generic RAT pulse and SPE-charge model, so the 15 mV trigger is not applied to the primary comparison. A separate sensitivity audit found the high-end P90 nearly unchanged, but it is not treated as a validated H6527 electronics response.\",\n";
    out << "    \"ttt_clock_hz\": " << kTttClockHz << ",\n";
    out << "    \"data_histogram_definition\": \"latest phys_tree; CH0+CH1; TTT-span-scaled background subtraction; negative subtracted bins clipped to zero only for shape normalization and quantiles\",\n";
    out << "    \"mc_histogram_definition\": \"output tree; event total from mcpecount; PMT totals from mcPMTID/mcPMTNPE; condition mcpecount > 0; channel zeros retained\",\n";
    out << "    \"primary_geometry_assumption\": \"exact 2 L underfill configuration; full-fill MC is retained as a fill-state systematic\",\n";
    out << "    \"normalization\": \"data and MC independently normalized to unit area; no absolute-rate comparison\",\n";
    out << "    \"quantile_windows_nominal_npe_or_pe\": {\"Cs137\": [0.0, 800.0], \"Co60\": [0.0, 1500.0], \"bin_width\": 0.5}\n";
    out << "  },\n";
    out << "  \"sources\": {\n";
    write_source_json(out, cs, true);
    write_source_json(out, co, false);
    out << "  },\n";
    out << "  \"common_response_scale_diagnostic\": {\n";
    out << "    \"calibration_source\": \"Cs137\",\n";
    out << "    \"definition\": \"Cs137 data P90 divided by Cs137 exact-2-L-underfill MC P90; applied unchanged to Co60 underfill MC as a cross-source prediction\",\n";
    out << "    \"scale_nominal_data_npe_per_simulated_pe\": " << commonScale << ",\n";
    out << "    \"co60_predicted_p90_nominal_npe\": " << coPrediction << ",\n";
    out << "    \"co60_measured_p90_nominal_npe\": " << co.dataTotal.p90 << ",\n";
    out << "    \"co60_fractional_residual_prediction_minus_data_over_data\": " << coResidual << ",\n";
    out << "    \"full_fill_systematic_cs137_scale_nominal_data_npe_per_simulated_pe\": " << fullFillScale << ",\n";
    out << "    \"full_fill_systematic_co60_predicted_p90_nominal_npe\": " << fullFillCoPrediction << ",\n";
    out << "    \"full_fill_systematic_co60_fractional_residual_prediction_minus_data_over_data\": " << fullFillCoResidual << ",\n";
    out << "    \"fill_state_discrimination\": \"The underfill and full-fill cross-source residuals are both small compared with run-specific SPE-calibration, trigger-response, source, and optical systematics; this comparison does not identify the measured fill state.\",\n";
    out << "    \"interpretation\": \"diagnostic response scale only; the target gain was set to 1e7, but realized run-specific SPE calibration and optical-response uncertainties remain, so this is not a precision energy or optical calibration\"\n";
    out << "  },\n";
    out << "  \"provisional_trigger_sensitivity_audit\": {\n";
    out << "    \"applied_to_primary_spectra\": false,\n";
    out << "    \"model\": \"stored per-PE front-end times and charges; generic RAT fallback lognormal pulse (sigma 0.4, median 6 ns), 50 ohm, 2 ns sampling, negative CH0 OR CH1 at 15 mV; MC charge mean rescaled to 1.602176634 pC\",\n";
    out << "    \"model_status\": \"provisional because the fallback pulse/SPE-charge response is not validated for H6527\",\n";
    out << "    \"Cs137_acceptance_among_mcpecount_gt_zero_clock_phase_range\": [0.9870111333, 0.9875820725],\n";
    out << "    \"Cs137_p90_pe_before_after\": [167.5, 168.0],\n";
    out << "    \"Co60_acceptance_among_mcpecount_gt_zero_clock_phase_range\": [0.9927639722, 0.9932400267],\n";
    out << "    \"Co60_p90_pe_before_after\": [400.0, 401.0],\n";
    out << "    \"conclusion\": \"At the user-supplied 15 mV threshold, this provisional selection changes P90 by less than 0.4 percent and moves it upward; it cannot explain the approximately threefold MC/data response-scale difference.\",\n";
    out << "    \"archived_config_warning\": \"A May 2026 local config file contains threshold register 14622. Combined with the Cs-run median baselines 15389.0 and 15244.6 ADC, it would imply effective CH0/CH1 drops of about 93.63/76.00 mV, not 15 mV. The config predates these August files and is not embedded in them, so it is not asserted to be the run config.\"\n";
    out << "  },\n";
    out << "  \"limitations\": [\n";
    out << "    \"Source activity, capsule, dead time, run-specific SPE calibration, temperature, and exact source coordinates are absent from the data files.\",\n";
    out << "    \"The hardware threshold is known to be 15 mV with negative-polarity channel-OR self-triggering, but the primary MC comparison conditions only on mcpecount > 0 because the current H6527 model has no validated pulse/noise response; low-NPE shape agreement is not a trigger-efficiency test.\",\n";
    out << "    \"HV was adjusted to a target gain of 1e7. Data values remain labelled nominal NPE because no run-specific SPE charge calibration and uncertainty are stored with these ROOT files.\",\n";
    out << "    \"The archived local threshold register is not proven to be the configuration used for these data; the user-supplied 15 mV threshold is authoritative here, and the register/baseline mismatch is retained only as a provenance warning.\",\n";
    out << "    \"The measurement files do not encode the liquid fill state; exact 2 L underfill is the primary working assumption and full fill is shown as a systematic alternative.\",\n";
    out << "    \"The physical CH0/CH1 to simulated PMT ID0/1 mapping is not recorded; the channel-asymmetry magnitude is diagnostic but its side assignment is unverified.\",\n";
    out << "    \"The Co60 macro includes the decay cascade while Cs137 is represented by a 661.657 keV gamma; capsule and finite source geometry are not modeled.\",\n";
    out << "    \"Negative background-subtracted bins are retained in comparison.root but clipped to zero for quantiles and normalized overlays.\"\n";
    out << "  ]\n";
    out << "}\n";
}

void write_tsv_row(std::ostream &out,
                   const SourceResult &source,
                   const std::string &sample,
                   Long64_t entries,
                   Long64_t selected,
                   double tttSeconds,
                   const Quantiles &total,
                   const Quantiles &pmt0,
                   const Quantiles &pmt1,
                   double scale) {
    out << source.key << '\t' << sample << '\t' << entries << '\t' << selected << '\t'
        << tttSeconds << '\t' << total.p50 << '\t' << total.p75 << '\t' << total.p90 << '\t'
        << pmt0.p50 << '\t' << pmt0.p75 << '\t' << pmt0.p90 << '\t'
        << pmt1.p50 << '\t' << pmt1.p75 << '\t' << pmt1.p90 << '\t'
        << pmt_ratio(pmt0, pmt1) << '\t' << scale << '\n';
}

void write_metrics_tsv(const std::string &path,
                       const SourceResult &cs,
                       const SourceResult &co) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot create TSV output: " + path);
    out << std::setprecision(17);
    out << "source\tsample\tentries\tselected_entries\tttt_span_seconds\ttotal_p50\ttotal_p75\ttotal_p90"
           "\tpmt0_p50\tpmt0_p75\tpmt0_p90\tpmt1_p50\tpmt1_p75\tpmt1_p90"
           "\tpmt1_over_pmt0_p90\tp90_data_over_mc_response_scale\n";
    for (const SourceResult *source : std::vector<const SourceResult *>{&cs, &co}) {
        write_tsv_row(out, *source, "data_bg_subtracted_positive_nominal_npe",
                      source->source.entries, static_cast<Long64_t>(regular_integral(*source->dataPositive.total)),
                      source->source.ttt.seconds, source->dataTotal, source->dataPmt0,
                      source->dataPmt1, source->responseScaleP90);
        write_tsv_row(out, *source, "mc_underfill_2L_mcpecount_gt_zero_pe",
                      source->mc.generatedEntries, source->mc.selectedNonzeroEntries, 0.0,
                      source->mcTotal, source->mcPmt0, source->mcPmt1,
                      source->responseScaleP90);
        write_tsv_row(out, *source, "mc_full_fill_mcpecount_gt_zero_pe",
                      source->mcFullFill.generatedEntries, source->mcFullFill.selectedNonzeroEntries, 0.0,
                      source->mcFullFillTotal, source->mcFullFillPmt0, source->mcFullFillPmt1,
                      source->fullFillResponseScaleP90);
    }
}

void write_results_markdown(const std::string &path,
                            const SourceResult &cs,
                            const SourceResult &co,
                            double commonScale) {
    std::ofstream out(path);
    if (!out) throw std::runtime_error("Cannot create Markdown output: " + path);
    const double coPrediction = commonScale * co.mcTotal.p90;
    const double coResidualPct = 100.0 * (coPrediction - co.dataTotal.p90) / co.dataTotal.p90;
    const double fullFillScale = cs.fullFillResponseScaleP90;
    const double fullFillCoPrediction = fullFillScale * co.mcFullFillTotal.p90;
    const double fullFillCoResidualPct =
        100.0 * (fullFillCoPrediction - co.dataTotal.p90) / co.dataTotal.p90;
    out << std::fixed << std::setprecision(3);
    out << "# Optical-gel data vs current-geometry MC\n\n";
    out << "Both measured spectra use the latest `phys_tree`, CH0+CH1, and background subtraction "
           "scaled by the exact first-to-last `SyncTime_TTT` span. The measurement HV was adjusted "
           "to a target gain of 1e7 (user-supplied condition). Data NPE remains nominal because no "
           "run-specific SPE charge calibration and uncertainty are stored with these files. "
           "MC spectra use `mcpecount > 0`; the known 15 mV negative-polarity CH0-or-CH1 hardware "
           "trigger is not applied to the primary MC because the H6527 electronics pulse/noise "
           "response has not been validated. "
           "Each curve is normalized independently, so this is not an absolute-rate comparison. "
           "The exact 2 L underfill is the primary working assumption; full fill is included as a "
           "systematic because the measurement files do not encode the fill state.\n\n";
    out << "| Source | Data P50 | Data P75 | Data P90 | Underfill MC P50 | Underfill MC P75 | Underfill MC P90 | Full-fill MC P90 | Data/underfill P90 | Data CH1/CH0 P90 | Underfill PMT1/PMT0 P90 |\n";
    out << "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n";
    for (const SourceResult *source : std::vector<const SourceResult *>{&cs, &co}) {
        out << "| " << source->label << " | " << source->dataTotal.p50 << " | "
            << source->dataTotal.p75 << " | " << source->dataTotal.p90 << " | "
            << source->mcTotal.p50 << " | " << source->mcTotal.p75 << " | "
            << source->mcTotal.p90 << " | " << source->mcFullFillTotal.p90 << " | "
            << source->responseScaleP90 << " | "
            << pmt_ratio(source->dataPmt0, source->dataPmt1) << " | "
            << pmt_ratio(source->mcPmt0, source->mcPmt1) << " |\n";
    }
    out << "\n## Cross-source response-scale diagnostic\n\n";
    out << "Cs-137 fixes a nominal response scale of **" << commonScale
        << " data NPE per simulated PE** using P90. Applying that scale unchanged predicts the "
        << "Co-60 P90 at **" << coPrediction << " nominal NPE**, compared with **"
        << co.dataTotal.p90 << " nominal NPE** in data (prediction minus data: "
        << std::showpos << coResidualPct << std::noshowpos << "%). This is a diagnostic, not a "
           "precision calibration: although the target gain is known, realized run-specific SPE "
           "calibration and optical-response uncertainties remain, and the primary spectra do "
           "not model the hardware trigger turn-on. Repeating the same Cs-P90 procedure with "
        << "full-fill MC gives scale **" << fullFillScale << "** and predicts Co-60 P90 **"
        << fullFillCoPrediction << " nominal NPE** (" << std::showpos << fullFillCoResidualPct
        << std::noshowpos << "%). The two residuals are too similar relative to run-specific SPE "
           "calibration, trigger-response, source, and optical systematics to identify the "
           "measured fill state.\n\n";
    out << "## Provisional 15 mV trigger sensitivity\n\n";
    out << "A separate sensitivity audit used the stored MC per-PE front-end times and charges "
           "with RAT's generic fallback lognormal pulse, 50 ohm load, 2 ns sampling, and a "
           "negative CH0-or-CH1 15 mV threshold. Across digitizer clock phases, acceptance among "
           "`mcpecount > 0` events was **98.701--98.758%** for Cs-137 and **99.276--99.324%** "
           "for Co-60. Conditional P90 moved from 167.5 to 168.0 PE (Cs-137) and 400.0 to "
           "401.0 PE (Co-60), below 0.4%. The selection moves P90 upward, so under this provisional "
           "model the threshold cannot explain the approximately threefold nominal data/MC "
           "response-scale difference. This audit is not applied to the primary spectra and is "
           "not a validated H6527 electronics model.\n\n";
    out << "Provenance warning: an archived May 2026 DAQ configuration contains threshold register "
           "14622. Combined with the measured Cs-run median baselines, that stale file would imply "
           "about 93.63/76.00 mV effective CH0/CH1 drops rather than 15 mV. It predates the August "
           "data and is not embedded in the ROOT files, so it is not asserted to be the run "
           "configuration; the user-supplied 15 mV value is authoritative here.\n\n";
    out << "The measured channel P90 ratio is about 0.79 while MC is near 1.0. The physical "
           "CH0/CH1 to simulated PMT ID0/1 mapping is not recorded, so the asymmetry magnitude "
           "is diagnostic but its side assignment is unverified.\n\n";
    out << "## TTT spans\n\n";
    out << "| Run | First tick | Last tick | Span (s at 125 MHz) | Entries |\n";
    out << "|---|---:|---:|---:|---:|\n";
    out << "| Cs-137 | " << cs.source.ttt.minimum << " | " << cs.source.ttt.maximum << " | "
        << cs.source.ttt.seconds << " | " << cs.source.entries << " |\n";
    out << "| Co-60 | " << co.source.ttt.minimum << " | " << co.source.ttt.maximum << " | "
        << co.source.ttt.seconds << " | " << co.source.entries << " |\n";
    out << "| Background | " << cs.background.ttt.minimum << " | " << cs.background.ttt.maximum << " | "
        << cs.background.ttt.seconds << " | " << cs.background.entries << " |\n\n";
    out << "See `metrics.json` for machine-readable definitions, overflow counts, PMT-vector checks, "
           "and limitations. `comparison.root` keeps both the signed background-subtracted "
           "histograms and the positive-clipped histograms used for quantiles.\n";
}

void run(const std::string &csData,
         const std::string &coData,
         const std::string &backgroundData,
         const std::string &csUnderfillMc,
         const std::string &coUnderfillMc,
         const std::string &csFullFillMc,
         const std::string &coFullFillMc,
         const std::string &outDir) {
    if (gSystem->mkdir(outDir.c_str(), true) != 0 && gSystem->AccessPathName(outDir.c_str())) {
        throw std::runtime_error("Cannot create output directory: " + outDir);
    }
    gStyle->SetOptStat(0);
    gStyle->SetTitleFont(42, "XYZ");
    gStyle->SetLabelFont(42, "XYZ");
    gStyle->SetLegendFont(42);

    // Established broad analysis windows with 0.5-NPE bins. Plotting uses a
    // narrower view but quantiles and normalization use these full windows.
    SourceResult cs = build_source_result("Cs137", "Cs-137", csData, backgroundData,
                                          csUnderfillMc, csFullFillMc, 1600, 800.0);
    SourceResult co = build_source_result("Co60", "Co-60", coData, backgroundData,
                                          coUnderfillMc, coFullFillMc, 3000, 1500.0);
    const double commonScale = cs.responseScaleP90;

    draw_overlay(cs, outDir);
    draw_overlay(co, outDir);
    draw_response_scale_diagnostic(cs, co, commonScale, outDir);
    write_root_output(join_path(outDir, "comparison.root"), cs, co, commonScale);
    write_metrics_json(join_path(outDir, "metrics.json"), cs, co, commonScale);
    write_metrics_tsv(join_path(outDir, "metrics.tsv"), cs, co);
    write_results_markdown(join_path(outDir, "RESULTS.md"), cs, co, commonScale);

    std::cout << std::setprecision(10)
              << "Cs137 data/underfill-MC P90 scale: " << cs.responseScaleP90 << "\n"
              << "Co60 data/underfill-MC P90 scale: " << co.responseScaleP90 << "\n"
              << "Cs-calibrated Co60 P90 prediction: " << commonScale * co.mcTotal.p90
              << " nominal NPE (data " << co.dataTotal.p90 << ")\n"
              << "Outputs: " << outDir << std::endl;
}

}  // namespace md_data_mc

void compare_optical_gel_data_mc(
    const char *csData = "data/final_module/optical_gel/Cs137_1hr_prod.root",
    const char *coData = "data/final_module/optical_gel/Co60_1hr_prod.root",
    const char *backgroundData = "data/final_module/optical_gel/background_1hr_prod.root",
    const char *csUnderfillMc = "results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt/Cs137_underfill_2L_mc.root",
    const char *coUnderfillMc = "results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt/Co60_underfill_2L_mc.root",
    const char *csFullFillMc = "results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt/Cs137_mc.root",
    const char *coFullFillMc = "results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt/Co60_mc.root",
    const char *outDir = "results/data_mc/optical_gel/20260819_current_geometry_20000evt") {
    try {
        md_data_mc::run(csData, coData, backgroundData,
                        csUnderfillMc, coUnderfillMc, csFullFillMc, coFullFillMc, outDir);
    } catch (const std::exception &error) {
        std::cerr << "compare_optical_gel_data_mc: " << error.what() << std::endl;
        gSystem->Exit(2);
    }
}
