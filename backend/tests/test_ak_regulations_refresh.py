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


class TestBuildContent:
    def test_layout_matches_the_scraper(self):
        content = build_content("(a) Text.", "Eff. 1/1/2000, Register 152", ["AS 08.01.065", "AS 08.63.050"])
        assert content == "(a) Text.\n\nNotes\nEff. 1/1/2000, Register 152\nAuthority: AS 08.01.065 AS 08.63.050"
        assert split_notes(content) == ("(a) Text.\n", "Eff. 1/1/2000, Register 152\nAuthority: AS 08.01.065 AS 08.63.050")

    def test_no_notes_block_when_there_is_nothing_to_note(self):
        assert build_content("(a) Text.", "", []) == "(a) Text."
