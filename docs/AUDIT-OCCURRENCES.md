# Audit occurrence inventory

Every pass statement and test-double call in shipped Python source is listed below. Test-double calls are intentionally retained inside tests; there are no mocked production network integrations.

| File | Function | Line | Occurrence |
|---|---|---:|---|
| unincognito/providers.py | ProfileHTML.handle_endtag | 73 | pass in an exception/optional-metadata handler |
| unincognito/providers.py | groq_results | 321 | pass in an exception/optional-metadata handler |
| unincognito/providers.py | groq_results | 335 | pass in an exception/optional-metadata handler |
| unincognito/server.py | serve | 126 | pass in an exception/optional-metadata handler |
| tests/test_audit.py | HandleProbeAuditTests.test_saturated_search_still_runs_exact_profile_probes | 36 | patch.object (test only) |
| tests/test_audit.py | HandleProbeAuditTests.test_saturated_search_still_runs_exact_profile_probes | 37 | patch.object (test only) |
| tests/test_audit.py | HandleProbeAuditTests.test_common_handle_observations_are_retained_but_not_expanded | 47 | patch.object (test only) |
| tests/test_audit.py | HandleProbeAuditTests.test_common_handle_observations_are_retained_but_not_expanded | 48 | patch.object (test only) |
| tests/test_audit.py | HandleProbeAuditTests.test_common_handle_observations_are_retained_but_not_expanded | 52 | patch.object (test only) |
| tests/test_audit.py | HandleProbeAuditTests.test_common_handle_observations_are_retained_but_not_expanded | 52 | patch.object (test only) |
| tests/test_audit.py | EvaluationAuditTests.test_corrupt_replay_marks_every_affected_ablation_incomplete | 100 | patch.object (test only) |
| tests/test_audit.py | EvaluationAuditTests.test_corrupt_replay_marks_every_affected_ablation_incomplete | 101 | patch (test only) |
| tests/test_audit.py | EvaluationAuditTests.test_mixed_synthetic_and_volunteer_cohort_is_refused | 112 | patch.object (test only) |
| tests/test_audit.py | EvaluationAuditTests.test_mixed_synthetic_and_volunteer_cohort_is_refused | 113 | patch (test only) |
| tests/test_core.py | ConsentTests.test_missing_consent_refuses_before_http | 101 | patch (test only) |
| tests/test_core.py | NetworkTests.test_missing_offline_receipt_is_unknown_without_network | 140 | patch.object (test only) |
| tests/test_core.py | NetworkTests.test_private_and_metadata_destinations_refused | 161 | patch (test only) |
| tests/test_core.py | NetworkTests.test_redirect_is_revalidated_before_connection | 171 | patch (test only) |
| tests/test_core.py | NetworkTests.test_redirect_is_revalidated_before_connection | 171 | patch.object (test only) |
| tests/test_core.py | NetworkTests.test_retry_after_is_respected_without_waiting_past_budget | 178 | patch (test only) |
| tests/test_core.py | NetworkTests.test_retry_after_is_respected_without_waiting_past_budget | 178 | patch.object (test only) |
| tests/test_core.py | NetworkTests.test_retry_after_is_respected_without_waiting_past_budget | 178 | patch (test only) |
| tests/test_core.py | NetworkTests.test_transient_error_retries_then_succeeds | 186 | patch (test only) |
| tests/test_core.py | NetworkTests.test_transient_error_retries_then_succeeds | 186 | patch.object (test only) |
| tests/test_core.py | NetworkTests.test_transient_error_retries_then_succeeds | 186 | patch (test only) |
| tests/test_core.py | NetworkTests.test_budget_includes_actual_requests | 192 | patch.object (test only) |
| tests/test_core.py | SearchProviderTests.test_live_recorded_search_replays_without_key | 244 | patch.dict (test only) |
| tests/test_core.py | SearchProviderTests.test_live_recorded_search_replays_without_key | 247 | patch.object (test only) |
| tests/test_core.py | IntegrationTests.run_case | 270 | patch (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_concurrent_requests_do_not_exceed_global_budget_after_pacing | 61 | httpx.MockTransport (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_concurrent_requests_do_not_exceed_global_budget_after_pacing | 63 | patch (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_social_and_profile_readme_are_real_parsed_responses | 78 | patch.object (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_independent_domains_execute_concurrently_with_real_async_client | 95 | httpx.MockTransport (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_independent_domains_execute_concurrently_with_real_async_client | 97 | patch (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_403_and_429_are_recorded_as_unknown_access_not_absence | 110 | httpx.MockTransport (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_403_and_429_are_recorded_as_unknown_access_not_absence | 112 | patch (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_real_public_search_adapter_parses_platform_user_results | 125 | httpx.MockTransport (test only) |
| tests/test_engine_v2.py | AsyncTransportTests.test_real_public_search_adapter_parses_platform_user_results | 127 | patch (test only) |

Synthetic hardcoded person/response data: scripts/build_synthetic.py functions build, build.put, build.results, build.github and binding; fixtures/roster.json, fixtures/ground-truth.synthetic.json, and fixtures/synthetic/. These form the offline test world, cannot authorize live scanning, and are not the self-consent execution proof.

Production fixed constants: net.AGENT/MAX_BODY, net.groq_search_payload model/tool parameters, model.PRIOR_LOG_ODDS/WEIGHTS/MECHANISMS, platform endpoint paths, intake validation rules and investigation bounds. These are implementations, not hardcoded person matches.

The static HTML placeholder attribute is an input hint. No TODO/FIXME/NotImplemented production bodies or commented-out implementations were found. See ENGINE-AUDIT.md for findings and replacements.
