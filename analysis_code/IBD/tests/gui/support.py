"""250k distinct synthetic IDs; only requested CandidatePair objects are hydrated.

This is an S05 table stress input, not a physics fixture or an AnalysisResult.
The index intentionally exists outside the GUI model, like an indexed row store.
"""

import hashlib
import json

from ibd_analysis.contracts import CandidatePair, SourceEventRef, segment_id


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


class SyntheticRows:
    def __init__(self, template: CandidatePair, count=250_003):
        self.template = template
        self.count = count
        self.sha = hashlib.sha256(b"S05 unique synthetic candidate table benchmark").hexdigest()
        self.first_entry = 2**53 + 101
        self.segment = segment_id(
            self.sha, "phys_tree", 2, self.first_entry, self.first_entry + 2 * count
        )
        self.ids = tuple(self._pair_id(i) for i in range(count))
        self.index = {pair_id: i for i, pair_id in enumerate(self.ids)}
        assert len(self.index) == count
        self.requests = []
        self.hydrated = 0

    def _source_id(self, entry):
        return "event:v1:" + digest(["source-event", 1, self.sha, "phys_tree", 2, entry])

    def _pair_id(self, row):
        entry = self.first_entry + 2 * row
        return "pair:v1:" + digest(
            ["ordered-pair", 1, self._source_id(entry), self._source_id(entry + 1)]
        )

    def row_count(self):
        return self.count

    def find_row(self, pair_id):
        return self.index.get(pair_id)

    def get_rows(self, offset, limit):
        assert 0 <= offset < self.count
        assert 0 < limit <= 128, "GUI must not scan the full row store"
        self.requests.append((offset, limit))
        self.hydrated += limit
        result = []
        for row in range(offset, min(offset + limit, self.count)):
            entry = self.first_entry + 2 * row
            prompt = SourceEventRef.create(self.sha, 2, entry)
            delayed = SourceEventRef.create(self.sha, 2, entry + 1)
            result.append(
                self.template.validated_replace(
                    pair_id=self.ids[row],
                    segment_id=self.segment,
                    prompt=prompt,
                    delayed=delayed,
                    prompt_local_ns=row * 1_000_000,
                    delayed_local_ns=row * 1_000_000 + 80_000,
                    dt_ns=80_000,
                )
            )
        return result
