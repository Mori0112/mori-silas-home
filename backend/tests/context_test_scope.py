"""Explicit frozen experiments; no pattern exclusion and no fabricated skips.

Original methods remain in Git and their modules. Run them against ff0165ed's
exported backend, not through a current service compatibility switch. Newly
discovered methods default to supported until individually reviewed.
"""
import unittest

PINNED='ff0165ed9121497ed969e3b45c575e1988a9b728'
FROZEN={
 'test_context_candidate.ContextCandidateTests.test_24_hot_then_restart_and_unrelated_history_recheck':
    ('C1 hot/cold execution; OPEN, not rerun', 'test_recent_continuity.RecentContinuityTests.test_24_rounds_then_actual_process_restart'),
 'test_context_candidate.ContextCandidateTests.test_96_hot_then_restart_and_unrelated_history_recheck':
    ('C1 hot/cold execution; OPEN, not rerun', 'test_recent_continuity.RecentContinuityTests.test_96_rounds_multiple_evictions_then_actual_process_restart'),
 'test_context_candidate.ContextCandidateTests.test_home_mutation_precedes_evidence_sync_and_refuses_far_ancestor':
    ('Old semantic recursion policy; current disclosure rejects affected material while clean input may continue', 'test_recent_semantics.RecentSemanticsTests.test_home_changes_off_shadow_before_a1_sync_and_new_clean_work'),
 'test_context_candidate_boundaries.ContextCandidateBoundaryTests.test_clock_rollback_and_schema_change_never_reuse':
    ('Frozen proof reuse/reattest behavior, no current permission derives from it', 'test_context_entry_isolation.ContextEntryIsolationTests.test_normal_current_g0_does_not_construct_or_execute_c1'),
 'test_context_candidate_boundaries.ContextCandidateBoundaryTests.test_future_boundary_invalidates_proof_without_new_pin_then_ends':
    ('Frozen proof time horizon; current temporal restriction remains supported', 'test_recent_semantics.RecentSemanticsTests.test_future_event_effective_at_final_acceptance_refuses_reply_not_consumption'),
 'test_context_candidate_boundaries.ContextCandidateBoundaryTests.test_current_authorization_lost_after_preparation_no_dispatch':
    ('Old recheck-step hook replaced by current post-preparation witness', 'test_context_entry_isolation.ContextEntryIsolationTests.test_current_authority_lost_after_real_preparation'),
 'test_context_candidate_boundaries.ContextCandidateBoundaryTests.test_immutable_keys_missing_child_and_mixed_scope_audit':
    ('Old runtime fixture frozen; nonempty immutable/history obligations moved, not waived', 'test_context_pinned_history.ContextPinnedHistoryTests.test_pinned_history_immutability_and_corruption_refusal'),
 'test_context_candidate_boundaries.ContextCandidateBoundaryTests.test_legacy_profile_and_home_replace_barrier':
    ('Old proof runtime assertion frozen; provenance: test_recent_disclosure.RecentDisclosureTests.test_v1_legacy_provider_ancestry_is_not_an_independent_leaf; exact unchanged Home REPLACE obligation separately retained', 'test_context_claim_binding.ContextClaimBindingTests.test_same_content_home_replace_advances_barrier_without_c1'),
}


def supported(tests):
    result=unittest.TestSuite()
    for test in tests:
        if isinstance(test,unittest.TestSuite):result.addTests(supported(test))
        elif test.id().removeprefix('tests.') not in FROZEN:result.addTest(test)
    return result
