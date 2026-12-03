# S01 계약·의존성 요청

- 상태: 공통 계약이나 의존성 변경 요청 없음. schema 1.0.0과 S00의 기존 `.venv`만으로 S01을 구현·검증했다. 패키지를 설치하지 않았다.
- S02/S03 입력은 기존 `ColumnBatch`의 27개 `SCALAR_DTYPES` 컬럼이며, `RootReader`가 `RecordReader` Protocol을 구현한다. 공개 진입점은 `ibd_analysis.io.manifest.build_manifest`, `ibd_analysis.io.root.RootReader`다.
- S06 통합 참고: `read_record(manifest, source_id)`는 지원하지만 해시형 ID의 최초 역조회는 O(N)이다. 후보에 이미 포함된 `SourceEventRef`를 `RootReader.register_sources()`에 등록하거나 `read_source(manifest, ref)`로 전달하면 직접 entry를 읽는다. 이를 위해 공유 Protocol을 변경할 필요는 없다. 전체 사건에 대한 Python 객체/ID 인덱스를 메모리에 만들지 않는다.
- S06이 cache 경로를 지정한다. ingestion의 기본값은 원본 옆에 cache를 만들지 않는다. 저장된 cache를 읽을 때도 원본 full SHA256을 reader 인스턴스당 한 번 확인하므로, 원본이 없는 offline cache 전용 실행은 별도 통합 정책이 필요하다. 이번 범위에서 이를 묵시적으로 허용하지 않았다.
- S03/S04는 `good_intervals=()`를 그대로 해석하고, segment 마지막 record의 context truncation 및 segment/GTI 경계를 검사해야 한다. ingestion은 마지막 record까지 보존하고 halo를 복제하지 않는다.

상세 구현·실행 증거는 [S01.md](S01.md)에 기록한다.
