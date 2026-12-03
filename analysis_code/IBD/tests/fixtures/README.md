# S00 synthetic fixtures

이 폴더의 자료는 **개발용 합성 예시**이며 실제 DAY4 측정이나 IBD 후보 결과가 아니다. 원본 데이터는 복사하지 않았다. 전체 JSON은 약 100 KiB다.

```bash
.venv/bin/python tests/fixtures/generate_s00.py
.venv/bin/python tests/fixtures/generate_s00.py --output /tmp/ibd-s00-fixture-check
.venv/bin/python -m pytest tests/fixtures/test_s00_contracts.py -q
```

`s00/part01.source.json`, `part02.source.json`은 scalar 시나리오와 정수 시간을 담은 작은 virtual tree 입력이다. ROOT 파일이 아니다. 생성기는 이 실제 bytes의 SHA256으로 source ID를 만들고 동등한 입력을 반복 생성하면 모든 JSON/ID/hash가 같다. fixture generator만 자기 출력 폴더에 파일을 쓴다. 새로운 검증용 ROOT/Parquet 파일은 pytest 임시 폴더에 만든다.

| 파일 | 내용 |
|---|---|
| config.json | explicit synthetic cut/threshold, recorded_peak_or, isolated 설정 |
| manifest.json | 두 part, 독립 segment, 재시작 TTT/EventID, unavailable/unknown capability |
| events.json | 16 EventFeatures: ch2-only/ch3-only/both, unknown, main+veto rail, 음수/비유한 charge, ambiguous/clean pair 예시 |
| tags.json | main 품질과 독립인 손으로 지정한 OR truth; true=4, false=11, unknown=1 |
| waveform_lookups.json | 모든 사건 missing waveform; 별도 lookup ID |
| result.json | 공유 prompt로 rejected된 두 row (50/100 μs), 두 번째 part의 accepted 예시 (80 μs); preview 상태 |
| expected.json | 시나리오별 source ID, 명시된 truth/count, 예시 dt |

segment elapsed는 각각 8 ms이고 첫/끝 quiet record는 경계 예시다. 첫 part EventID=0과 두 번째 part EventID=0의 source ID는 다르다. 3개 pair는 GUI/계약용 대표 row이지 모든 ordered pair나 최종 후보 수가 아니다. 음수 전하는 원값을 보존하며 NaN은 JSON null+원인으로 표현한다. rail proxy record의 main feature는 invalid지만 veto tag는 true다.

GUI/후속 backend에서 읽는 예:

```python
import json
from pathlib import Path
from ibd_analysis.contracts import AnalysisResult, DatasetManifest, EventFeatures

root = Path("tests/fixtures/s00")
manifest = DatasetManifest.read_json(root / "manifest.json")
result = AnalysisResult.read_json(root / "result.json")
result.validate_manifest(manifest)
events = [
    EventFeatures.model_validate(row) for row in json.loads((root / "events.json").read_text())
]
by_source_id = {event.source.source_id: event for event in events}
prompt = by_source_id[result.candidates[0].prompt.source_id]
```

대규모 S05 table 검증은 이 객체들을 그대로 반복 복사하며 ID를 중복시키지 말고 별도 synthetic source/pair IDs로 200k 이상 row를 생성한다. 그 성능 검증과 실제 GUI는 S05 소유다. `environment_smoke.py`는 설치된 Qt/plot 라이브러리의 offscreen import/render 확인만 담당한다.
