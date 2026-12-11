"""Tests for the barrier review write-back (no database)."""
from datetime import date

from scripts.statute_review.apply_barrier_reviews import (
    UNSUPPORTED_SEVERITY, build_note, normalize,
)


def result(**overrides):
    base = {
        'issue_id': 1, 'verdict': 'overstated', 'final_severity': 4,
        'reasoning': 'The text requires a notarized form; AS 44.50.075 allows remote notarization.',
        'statute_mandate': 'authorized', 'statutes_checked': ['AS 44.50.075'],
        'text_differs_from_official': False, 'factual_errors': [], 'evidence_gap': None,
    }
    base.update(overrides)
    return base


class TestNormalize:
    def test_valid_result_is_kept(self):
        review = normalize(result(), original_severity=7)
        assert review['verdict'] == 'overstated'
        assert review['final_severity'] == 4

    def test_unknown_verdict_is_rejected(self):
        assert normalize(result(verdict='burdensome'), 7) is None

    def test_missing_reasoning_is_rejected(self):
        assert normalize(result(reasoning='  '), 7) is None

    def test_severity_out_of_range_is_rejected(self):
        assert normalize(result(final_severity=11), 7) is None
        assert normalize(result(final_severity=None), 7) is None
        assert normalize(result(final_severity=True), 7) is None

    def test_not_supported_is_stored_at_the_floor(self):
        review = normalize(result(verdict='not_supported', final_severity=None), 7)
        assert review['final_severity'] == UNSUPPORTED_SEVERITY

    def test_upheld_with_a_large_drop_becomes_overstated(self):
        assert normalize(result(verdict='upheld', final_severity=4), 7)['verdict'] == 'overstated'
        assert normalize(result(verdict='upheld', final_severity=6), 7)['verdict'] == 'upheld'

    def test_unknown_mandate_becomes_not_checked(self):
        assert normalize(result(statute_mandate='maybe'), 7)['statute_mandate'] == 'not_checked'

    def test_text_difference_needs_an_explicit_true(self):
        assert normalize(result(text_differs_from_official='yes'), 7)['text_differs_from_official'] is False
        assert normalize(result(text_differs_from_official=True), 7)['text_differs_from_official'] is True


class TestBuildNote:
    def test_note_records_the_severity_change_and_that_it_is_not_human(self):
        note = build_note(normalize(result(), 7), 7, date(2026, 12, 11))
        assert 'not a human review' in note
        assert '2026-12-11' in note
        assert 'Severity 7 -> 4' in note
        assert 'AS 44.50.075' in note

    def test_note_flags_a_copy_that_differs_from_the_official_text(self):
        review = normalize(result(verdict='not_supported', text_differs_from_official=True), 7)
        assert 'differs from the akleg.gov text' in build_note(review, 7, date(2026, 12, 11))

    def test_note_says_when_no_agent_read_anything(self):
        review = normalize(result(verdict='not_supported', reviewer='snapshot_check'), 3)
        note = build_note(review, 3, date(2026, 12, 11))
        assert 'automatic lookup' in note
        assert 'AI agent' not in note
