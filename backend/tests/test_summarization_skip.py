"""Skip rules for documents the summarizer should not send to the model."""
import pytest

from scripts.summarization.prompts import get_standard_summary, should_skip_content


class TestNotesOnlyDocuments:
    """Alaska stores a section with a history line but no body as "Notes\\n<history>"."""

    @pytest.mark.parametrize("title, content, reason", [
        ("7 AAC 46.020 - Head of household (Repealed)", "Notes\nRepealed 12/26/86.", "repealed"),
        ("3 AAC 146.070 - Match requirement (Expired)",
         "Notes\nIn effect 11/9/2006 - 3/8/2007, by em. adop., Register 180", "repealed"),
        ("11 AAC 39.255 - Moratorium on loans ((Expired))", "Notes\nIn effect 11/8/90 - 3/7/91", "repealed"),
        ("3 AAC 95.010 - Solicitation (Repealed and Deleted)", "Notes\nEff. 1/1/90, Register 112", "repealed"),
        ("15 AAC 50.130 - [Reserved]", "Notes\nEff. 1/1/2005, Register 172", "reserved"),
        ("6 AAC 20.010 - Standards (Relocated)", "Notes\nRelocated to 13 AAC 85.", "relocated"),
        # No marker in the title: the history line says it was repealed
        ("4 AAC 52.110 - Referral",
         "Notes\nEff. 7/1/83, Register 86; am 6/9/85, Register 94; repealed 8/22/2001, Register 159", "repealed"),
        ("3 AAC 93.010 - Petitions", "Notes\nEff. 1/1/80, Register 72; deleted as of Register 151", "repealed"),
    ])
    def test_skipped(self, title, content, reason):
        assert should_skip_content(content, title) == (True, reason)

    def test_long_repealed_note_is_skipped_when_the_title_says_so(self):
        content = "Notes\nRepealed 9/1/82\n" + "The regulations in this section were replaced by 18 AAC 32. " * 20
        assert should_skip_content(content, "11 AAC 32.300 - Dairy sanitation (Repealed)") == (True, "repealed")

    def test_container_is_kept_even_when_marked_deleted(self):
        """A deleted chapter can still have sections in force; it is summarized from them."""
        content = "Notes\nDeleted as of Register 151."
        title = "Tit. 19, pt. 2, ch. 40 AAC - Legal Assistance Grant Program (Deleted)"
        assert should_skip_content(content, title, is_container=True) == (False, None)
        assert should_skip_content(content, title) == (True, "repealed")

    def test_long_note_mentioning_a_repeal_date_is_kept_without_a_title_marker(self):
        content = "Notes\n" + "Editor's note: a predecessor provision was repealed 7/1/93, Register 126. " * 6
        assert should_skip_content(content, "Article 5 - Log Brands") == (False, None)

    def test_section_with_a_body_is_kept_even_if_later_notes_mention_a_repeal(self):
        content = ("(a) The department will apply the following options.\n\n"
                   "Notes\nEff. 12/26/86, Register 100; am 4/10/91, Register 118\nAuthority: AS 47.25.975")
        assert should_skip_content(content, "7 AAC 46.021 - State options") == (False, None)

    def test_marker_in_the_middle_of_a_title_does_not_count(self):
        content = "Notes\nEff. 1/1/2010, Register 192"
        assert should_skip_content(content, "5 AAC 92.010 - Reserved areas and repealed permits: reporting") == (False, None)

    def test_relocated_has_its_own_standard_summary(self):
        assert "Relocated" in get_standard_summary("relocated")


class TestExistingRulesStillHold:
    def test_empty(self):
        assert should_skip_content("", "x") == (True, "empty")

    def test_short_reserved_by_title(self):
        assert should_skip_content("Reserved.", "Section 5 - Reserved") == (True, "reserved")

    def test_ordinary_text_is_kept(self):
        assert should_skip_content("A licensee shall keep records for three years." * 5, "Records") == (False, None)


class TestSectionTypeNormalization:
    """The model sometimes invents a category; imports keep only the allowed list."""

    @pytest.mark.parametrize("raw, expected", [
        ("requirements", "requirements"),
        (" Definitions ", "definitions"),
        ("criteria", "other"),
        ("filing_procedures", "other"),
        ("reserved", "reserved"),
        ("", ""),
        (None, None),
    ])
    def test_normalize(self, raw, expected):
        from scripts.summarization.import_summaries import normalize_section_type
        assert normalize_section_type(raw) == expected
