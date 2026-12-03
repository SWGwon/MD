# S02 계약 검토 요청

공통 schema 1.0.0과 의존성은 수정하지 않는다. 추가 패키지는 필요 없다.

- FEATURE_DTYPES에는 채널별 QC, feature_status/invalid reasons, feature 설정 hash가 없다. main height/asymmetry 실패를 나타내는 QualityFlag도 없다. S02는 기존 bit를 다른 뜻으로 사용하지 않고, `energy_status=invalid`와 단일 사건의 `feature_status/invalid_reasons`로 품질 실패를 전달한다. S03은 `main_quality_mask == 0`만으로 품질 통과를 판단하면 안 된다. batch provenance는 S02의 `dependency_snapshot()`과 함께 저장해야 한다. S06에서 batch+provenance 저장 경계를 연결할 것.
- AnalysisConfig에 baseline bounds/채널 유효 시간 범위가 없다. S02 소유 `FeatureSettings`를 builder 생성 시 주입하고 dependency hash에 포함한다. signal threshold/ADC 단위 자체는 AnalysisConfig.veto를 그대로 사용한다. 적용 범위 밖은 invalid이며 자동 no_signal이 아니다. S06은 이 sidecar 설정도 결과와 함께 직렬화해야 한다. 공유 config로 승격할지는 계약 소유자가 결정한다.
- 과거 tag123 NPZ에는 ch2/ch3 개별 배열이 없다. OR bool로 두 채널 상태를 만들어내지 않는다. ROOT global peak와 해당 cache의 `_new_channel_tags.csv`를 대조하여 복원하는 경우만 개별 상태를 제공한다. OR 원본만 읽는 경로는 별도 legacy 자료이며 S03용 채널 상태로 사용할 수 없다.
