"""Explicit exploratory profiles; values are examples, not measured efficiencies."""

from ibd_analysis.contracts import AnalysisConfig, EnergyWindow, MultiplicityConfig, VetoConfig


def exploratory_profile(
    *,
    prompt,
    delayed,
    main_like_window,
    threshold_ch2_adc,
    threshold_ch3_adc,
    threshold_basis,
    before_ns=200_000,
    after_ns=200_000,
    pre_ns=0,
    post_ns=0,
):
    return AnalysisConfig(
        profile_name="recorded_peak_or_isolated_exploratory",
        prompt=prompt,
        delayed=delayed,
        veto=VetoConfig(
            ch2_threshold_adc=threshold_ch2_adc,
            ch3_threshold_adc=threshold_ch3_adc,
            threshold_basis=threshold_basis,
            pre_ns=pre_ns,
            post_ns=post_ns,
        ),
        multiplicity=MultiplicityConfig(
            main_like_window=main_like_window, before_prompt_ns=before_ns, after_delayed_ns=after_ns
        ),
        notes=("Exploratory values; no measured detection efficiency or complete muon history.",),
    )


def legacy_inband_profile():
    """S02 in-band evidence with S03 contract selection (not historic count reproduction).

    The distinct compatibility selector in legacy.py applies the 20260909 forward
    definition. This config alone retains modern half-open/context semantics.
    """
    from ibd_analysis.contracts import QualityConfig

    return AnalysisConfig(
        profile_name="legacy_inband_veto_contract_selection",
        purpose="legacy_reproduction",
        dt_min_ns=10_000,
        dt_max_ns=200_000,
        prompt=EnergyWindow(low=2000, high=60000),
        delayed=EnergyWindow(low=10000, high=100000),
        veto=VetoConfig(
            mode="legacy_inband_veto",
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="Stored 20260909 in-band tag30 evidence",
            post_ns=200_000,
            inband_half_width_ns=100,
            inband_reference="mean_main_global_peak",
            legacy_algorithm="legacy_coincident_veto_20260909",
        ),
        quality=QualityConfig(
            main_min_height_adc=(123, 123), max_main_peak_difference_ns=20, max_abs_asymmetry=1
        ),
        multiplicity=MultiplicityConfig(
            population="all_source_records",
            main_like_window=None,
            before_prompt_ns=200_000,
            after_delayed_ns=200_000,
            max_extra_events=2**63 - 1,
            shared_event_policy="allow",
        ),
        final_selection="all_pairs",
        notes=(
            "Not the exact historical forward selection; "
            "use legacy compatibility API for QA/boundaries.",
        ),
    )
