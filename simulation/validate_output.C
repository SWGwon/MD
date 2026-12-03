#include <TFile.h>
#include <TObjArray.h>
#include <TObject.h>
#include <TSystem.h>
#include <TTree.h>

#include <cerrno>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

namespace {

std::string json_escape(const std::string &value) {
  std::string escaped;
  escaped.reserve(value.size());
  constexpr char hex[] = "0123456789abcdef";
  for (const unsigned char c : value) {
    switch (c) {
      case '"':
        escaped += "\\\"";
        break;
      case '\\':
        escaped += "\\\\";
        break;
      case '\b':
        escaped += "\\b";
        break;
      case '\f':
        escaped += "\\f";
        break;
      case '\n':
        escaped += "\\n";
        break;
      case '\r':
        escaped += "\\r";
        break;
      case '\t':
        escaped += "\\t";
        break;
      default:
        if (c < 0x20) {
          escaped += "\\u00";
          escaped += hex[(c >> 4) & 0x0f];
          escaped += hex[c & 0x0f];
        } else {
          escaped += static_cast<char>(c);
        }
    }
  }
  return escaped;
}

void write_nullable_integer(std::ostream &stream, Long64_t value) {
  if (value < 0) {
    stream << "null";
  } else {
    stream << value;
  }
}

}  // namespace

void validate_output() {
  const char *output_path = gSystem->Getenv("RATPAC_PARALLEL_OUTPUT");
  const char *expected_text = gSystem->Getenv("RATPAC_EXPECTED_EVENTS");
  const char *mode_text = gSystem->Getenv("RATPAC_VALIDATION_MODE");
  const char *json_path = gSystem->Getenv("RATPAC_VALIDATION_JSON");

  const std::string mode = mode_text ? mode_text : "";
  bool ok = true;
  std::string error;
  std::vector<std::string> warnings;
  Long64_t expected_events = -1;
  Long64_t root_keys = 0;
  Long64_t output_entries = -1;
  Long64_t meta_entries = -1;
  Long64_t processed_ds_events = -1;
  std::vector<std::string> output_branches;

  auto fail = [&](const std::string &message) {
    if (ok) error = message;
    ok = false;
    std::cerr << "validation error: " << message << std::endl;
  };

  if (!output_path || !*output_path) {
    fail("RATPAC_PARALLEL_OUTPUT is not set");
  }
  if (mode != "root" && mode != "outntuple") {
    fail("RATPAC_VALIDATION_MODE must be 'root' or 'outntuple'");
  }
  if (expected_text && *expected_text) {
    errno = 0;
    char *end = nullptr;
    const long long parsed = std::strtoll(expected_text, &end, 10);
    if (errno == ERANGE || end == expected_text || *end != '\0' || parsed < 0) {
      fail("RATPAC_EXPECTED_EVENTS must be a non-negative integer");
    } else {
      expected_events = static_cast<Long64_t>(parsed);
    }
  }

  TFile *file = nullptr;
  TTree *output_tree = nullptr;
  TTree *meta_tree = nullptr;
  if (ok) {
    file = TFile::Open(output_path, "READ");
    if (!file || file->IsZombie() || file->TestBit(TFile::kRecovered)) {
      fail("output is missing, corrupt, or recovered");
    }
  }
  if (ok) {
    root_keys = file->GetNkeys();
    if (root_keys <= 0) fail("ROOT file contains no keys");
  }

  if (ok && mode == "outntuple") {
    output_tree = dynamic_cast<TTree *>(file->Get("output"));
    meta_tree = dynamic_cast<TTree *>(file->Get("meta"));
    if (!output_tree) fail("tree 'output' is missing or has the wrong type");
    if (!meta_tree) fail("tree 'meta' is missing or has the wrong type");
  }

  if (output_tree) {
    output_entries = output_tree->GetEntries();
    TObjArray *branches = output_tree->GetListOfBranches();
    if (branches) {
      output_branches.reserve(branches->GetEntriesFast());
      for (int i = 0; i < branches->GetEntriesFast(); ++i) {
        TObject *branch = branches->At(i);
        if (branch) output_branches.emplace_back(branch->GetName());
      }
    }
  }

  if (ok && mode == "outntuple") {
    if (!output_tree->GetBranch("evid")) {
      fail("output branch is missing: evid");
    }
    if (!meta_tree->GetBranch("dsentries")) {
      fail("meta branch is missing: dsentries");
    }
  }

  Int_t dsentries = 0;
  if (ok && mode == "outntuple") {
    meta_entries = meta_tree->GetEntries();
    if (meta_entries < 1) {
      fail("meta tree is empty");
    } else if (meta_tree->SetBranchAddress("dsentries", &dsentries) < 0) {
      fail("meta branch type is incompatible: dsentries");
    }
  }

  if (ok && mode == "outntuple") {
    processed_ds_events = 0;
    for (Long64_t i = 0; i < meta_entries; ++i) {
      if (meta_tree->GetEntry(i) <= 0) {
        fail("cannot read meta entry " + std::to_string(i));
        break;
      }
      if (dsentries < 0) {
        fail("negative dsentries at meta entry " + std::to_string(i));
        break;
      }
      if (processed_ds_events >
          std::numeric_limits<Long64_t>::max() - dsentries) {
        fail("sum(meta.dsentries) exceeds the supported integer range");
        break;
      }
      processed_ds_events += dsentries;
    }
  }

  if (ok && mode == "outntuple" && expected_events >= 0 &&
      processed_ds_events != expected_events) {
    fail("sum(meta.dsentries) " + std::to_string(processed_ds_events) +
         " does not match requested events " +
         std::to_string(expected_events));
  }
  if (ok && mode == "outntuple" && output_entries == 0) {
    warnings.emplace_back(
        "output tree has zero entries; no triggered or retained subevents were written");
  }

  if (json_path && *json_path) {
    std::ofstream json(json_path);
    if (!json) {
      fail("cannot open RATPAC_VALIDATION_JSON for writing");
    } else {
      json << "{\n"
           << "  \"schema_version\": 2,\n"
           << "  \"ok\": " << (ok ? "true" : "false") << ",\n"
           << "  \"mode\": \"" << json_escape(mode) << "\",\n"
           << "  \"root_keys\": " << root_keys << ",\n"
           << "  \"output_entries\": ";
      write_nullable_integer(json, output_entries);
      json << ",\n"
           << "  \"output_branches\": [";
      for (std::size_t i = 0; i < output_branches.size(); ++i) {
        if (i != 0) json << ", ";
        json << '"' << json_escape(output_branches[i]) << '"';
      }
      json << "],\n"
           << "  \"meta_entries\": ";
      write_nullable_integer(json, meta_entries);
      json << ",\n"
           << "  \"processed_ds_events\": ";
      write_nullable_integer(json, processed_ds_events);
      json << ",\n"
           << "  \"expected_ds_events\": ";
      write_nullable_integer(json, expected_events);
      json << ",\n"
           << "  \"warnings\": [";
      for (std::size_t i = 0; i < warnings.size(); ++i) {
        if (i != 0) json << ", ";
        json << '"' << json_escape(warnings[i]) << '"';
      }
      json << "],\n"
           << "  \"error\": \"" << json_escape(error) << "\"\n"
           << "}\n";
      if (!json) fail("failed to write validation JSON");
    }
  }

  if (file) {
    file->Close();
    delete file;
  }

  if (ok) {
    std::cout << "Validated ROOT output in " << mode << " mode";
    if (mode == "outntuple") {
      std::cout << "; processed DS events = " << processed_ds_events
                << "; output entries = " << output_entries;
    }
    std::cout << std::endl;
    for (const std::string &warning : warnings) {
      std::cerr << "validation warning: " << warning << std::endl;
    }
  }

  gSystem->Exit(ok ? 0 : 1);
}
