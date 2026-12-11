"""Rules for refreshing stale AAC sections from the akleg.gov snapshot."""
import pytest

from scripts.ak_regulations_refresh import (
    build_content, latest_register, parse_authority, refresh_reason, split_notes, wording,
)

DB = ("(a) An applicant shall submit a notarized application.\n\n"
      "Notes\nEff. 10/1/93, Register 127; am 6/24/2012, Register 202\nAuthority: AS 08.63.050")


def snapshot(**overrides):
    row = {"status": "active", "register": 255,
           "text": "(a) An applicant shall submit an application.", "history": "", "authority": "[]"}
    row.update(overrides)
    return row


class TestParsing:
    def test_split_notes(self):
        body, notes = split_notes(DB)
        assert body.strip().endswith("notarized application.")
        assert notes.startswith("Eff. 10/1/93")

    def test_split_notes_without_a_notes_block(self):
        assert split_notes("(a) Text only.") == ("(a) Text only.", "")
        assert split_notes(None) == ("", "")

    def test_latest_register_takes_the_highest(self):
        assert latest_register("Eff. 10/1/93, Register 127; am 6/24/2012, Register 202") == 202
        assert latest_register("am 7/1/2025 , Register 254, July 2025") == 254
        assert latest_register("Repealed 12/26/86.") is None

    def test_latest_register_ignores_four_digit_noise(self):
        # A mangled "Register 2052" must not make the database copy look newer.
        assert latest_register("Eff. 1/1/2000, Register 2052") is None

    def test_wording_ignores_case_spacing_and_punctuation(self):
        assert wording("(a) The  Board,  may") == wording("(A) the board may.")
        assert wording("11AAC05") != wording("11 AAC 05")

    def test_parse_authority(self):
        assert parse_authority('["AS 47.25.975", "AS 47.25.980"]') == ["AS 47.25.975", "AS 47.25.980"]
        assert parse_authority(None) == []
        assert parse_authority("not json") == []


class TestRefreshReason:
    def test_newer_register_with_different_wording_is_refreshed(self):
        assert refresh_reason(DB, snapshot()) is None

    @pytest.mark.parametrize("overrides, reason", [
        ({"status": "repealed"}, "snapshot not active"),
        ({"register": None}, "no register to compare"),
        ({"register": 202}, "not newer"),
        ({"register": 150}, "not newer"),
        ({"text": "(A) An applicant shall submit a notarized application"}, "same wording"),
    ])
    def test_left_alone(self, overrides, reason):
        assert refresh_reason(DB, snapshot(**overrides)) == reason

    def test_database_copy_without_a_register_is_left_alone(self):
        assert refresh_reason("(a) Text.\n\nNotes\nEff. 1/1/60", snapshot()) == "no register to compare"

    def test_table_in_database_copy_is_not_discarded(self):
        with_table = "| Fee | Amount |\n| --- | --- |\n| License | $100 |\n\nNotes\nEff. 1/1/2000, Register 152"
        assert refresh_reason(with_table, snapshot(text="Fee Amount License $150")) == "would lose a table"
        assert refresh_reason(with_table, snapshot(text="| Fee | Amount |\n| License | $150 |")) is None


class TestNamedSections:
    """--citation: the Cornell text is known to be wrong at the same Register."""

    def test_same_register_is_refreshed_when_named(self):
        assert refresh_reason(DB, snapshot(register=202), require_newer=False) is None

    def test_missing_register_is_refreshed_when_named(self):
        assert refresh_reason("(a) Text.\n\nNotes\nEff. 1/1/60", snapshot(), require_newer=False) is None

    def test_other_tests_still_apply_when_named(self):
        assert refresh_reason(DB, snapshot(status="repealed"), require_newer=False) == "snapshot not active"
        with_table = "| Fee | Amount |\n| License | $100 |\n\nNotes\nEff. 1/1/2010, Register 202"
        assert refresh_reason(with_table, snapshot(text="Fee Amount License $150"),
                              require_newer=False) == "would lose a table"


class TestBuildContent:
    def test_layout_matches_the_scraper(self):
        content = build_content("(a) Text.", "Eff. 1/1/2000, Register 152", ["AS 08.01.065", "AS 08.63.050"])
        assert content == "(a) Text.\n\nNotes\nEff. 1/1/2000, Register 152\nAuthority: AS 08.01.065 AS 08.63.050"
        assert split_notes(content) == ("(a) Text.\n", "Eff. 1/1/2000, Register 152\nAuthority: AS 08.01.065 AS 08.63.050")

    def test_no_notes_block_when_there_is_nothing_to_note(self):
        assert build_content("(a) Text.", "", []) == "(a) Text."


class TestAddMissing:
    """Placement of sections the snapshot has and Cornell does not."""

    ARTICLES = [
        {'id': 1, 'low': 5, 'high': 90},
        {'id': 5, 'low': 400, 'high': 460},
    ]

    def test_parse_citation(self):
        from scripts.ak_regulations_refresh import parse_citation
        assert parse_citation('20 AAC 25.1000') == ('20', '25', '1000')
        assert parse_citation('7 AAC 110.605') == ('7', '110', '605')
        assert parse_citation('3 AAC 08.810') == ('3', '08', '810')

    @pytest.mark.parametrize('citation', ['AS 08.01.065', '20 AAC 25', '20 AAC 25.10a', '', None])
    def test_parse_citation_rejects_other_forms(self, citation):
        from scripts.ak_regulations_refresh import parse_citation
        assert parse_citation(citation) is None

    def test_number_inside_an_article_goes_to_that_article(self):
        from scripts.ak_regulations_refresh import choose_parent
        assert choose_parent(435, self.ARTICLES, chapter_id=99) == 5
        assert choose_parent(5, self.ARTICLES, chapter_id=99) == 1
        assert choose_parent(460, self.ARTICLES, chapter_id=99) == 5

    def test_number_outside_every_article_goes_to_the_chapter(self):
        from scripts.ak_regulations_refresh import choose_parent
        assert choose_parent(1000, self.ARTICLES, chapter_id=99) == 99
        assert choose_parent(200, self.ARTICLES, chapter_id=99) == 99

    def test_chapter_without_articles_takes_the_section(self):
        from scripts.ak_regulations_refresh import choose_parent
        assert choose_parent(106, [], chapter_id=99) == 99

    def test_section_url_points_at_the_akleg_anchor(self):
        from scripts.ak_regulations_refresh import AKLEG_SECTION_URL
        assert (AKLEG_SECTION_URL.format(title='20', chapter='25', number='1000')
                == 'https://www.akleg.gov/basis/aac.asp#20.25.1000')


class TestCorrectedAuthority:
    STATUS = {'AS 03.05.010': 'active', 'AS 03.05.076': 'active', 'AS 08.18.020': 'repealed',
              'AS 44.33.020': 'active', 'AS 36.30.015': 'active', 'AS 18.56.088': 'active',
              'AS 38.05.058': 'repealed'}

    def test_nonexistent_statute_is_swapped_for_the_official_one(self):
        from scripts.ak_regulations_refresh import corrected_authority
        notes = 'Eff. 1/1/90, Register 112\nAuthority: AS 03.05.010 AS 03.09.076'
        old, new = corrected_authority(notes, ['AS 03.05.010', 'AS 03.05.076'], self.STATUS)
        assert old == 'Authority: AS 03.05.010 AS 03.09.076'
        assert new == 'Authority: AS 03.05.010 AS 03.05.076'

    def test_subsection_in_our_note_is_kept(self):
        from scripts.ak_regulations_refresh import corrected_authority
        notes = 'Authority: AS 18.56.008 AS 36.30.015(f)'
        _, new = corrected_authority(notes, ['AS 18.56.088', 'AS 36.30.015'], self.STATUS)
        assert new == 'Authority: AS 18.56.088 AS 36.30.015(f)'

    def test_statute_the_official_note_merely_omits_is_left_alone(self):
        from scripts.ak_regulations_refresh import corrected_authority
        notes = 'Authority: AS 03.05.010 Former AS 38.05.058'
        assert corrected_authority(notes, ['AS 03.05.010'], self.STATUS) is None

    def test_live_statutes_that_differ_are_left_alone(self):
        from scripts.ak_regulations_refresh import corrected_authority
        notes = 'Authority: AS 03.05.010 AS 44.33.020'
        assert corrected_authority(notes, ['AS 03.05.010', 'AS 03.05.076'], self.STATUS) is None

    def test_same_statutes_need_no_change(self):
        from scripts.ak_regulations_refresh import corrected_authority
        assert corrected_authority('Authority: AS 03.05.010', ['AS 03.05.010'], self.STATUS) is None
