#include <TCanvas.h>
#include <TFile.h>
#include <TH1D.h>
#include <TLegend.h>
#include <TLeaf.h>
#include <TMath.h>
#include <TNamed.h>
#include <TParameter.h>
#include <TPaveText.h>
#include <TProfile.h>
#include <TROOT.h>
#include <TStyle.h>
#include <TSystem.h>
#include <TTree.h>
#include <TVirtualPad.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace md_ibd_fill_comparison {

constexpr int kPositronPdg = -11;
constexpr double kZ95 = 1.959963984540054;
constexpr double kPi = 3.141592653589793238462643383279502884;
constexpr double kMainHalfLengthXmm = 500.0;
constexpr double kMainHalfLengthYmm = 85.0;
constexpr double kMainBottomZmm = -85.0;
constexpr double kMainFullTopZmm = 85.0;
constexpr double kUnderfillVolumeMm3 = 2.0e6;
constexpr double kMainHorizontalAreaMm2 =
    2.0 * kMainHalfLengthXmm * 2.0 * kMainHalfLengthYmm;
constexpr double kHeadspaceHeightMm =
    kUnderfillVolumeMm3 / kMainHorizontalAreaMm2;
constexpr double kMainUnderfillTopZmm =
    kMainFullTopZmm - kHeadspaceHeightMm;
constexpr double kPortInnerAbsXmm = 500.0;
constexpr double kPortOuterAbsXmm = 502.0;
constexpr double kPortRadiusMm = 71.5;
constexpr double kPortCenterZmm = 0.0;
constexpr double kMainFullVolumeMm3 =
    kMainHorizontalAreaMm2 * (kMainFullTopZmm - kMainBottomZmm);
constexpr double kMainUnderfillVolumeMm3 =
    kMainFullVolumeMm3 - kUnderfillVolumeMm3;
// Two radius-71.5 mm, 2 mm-long Gd-LS plugs occupy the end-cap apertures.
constexpr double kSinglePortVolumeMm3 =
    kPi * kPortRadiusMm * kPortRadiusMm *
    (kPortOuterAbsXmm - kPortInnerAbsXmm);
constexpr double kPortPairVolumeMm3 = 2.0 * kSinglePortVolumeMm3;
constexpr double kFullVolumeLitres =
    (kMainFullVolumeMm3 + kPortPairVolumeMm3) / 1.0e6;
constexpr double kUnderfillVolumeLitres =
    (kMainUnderfillVolumeMm3 + kPortPairVolumeMm3) / 1.0e6;
constexpr double kTargetVolumeRatio =
    (kMainUnderfillVolumeMm3 + kPortPairVolumeMm3) /
    (kMainFullVolumeMm3 + kPortPairVolumeMm3);
static_assert(kMainUnderfillTopZmm > kPortCenterZmm + kPortRadiusMm,
              "2 L underfill must leave both end ports fully submerged");
constexpr double kBoundsToleranceMm = 1.0e-6;
constexpr std::size_t kEnergyStandardizationBins = 40;

struct Bounds {
  double xmin;
  double xmax;
  double ymin;
  double ymax;
  double zmin;
  double zmax;
};

struct Sample {
  std::string label;
  std::string path;
  Bounds required;
  std::vector<double> npe;
  std::vector<double> energy;
  std::vector<double> x;
  std::vector<double> y;
  std::vector<double> z;
  Bounds observed;
  double modeled_main_volume_mm3 = 0.0;
  std::size_t main_event_count = 0;
  std::size_t port_plus_event_count = 0;
  std::size_t port_minus_event_count = 0;
};

enum class TargetRegion { kOutside, kMain, kPortPlus, kPortMinus };

struct Stats {
  std::size_t n = 0;
  double sum = 0.0;
  double mean = 0.0;
  double sample_sd = 0.0;
  double sem = 0.0;
  double median = 0.0;
  double p10 = 0.0;
  double p90 = 0.0;
  double zero_fraction = 0.0;
};

struct Interval {
  double low = std::numeric_limits<double>::quiet_NaN();
  double high = std::numeric_limits<double>::quiet_NaN();
};

struct Comparison {
  double difference = std::numeric_limits<double>::quiet_NaN();
  Interval difference_ci95;
  double ratio = std::numeric_limits<double>::quiet_NaN();
  double ratio_se_delta = std::numeric_limits<double>::quiet_NaN();
  Interval ratio_ci95_delta;
};

struct KSResult {
  double d = 0.0;
  double p = 1.0;
  std::uint64_t d_numerator = 0;
  std::uint64_t denominator = 1;
  double effective_n = 0.0;
  double corrected_lambda = 0.0;
};

struct EnergyStratum {
  std::size_t index = 0;
  double lower_edge_MeV = std::numeric_limits<double>::quiet_NaN();
  double upper_edge_MeV = std::numeric_limits<double>::quiet_NaN();
  std::size_t pooled_count = 0;
  double pooled_weight = 0.0;
  std::size_t full_count = 0;
  std::size_t airgap_count = 0;
  double full_mean_npe = std::numeric_limits<double>::quiet_NaN();
  double airgap_mean_npe = std::numeric_limits<double>::quiet_NaN();
  double full_sample_variance_npe =
      std::numeric_limits<double>::quiet_NaN();
  double airgap_sample_variance_npe =
      std::numeric_limits<double>::quiet_NaN();
};

struct StandardizedArm {
  double mean_npe = std::numeric_limits<double>::quiet_NaN();
  double variance_of_mean = std::numeric_limits<double>::quiet_NaN();
  double sem = std::numeric_limits<double>::quiet_NaN();
};

struct EnergyStandardization {
  bool available = false;
  std::string unavailable_reason;
  std::vector<double> internal_edges_MeV;
  std::vector<EnergyStratum> strata;
  StandardizedArm full;
  StandardizedArm airgap;
  Comparison comparison;
};

std::string JsonEscape(const std::string &input) {
  std::ostringstream out;
  for (unsigned char c : input) {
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
              << static_cast<unsigned int>(c) << std::dec << std::setfill(' ');
        } else {
          out << static_cast<char>(c);
        }
    }
  }
  return out.str();
}

void WriteNumber(std::ostream &out, double value) {
  if (std::isfinite(value)) {
    out << std::setprecision(17) << value;
  } else {
    out << "null";
  }
}

std::string TsvNumber(double value) {
  if (!std::isfinite(value)) return "NA";
  std::ostringstream out;
  out << std::setprecision(17) << value;
  return out.str();
}

bool InClosedRange(double value, double low, double high) {
  return value >= low - kBoundsToleranceMm &&
         value <= high + kBoundsToleranceMm;
}

TargetRegion ClassifyTargetVertex(double x, double y, double z,
                                  double main_top_z) {
  const bool in_main =
      InClosedRange(x, -kMainHalfLengthXmm, kMainHalfLengthXmm) &&
      InClosedRange(y, -kMainHalfLengthYmm, kMainHalfLengthYmm) &&
      InClosedRange(z, kMainBottomZmm, main_top_z);
  if (in_main) return TargetRegion::kMain;

  const double radial_limit = kPortRadiusMm + kBoundsToleranceMm;
  const double dz = z - kPortCenterZmm;
  const bool in_port_radius = y * y + dz * dz <= radial_limit * radial_limit;
  if (!in_port_radius) return TargetRegion::kOutside;
  if (InClosedRange(x, kPortInnerAbsXmm, kPortOuterAbsXmm)) {
    return TargetRegion::kPortPlus;
  }
  if (InClosedRange(x, -kPortOuterAbsXmm, -kPortInnerAbsXmm)) {
    return TargetRegion::kPortMinus;
  }
  return TargetRegion::kOutside;
}

std::size_t PortEventCount(const Sample &sample) {
  return sample.port_plus_event_count + sample.port_minus_event_count;
}

double EventFraction(std::size_t count, const Sample &sample) {
  return sample.npe.empty()
             ? std::numeric_limits<double>::quiet_NaN()
             : static_cast<double>(count) /
                   static_cast<double>(sample.npe.size());
}

double ExpectedMainVolumeFraction(const Sample &sample) {
  return sample.modeled_main_volume_mm3 /
         (sample.modeled_main_volume_mm3 + kPortPairVolumeMm3);
}

double ExpectedPortPairVolumeFraction(const Sample &sample) {
  return kPortPairVolumeMm3 /
         (sample.modeled_main_volume_mm3 + kPortPairVolumeMm3);
}

double ExpectedSinglePortVolumeFraction(const Sample &sample) {
  return kSinglePortVolumeMm3 /
         (sample.modeled_main_volume_mm3 + kPortPairVolumeMm3);
}

double QuantileType7(const std::vector<double> &sorted, double probability) {
  if (sorted.empty()) throw std::runtime_error("Cannot take a quantile of an empty sample");
  if (probability <= 0.0) return sorted.front();
  if (probability >= 1.0) return sorted.back();
  const double position = probability * static_cast<double>(sorted.size() - 1);
  const std::size_t lower = static_cast<std::size_t>(std::floor(position));
  const std::size_t upper = static_cast<std::size_t>(std::ceil(position));
  const double fraction = position - static_cast<double>(lower);
  return sorted[lower] + fraction * (sorted[upper] - sorted[lower]);
}

Stats CalculateStats(const std::vector<double> &values) {
  if (values.size() < 2) {
    throw std::runtime_error("At least two events are required for sample SD and SEM");
  }

  Stats result;
  result.n = values.size();
  long double sum = 0.0L;
  std::size_t zeros = 0;
  for (double value : values) {
    if (!std::isfinite(value)) throw std::runtime_error("Non-finite value in sample");
    sum += static_cast<long double>(value);
    if (value == 0.0) ++zeros;
  }
  result.sum = static_cast<double>(sum);
  result.mean = static_cast<double>(sum / static_cast<long double>(result.n));

  long double squared_deviation = 0.0L;
  for (double value : values) {
    const long double delta = static_cast<long double>(value) - result.mean;
    squared_deviation += delta * delta;
  }
  result.sample_sd = std::sqrt(static_cast<double>(
      squared_deviation / static_cast<long double>(result.n - 1)));
  result.sem = result.sample_sd / std::sqrt(static_cast<double>(result.n));

  std::vector<double> sorted(values);
  std::sort(sorted.begin(), sorted.end());
  result.median = QuantileType7(sorted, 0.5);
  result.p10 = QuantileType7(sorted, 0.1);
  result.p90 = QuantileType7(sorted, 0.9);
  result.zero_fraction = static_cast<double>(zeros) / static_cast<double>(result.n);
  return result;
}

Comparison CompareMeans(const Stats &full, const Stats &airgap) {
  Comparison result;
  result.difference = airgap.mean - full.mean;
  const double difference_se = std::hypot(full.sem, airgap.sem);
  result.difference_ci95 = {result.difference - kZ95 * difference_se,
                            result.difference + kZ95 * difference_se};

  if (full.mean != 0.0) {
    result.ratio = airgap.mean / full.mean;
    const double ratio_variance =
        (airgap.sem * airgap.sem) / (full.mean * full.mean) +
        (airgap.mean * airgap.mean * full.sem * full.sem) /
            (full.mean * full.mean * full.mean * full.mean);
    result.ratio_se_delta = std::sqrt(std::max(0.0, ratio_variance));
    result.ratio_ci95_delta = {
        result.ratio - kZ95 * result.ratio_se_delta,
        result.ratio + kZ95 * result.ratio_se_delta};
  }
  return result;
}

EnergyStandardization CalculateEnergyStandardization(const Sample &full,
                                                     const Sample &airgap) {
  if (full.energy.size() != full.npe.size() ||
      airgap.energy.size() != airgap.npe.size()) {
    throw std::runtime_error(
        "Energy-standardization inputs have inconsistent vector lengths");
  }

  EnergyStandardization result;
  std::vector<double> pooled_energy;
  pooled_energy.reserve(full.energy.size() + airgap.energy.size());
  pooled_energy.insert(pooled_energy.end(), full.energy.begin(), full.energy.end());
  pooled_energy.insert(pooled_energy.end(), airgap.energy.begin(),
                       airgap.energy.end());
  if (pooled_energy.empty()) {
    result.unavailable_reason = "pooled energy sample is empty";
    return result;
  }
  std::sort(pooled_energy.begin(), pooled_energy.end());

  result.internal_edges_MeV.reserve(kEnergyStandardizationBins - 1);
  for (std::size_t boundary = 1; boundary < kEnergyStandardizationBins;
       ++boundary) {
    // Deterministic pooled-quantile convention: take sorted[floor(b*N/40)]
    // as boundary b, then assign with upper_bound. With continuous energies
    // this places exactly N/40 pooled events in every bin when divisible.
    const std::size_t edge_index =
        boundary * pooled_energy.size() / kEnergyStandardizationBins;
    result.internal_edges_MeV.push_back(pooled_energy.at(edge_index));
  }

  struct Accumulator {
    std::size_t count = 0;
    long double sum = 0.0L;
    long double sum_squares = 0.0L;
  };
  std::vector<Accumulator> full_acc(kEnergyStandardizationBins);
  std::vector<Accumulator> airgap_acc(kEnergyStandardizationBins);

  auto accumulate = [&result](const Sample &sample,
                              std::vector<Accumulator> &accumulators) {
    for (std::size_t i = 0; i < sample.energy.size(); ++i) {
      const std::size_t bin = static_cast<std::size_t>(std::upper_bound(
          result.internal_edges_MeV.begin(), result.internal_edges_MeV.end(),
          sample.energy[i]) - result.internal_edges_MeV.begin());
      Accumulator &accumulator = accumulators.at(bin);
      const long double npe = static_cast<long double>(sample.npe[i]);
      ++accumulator.count;
      accumulator.sum += npe;
      accumulator.sum_squares += npe * npe;
    }
  };
  accumulate(full, full_acc);
  accumulate(airgap, airgap_acc);

  result.strata.resize(kEnergyStandardizationBins);
  bool sufficient_counts = true;
  std::size_t first_insufficient_bin = kEnergyStandardizationBins;
  const long double pooled_count =
      static_cast<long double>(pooled_energy.size());
  long double standardized_full_mean = 0.0L;
  long double standardized_airgap_mean = 0.0L;
  long double standardized_full_variance = 0.0L;
  long double standardized_airgap_variance = 0.0L;

  for (std::size_t bin = 0; bin < kEnergyStandardizationBins; ++bin) {
    const Accumulator &full_bin = full_acc[bin];
    const Accumulator &airgap_bin = airgap_acc[bin];
    EnergyStratum &stratum = result.strata[bin];
    stratum.index = bin;
    if (bin > 0) stratum.lower_edge_MeV = result.internal_edges_MeV[bin - 1];
    if (bin + 1 < kEnergyStandardizationBins) {
      stratum.upper_edge_MeV = result.internal_edges_MeV[bin];
    }
    stratum.full_count = full_bin.count;
    stratum.airgap_count = airgap_bin.count;
    stratum.pooled_count = full_bin.count + airgap_bin.count;
    stratum.pooled_weight =
        static_cast<double>(static_cast<long double>(stratum.pooled_count) /
                            pooled_count);

    if (full_bin.count > 0) {
      stratum.full_mean_npe = static_cast<double>(
          full_bin.sum / static_cast<long double>(full_bin.count));
    }
    if (airgap_bin.count > 0) {
      stratum.airgap_mean_npe = static_cast<double>(
          airgap_bin.sum / static_cast<long double>(airgap_bin.count));
    }
    if (full_bin.count > 1) {
      const long double variance =
          (full_bin.sum_squares -
           full_bin.sum * full_bin.sum /
               static_cast<long double>(full_bin.count)) /
          static_cast<long double>(full_bin.count - 1);
      stratum.full_sample_variance_npe =
          static_cast<double>(std::max(0.0L, variance));
    }
    if (airgap_bin.count > 1) {
      const long double variance =
          (airgap_bin.sum_squares -
           airgap_bin.sum * airgap_bin.sum /
               static_cast<long double>(airgap_bin.count)) /
          static_cast<long double>(airgap_bin.count - 1);
      stratum.airgap_sample_variance_npe =
          static_cast<double>(std::max(0.0L, variance));
    }

    if (full_bin.count < 2 || airgap_bin.count < 2) {
      sufficient_counts = false;
      if (first_insufficient_bin == kEnergyStandardizationBins) {
        first_insufficient_bin = bin;
      }
      continue;
    }

    const long double weight =
        static_cast<long double>(stratum.pooled_count) / pooled_count;
    const long double full_mean =
        full_bin.sum / static_cast<long double>(full_bin.count);
    const long double airgap_mean =
        airgap_bin.sum / static_cast<long double>(airgap_bin.count);
    const long double full_variance =
        static_cast<long double>(stratum.full_sample_variance_npe);
    const long double airgap_variance =
        static_cast<long double>(stratum.airgap_sample_variance_npe);
    standardized_full_mean += weight * full_mean;
    standardized_airgap_mean += weight * airgap_mean;
    standardized_full_variance +=
        weight * weight * full_variance /
        static_cast<long double>(full_bin.count);
    standardized_airgap_variance +=
        weight * weight * airgap_variance /
        static_cast<long double>(airgap_bin.count);
  }

  if (!sufficient_counts) {
    std::ostringstream reason;
    reason << "at least two events per arm are required in every energy "
              "stratum; first insufficient stratum is "
           << first_insufficient_bin;
    result.unavailable_reason = reason.str();
    return result;
  }

  result.available = true;
  result.full.mean_npe = static_cast<double>(standardized_full_mean);
  result.airgap.mean_npe = static_cast<double>(standardized_airgap_mean);
  result.full.variance_of_mean =
      static_cast<double>(standardized_full_variance);
  result.airgap.variance_of_mean =
      static_cast<double>(standardized_airgap_variance);
  result.full.sem = std::sqrt(result.full.variance_of_mean);
  result.airgap.sem = std::sqrt(result.airgap.variance_of_mean);

  const long double difference =
      standardized_airgap_mean - standardized_full_mean;
  const long double difference_se = std::sqrt(
      standardized_full_variance + standardized_airgap_variance);
  result.comparison.difference = static_cast<double>(difference);
  result.comparison.difference_ci95 = {
      static_cast<double>(difference - kZ95 * difference_se),
      static_cast<double>(difference + kZ95 * difference_se)};

  if (standardized_full_mean != 0.0L) {
    const long double ratio =
        standardized_airgap_mean / standardized_full_mean;
    const long double ratio_variance =
        standardized_airgap_variance /
            (standardized_full_mean * standardized_full_mean) +
        standardized_airgap_mean * standardized_airgap_mean *
            standardized_full_variance /
            (standardized_full_mean * standardized_full_mean *
             standardized_full_mean * standardized_full_mean);
    const long double ratio_se = std::sqrt(std::max(0.0L, ratio_variance));
    result.comparison.ratio = static_cast<double>(ratio);
    result.comparison.ratio_se_delta = static_cast<double>(ratio_se);
    result.comparison.ratio_ci95_delta = {
        static_cast<double>(ratio - kZ95 * ratio_se),
        static_cast<double>(ratio + kZ95 * ratio_se)};
  }
  return result;
}

// D is evaluated directly from the two raw empirical CDFs, grouping ties
// before each EDF comparison.  The two-sided p-value uses the asymptotic
// Kolmogorov survival function with the common finite-N correction
// lambda=(sqrt(n_eff)+0.12+0.11/sqrt(n_eff))*D, where this implementation's
// effective_n field stores n_eff=n*m/(n+m).  This remains O((n+m)log(n+m)) at
// the 100k-event production scale.  Because NPE is discrete, its asymptotic
// continuous-null p-value should be interpreted as a diagnostic rather than
// an exact permutation probability.
KSResult TwoSampleKS(const std::vector<double> &first_values,
                     const std::vector<double> &second_values) {
  if (first_values.empty() || second_values.empty()) {
    throw std::runtime_error("KS test requires two non-empty samples");
  }
  if (first_values.size() > static_cast<std::size_t>(std::numeric_limits<int>::max()) ||
      second_values.size() > static_cast<std::size_t>(std::numeric_limits<int>::max())) {
    throw std::runtime_error("KS sample exceeds supported raw EDF index range");
  }

  std::vector<double> first(first_values);
  std::vector<double> second(second_values);
  std::sort(first.begin(), first.end());
  std::sort(second.begin(), second.end());
  const long long n = static_cast<long long>(first.size());
  const long long m = static_cast<long long>(second.size());

  std::size_t i = 0;
  std::size_t j = 0;
  long long dnum = 0;
  while (i < first.size() || j < second.size()) {
    double value = 0.0;
    if (j == second.size() ||
        (i < first.size() && first[i] < second[j])) {
      value = first[i];
    } else {
      value = second[j];
    }
    while (i < first.size() && first[i] == value) ++i;
    while (j < second.size() && second[j] == value) ++j;
    const long long numerator = std::llabs(
        static_cast<long long>(i) * m - static_cast<long long>(j) * n);
    dnum = std::max(dnum, numerator);
  }

  KSResult result;
  result.d_numerator = static_cast<std::uint64_t>(dnum);
  result.denominator = static_cast<std::uint64_t>(n * m);
  result.d = static_cast<double>(static_cast<long double>(dnum) /
                                 static_cast<long double>(n * m));
  result.effective_n = static_cast<double>(
      static_cast<long double>(n) * static_cast<long double>(m) /
      static_cast<long double>(n + m));
  const double sqrt_effective_n = std::sqrt(result.effective_n);
  result.corrected_lambda =
      (sqrt_effective_n + 0.12 + 0.11 / sqrt_effective_n) * result.d;
  result.p = result.d == 0.0 ? 1.0 : TMath::KolmogorovProb(result.corrected_lambda);
  result.p = std::max(0.0, std::min(1.0, result.p));
  return result;
}

void RequireScalarBranch(TTree *tree, const char *name) {
  TBranch *branch = tree->GetBranch(name);
  TLeaf *leaf = tree->GetLeaf(name);
  if (!branch || !leaf || leaf->GetLeafCount() != nullptr || leaf->GetLenStatic() != 1) {
    throw std::runtime_error(std::string("Missing or non-scalar branch: ") + name);
  }
}

Sample ReadSample(const std::string &label, const std::string &path,
                  const Bounds &required, double main_top_z,
                  double modeled_main_volume_mm3) {
  TFile input(path.c_str(), "READ");
  if (input.IsZombie()) throw std::runtime_error("Cannot open " + label + " ROOT file: " + path);
  TTree *tree = dynamic_cast<TTree *>(input.Get("output"));
  if (!tree) throw std::runtime_error("Missing output tree in " + label + " ROOT file: " + path);

  const char *branches[] = {"mcpdg", "mcparticlecount", "mcpecount", "mcke",
                            "mcx", "mcy", "mcz"};
  for (const char *branch : branches) RequireScalarBranch(tree, branch);

  Int_t mcpdg = 0;
  Int_t mcparticlecount = 0;
  Int_t mcpecount = 0;
  Double_t mcke = 0.0;
  Double_t mcx = 0.0;
  Double_t mcy = 0.0;
  Double_t mcz = 0.0;
  tree->SetBranchStatus("*", 0);
  for (const char *branch : branches) tree->SetBranchStatus(branch, 1);
  if (tree->SetBranchAddress("mcpdg", &mcpdg) < 0 ||
      tree->SetBranchAddress("mcparticlecount", &mcparticlecount) < 0 ||
      tree->SetBranchAddress("mcpecount", &mcpecount) < 0 ||
      tree->SetBranchAddress("mcke", &mcke) < 0 ||
      tree->SetBranchAddress("mcx", &mcx) < 0 ||
      tree->SetBranchAddress("mcy", &mcy) < 0 ||
      tree->SetBranchAddress("mcz", &mcz) < 0) {
    throw std::runtime_error("Incompatible scalar branch schema in " + label + " ROOT file");
  }

  const Long64_t entries = tree->GetEntries();
  if (entries < 2) throw std::runtime_error(label + " sample must contain at least two events");
  Sample sample;
  sample.label = label;
  sample.path = path;
  sample.required = required;
  sample.modeled_main_volume_mm3 = modeled_main_volume_mm3;
  sample.npe.reserve(static_cast<std::size_t>(entries));
  sample.energy.reserve(static_cast<std::size_t>(entries));
  sample.x.reserve(static_cast<std::size_t>(entries));
  sample.y.reserve(static_cast<std::size_t>(entries));
  sample.z.reserve(static_cast<std::size_t>(entries));
  sample.observed = {std::numeric_limits<double>::infinity(),
                     -std::numeric_limits<double>::infinity(),
                     std::numeric_limits<double>::infinity(),
                     -std::numeric_limits<double>::infinity(),
                     std::numeric_limits<double>::infinity(),
                     -std::numeric_limits<double>::infinity()};

  for (Long64_t entry = 0; entry < entries; ++entry) {
    if (tree->GetEntry(entry) <= 0) {
      throw std::runtime_error(label + " failed to read event " + std::to_string(entry));
    }
    if (mcparticlecount != 1 || mcpdg != kPositronPdg) {
      std::ostringstream message;
      message << label << " event " << entry
              << " is not exactly one positron (mcparticlecount=" << mcparticlecount
              << ", mcpdg=" << mcpdg << ")";
      throw std::runtime_error(message.str());
    }
    if (mcpecount < 0 || !std::isfinite(mcke) || mcke < 0.0 ||
        !std::isfinite(mcx) || !std::isfinite(mcy) || !std::isfinite(mcz)) {
      throw std::runtime_error(label + " has invalid physics data at event " +
                               std::to_string(entry));
    }
    if (!InClosedRange(mcx, required.xmin, required.xmax) ||
        !InClosedRange(mcy, required.ymin, required.ymax) ||
        !InClosedRange(mcz, required.zmin, required.zmax)) {
      std::ostringstream message;
      message << std::setprecision(17) << label << " event " << entry
              << " vertex is outside required bounds: (" << mcx << ", " << mcy
              << ", " << mcz << ") mm";
      throw std::runtime_error(message.str());
    }

    const TargetRegion region = ClassifyTargetVertex(mcx, mcy, mcz, main_top_z);
    if (region == TargetRegion::kOutside) {
      std::ostringstream message;
      message << std::setprecision(17) << label << " event " << entry
              << " vertex is inside the enclosing bounds but outside the exact "
                 "Gd-LS box-plus-ports union: ("
              << mcx << ", " << mcy << ", " << mcz << ") mm";
      throw std::runtime_error(message.str());
    }
    if (region == TargetRegion::kMain) {
      ++sample.main_event_count;
    } else if (region == TargetRegion::kPortPlus) {
      ++sample.port_plus_event_count;
    } else {
      ++sample.port_minus_event_count;
    }

    sample.npe.push_back(static_cast<double>(mcpecount));
    sample.energy.push_back(mcke);
    sample.x.push_back(mcx);
    sample.y.push_back(mcy);
    sample.z.push_back(mcz);
    sample.observed.xmin = std::min(sample.observed.xmin, static_cast<double>(mcx));
    sample.observed.xmax = std::max(sample.observed.xmax, static_cast<double>(mcx));
    sample.observed.ymin = std::min(sample.observed.ymin, static_cast<double>(mcy));
    sample.observed.ymax = std::max(sample.observed.ymax, static_cast<double>(mcy));
    sample.observed.zmin = std::min(sample.observed.zmin, static_cast<double>(mcz));
    sample.observed.zmax = std::max(sample.observed.zmax, static_cast<double>(mcz));
  }
  const std::size_t classified_events =
      sample.main_event_count + sample.port_plus_event_count +
      sample.port_minus_event_count;
  if (classified_events != sample.npe.size()) {
    throw std::runtime_error(label +
                             " exact target-membership accounting is inconsistent");
  }
  tree->ResetBranchAddresses();
  input.Close();
  return sample;
}

void WriteStatsJson(std::ostream &out, const Stats &stats, int indent) {
  const std::string pad(static_cast<std::size_t>(indent), ' ');
  out << "{\n";
  out << pad << "  \"n\": " << stats.n << ",\n";
  out << pad << "  \"sum\": "; WriteNumber(out, stats.sum); out << ",\n";
  out << pad << "  \"mean\": "; WriteNumber(out, stats.mean); out << ",\n";
  out << pad << "  \"sample_sd\": "; WriteNumber(out, stats.sample_sd); out << ",\n";
  out << pad << "  \"sem\": "; WriteNumber(out, stats.sem); out << ",\n";
  out << pad << "  \"median\": "; WriteNumber(out, stats.median); out << ",\n";
  out << pad << "  \"p10\": "; WriteNumber(out, stats.p10); out << ",\n";
  out << pad << "  \"p90\": "; WriteNumber(out, stats.p90); out << ",\n";
  out << pad << "  \"zero_fraction\": "; WriteNumber(out, stats.zero_fraction); out << "\n";
  out << pad << "}";
}

void WriteBoundsJson(std::ostream &out, const Bounds &bounds) {
  out << "{\"x\": ["; WriteNumber(out, bounds.xmin); out << ", "; WriteNumber(out, bounds.xmax);
  out << "], \"y\": ["; WriteNumber(out, bounds.ymin); out << ", "; WriteNumber(out, bounds.ymax);
  out << "], \"z\": ["; WriteNumber(out, bounds.zmin); out << ", "; WriteNumber(out, bounds.zmax);
  out << "]}";
}

void WriteMembershipJson(std::ostream &out, const Sample &sample, int indent) {
  const std::string pad(static_cast<std::size_t>(indent), ' ');
  const std::size_t port_events = PortEventCount(sample);
  out << "{\n";
  out << pad << "  \"main_event_count\": " << sample.main_event_count << ",\n";
  out << pad << "  \"port_plus_event_count\": "
      << sample.port_plus_event_count << ",\n";
  out << pad << "  \"port_minus_event_count\": "
      << sample.port_minus_event_count << ",\n";
  out << pad << "  \"port_pair_event_count\": " << port_events << ",\n";
  out << pad << "  \"observed_main_fraction\": ";
  WriteNumber(out, EventFraction(sample.main_event_count, sample)); out << ",\n";
  out << pad << "  \"observed_port_plus_fraction\": ";
  WriteNumber(out, EventFraction(sample.port_plus_event_count, sample)); out << ",\n";
  out << pad << "  \"observed_port_minus_fraction\": ";
  WriteNumber(out, EventFraction(sample.port_minus_event_count, sample)); out << ",\n";
  out << pad << "  \"observed_port_pair_fraction\": ";
  WriteNumber(out, EventFraction(port_events, sample)); out << ",\n";
  out << pad << "  \"expected_main_volume_fraction\": ";
  WriteNumber(out, ExpectedMainVolumeFraction(sample)); out << ",\n";
  out << pad << "  \"expected_port_plus_volume_fraction\": ";
  WriteNumber(out, ExpectedSinglePortVolumeFraction(sample)); out << ",\n";
  out << pad << "  \"expected_port_minus_volume_fraction\": ";
  WriteNumber(out, ExpectedSinglePortVolumeFraction(sample)); out << ",\n";
  out << pad << "  \"expected_port_pair_volume_fraction\": ";
  WriteNumber(out, ExpectedPortPairVolumeFraction(sample)); out << "\n";
  out << pad << "}";
}

void WriteComparisonJson(std::ostream &out, const Comparison &comparison, int indent) {
  const std::string pad(static_cast<std::size_t>(indent), ' ');
  out << "{\n";
  out << pad << "  \"mean_difference_airgap_minus_full\": ";
  WriteNumber(out, comparison.difference); out << ",\n";
  out << pad << "  \"mean_difference_ci95_normal\": [";
  WriteNumber(out, comparison.difference_ci95.low); out << ", ";
  WriteNumber(out, comparison.difference_ci95.high); out << "],\n";
  out << pad << "  \"mean_ratio_airgap_over_full\": ";
  WriteNumber(out, comparison.ratio); out << ",\n";
  out << pad << "  \"mean_ratio_se_delta\": ";
  WriteNumber(out, comparison.ratio_se_delta); out << ",\n";
  out << pad << "  \"mean_ratio_ci95_delta\": [";
  WriteNumber(out, comparison.ratio_ci95_delta.low); out << ", ";
  WriteNumber(out, comparison.ratio_ci95_delta.high); out << "],\n";
  out << pad << "  \"mean_percent_change_airgap_vs_full\": ";
  WriteNumber(out, 100.0 * (comparison.ratio - 1.0)); out << ",\n";
  out << pad << "  \"mean_percent_change_ci95_delta\": [";
  WriteNumber(out, 100.0 * (comparison.ratio_ci95_delta.low - 1.0)); out << ", ";
  WriteNumber(out, 100.0 * (comparison.ratio_ci95_delta.high - 1.0)); out << "]\n";
  out << pad << "}";
}

void WriteEnergyStandardizationJson(
    std::ostream &out, const EnergyStandardization &standardization,
    int indent) {
  const std::string pad(static_cast<std::size_t>(indent), ' ');
  out << "{\n";
  out << pad << "  \"available\": "
      << (standardization.available ? "true" : "false") << ",\n";
  out << pad << "  \"method\": \"pooled-reference quantile-bin direct standardization\",\n";
  out << pad << "  \"bin_count\": " << kEnergyStandardizationBins << ",\n";
  out << pad << "  \"edge_definition\": \"sorted_pooled_energy[floor(boundary * N / 40)] for boundaries 1..39\",\n";
  out << pad << "  \"bin_assignment\": \"upper_bound over internal edges; lower-inclusive and upper-exclusive except unbounded end bins\",\n";
  out << pad << "  \"weight_definition\": \"pooled stratum count divided by pooled event count\",\n";
  out << pad << "  \"variance_of_standardized_mean\": \"sum_h(weight_h^2 * sample_variance_h / arm_count_h)\",\n";
  out << pad << "  \"unavailable_reason\": ";
  if (standardization.available) {
    out << "null,\n";
  } else {
    out << "\"" << JsonEscape(standardization.unavailable_reason) << "\",\n";
  }
  out << pad << "  \"internal_edges_MeV\": [";
  for (std::size_t i = 0; i < standardization.internal_edges_MeV.size(); ++i) {
    if (i > 0) out << ", ";
    WriteNumber(out, standardization.internal_edges_MeV[i]);
  }
  out << "],\n";
  out << pad << "  \"full\": {\"standardized_mean_npe\": ";
  WriteNumber(out, standardization.full.mean_npe);
  out << ", \"variance_of_mean\": ";
  WriteNumber(out, standardization.full.variance_of_mean);
  out << ", \"sem\": "; WriteNumber(out, standardization.full.sem);
  out << "},\n";
  out << pad << "  \"airgap\": {\"standardized_mean_npe\": ";
  WriteNumber(out, standardization.airgap.mean_npe);
  out << ", \"variance_of_mean\": ";
  WriteNumber(out, standardization.airgap.variance_of_mean);
  out << ", \"sem\": "; WriteNumber(out, standardization.airgap.sem);
  out << "},\n";
  out << pad << "  \"comparison\": ";
  WriteComparisonJson(out, standardization.comparison, indent + 2);
  out << ",\n";
  out << pad << "  \"strata\": [\n";
  for (std::size_t i = 0; i < standardization.strata.size(); ++i) {
    const EnergyStratum &stratum = standardization.strata[i];
    out << pad << "    {\"index\": " << stratum.index
        << ", \"lower_edge_MeV\": ";
    WriteNumber(out, stratum.lower_edge_MeV);
    out << ", \"upper_edge_MeV\": ";
    WriteNumber(out, stratum.upper_edge_MeV);
    out << ", \"pooled_count\": " << stratum.pooled_count
        << ", \"pooled_weight\": ";
    WriteNumber(out, stratum.pooled_weight);
    out << ", \"full_count\": " << stratum.full_count
        << ", \"airgap_count\": " << stratum.airgap_count
        << ", \"full_mean_npe\": ";
    WriteNumber(out, stratum.full_mean_npe);
    out << ", \"airgap_mean_npe\": ";
    WriteNumber(out, stratum.airgap_mean_npe);
    out << ", \"full_sample_variance_npe\": ";
    WriteNumber(out, stratum.full_sample_variance_npe);
    out << ", \"airgap_sample_variance_npe\": ";
    WriteNumber(out, stratum.airgap_sample_variance_npe);
    out << "}";
    if (i + 1 < standardization.strata.size()) out << ',';
    out << '\n';
  }
  out << pad << "  ]\n";
  out << pad << "}";
}

void WriteKSJson(std::ostream &out, const KSResult &ks, int indent) {
  const std::string pad(static_cast<std::size_t>(indent), ' ');
  out << "{\n";
  out << pad << "  \"D\": "; WriteNumber(out, ks.d); out << ",\n";
  out << pad << "  \"p_value_asymptotic\": "; WriteNumber(out, ks.p); out << ",\n";
  out << pad << "  \"D_numerator\": " << ks.d_numerator << ",\n";
  out << pad << "  \"D_denominator\": " << ks.denominator << ",\n";
  out << pad << "  \"effective_n\": "; WriteNumber(out, ks.effective_n); out << ",\n";
  out << pad << "  \"finite_n_corrected_lambda\": "; WriteNumber(out, ks.corrected_lambda); out << ",\n";
  out << pad << "  \"method\": \"raw two-sample EDF D; two-sided asymptotic Kolmogorov p-value with finite-N correction\"\n";
  out << pad << "}";
}

void WriteJson(const std::string &path, const Sample &full, const Sample &airgap,
               const Stats &full_npe, const Stats &airgap_npe,
               const Stats &full_energy, const Stats &airgap_energy,
               const Comparison &npe_comparison, const Comparison &energy_comparison,
               const EnergyStandardization &energy_standardization,
               const KSResult &npe_ks, const KSResult &energy_ks) {
  std::ofstream out(path);
  if (!out) throw std::runtime_error("Cannot create JSON output: " + path);
  out << "{\n";
  out << "  \"schema_version\": 4,\n";
  out << "  \"comparison_direction\": \"2 L underfill minus/over full; legacy airgap field names retained\",\n";
  out << "  \"units\": {\"npe\": \"photoelectrons\", \"kinetic_energy\": \"MeV\", \"vertex\": \"mm\"},\n";
  out << "  \"quantile_method\": \"linear interpolation at p*(N-1) (Hyndman-Fan type 7)\",\n";
  out << "  \"ci_method\": \"independent-sample normal 95% CI; first-order delta method for ratios\",\n";
  out << "  \"geometry_configuration\": {\n";
  out << "    \"underfill_volume_L\": ";
  WriteNumber(out, kUnderfillVolumeMm3 / 1.0e6); out << ",\n";
  out << "    \"headspace_height_mm\": ";
  WriteNumber(out, kHeadspaceHeightMm); out << ",\n";
  out << "    \"liquid_surface_global_z_mm\": ";
  WriteNumber(out, kMainUnderfillTopZmm); out << ",\n";
  out << "    \"port_crown_global_z_mm\": ";
  WriteNumber(out, kPortCenterZmm + kPortRadiusMm); out << ",\n";
  out << "    \"port_submergence_margin_mm\": ";
  WriteNumber(out, kMainUnderfillTopZmm -
                   (kPortCenterZmm + kPortRadiusMm)); out << ",\n";
  out << "    \"free_surface_assumption\": \"horizontal planar surface in a level detector\"\n";
  out << "  },\n";
  out << "  \"validation\": {\n";
  out << "    \"required_pdg\": " << kPositronPdg << ",\n";
  out << "    \"required_particles_per_event\": 1,\n";
  out << "    \"bounds_tolerance_mm\": " << kBoundsToleranceMm << ",\n";
  out << "    \"target_membership\": \"main box union two axial cylindrical ports\",\n";
  out << "    \"main_x_bounds_mm\": [" << -kMainHalfLengthXmm << ", "
      << kMainHalfLengthXmm << "],\n";
  out << "    \"main_y_bounds_mm\": [" << -kMainHalfLengthYmm << ", "
      << kMainHalfLengthYmm << "],\n";
  out << "    \"main_bottom_z_mm\": " << kMainBottomZmm << ",\n";
  out << "    \"port_abs_x_bounds_mm\": [" << kPortInnerAbsXmm << ", "
      << kPortOuterAbsXmm << "],\n";
  out << "    \"port_radius_mm\": " << kPortRadiusMm << ",\n";
  out << "    \"port_center_z_mm\": " << kPortCenterZmm << ",\n";
  out << "    \"full_required_bounds_mm\": "; WriteBoundsJson(out, full.required); out << ",\n";
  out << "    \"airgap_required_bounds_mm\": "; WriteBoundsJson(out, airgap.required); out << "\n";
  out << "  },\n";
  out << "  \"samples\": {\n";
  out << "    \"full\": {\n";
  out << "      \"path\": \"" << JsonEscape(full.path) << "\",\n";
  out << "      \"observed_vertex_bounds_mm\": "; WriteBoundsJson(out, full.observed); out << ",\n";
  out << "      \"vertex_membership\": "; WriteMembershipJson(out, full, 6); out << ",\n";
  out << "      \"npe\": "; WriteStatsJson(out, full_npe, 6); out << ",\n";
  out << "      \"kinetic_energy_MeV\": "; WriteStatsJson(out, full_energy, 6); out << "\n";
  out << "    },\n";
  out << "    \"airgap\": {\n";
  out << "      \"path\": \"" << JsonEscape(airgap.path) << "\",\n";
  out << "      \"observed_vertex_bounds_mm\": "; WriteBoundsJson(out, airgap.observed); out << ",\n";
  out << "      \"vertex_membership\": "; WriteMembershipJson(out, airgap, 6); out << ",\n";
  out << "      \"npe\": "; WriteStatsJson(out, airgap_npe, 6); out << ",\n";
  out << "      \"kinetic_energy_MeV\": "; WriteStatsJson(out, airgap_energy, 6); out << "\n";
  out << "    }\n";
  out << "  },\n";
  out << "  \"comparison\": {\n";
  out << "    \"npe\": "; WriteComparisonJson(out, npe_comparison, 4); out << ",\n";
  out << "    \"kinetic_energy_MeV\": "; WriteComparisonJson(out, energy_comparison, 4); out << ",\n";
  out << "    \"energy_standardized_npe\": ";
  WriteEnergyStandardizationJson(out, energy_standardization, 4); out << ",\n";
  out << "    \"modeled_gdls_volume_full_L\": "; WriteNumber(out, kFullVolumeLitres); out << ",\n";
  out << "    \"modeled_gdls_volume_airgap_L\": "; WriteNumber(out, kUnderfillVolumeLitres); out << ",\n";
  out << "    \"modeled_gdls_volume_ratio_airgap_over_full\": "; WriteNumber(out, kTargetVolumeRatio); out << ",\n";
  out << "    \"mass_weighted_npe_exposure_ratio_airgap_over_full\": ";
  WriteNumber(out, npe_comparison.ratio * kTargetVolumeRatio); out << ",\n";
  out << "    \"mass_weighted_npe_exposure_ratio_ci95_delta\": [";
  WriteNumber(out, npe_comparison.ratio_ci95_delta.low * kTargetVolumeRatio); out << ", ";
  WriteNumber(out, npe_comparison.ratio_ci95_delta.high * kTargetVolumeRatio); out << "],\n";
  out << "    \"mass_weighted_npe_exposure_percent_change\": ";
  WriteNumber(out, 100.0 * (npe_comparison.ratio * kTargetVolumeRatio - 1.0)); out << ",\n";
  out << "    \"mass_weighted_npe_exposure_percent_change_ci95_delta\": [";
  WriteNumber(out, 100.0 * (npe_comparison.ratio_ci95_delta.low * kTargetVolumeRatio - 1.0)); out << ", ";
  WriteNumber(out, 100.0 * (npe_comparison.ratio_ci95_delta.high * kTargetVolumeRatio - 1.0)); out << "],\n";
  out << "    \"ks_npe\": "; WriteKSJson(out, npe_ks, 4); out << ",\n";
  out << "    \"ks_kinetic_energy\": "; WriteKSJson(out, energy_ks, 4); out << "\n";
  out << "  }\n";
  out << "}\n";
  out.close();
  if (!out) throw std::runtime_error("Failed while writing JSON output: " + path);
}

void WriteTsv(const std::string &path, const Sample &full, const Sample &airgap,
              const Stats &full_npe, const Stats &airgap_npe,
              const Stats &full_energy, const Stats &airgap_energy,
              const Comparison &npe_comparison, const Comparison &energy_comparison,
              const EnergyStandardization &energy_standardization,
              const KSResult &npe_ks, const KSResult &energy_ks) {
  std::ofstream out(path);
  if (!out) throw std::runtime_error("Cannot create TSV output: " + path);
  out << "section\tvariable\tmetric\tfull\tairgap\tcomparison_value\n";
  out << "geometry\tunderfill\tremoved_volume_L\t\t\t"
      << TsvNumber(kUnderfillVolumeMm3 / 1.0e6) << '\n';
  out << "geometry\tunderfill\theadspace_height_mm\t\t\t"
      << TsvNumber(kHeadspaceHeightMm) << '\n';
  out << "geometry\tunderfill\tliquid_surface_global_z_mm\t\t\t"
      << TsvNumber(kMainUnderfillTopZmm) << '\n';
  out << "geometry\tunderfill\tport_submergence_margin_mm\t\t\t"
      << TsvNumber(kMainUnderfillTopZmm -
                   (kPortCenterZmm + kPortRadiusMm)) << '\n';
  auto sample_rows = [&out](const std::string &variable, const Stats &a, const Stats &b) {
    out << "sample\t" << variable << "\tn\t" << a.n << '\t' << b.n << "\t\n";
    out << "sample\t" << variable << "\tsum\t" << TsvNumber(a.sum) << '\t' << TsvNumber(b.sum) << "\t\n";
    out << "sample\t" << variable << "\tmean\t" << TsvNumber(a.mean) << '\t' << TsvNumber(b.mean) << "\t\n";
    out << "sample\t" << variable << "\tsample_sd\t" << TsvNumber(a.sample_sd) << '\t' << TsvNumber(b.sample_sd) << "\t\n";
    out << "sample\t" << variable << "\tsem\t" << TsvNumber(a.sem) << '\t' << TsvNumber(b.sem) << "\t\n";
    out << "sample\t" << variable << "\tmedian\t" << TsvNumber(a.median) << '\t' << TsvNumber(b.median) << "\t\n";
    out << "sample\t" << variable << "\tp10\t" << TsvNumber(a.p10) << '\t' << TsvNumber(b.p10) << "\t\n";
    out << "sample\t" << variable << "\tp90\t" << TsvNumber(a.p90) << '\t' << TsvNumber(b.p90) << "\t\n";
    out << "sample\t" << variable << "\tzero_fraction\t" << TsvNumber(a.zero_fraction) << '\t' << TsvNumber(b.zero_fraction) << "\t\n";
  };
  auto mean_comparison_rows = [&out](const std::string &variable,
                                     const Comparison &value) {
    out << "comparison\t" << variable << "\tmean_difference_airgap_minus_full\t\t\t" << TsvNumber(value.difference) << '\n';
    out << "comparison\t" << variable << "\tmean_difference_ci95_low\t\t\t" << TsvNumber(value.difference_ci95.low) << '\n';
    out << "comparison\t" << variable << "\tmean_difference_ci95_high\t\t\t" << TsvNumber(value.difference_ci95.high) << '\n';
    out << "comparison\t" << variable << "\tmean_ratio_airgap_over_full\t\t\t" << TsvNumber(value.ratio) << '\n';
    out << "comparison\t" << variable << "\tmean_ratio_se_delta\t\t\t" << TsvNumber(value.ratio_se_delta) << '\n';
    out << "comparison\t" << variable << "\tmean_ratio_ci95_delta_low\t\t\t" << TsvNumber(value.ratio_ci95_delta.low) << '\n';
    out << "comparison\t" << variable << "\tmean_ratio_ci95_delta_high\t\t\t" << TsvNumber(value.ratio_ci95_delta.high) << '\n';
    out << "comparison\t" << variable << "\tmean_percent_change_airgap_vs_full\t\t\t" << TsvNumber(100.0 * (value.ratio - 1.0)) << '\n';
    out << "comparison\t" << variable << "\tmean_percent_change_ci95_delta_low\t\t\t" << TsvNumber(100.0 * (value.ratio_ci95_delta.low - 1.0)) << '\n';
    out << "comparison\t" << variable << "\tmean_percent_change_ci95_delta_high\t\t\t" << TsvNumber(100.0 * (value.ratio_ci95_delta.high - 1.0)) << '\n';
  };
  auto comparison_rows = [&out, &mean_comparison_rows](
                             const std::string &variable,
                             const Comparison &value, const KSResult &ks) {
    mean_comparison_rows(variable, value);
    out << "comparison\t" << variable << "\tks_D\t\t\t" << TsvNumber(ks.d) << '\n';
    out << "comparison\t" << variable << "\tks_asymptotic_p_value\t\t\t" << TsvNumber(ks.p) << '\n';
  };
  sample_rows("npe", full_npe, airgap_npe);
  sample_rows("kinetic_energy_MeV", full_energy, airgap_energy);
  out << "sample\tvertex_membership\tmain_event_count\t"
      << full.main_event_count << '\t' << airgap.main_event_count << "\t\n";
  out << "sample\tvertex_membership\tport_plus_event_count\t"
      << full.port_plus_event_count << '\t' << airgap.port_plus_event_count
      << "\t\n";
  out << "sample\tvertex_membership\tport_minus_event_count\t"
      << full.port_minus_event_count << '\t' << airgap.port_minus_event_count
      << "\t\n";
  out << "sample\tvertex_membership\tport_pair_event_count\t"
      << PortEventCount(full) << '\t' << PortEventCount(airgap) << "\t\n";
  out << "sample\tvertex_membership\tobserved_main_fraction\t"
      << TsvNumber(EventFraction(full.main_event_count, full)) << '\t'
      << TsvNumber(EventFraction(airgap.main_event_count, airgap)) << "\t\n";
  out << "sample\tvertex_membership\tobserved_port_plus_fraction\t"
      << TsvNumber(EventFraction(full.port_plus_event_count, full)) << '\t'
      << TsvNumber(EventFraction(airgap.port_plus_event_count, airgap)) << "\t\n";
  out << "sample\tvertex_membership\tobserved_port_minus_fraction\t"
      << TsvNumber(EventFraction(full.port_minus_event_count, full)) << '\t'
      << TsvNumber(EventFraction(airgap.port_minus_event_count, airgap)) << "\t\n";
  out << "sample\tvertex_membership\tobserved_port_pair_fraction\t"
      << TsvNumber(EventFraction(PortEventCount(full), full)) << '\t'
      << TsvNumber(EventFraction(PortEventCount(airgap), airgap)) << "\t\n";
  out << "sample\tvertex_membership\texpected_main_volume_fraction\t"
      << TsvNumber(ExpectedMainVolumeFraction(full)) << '\t'
      << TsvNumber(ExpectedMainVolumeFraction(airgap)) << "\t\n";
  out << "sample\tvertex_membership\texpected_port_plus_volume_fraction\t"
      << TsvNumber(ExpectedSinglePortVolumeFraction(full)) << '\t'
      << TsvNumber(ExpectedSinglePortVolumeFraction(airgap)) << "\t\n";
  out << "sample\tvertex_membership\texpected_port_minus_volume_fraction\t"
      << TsvNumber(ExpectedSinglePortVolumeFraction(full)) << '\t'
      << TsvNumber(ExpectedSinglePortVolumeFraction(airgap)) << "\t\n";
  out << "sample\tvertex_membership\texpected_port_pair_volume_fraction\t"
      << TsvNumber(ExpectedPortPairVolumeFraction(full)) << '\t'
      << TsvNumber(ExpectedPortPairVolumeFraction(airgap)) << "\t\n";
  comparison_rows("npe", npe_comparison, npe_ks);
  comparison_rows("kinetic_energy_MeV", energy_comparison, energy_ks);
  out << "standardization\tenergy_standardized_npe\tavailable\t\t\t"
      << (energy_standardization.available ? "true" : "false") << '\n';
  out << "standardization\tenergy_standardized_npe\tmethod\t\t\t"
      << "pooled-reference 40-quantile-bin direct standardization\n";
  out << "standardization\tenergy_standardized_npe\tedge_definition\t\t\t"
      << "sorted_pooled_energy[floor(boundary*N/40)]; upper_bound assignment\n";
  out << "standardization\tenergy_standardized_npe\tunavailable_reason\t\t\t"
      << (energy_standardization.available
              ? "NA"
              : energy_standardization.unavailable_reason)
      << '\n';
  out << "standardization\tenergy_standardized_npe\tstandardized_mean\t"
      << TsvNumber(energy_standardization.full.mean_npe) << '\t'
      << TsvNumber(energy_standardization.airgap.mean_npe) << "\t\n";
  out << "standardization\tenergy_standardized_npe\tvariance_of_mean\t"
      << TsvNumber(energy_standardization.full.variance_of_mean) << '\t'
      << TsvNumber(energy_standardization.airgap.variance_of_mean) << "\t\n";
  out << "standardization\tenergy_standardized_npe\tsem\t"
      << TsvNumber(energy_standardization.full.sem) << '\t'
      << TsvNumber(energy_standardization.airgap.sem) << "\t\n";
  mean_comparison_rows("energy_standardized_npe",
                       energy_standardization.comparison);
  for (const EnergyStratum &stratum : energy_standardization.strata) {
    std::ostringstream variable;
    variable << "energy_bin_" << std::setw(2) << std::setfill('0')
             << stratum.index;
    out << "standardization_bin\t" << variable.str()
        << "\tenergy_edges_MeV\t\t\t"
        << TsvNumber(stratum.lower_edge_MeV) << ','
        << TsvNumber(stratum.upper_edge_MeV) << '\n';
    out << "standardization_bin\t" << variable.str()
        << "\tevent_count\t" << stratum.full_count << '\t'
        << stratum.airgap_count << '\t' << stratum.pooled_count << '\n';
    out << "standardization_bin\t" << variable.str()
        << "\tpooled_weight\t\t\t"
        << TsvNumber(stratum.pooled_weight) << '\n';
    out << "standardization_bin\t" << variable.str()
        << "\tmean_npe\t" << TsvNumber(stratum.full_mean_npe) << '\t'
        << TsvNumber(stratum.airgap_mean_npe) << "\t\n";
    out << "standardization_bin\t" << variable.str()
        << "\tsample_variance_npe\t"
        << TsvNumber(stratum.full_sample_variance_npe) << '\t'
        << TsvNumber(stratum.airgap_sample_variance_npe) << "\t\n";
  }
  out << "exposure\tnpe\tmodeled_gdls_volume_full_L\t\t\t"
      << TsvNumber(kFullVolumeLitres) << '\n';
  out << "exposure\tnpe\tmodeled_gdls_volume_airgap_L\t\t\t"
      << TsvNumber(kUnderfillVolumeLitres) << '\n';
  out << "exposure\tnpe\tmodeled_gdls_volume_ratio_airgap_over_full\t\t\t"
      << TsvNumber(kTargetVolumeRatio) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_ratio_airgap_over_full\t\t\t"
      << TsvNumber(npe_comparison.ratio * kTargetVolumeRatio) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_ratio_ci95_delta_low\t\t\t"
      << TsvNumber(npe_comparison.ratio_ci95_delta.low * kTargetVolumeRatio) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_ratio_ci95_delta_high\t\t\t"
      << TsvNumber(npe_comparison.ratio_ci95_delta.high * kTargetVolumeRatio) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_percent_change\t\t\t"
      << TsvNumber(100.0 * (npe_comparison.ratio * kTargetVolumeRatio - 1.0)) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_percent_change_ci95_delta_low\t\t\t"
      << TsvNumber(100.0 * (npe_comparison.ratio_ci95_delta.low * kTargetVolumeRatio - 1.0)) << '\n';
  out << "exposure\tnpe\tmass_weighted_npe_exposure_percent_change_ci95_delta_high\t\t\t"
      << TsvNumber(100.0 * (npe_comparison.ratio_ci95_delta.high * kTargetVolumeRatio - 1.0)) << '\n';
  out.close();
  if (!out) throw std::runtime_error("Failed while writing TSV output: " + path);
}

std::pair<double, double> PaddedRange(const std::vector<double> &first,
                                      const std::vector<double> &second,
                                      double minimum_padding) {
  const auto first_limits = std::minmax_element(first.begin(), first.end());
  const auto second_limits = std::minmax_element(second.begin(), second.end());
  double low = std::min(*first_limits.first, *second_limits.first);
  double high = std::max(*first_limits.second, *second_limits.second);
  const double padding = std::max(minimum_padding, 0.025 * (high - low));
  if (high == low) {
    low -= minimum_padding;
    high += minimum_padding;
  } else {
    low -= padding;
    high += padding;
  }
  return {low, high};
}

void EnsureParentDirectory(const std::string &prefix) {
  TString directory = gSystem->DirName(prefix.c_str());
  if (directory.IsNull() || directory == ".") return;
  if (gSystem->AccessPathName(directory.Data())) {
    if (gSystem->mkdir(directory.Data(), true) != 0 ||
        gSystem->AccessPathName(directory.Data())) {
      throw std::runtime_error("Cannot create output directory: " + std::string(directory.Data()));
    }
  }
}

void RequireNonemptyFile(const std::string &path) {
  Long_t id = 0;
  Long_t size = 0;
  Long_t flags = 0;
  Long_t mtime = 0;
  if (gSystem->GetPathInfo(path.c_str(), &id, &size, &flags, &mtime) != 0 || size <= 0) {
    throw std::runtime_error("Output file is missing or empty: " + path);
  }
}

void WriteRootAndPlots(const std::string &root_path, const std::string &png_path,
                       const std::string &pdf_path, const Sample &full,
                       const Sample &airgap, const Stats &full_npe,
                       const Stats &airgap_npe, const Comparison &npe_comparison,
                       const EnergyStandardization &energy_standardization,
                       const KSResult &npe_ks, const KSResult &energy_ks) {
  const auto npe_limits = PaddedRange(full.npe, airgap.npe, 0.5);
  const auto energy_limits = PaddedRange(full.energy, airgap.energy, 0.01);
  const double npe_span = npe_limits.second - npe_limits.first;
  const int npe_bins = std::max(40, std::min(400, static_cast<int>(std::ceil(npe_span))));
  constexpr int energy_bins = 160;

  TH1D h_npe_full("hNPEFull", "Total NPE;Total MC NPE;Events", npe_bins,
                  npe_limits.first, npe_limits.second);
  TH1D h_npe_airgap("hNPEAirGap", "Total NPE;Total MC NPE;Events", npe_bins,
                    npe_limits.first, npe_limits.second);
  TH1D h_energy_full("hEnergyFull", "Generated positron energy;Kinetic energy [MeV];Events",
                     energy_bins, energy_limits.first, energy_limits.second);
  TH1D h_energy_airgap("hEnergyAirGap", "Generated positron energy;Kinetic energy [MeV];Events",
                       energy_bins, energy_limits.first, energy_limits.second);
  TProfile p_npe_energy_full("pNPEvsEnergyFull",
                             "Full: NPE response;Kinetic energy [MeV];Mean total MC NPE",
                             80, energy_limits.first, energy_limits.second);
  TProfile p_npe_energy_airgap("pNPEvsEnergyAirGap",
                               "2 L underfill: NPE response;Kinetic energy [MeV];Mean total MC NPE",
                               80, energy_limits.first, energy_limits.second);
  TProfile p_npe_z_full("pNPEvsZFull", "Full: vertical response;z [mm];Mean total MC NPE",
                        34, -85.0, 85.0);
  TProfile p_npe_z_airgap("pNPEvsZAirGap", "2 L underfill: vertical response;z [mm];Mean total MC NPE",
                          32, kMainBottomZmm, kMainUnderfillTopZmm);
  TH1D h_standardization_weights(
      "hEnergyStandardizationPooledWeights",
      "Pooled-reference energy weights;Energy-quantile stratum;Pooled weight",
      static_cast<int>(kEnergyStandardizationBins), 0.0,
      static_cast<double>(kEnergyStandardizationBins));
  TH1D h_standardization_full_means(
      "hEnergyStandardizationMeanNPEFull",
      "Full per-stratum NPE means;Energy-quantile stratum;Mean total MC NPE",
      static_cast<int>(kEnergyStandardizationBins), 0.0,
      static_cast<double>(kEnergyStandardizationBins));
  TH1D h_standardization_airgap_means(
      "hEnergyStandardizationMeanNPEAirGap",
      "Air-gap per-stratum NPE means;Energy-quantile stratum;Mean total MC NPE",
      static_cast<int>(kEnergyStandardizationBins), 0.0,
      static_cast<double>(kEnergyStandardizationBins));
  TH1D h_standardization_full_counts(
      "hEnergyStandardizationCountsFull",
      "Full per-stratum event counts;Energy-quantile stratum;Events",
      static_cast<int>(kEnergyStandardizationBins), 0.0,
      static_cast<double>(kEnergyStandardizationBins));
  TH1D h_standardization_airgap_counts(
      "hEnergyStandardizationCountsAirGap",
      "Air-gap per-stratum event counts;Energy-quantile stratum;Events",
      static_cast<int>(kEnergyStandardizationBins), 0.0,
      static_cast<double>(kEnergyStandardizationBins));
  h_npe_full.SetDirectory(nullptr);
  h_npe_airgap.SetDirectory(nullptr);
  h_energy_full.SetDirectory(nullptr);
  h_energy_airgap.SetDirectory(nullptr);
  p_npe_energy_full.SetDirectory(nullptr);
  p_npe_energy_airgap.SetDirectory(nullptr);
  p_npe_z_full.SetDirectory(nullptr);
  p_npe_z_airgap.SetDirectory(nullptr);
  h_standardization_weights.SetDirectory(nullptr);
  h_standardization_full_means.SetDirectory(nullptr);
  h_standardization_airgap_means.SetDirectory(nullptr);
  h_standardization_full_counts.SetDirectory(nullptr);
  h_standardization_airgap_counts.SetDirectory(nullptr);

  for (std::size_t i = 0; i < full.npe.size(); ++i) {
    h_npe_full.Fill(full.npe[i]);
    h_energy_full.Fill(full.energy[i]);
    p_npe_energy_full.Fill(full.energy[i], full.npe[i]);
    p_npe_z_full.Fill(full.z[i], full.npe[i]);
  }
  for (std::size_t i = 0; i < airgap.npe.size(); ++i) {
    h_npe_airgap.Fill(airgap.npe[i]);
    h_energy_airgap.Fill(airgap.energy[i]);
    p_npe_energy_airgap.Fill(airgap.energy[i], airgap.npe[i]);
    p_npe_z_airgap.Fill(airgap.z[i], airgap.npe[i]);
  }
  for (const EnergyStratum &stratum : energy_standardization.strata) {
    const int bin = static_cast<int>(stratum.index + 1);
    h_standardization_weights.SetBinContent(bin, stratum.pooled_weight);
    h_standardization_full_counts.SetBinContent(
        bin, static_cast<double>(stratum.full_count));
    h_standardization_airgap_counts.SetBinContent(
        bin, static_cast<double>(stratum.airgap_count));
    if (std::isfinite(stratum.full_mean_npe)) {
      h_standardization_full_means.SetBinContent(bin, stratum.full_mean_npe);
    }
    if (std::isfinite(stratum.airgap_mean_npe)) {
      h_standardization_airgap_means.SetBinContent(bin,
                                                   stratum.airgap_mean_npe);
    }
  }

  TFile output(root_path.c_str(), "RECREATE");
  if (output.IsZombie()) throw std::runtime_error("Cannot create ROOT output: " + root_path);
  output.cd();
  if (h_npe_full.Write() <= 0 || h_npe_airgap.Write() <= 0 ||
      h_energy_full.Write() <= 0 || h_energy_airgap.Write() <= 0 ||
      p_npe_energy_full.Write() <= 0 || p_npe_energy_airgap.Write() <= 0 ||
      p_npe_z_full.Write() <= 0 || p_npe_z_airgap.Write() <= 0 ||
      h_standardization_weights.Write() <= 0 ||
      h_standardization_full_means.Write() <= 0 ||
      h_standardization_airgap_means.Write() <= 0 ||
      h_standardization_full_counts.Write() <= 0 ||
      h_standardization_airgap_counts.Write() <= 0 ||
      TParameter<Long64_t>("events_full", static_cast<Long64_t>(full.npe.size())).Write() <= 0 ||
      TParameter<Long64_t>("events_airgap", static_cast<Long64_t>(airgap.npe.size())).Write() <= 0 ||
      TParameter<Long64_t>("main_vertex_events_full",
                           static_cast<Long64_t>(full.main_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("main_vertex_events_airgap",
                           static_cast<Long64_t>(airgap.main_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("port_plus_vertex_events_full",
                           static_cast<Long64_t>(full.port_plus_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("port_plus_vertex_events_airgap",
                           static_cast<Long64_t>(airgap.port_plus_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("port_minus_vertex_events_full",
                           static_cast<Long64_t>(full.port_minus_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("port_minus_vertex_events_airgap",
                           static_cast<Long64_t>(airgap.port_minus_event_count)).Write() <= 0 ||
      TParameter<Long64_t>("port_pair_vertex_events_full",
                           static_cast<Long64_t>(PortEventCount(full))).Write() <= 0 ||
      TParameter<Long64_t>("port_pair_vertex_events_airgap",
                           static_cast<Long64_t>(PortEventCount(airgap))).Write() <= 0 ||
      TParameter<double>("observed_port_pair_fraction_full",
                         EventFraction(PortEventCount(full), full)).Write() <= 0 ||
      TParameter<double>("observed_port_pair_fraction_airgap",
                         EventFraction(PortEventCount(airgap), airgap)).Write() <= 0 ||
      TParameter<double>("expected_port_pair_volume_fraction_full",
                         ExpectedPortPairVolumeFraction(full)).Write() <= 0 ||
      TParameter<double>("expected_port_pair_volume_fraction_airgap",
                         ExpectedPortPairVolumeFraction(airgap)).Write() <= 0 ||
      TParameter<double>("underfill_volume_L",
                         kUnderfillVolumeMm3 / 1.0e6).Write() <= 0 ||
      TParameter<double>("headspace_height_mm",
                         kHeadspaceHeightMm).Write() <= 0 ||
      TParameter<double>("liquid_surface_global_z_mm",
                         kMainUnderfillTopZmm).Write() <= 0 ||
      TParameter<double>("mean_npe_full", full_npe.mean).Write() <= 0 ||
      TParameter<double>("mean_npe_airgap", airgap_npe.mean).Write() <= 0 ||
      TParameter<double>("npe_mean_difference_airgap_minus_full", npe_comparison.difference).Write() <= 0 ||
      TParameter<double>("npe_mean_ratio_airgap_over_full", npe_comparison.ratio).Write() <= 0 ||
      TParameter<int>("energy_standardization_available",
                      energy_standardization.available ? 1 : 0).Write() <= 0 ||
      TParameter<int>("energy_standardization_bin_count",
                      static_cast<int>(kEnergyStandardizationBins)).Write() <= 0 ||
      TParameter<double>("energy_standardized_mean_npe_full",
                         energy_standardization.full.mean_npe).Write() <= 0 ||
      TParameter<double>("energy_standardized_mean_npe_airgap",
                         energy_standardization.airgap.mean_npe).Write() <= 0 ||
      TParameter<double>("energy_standardized_variance_of_mean_full",
                         energy_standardization.full.variance_of_mean).Write() <= 0 ||
      TParameter<double>("energy_standardized_variance_of_mean_airgap",
                         energy_standardization.airgap.variance_of_mean).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_difference_airgap_minus_full",
                         energy_standardization.comparison.difference).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_difference_ci95_low",
                         energy_standardization.comparison.difference_ci95.low).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_difference_ci95_high",
                         energy_standardization.comparison.difference_ci95.high).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_ratio_airgap_over_full",
                         energy_standardization.comparison.ratio).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_ratio_se_delta",
                         energy_standardization.comparison.ratio_se_delta).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_ratio_ci95_low",
                         energy_standardization.comparison.ratio_ci95_delta.low).Write() <= 0 ||
      TParameter<double>("energy_standardized_npe_ratio_ci95_high",
                         energy_standardization.comparison.ratio_ci95_delta.high).Write() <= 0 ||
      TParameter<double>("modeled_gdls_volume_ratio_airgap_over_full", kTargetVolumeRatio).Write() <= 0 ||
      TParameter<double>("mass_weighted_npe_exposure_ratio_airgap_over_full",
                         npe_comparison.ratio * kTargetVolumeRatio).Write() <= 0 ||
      TParameter<double>("ks_npe_D", npe_ks.d).Write() <= 0 ||
      TParameter<double>("ks_npe_asymptotic_p", npe_ks.p).Write() <= 0 ||
      TParameter<double>("ks_energy_D", energy_ks.d).Write() <= 0 ||
      TParameter<double>("ks_energy_asymptotic_p", energy_ks.p).Write() <= 0 ||
      TNamed("full_input_path", full.path.c_str()).Write() <= 0 ||
      TNamed("airgap_input_path", airgap.path.c_str()).Write() <= 0 ||
      TNamed("energy_standardization_method",
             "40 pooled energy quantile bins; edges sorted[floor(b*N/40)]; upper_bound assignment; pooled stratum weights")
              .Write() <= 0 ||
      TNamed("ks_method", "raw EDF D; two-sided asymptotic Kolmogorov p-value with finite-N correction").Write() <= 0) {
    output.Close();
    throw std::runtime_error("Failed to write one or more ROOT summary objects");
  }
  output.Close();

  TH1D npe_full_plot(h_npe_full);
  TH1D npe_airgap_plot(h_npe_airgap);
  TH1D energy_full_plot(h_energy_full);
  TH1D energy_airgap_plot(h_energy_airgap);
  npe_full_plot.SetName("hNPEFullPlot");
  npe_airgap_plot.SetName("hNPEAirGapPlot");
  energy_full_plot.SetName("hEnergyFullPlot");
  energy_airgap_plot.SetName("hEnergyAirGapPlot");
  if (npe_full_plot.Integral() > 0.0) npe_full_plot.Scale(1.0 / npe_full_plot.Integral());
  if (npe_airgap_plot.Integral() > 0.0) npe_airgap_plot.Scale(1.0 / npe_airgap_plot.Integral());
  if (energy_full_plot.Integral() > 0.0) energy_full_plot.Scale(1.0 / energy_full_plot.Integral());
  if (energy_airgap_plot.Integral() > 0.0) energy_airgap_plot.Scale(1.0 / energy_airgap_plot.Integral());

  constexpr Color_t full_color = kAzure + 2;
  constexpr Color_t airgap_color = kOrange + 7;
  auto style_histograms = [](TH1D &first, TH1D &second) {
    first.SetLineColor(full_color);
    first.SetLineWidth(3);
    second.SetLineColor(airgap_color);
    second.SetLineWidth(3);
    first.SetStats(false);
    second.SetStats(false);
  };
  style_histograms(npe_full_plot, npe_airgap_plot);
  style_histograms(energy_full_plot, energy_airgap_plot);
  p_npe_energy_full.SetLineColor(full_color);
  p_npe_energy_full.SetMarkerColor(full_color);
  p_npe_energy_full.SetMarkerStyle(20);
  p_npe_energy_airgap.SetLineColor(airgap_color);
  p_npe_energy_airgap.SetMarkerColor(airgap_color);
  p_npe_energy_airgap.SetMarkerStyle(24);

  gROOT->SetBatch(kTRUE);
  gStyle->SetOptStat(0);
  TCanvas canvas("cIBDFillComparison", "IBD fill comparison", 1500, 1050);
  canvas.Divide(2, 2, 0.008, 0.008);

  canvas.cd(1);
  gPad->SetGrid(0, 1);
  npe_full_plot.SetTitle("Total photoelectron response;Total MC NPE;Fraction of events / bin");
  const double npe_ymax = 1.15 * std::max(npe_full_plot.GetMaximum(), npe_airgap_plot.GetMaximum());
  npe_full_plot.SetMaximum(npe_ymax > 0.0 ? npe_ymax : 1.0);
  npe_full_plot.Draw("HIST");
  npe_airgap_plot.Draw("HIST SAME");
  TLegend npe_legend(0.55, 0.73, 0.88, 0.88);
  npe_legend.SetBorderSize(0);
  npe_legend.SetFillStyle(0);
  npe_legend.AddEntry(&npe_full_plot, "Full Gd-LS", "l");
  npe_legend.AddEntry(&npe_airgap_plot,
                      "2 L underfill (11.765 mm headspace)", "l");
  npe_legend.Draw();

  canvas.cd(2);
  gPad->SetGrid(0, 1);
  energy_full_plot.SetTitle("Generated positron spectrum;Kinetic energy [MeV];Fraction of events / bin");
  const double energy_ymax = 1.15 * std::max(energy_full_plot.GetMaximum(), energy_airgap_plot.GetMaximum());
  energy_full_plot.SetMaximum(energy_ymax > 0.0 ? energy_ymax : 1.0);
  energy_full_plot.Draw("HIST");
  energy_airgap_plot.Draw("HIST SAME");
  TLegend energy_legend(0.55, 0.73, 0.88, 0.88);
  energy_legend.SetBorderSize(0);
  energy_legend.SetFillStyle(0);
  energy_legend.AddEntry(&energy_full_plot, "Full Gd-LS", "l");
  energy_legend.AddEntry(&energy_airgap_plot,
                         "2 L underfill (11.765 mm headspace)", "l");
  energy_legend.Draw();

  canvas.cd(3);
  gPad->SetGrid();
  p_npe_energy_full.SetTitle("Energy response;Kinetic energy [MeV];Mean total MC NPE");
  p_npe_energy_full.Draw("E1");
  p_npe_energy_airgap.Draw("E1 SAME");
  TLegend profile_legend(0.55, 0.73, 0.88, 0.88);
  profile_legend.SetBorderSize(0);
  profile_legend.SetFillStyle(0);
  profile_legend.AddEntry(&p_npe_energy_full, "Full Gd-LS", "lep");
  profile_legend.AddEntry(&p_npe_energy_airgap,
                          "2 L underfill (11.765 mm headspace)", "lep");
  profile_legend.Draw();

  canvas.cd(4);
  gPad->SetMargin(0.08, 0.04, 0.08, 0.05);
  TPaveText summary(0.06, 0.08, 0.96, 0.94, "NDC");
  summary.SetFillColor(kWhite);
  summary.SetBorderSize(1);
  summary.SetTextAlign(12);
  summary.SetTextFont(42);
  summary.SetTextSize(0.036);
  summary.AddText("IBD positron fill comparison");
  summary.AddText(Form("Full: N = %zu, mean NPE = %.4g #pm %.3g (SEM)",
                       full.npe.size(), full_npe.mean, full_npe.sem));
  summary.AddText(Form("2 L underfill: N = %zu, mean NPE = %.4g #pm %.3g (SEM)",
                       airgap.npe.size(), airgap_npe.mean, airgap_npe.sem));
  summary.AddText(Form("#Delta mean (2 L underfill - full) = %.4g",
                       npe_comparison.difference));
  summary.AddText(Form("95%% CI(#Delta) = [%.4g, %.4g]",
                       npe_comparison.difference_ci95.low,
                       npe_comparison.difference_ci95.high));
  summary.AddText(Form("Mean ratio (2 L underfill/full) = %.6g",
                       npe_comparison.ratio));
  summary.AddText(Form("95%% delta CI(ratio) = [%.6g, %.6g]",
                       npe_comparison.ratio_ci95_delta.low,
                       npe_comparison.ratio_ci95_delta.high));
  if (energy_standardization.available) {
    summary.AddText(Form("Energy-standardized means: full %.5g, 2 L underfill %.5g",
                         energy_standardization.full.mean_npe,
                         energy_standardization.airgap.mean_npe));
    summary.AddText(Form("Std. ratio = %.6g, 95%% CI [%.6g, %.6g]",
                         energy_standardization.comparison.ratio,
                         energy_standardization.comparison.ratio_ci95_delta.low,
                         energy_standardization.comparison.ratio_ci95_delta.high));
  } else {
    summary.AddText("Energy-standardized estimate unavailable (sparse bins)");
  }
  summary.AddText(Form("Mass-weighted exposure ratio = %.6g #times %.8g = %.6g",
                       npe_comparison.ratio,
                       kTargetVolumeRatio,
                       npe_comparison.ratio * kTargetVolumeRatio));
  summary.AddText(Form("NPE KS (asymptotic): D = %.6g, p = %.6g", npe_ks.d, npe_ks.p));
  summary.AddText(Form("Energy KS (asymptotic): D = %.6g, p = %.6g", energy_ks.d, energy_ks.p));
  summary.Draw();

  canvas.SaveAs(png_path.c_str());
  canvas.SaveAs(pdf_path.c_str());
  RequireNonemptyFile(root_path);
  RequireNonemptyFile(png_path);
  RequireNonemptyFile(pdf_path);
}

void Run(const std::string &full_path, const std::string &airgap_path,
         const std::string &output_prefix) {
  if (full_path.empty() || airgap_path.empty() || output_prefix.empty()) {
    throw std::runtime_error("full ROOT path, 2 L-underfill ROOT path, and output prefix are required");
  }
  EnsureParentDirectory(output_prefix);
  const Bounds full_bounds{-kPortOuterAbsXmm, kPortOuterAbsXmm,
                           -kMainHalfLengthYmm, kMainHalfLengthYmm,
                           kMainBottomZmm, kMainFullTopZmm};
  const Bounds airgap_bounds{-kPortOuterAbsXmm, kPortOuterAbsXmm,
                             -kMainHalfLengthYmm, kMainHalfLengthYmm,
                             kMainBottomZmm, kMainUnderfillTopZmm};
  const Sample full = ReadSample("full", full_path, full_bounds,
                                 kMainFullTopZmm, kMainFullVolumeMm3);
  const Sample airgap = ReadSample("airgap", airgap_path, airgap_bounds,
                                   kMainUnderfillTopZmm,
                                   kMainUnderfillVolumeMm3);

  const Stats full_npe = CalculateStats(full.npe);
  const Stats airgap_npe = CalculateStats(airgap.npe);
  const Stats full_energy = CalculateStats(full.energy);
  const Stats airgap_energy = CalculateStats(airgap.energy);
  const Comparison npe_comparison = CompareMeans(full_npe, airgap_npe);
  const Comparison energy_comparison = CompareMeans(full_energy, airgap_energy);
  const EnergyStandardization energy_standardization =
      CalculateEnergyStandardization(full, airgap);
  const KSResult npe_ks = TwoSampleKS(full.npe, airgap.npe);
  const KSResult energy_ks = TwoSampleKS(full.energy, airgap.energy);

  const std::string json_path = output_prefix + ".json";
  const std::string tsv_path = output_prefix + ".tsv";
  const std::string root_path = output_prefix + ".root";
  const std::string png_path = output_prefix + ".png";
  const std::string pdf_path = output_prefix + ".pdf";
  WriteRootAndPlots(root_path, png_path, pdf_path, full, airgap, full_npe,
                    airgap_npe, npe_comparison, energy_standardization,
                    npe_ks, energy_ks);
  WriteJson(json_path, full, airgap, full_npe, airgap_npe, full_energy,
            airgap_energy, npe_comparison, energy_comparison,
            energy_standardization, npe_ks, energy_ks);
  WriteTsv(tsv_path, full, airgap, full_npe, airgap_npe,
           full_energy, airgap_energy,
           npe_comparison, energy_comparison, energy_standardization,
           npe_ks, energy_ks);
  RequireNonemptyFile(json_path);
  RequireNonemptyFile(tsv_path);

  std::cout << "Compared " << full.npe.size() << " full and " << airgap.npe.size()
            << " 2 L-underfill events\n"
            << "Mean total NPE: full=" << std::setprecision(10) << full_npe.mean
            << ", underfill=" << airgap_npe.mean
            << ", ratio=" << npe_comparison.ratio << '\n'
            << "Port vertices: full=" << PortEventCount(full) << "/"
            << full.npe.size() << " (expected fraction "
            << ExpectedPortPairVolumeFraction(full) << "), underfill="
            << PortEventCount(airgap) << "/" << airgap.npe.size()
            << " (expected fraction "
            << ExpectedPortPairVolumeFraction(airgap) << ")\n"
            << "Energy-standardized NPE ratio: ";
  if (energy_standardization.available) {
    std::cout << energy_standardization.comparison.ratio << " (95% CI "
              << energy_standardization.comparison.ratio_ci95_delta.low
              << ".."
              << energy_standardization.comparison.ratio_ci95_delta.high
              << ")\n";
  } else {
    std::cout << "unavailable: "
              << energy_standardization.unavailable_reason << '\n';
  }
  std::cout
            << "Mass-weighted exposure ratio (modeled Gd-LS volume): "
            << npe_comparison.ratio * kTargetVolumeRatio << '\n'
            << "Wrote " << output_prefix << ".{json,tsv,root,png,pdf}" << std::endl;
}

}  // namespace md_ibd_fill_comparison

void compare_npe(const char *full_root_path, const char *airgap_root_path,
                 const char *output_prefix) {
  try {
    md_ibd_fill_comparison::Run(full_root_path ? full_root_path : "",
                                airgap_root_path ? airgap_root_path : "",
                                output_prefix ? output_prefix : "");
  } catch (const std::exception &error) {
    std::cerr << "compare_npe: ERROR: " << error.what() << std::endl;
    gSystem->Exit(1);
  }
}
