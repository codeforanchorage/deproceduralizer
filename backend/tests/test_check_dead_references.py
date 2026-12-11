"""Tests for the dead-reference lookup (no database, no snapshot)."""
from scripts.statute_review.check_dead_references import (
    CONFIRMED_SEVERITY_CAP, check_finding, citations_in, is_stub,
)

STATUS = {
    '12 AAC 04.310': 'active', '12 AAC 04.410': 'repealed', '7 AAC 72.400': 'repealed',
    'AS 08.72.175': 'repealed', 'AS 47.07.030': 'not_published',
}


def finding(**overrides):
    base = {'issue_id': 1, 'severity': 5, 'citation': '12 AAC 04.430', 'explanation': 'A claim.',
            'matched_phrases': [], 'text_examples': []}
    base.update(overrides)
    return base


class TestCitationsIn:
    def test_finds_statutes_and_regulations_once_each_in_order(self):
        text = 'under AS 08.72.175 and 12 AAC 04.310 - 12 AAC 04.410, and again AS 08.72.175'
        assert citations_in(text) == ['AS 08.72.175', '12 AAC 04.310', '12 AAC 04.410']

    def test_chapter_references_are_ignored(self):
        assert citations_in('in compliance with AS 47.32 and 20 AAC 15') == []


class TestIsStub:
    def test_dated_placeholders_are_stubs(self):
        assert is_stub(['(c) Repealed 4/6/2002.', 'repealed 5/18/85', '(6) repealed 4/5/2025;'])

    def test_a_sentence_about_a_repeal_is_not_a_stub(self):
        assert not is_stub(['(c) Repealed 4/6/2002.', 'as required by the repealed section'])

    def test_no_phrases_is_not_a_stub(self):
        assert not is_stub([])


class TestCheckFinding:
    def test_stub_is_not_supported(self):
        result = check_finding(finding(matched_phrases=['(f) Repealed 4/6/2002.']), STATUS)
        assert result['verdict'] == 'not_supported'
        assert result['reviewer'] == 'snapshot_check'

    def test_repealed_section_in_the_text_is_upheld_and_capped(self):
        result = check_finding(
            finding(matched_phrases=['in accordance with 12 AAC 04.310 - 12 AAC 04.410']), STATUS)
        assert result['verdict'] == 'upheld'
        assert result['final_severity'] == CONFIRMED_SEVERITY_CAP
        assert result['statutes_checked'] == ['12 AAC 04.410']

    def test_cap_does_not_raise_a_low_severity(self):
        result = check_finding(
            finding(severity=2, matched_phrases=['under 12 AAC 04.410']), STATUS)
        assert result['final_severity'] == 2

    def test_history_note_is_left_for_a_reader(self):
        phrases = ['The subject matter of 7 AAC 72.165 was formerly located at 7 AAC 72.400', '7 AAC 72.400']
        assert check_finding(finding(matched_phrases=phrases), STATUS) is None

    def test_former_statute_is_left_for_a_reader(self):
        phrases = ['a license endorsement under former AS 08.72.175 issued before June 2, 2010']
        assert check_finding(finding(matched_phrases=phrases), STATUS) is None

    def test_authority_note_is_left_for_a_reader(self):
        assert check_finding(finding(matched_phrases=['Authority: AS 08.72.175']), STATUS) is None

    def test_unpublished_statute_is_not_called_dead(self):
        assert check_finding(finding(matched_phrases=['as provided in AS 47.07.030']), STATUS) is None

    def test_own_citation_is_ignored(self):
        assert check_finding(finding(citation='12 AAC 04.410',
                                     matched_phrases=['12 AAC 04.410 applies']), STATUS) is None
