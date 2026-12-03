#include <TBranch.h>
#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace md_trigger {

// DT5730S / local DAQ conventions.
constexpr double kAdcFullScaleMv = 2000.0;
constexpr long kAdcLevels = 16384;
constexpr double kAdcMvPerCount = kAdcFullScaleMv / kAdcLevels;
constexpr double kSampleNs = 2.0;  // 500 MS/s
constexpr double kTerminationOhm = 50.0;
constexpr double kElectronChargeC = 1.602176634e-19;

// RAT's generic default PMTPULSE record. This is not H6527-specific.
constexpr double kPulseSigma = 0.4;
constexpr double kPulseMedianNs = 6.0;
constexpr double kPulseTimeOffsetNs = 60.0;
constexpr double kPulseMinimumMv = 1.0e-6;

struct Quantiles {
  double p50 = 0.0;
  double p75 = 0.0;
  double p90 = 0.0;
};

struct SampleSpec {
  std::string label;
  std::string path;
};

struct Options {
  std::vector<SampleSpec> samples;
  std::string outputDir =
      "results/data_mc/trigger_emulation/current_geometry_20000evt";
  std::vector<double> phasesNs = {0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75};
  double trueThresholdMv = 15.0;
  std::array<long, 2> archivedRegisters = {14622, 14622};
  std::array<double, 2> archivedBaselines = {
      15388.9923076923, 15244.5846153846};
  double targetGain = 1.0e7;
  bool rescaleChargeMean = true;
  double maximumHitTimeNs = 1.0e6;
  double pulseTailNs = 40.0;
};

struct PhaseMetrics {
  double phaseNs = 0.0;
  long long passedEvents = 0;
  double acceptanceAll = 0.0;
  double acceptanceNonzero = 0.0;
  double acceptanceEvaluableNonzero = 0.0;
  Quantiles npe;
  double p90ShiftFraction = 0.0;
};

struct ModeResult {
  std::string key;
  std::string label;
  std::array<double, 2> thresholdMv = {0.0, 0.0};
  std::vector<PhaseMetrics> phases;
};

struct SampleResult {
  SampleSpec sample;
  long long entries = 0;
  long long nonzeroEvents = 0;
  long long evaluableNonzeroEvents = 0;
  long long malformedEvents = 0;
  long long pmtCountMismatchEvents = 0;
  long long peVectorSizeMismatchEvents = 0;
  long long unknownPmtIdEvents = 0;
  long long rejectedNonfinitePe = 0;
  long long rejectedOutOfWindowPe = 0;
  long long rejectedInvalidChargePe = 0;
  Quantiles nonzeroNpe;
  std::vector<ModeResult> modes;
};

struct ChargeSummary {
  long long peCount = 0;
  double storedMeanPc = 0.0;
  double targetMeanPc = 0.0;
  double appliedScale = 1.0;
};

std::string jsonEscape(const std::string &value) {
  std::string escaped;
  escaped.reserve(value.size() + 8);
  for (unsigned char character : value) {
    switch (character) {
      case '"': escaped += "\\\""; break;
      case '\\': escaped += "\\\\"; break;
      case '\b': escaped += "\\b"; break;
      case '\f': escaped += "\\f"; break;
      case '\n': escaped += "\\n"; break;
      case '\r': escaped += "\\r"; break;
      case '\t': escaped += "\\t"; break;
      default:
        if (character < 0x20) {
          const char hex[] = "0123456789abcdef";
          escaped += "\\u00";
          escaped += hex[(character >> 4) & 0xf];
          escaped += hex[character & 0xf];
        } else {
          escaped += static_cast<char>(character);
        }
    }
  }
  return escaped;
}

double parseDouble(const std::string &value, const std::string &option) {
  std::size_t consumed = 0;
  const double parsed = std::stod(value, &consumed);
  if (consumed != value.size() || !std::isfinite(parsed))
    throw std::runtime_error("Invalid value for " + option + ": " + value);
  return parsed;
}

long parseLong(const std::string &value, const std::string &option) {
  std::size_t consumed = 0;
  const long parsed = std::stol(value, &consumed);
  if (consumed != value.size())
    throw std::runtime_error("Invalid value for " + option + ": " + value);
  return parsed;
}

std::vector<double> parseCsvDoubles(const std::string &value) {
  std::vector<double> parsed;
  std::size_t start = 0;
  while (start <= value.size()) {
    const std::size_t comma = value.find(',', start);
    const std::string token = value.substr(
        start, comma == std::string::npos ? std::string::npos : comma - start);
    if (token.empty()) throw std::runtime_error("Empty value in --phases-ns");
    parsed.push_back(parseDouble(token, "--phases-ns"));
    if (comma == std::string::npos) break;
    start = comma + 1;
  }
  return parsed;
}

void printUsage(std::ostream &out, const char *program) {
  out << "Usage: " << program << " [options]\n\n"
      << "Options:\n"
      << "  --sample LABEL=ROOT             Add an MC output tree (repeatable)\n"
      << "  --output-dir DIR                Output directory\n"
      << "  --phases-ns CSV                 Clock phases in [0,2) ns\n"
      << "  --true-threshold-mv MV          Authoritative depth (default 15)\n"
      << "  --archived-register-ch0 ADC     Archived absolute register\n"
      << "  --archived-register-ch1 ADC     Archived absolute register\n"
      << "  --archived-baseline-ch0 ADC     Measured median baseline\n"
      << "  --archived-baseline-ch1 ADC     Measured median baseline\n"
      << "  --target-gain GAIN              Mean SPE charge target (default 1e7)\n"
      << "  --no-charge-rescale             Preserve stored mcPECharge mean\n"
      << "  --maximum-hit-time-ns NS        RAT hit-time ceiling (default 1e6)\n"
      << "  --pulse-tail-ns NS              Evaluated pulse support (default 40)\n"
      << "  -h, --help                      Show this help\n";
}

Options parseOptions(int argc, char **argv) {
  Options options;
  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    auto next = [&]() -> std::string {
      if (++i >= argc) throw std::runtime_error(arg + " requires a value");
      return argv[i];
    };
    if (arg == "-h" || arg == "--help") {
      printUsage(std::cout, argv[0]);
      std::exit(0);
    } else if (arg == "--sample") {
      const std::string value = next();
      const std::size_t equal = value.find('=');
      if (equal == std::string::npos || equal == 0 || equal + 1 == value.size())
        throw std::runtime_error("--sample must be LABEL=ROOT");
      options.samples.push_back({value.substr(0, equal), value.substr(equal + 1)});
    } else if (arg == "--output-dir") {
      options.outputDir = next();
    } else if (arg == "--phases-ns") {
      options.phasesNs = parseCsvDoubles(next());
    } else if (arg == "--true-threshold-mv") {
      options.trueThresholdMv = parseDouble(next(), arg);
    } else if (arg == "--archived-register-ch0") {
      options.archivedRegisters[0] = parseLong(next(), arg);
    } else if (arg == "--archived-register-ch1") {
      options.archivedRegisters[1] = parseLong(next(), arg);
    } else if (arg == "--archived-baseline-ch0") {
      options.archivedBaselines[0] = parseDouble(next(), arg);
    } else if (arg == "--archived-baseline-ch1") {
      options.archivedBaselines[1] = parseDouble(next(), arg);
    } else if (arg == "--target-gain") {
      options.targetGain = parseDouble(next(), arg);
    } else if (arg == "--no-charge-rescale") {
      options.rescaleChargeMean = false;
    } else if (arg == "--maximum-hit-time-ns") {
      options.maximumHitTimeNs = parseDouble(next(), arg);
    } else if (arg == "--pulse-tail-ns") {
      options.pulseTailNs = parseDouble(next(), arg);
    } else {
      throw std::runtime_error("Unknown option: " + arg);
    }
  }

  if (options.samples.empty()) {
    const std::string base =
        "results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt/";
    options.samples.push_back(
        {"Cs137_underfill_2L", base + "Cs137_underfill_2L_mc.root"});
    options.samples.push_back(
        {"Co60_underfill_2L", base + "Co60_underfill_2L_mc.root"});
  }
  if (options.phasesNs.empty()) throw std::runtime_error("At least one clock phase is required");
  std::sort(options.phasesNs.begin(), options.phasesNs.end());
  if (std::adjacent_find(options.phasesNs.begin(), options.phasesNs.end()) !=
      options.phasesNs.end())
    throw std::runtime_error("Clock phases must be unique");
  for (double phase : options.phasesNs) {
    if (phase < 0.0 || phase >= kSampleNs)
      throw std::runtime_error("Clock phases must satisfy 0 <= phase < 2 ns");
  }
  if (options.trueThresholdMv <= 0.0 || options.targetGain <= 0.0 ||
      options.maximumHitTimeNs <= 0.0 || options.pulseTailNs <= 0.0)
    throw std::runtime_error("Threshold, gain, hit-time ceiling, and pulse tail must be positive");
  for (std::size_t channel = 0; channel < 2; ++channel) {
    if (options.archivedRegisters[channel] < 0 ||
        options.archivedRegisters[channel] >= kAdcLevels ||
        options.archivedBaselines[channel] <= options.archivedRegisters[channel])
      throw std::runtime_error("Archived baseline must exceed a valid 14-bit register");
  }
  for (std::size_t i = 0; i < options.samples.size(); ++i) {
    if (options.samples[i].label.empty() || !fs::is_regular_file(options.samples[i].path))
      throw std::runtime_error("Missing or invalid sample: " + options.samples[i].label +
                               "=" + options.samples[i].path);
    for (std::size_t j = 0; j < i; ++j)
      if (options.samples[j].label == options.samples[i].label)
        throw std::runtime_error("Duplicate sample label: " + options.samples[i].label);
  }
  return options;
}

void requireBranch(TTree *tree, const char *branch, const std::string &path) {
  if (!tree->GetBranch(branch))
    throw std::runtime_error("Missing branch '" + std::string(branch) + "' in " + path);
}

Quantiles quantiles(std::vector<int> values) {
  Quantiles result;
  if (values.empty()) return result;
  std::sort(values.begin(), values.end());
  auto get = [&](double probability) {
    const double index = probability * static_cast<double>(values.size() - 1);
    const std::size_t low = static_cast<std::size_t>(std::floor(index));
    const std::size_t high = static_cast<std::size_t>(std::ceil(index));
    const double fraction = index - static_cast<double>(low);
    return values[low] * (1.0 - fraction) + values[high] * fraction;
  };
  result.p50 = get(0.50);
  result.p75 = get(0.75);
  result.p90 = get(0.90);
  return result;
}

double lognormalPdf(double timeNs) {
  if (timeNs <= 0.0) return 0.0;
  constexpr double sqrtTwoPi = 2.5066282746310005024;
  const double z = std::log(timeNs / kPulseMedianNs) / kPulseSigma;
  return std::exp(-0.5 * z * z) /
         (timeNs * kPulseSigma * sqrtTwoPi);
}

struct PeHit {
  double timeNs = 0.0;
  double chargePc = 0.0;
};

// Evaluate sparse groups of overlapping pulses. This is equivalent to a full
// sampled waveform but avoids allocating empty bins between rare timing tails.
double sampledPeakMv(std::vector<PeHit> hits, double phaseNs, double pulseTailNs,
                     double chargeScale) {
  if (hits.empty()) return 0.0;
  std::sort(hits.begin(), hits.end(),
            [](const PeHit &left, const PeHit &right) { return left.timeNs < right.timeNs; });
  double globalPeak = 0.0;
  std::size_t clusterBegin = 0;
  while (clusterBegin < hits.size()) {
    std::size_t clusterEnd = clusterBegin + 1;
    double supportEnd = hits[clusterBegin].timeNs + pulseTailNs;
    while (clusterEnd < hits.size() && hits[clusterEnd].timeNs <= supportEnd) {
      supportEnd = std::max(supportEnd, hits[clusterEnd].timeNs + pulseTailNs);
      ++clusterEnd;
    }
    const long firstBin = static_cast<long>(
                              std::floor((hits[clusterBegin].timeNs - phaseNs) / kSampleNs)) -
                          1;
    const long lastBin =
        static_cast<long>(std::ceil((supportEnd - phaseNs) / kSampleNs)) + 1;
    std::vector<double> waveform(static_cast<std::size_t>(lastBin - firstBin + 1), 0.0);
    for (std::size_t i = clusterBegin; i < clusterEnd; ++i) {
      const long pulseFirst =
          static_cast<long>(std::ceil((hits[i].timeNs - phaseNs) / kSampleNs));
      const long pulseLast = static_cast<long>(
          std::floor((hits[i].timeNs + pulseTailNs - phaseNs) / kSampleNs));
      for (long bin = pulseFirst; bin <= pulseLast; ++bin) {
        const double sampleTime = phaseNs + bin * kSampleNs;
        const double heightMv = hits[i].chargePc * chargeScale * kTerminationOhm *
                                lognormalPdf(sampleTime - hits[i].timeNs);
        if (heightMv >= kPulseMinimumMv)
          waveform[static_cast<std::size_t>(bin - firstBin)] += heightMv;
      }
    }
    globalPeak = std::max(globalPeak, *std::max_element(waveform.begin(), waveform.end()));
    clusterBegin = clusterEnd;
  }
  return globalPeak;
}

ChargeSummary calculateChargeSummary(const Options &options) {
  long long count = 0;
  long double sum = 0.0L;
  for (const SampleSpec &sample : options.samples) {
    TFile file(sample.path.c_str(), "READ");
    if (file.IsZombie()) throw std::runtime_error("Cannot open " + sample.path);
    auto *tree = dynamic_cast<TTree *>(file.Get("output"));
    if (!tree) throw std::runtime_error("Missing output tree in " + sample.path);
    requireBranch(tree, "mcPECharge", sample.path);
    std::vector<double> *charges = nullptr;
    tree->SetBranchStatus("*", 0);
    tree->SetBranchStatus("mcPECharge", 1);
    tree->SetBranchAddress("mcPECharge", &charges);
    for (Long64_t entry = 0; entry < tree->GetEntries(); ++entry) {
      tree->GetEntry(entry);
      if (!charges) continue;
      for (double charge : *charges) {
        if (std::isfinite(charge) && charge >= 0.0) {
          sum += charge;
          ++count;
        }
      }
    }
  }
  if (count == 0) throw std::runtime_error("No finite non-negative mcPECharge values");
  ChargeSummary result;
  result.peCount = count;
  result.storedMeanPc = static_cast<double>(sum / count);
  result.targetMeanPc = options.targetGain * kElectronChargeC * 1.0e12;
  result.appliedScale = options.rescaleChargeMean
                            ? result.targetMeanPc / result.storedMeanPc
                            : 1.0;
  return result;
}

std::vector<ModeResult> makeModeResults(const Options &options) {
  ModeResult trueMode;
  trueMode.key = "true_15mV";
  trueMode.label = "user-supplied true threshold depth";
  trueMode.thresholdMv = {options.trueThresholdMv, options.trueThresholdMv};
  trueMode.phases.resize(options.phasesNs.size());

  ModeResult archivedMode;
  archivedMode.key = "archived_gui_register_effective";
  archivedMode.label = "stale archived absolute register plus measured median baseline";
  for (std::size_t channel = 0; channel < 2; ++channel)
    archivedMode.thresholdMv[channel] =
        (options.archivedBaselines[channel] - options.archivedRegisters[channel]) *
        kAdcMvPerCount;
  archivedMode.phases.resize(options.phasesNs.size());
  return {trueMode, archivedMode};
}

SampleResult processSample(const Options &options, const SampleSpec &sample,
                           const ChargeSummary &chargeSummary) {
  TFile file(sample.path.c_str(), "READ");
  if (file.IsZombie()) throw std::runtime_error("Cannot open " + sample.path);
  auto *tree = dynamic_cast<TTree *>(file.Get("output"));
  if (!tree) throw std::runtime_error("Missing output tree in " + sample.path);
  for (const char *branch : {"mcpecount", "mcPMTID", "mcPMTNPE",
                             "mcPEFrontEndTime", "mcPECharge"})
    requireBranch(tree, branch, sample.path);

  int npe = 0;
  std::vector<int> *pmtIds = nullptr;
  std::vector<int> *pmtCounts = nullptr;
  std::vector<double> *times = nullptr;
  std::vector<double> *charges = nullptr;
  tree->SetBranchStatus("*", 0);
  for (const char *branch : {"mcpecount", "mcPMTID", "mcPMTNPE",
                             "mcPEFrontEndTime", "mcPECharge"})
    tree->SetBranchStatus(branch, 1);
  tree->SetBranchAddress("mcpecount", &npe);
  tree->SetBranchAddress("mcPMTID", &pmtIds);
  tree->SetBranchAddress("mcPMTNPE", &pmtCounts);
  tree->SetBranchAddress("mcPEFrontEndTime", &times);
  tree->SetBranchAddress("mcPECharge", &charges);

  SampleResult result;
  result.sample = sample;
  result.entries = tree->GetEntries();
  result.modes = makeModeResults(options);
  std::vector<int> nonzeroNpe;
  std::vector<std::vector<std::vector<int>>> passed(
      result.modes.size(),
      std::vector<std::vector<int>>(options.phasesNs.size()));
  const long trueComparatorCounts =
      std::lround(options.trueThresholdMv / kAdcMvPerCount);

  for (Long64_t entry = 0; entry < tree->GetEntries(); ++entry) {
    tree->GetEntry(entry);
    if (npe <= 0) continue;
    ++result.nonzeroEvents;
    nonzeroNpe.push_back(npe);

    bool malformed = false;
    if (!pmtIds || !pmtCounts || !times || !charges ||
        pmtIds->size() != pmtCounts->size()) {
      malformed = true;
      ++result.pmtCountMismatchEvents;
    }
    std::size_t expectedPe = 0;
    bool unknownId = false;
    if (!malformed) {
      for (std::size_t i = 0; i < pmtIds->size(); ++i) {
        if (pmtCounts->at(i) < 0) malformed = true;
        else expectedPe += static_cast<std::size_t>(pmtCounts->at(i));
        if (pmtIds->at(i) < 0 || pmtIds->at(i) > 1) unknownId = true;
      }
      if (unknownId) {
        malformed = true;
        ++result.unknownPmtIdEvents;
      }
      if (expectedPe != times->size() || expectedPe != charges->size() ||
          expectedPe != static_cast<std::size_t>(npe)) {
        malformed = true;
        ++result.peVectorSizeMismatchEvents;
      }
    }
    if (malformed) {
      ++result.malformedEvents;
      continue;
    }
    ++result.evaluableNonzeroEvents;

    std::array<std::vector<PeHit>, 2> pmtHits;
    std::size_t offset = 0;
    for (std::size_t pmtIndex = 0; pmtIndex < pmtIds->size(); ++pmtIndex) {
      const int pmtId = pmtIds->at(pmtIndex);
      for (int i = 0; i < pmtCounts->at(pmtIndex); ++i) {
        const double time = times->at(offset + static_cast<std::size_t>(i));
        const double charge = charges->at(offset + static_cast<std::size_t>(i));
        if (!std::isfinite(time)) {
          ++result.rejectedNonfinitePe;
        } else if (time < 0.0 || time > options.maximumHitTimeNs) {
          ++result.rejectedOutOfWindowPe;
        } else if (!std::isfinite(charge) || charge < 0.0) {
          ++result.rejectedInvalidChargePe;
        } else {
          pmtHits[static_cast<std::size_t>(pmtId)].push_back({time, charge});
        }
      }
      offset += static_cast<std::size_t>(pmtCounts->at(pmtIndex));
    }

    for (std::size_t phaseIndex = 0; phaseIndex < options.phasesNs.size(); ++phaseIndex) {
      const double phase = options.phasesNs[phaseIndex];
      const double peak0 = sampledPeakMv(pmtHits[0], phase, options.pulseTailNs,
                                         chargeSummary.appliedScale);
      const double peak1 = sampledPeakMv(pmtHits[1], phase, options.pulseTailNs,
                                         chargeSummary.appliedScale);
      const long drop0 = std::lround(peak0 / kAdcMvPerCount);
      const long drop1 = std::lround(peak1 / kAdcMvPerCount);
      const bool passTrue = drop0 >= trueComparatorCounts || drop1 >= trueComparatorCounts;
      const bool passArchived =
          peak0 >= result.modes[1].thresholdMv[0] ||
          peak1 >= result.modes[1].thresholdMv[1];
      if (passTrue) passed[0][phaseIndex].push_back(npe);
      if (passArchived) passed[1][phaseIndex].push_back(npe);
    }
  }

  result.nonzeroNpe = quantiles(nonzeroNpe);
  for (std::size_t modeIndex = 0; modeIndex < result.modes.size(); ++modeIndex) {
    for (std::size_t phaseIndex = 0; phaseIndex < options.phasesNs.size(); ++phaseIndex) {
      PhaseMetrics &metrics = result.modes[modeIndex].phases[phaseIndex];
      metrics.phaseNs = options.phasesNs[phaseIndex];
      metrics.passedEvents = static_cast<long long>(passed[modeIndex][phaseIndex].size());
      metrics.acceptanceAll = result.entries > 0
                                  ? static_cast<double>(metrics.passedEvents) / result.entries
                                  : 0.0;
      metrics.acceptanceNonzero = result.nonzeroEvents > 0
                                      ? static_cast<double>(metrics.passedEvents) /
                                            result.nonzeroEvents
                                      : 0.0;
      metrics.acceptanceEvaluableNonzero = result.evaluableNonzeroEvents > 0
                                               ? static_cast<double>(metrics.passedEvents) /
                                                     result.evaluableNonzeroEvents
                                               : 0.0;
      metrics.npe = quantiles(passed[modeIndex][phaseIndex]);
      metrics.p90ShiftFraction = result.nonzeroNpe.p90 > 0.0
                                     ? metrics.npe.p90 / result.nonzeroNpe.p90 - 1.0
                                     : 0.0;
    }
  }
  return result;
}

void writeQuantiles(std::ostream &out, const Quantiles &q) {
  out << "{\"p50\": " << q.p50 << ", \"p75\": " << q.p75
      << ", \"p90\": " << q.p90 << "}";
}

std::pair<double, double> rangeOf(const std::vector<PhaseMetrics> &phases,
                                  double PhaseMetrics::*member) {
  if (phases.empty()) return {0.0, 0.0};
  double minimum = phases.front().*member;
  double maximum = minimum;
  for (const PhaseMetrics &phase : phases) {
    minimum = std::min(minimum, phase.*member);
    maximum = std::max(maximum, phase.*member);
  }
  return {minimum, maximum};
}

void writeJson(const Options &options, const ChargeSummary &charge,
               const std::vector<SampleResult> &results, const fs::path &path) {
  const fs::path temporary = path.string() + ".tmp";
  std::ofstream out(temporary);
  if (!out) throw std::runtime_error("Cannot create " + temporary.string());
  out << std::setprecision(17);
  const long trueCounts = std::lround(options.trueThresholdMv / kAdcMvPerCount);
  const double trueBoundary = (trueCounts - 0.5) * kAdcMvPerCount;
  const double continuousSpePeak = charge.targetMeanPc * kTerminationOhm *
      lognormalPdf(kPulseMedianNs * std::exp(-kPulseSigma * kPulseSigma));
  out << "{\n"
      << "  \"schema_version\": 1,\n"
      << "  \"analysis_status\": \"provisional sensitivity diagnostic, not a validated H6527 electronics simulation\",\n"
      << "  \"daq_semantics\": {\n"
      << "    \"digitizer\": \"CAEN DT5730S / V1730 family\",\n"
      << "    \"sampling_ns\": " << kSampleNs << ",\n"
      << "    \"adc_bits\": 14,\n"
      << "    \"adc_full_scale_mV\": " << kAdcFullScaleMv << ",\n"
      << "    \"adc_mV_per_count\": " << kAdcMvPerCount << ",\n"
      << "    \"polarity\": \"negative\",\n"
      << "    \"channel_logic\": \"CH0 OR CH1 self-trigger\",\n"
      << "    \"source\": \"local DAQManager sends absolute channel threshold registers directly and enables standard channel-OR self-triggering\"\n"
      << "  },\n"
      << "  \"generic_rat_fallback_model\": {\n"
      << "    \"pmt_name_requested\": \"h6527\",\n"
      << "    \"pulse_table_status\": \"missing H6527-specific table; generic RAT default PMTPULSE fallback used\",\n"
      << "    \"charge_model_status\": \"generic RAT DEFAULT PMTCHARGE stored in mcPECharge; not measured H6527 SPE response\",\n"
      << "    \"pulse_shape\": \"analytic lognormal\",\n"
      << "    \"pulse_sigma\": " << kPulseSigma << ",\n"
      << "    \"pulse_median_ns\": " << kPulseMedianNs << ",\n"
      << "    \"pulse_time_offset_ns\": " << kPulseTimeOffsetNs << ",\n"
      << "    \"pulse_tail_evaluated_ns\": " << options.pulseTailNs << ",\n"
      << "    \"termination_ohm\": " << kTerminationOhm << ",\n"
      << "    \"continuous_single_pe_peak_at_target_mean_charge_mV\": "
      << continuousSpePeak << "\n"
      << "  },\n"
      << "  \"charge_normalization\": {\n"
      << "    \"stored_finite_pe_count\": " << charge.peCount << ",\n"
      << "    \"stored_mcPECharge_mean_pC\": " << charge.storedMeanPc << ",\n"
      << "    \"target_gain\": " << options.targetGain << ",\n"
      << "    \"target_mean_charge_pC\": " << charge.targetMeanPc << ",\n"
      << "    \"mean_rescale_applied\": "
      << (options.rescaleChargeMean ? "true" : "false") << ",\n"
      << "    \"applied_charge_scale\": " << charge.appliedScale << "\n"
      << "  },\n"
      << "  \"threshold_modes\": {\n"
      << "    \"true_15mV\": {\n"
      << "      \"requested_depth_mV\": " << options.trueThresholdMv << ",\n"
      << "      \"rounded_drop_counts\": " << trueCounts << ",\n"
      << "      \"effective_rounding_boundary_mV\": " << trueBoundary << ",\n"
      << "      \"comparator\": \"round sampled drop to ADC count, require drop >= rounded threshold count\"\n"
      << "    },\n"
      << "    \"archived_gui_register_effective\": {\n"
      << "      \"register_ch0\": " << options.archivedRegisters[0] << ",\n"
      << "      \"register_ch1\": " << options.archivedRegisters[1] << ",\n"
      << "      \"median_baseline_ch0_adc\": " << options.archivedBaselines[0] << ",\n"
      << "      \"median_baseline_ch1_adc\": " << options.archivedBaselines[1] << ",\n"
      << "      \"effective_depth_ch0_mV\": "
      << (options.archivedBaselines[0] - options.archivedRegisters[0]) * kAdcMvPerCount << ",\n"
      << "      \"effective_depth_ch1_mV\": "
      << (options.archivedBaselines[1] - options.archivedRegisters[1]) * kAdcMvPerCount << ",\n"
      << "      \"provenance_warning\": \"May 2026 GUI/config values predate August data and are not embedded in its ROOT files; this is an alternative sensitivity case, not asserted run configuration\"\n"
      << "    }\n"
      << "  },\n"
      << "  \"maximum_front_end_hit_time_ns\": " << options.maximumHitTimeNs << ",\n"
      << "  \"clock_phases_ns\": [";
  for (std::size_t i = 0; i < options.phasesNs.size(); ++i) {
    if (i) out << ", ";
    out << options.phasesNs[i];
  }
  out << "],\n  \"samples\": {\n";
  for (std::size_t sampleIndex = 0; sampleIndex < results.size(); ++sampleIndex) {
    const SampleResult &result = results[sampleIndex];
    out << "    \"" << jsonEscape(result.sample.label) << "\": {\n"
        << "      \"path\": \"" << jsonEscape(result.sample.path) << "\",\n"
        << "      \"generated_entries\": " << result.entries << ",\n"
        << "      \"mcpecount_gt_zero_entries\": " << result.nonzeroEvents << ",\n"
        << "      \"evaluable_nonzero_entries\": " << result.evaluableNonzeroEvents << ",\n"
        << "      \"malformed_entries\": " << result.malformedEvents << ",\n"
        << "      \"pmt_count_mismatch_entries\": " << result.pmtCountMismatchEvents << ",\n"
        << "      \"pe_vector_size_mismatch_entries\": " << result.peVectorSizeMismatchEvents << ",\n"
        << "      \"unknown_pmt_id_entries\": " << result.unknownPmtIdEvents << ",\n"
        << "      \"rejected_nonfinite_pe\": " << result.rejectedNonfinitePe << ",\n"
        << "      \"rejected_out_of_window_pe\": " << result.rejectedOutOfWindowPe << ",\n"
        << "      \"rejected_invalid_charge_pe\": " << result.rejectedInvalidChargePe << ",\n"
        << "      \"untriggered_nonzero_npe_quantiles\": ";
    writeQuantiles(out, result.nonzeroNpe);
    out << ",\n      \"modes\": {\n";
    for (std::size_t modeIndex = 0; modeIndex < result.modes.size(); ++modeIndex) {
      const ModeResult &mode = result.modes[modeIndex];
      const auto acceptanceRange =
          rangeOf(mode.phases, &PhaseMetrics::acceptanceNonzero);
      const auto p90ShiftRange = rangeOf(mode.phases, &PhaseMetrics::p90ShiftFraction);
      out << "        \"" << mode.key << "\": {\n"
          << "          \"label\": \"" << jsonEscape(mode.label) << "\",\n"
          << "          \"threshold_ch0_mV\": " << mode.thresholdMv[0] << ",\n"
          << "          \"threshold_ch1_mV\": " << mode.thresholdMv[1] << ",\n"
          << "          \"acceptance_nonzero_clock_phase_range\": ["
          << acceptanceRange.first << ", " << acceptanceRange.second << "],\n"
          << "          \"p90_shift_fraction_clock_phase_range\": ["
          << p90ShiftRange.first << ", " << p90ShiftRange.second << "],\n"
          << "          \"phase_results\": [\n";
      for (std::size_t phaseIndex = 0; phaseIndex < mode.phases.size(); ++phaseIndex) {
        const PhaseMetrics &phase = mode.phases[phaseIndex];
        out << "            {\"phase_ns\": " << phase.phaseNs
            << ", \"passed_entries\": " << phase.passedEvents
            << ", \"acceptance_all\": " << phase.acceptanceAll
            << ", \"acceptance_nonzero\": " << phase.acceptanceNonzero
            << ", \"acceptance_evaluable_nonzero\": "
            << phase.acceptanceEvaluableNonzero << ", \"npe_quantiles\": ";
        writeQuantiles(out, phase.npe);
        out << ", \"p90_shift_fraction_vs_untriggered_nonzero\": "
            << phase.p90ShiftFraction << "}"
            << (phaseIndex + 1 == mode.phases.size() ? "\n" : ",\n");
      }
      out << "          ]\n        }"
          << (modeIndex + 1 == result.modes.size() ? "\n" : ",\n");
    }
    out << "      }\n    }"
        << (sampleIndex + 1 == results.size() ? "\n" : ",\n");
  }
  out << "  },\n"
      << "  \"limitations\": [\n"
      << "    \"No electronic noise, baseline fluctuation, discriminator hysteresis, bandwidth, cable response, dead time, or hardware trigger latency is modeled.\",\n"
      << "    \"The generic RAT default pulse and charge distributions are fallbacks, not measurements of this H6527 assembly.\",\n"
      << "    \"The archived absolute register case is intentionally not treated as the data-taking configuration.\",\n"
      << "    \"This diagnostic selects existing MC events; it does not generate new detector or source data.\"\n"
      << "  ]\n}\n";
  out.close();
  if (!out) throw std::runtime_error("Failed while writing " + temporary.string());
  fs::rename(temporary, path);
}

void writeTsv(const std::vector<SampleResult> &results, const fs::path &path) {
  const fs::path temporary = path.string() + ".tmp";
  std::ofstream out(temporary);
  if (!out) throw std::runtime_error("Cannot create " + temporary.string());
  out << std::setprecision(17)
      << "sample\tmode\tphase_ns\tgenerated_entries\tnonzero_entries\t"
         "evaluable_nonzero_entries\tpassed_entries\tacceptance_all\t"
         "acceptance_nonzero\tacceptance_evaluable_nonzero\tthreshold_ch0_mV\t"
         "threshold_ch1_mV\tuntriggered_p50\tuntriggered_p75\tuntriggered_p90\t"
         "triggered_p50\ttriggered_p75\ttriggered_p90\tp90_shift_fraction\n";
  for (const SampleResult &result : results) {
    for (const ModeResult &mode : result.modes) {
      for (const PhaseMetrics &phase : mode.phases) {
        out << result.sample.label << '\t' << mode.key << '\t' << phase.phaseNs << '\t'
            << result.entries << '\t' << result.nonzeroEvents << '\t'
            << result.evaluableNonzeroEvents << '\t' << phase.passedEvents << '\t'
            << phase.acceptanceAll << '\t' << phase.acceptanceNonzero << '\t'
            << phase.acceptanceEvaluableNonzero << '\t' << mode.thresholdMv[0] << '\t'
            << mode.thresholdMv[1] << '\t' << result.nonzeroNpe.p50 << '\t'
            << result.nonzeroNpe.p75 << '\t' << result.nonzeroNpe.p90 << '\t'
            << phase.npe.p50 << '\t' << phase.npe.p75 << '\t' << phase.npe.p90 << '\t'
            << phase.p90ShiftFraction << '\n';
      }
    }
  }
  out.close();
  if (!out) throw std::runtime_error("Failed while writing " + temporary.string());
  fs::rename(temporary, path);
}

int run(const Options &options) {
  fs::create_directories(options.outputDir);
  const ChargeSummary charge = calculateChargeSummary(options);
  std::vector<SampleResult> results;
  results.reserve(options.samples.size());
  for (const SampleSpec &sample : options.samples) {
    std::cerr << "Processing " << sample.label << " from " << sample.path << "...\n";
    results.push_back(processSample(options, sample, charge));
  }
  const fs::path outputDir(options.outputDir);
  writeJson(options, charge, results, outputDir / "trigger_emulation.json");
  writeTsv(results, outputDir / "trigger_emulation.tsv");

  std::cout << std::setprecision(10)
            << "Provisional generic-RAT fallback trigger diagnostic\n"
            << "Stored mean mcPECharge: " << charge.storedMeanPc
            << " pC; applied scale: " << charge.appliedScale << "\n";
  for (const SampleResult &result : results) {
    std::cout << result.sample.label << ": NPE>0=" << result.nonzeroEvents;
    for (const ModeResult &mode : result.modes) {
      const auto acceptance = rangeOf(mode.phases, &PhaseMetrics::acceptanceNonzero);
      std::cout << "; " << mode.key << " acceptance=[" << acceptance.first << ", "
                << acceptance.second << "]";
    }
    std::cout << '\n';
  }
  std::cout << "Outputs: " << outputDir << '\n';
  return 0;
}

}  // namespace md_trigger

int main(int argc, char **argv) {
  try {
    return md_trigger::run(md_trigger::parseOptions(argc, argv));
  } catch (const std::exception &error) {
    std::cerr << "trigger_emulation: " << error.what() << '\n';
    return 2;
  }
}
