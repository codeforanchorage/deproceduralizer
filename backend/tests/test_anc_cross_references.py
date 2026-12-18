"""Anchorage citation patterns: Municipal Code (AMC), Code of Regulations (AMCR), Charter."""
from scripts.cross_references.patterns import RefType, extract_all_matches


def _norm(text, jurisdiction="ANC", ref_type=None):
    return [
        m.normalized for m in extract_all_matches(text, jurisdiction)
        if ref_type is None or m.ref_type == ref_type
    ]


class TestAmcPattern:
    def test_prefixed_forms(self):
        text = "AMC Section 8.20.050, AMC section 10.20.041B and AMC § 10.40.015A."
        assert _norm(text) == ["AMC 8.20.050", "AMC 10.20.041", "AMC 10.40.015"]

    def test_subsection_kept_in_components(self):
        (m,) = extract_all_matches("under AMC 9.28.019B.1, the", "ANC")
        assert m.raw_text == "AMC 9.28.019B.1"
        assert m.components["section"] == "9.28.019B.1"
        assert m.components["section_base"] == "9.28.019"

    def test_chapter_and_title(self):
        assert _norm("AMC Chapter 10.55 and AMC Title 21") == ["AMC 10.55", "AMC Title 21"]

    def test_long_form_any_jurisdiction(self):
        text = "section 21.25.030B of the Anchorage Municipal Code"
        assert _norm(text, "AK") == ["AMC 21.25.030"]
        assert _norm("the Anchorage Municipal Code, Chapter 21.05", "AK") == ["AMC 21.05"]

    def test_list_expands(self):
        text = "sections 10.50.010, 10.50.020 and 10.50.030 apply"
        assert _norm(text) == ["AMC 10.50.010", "AMC 10.50.020", "AMC 10.50.030"]

    def test_word_after_number_is_not_a_subsection(self):
        (m,) = extract_all_matches("AMC 21.05.010The", "ANC")
        assert m.raw_text == "AMC 21.05.010"


class TestAmcrPattern:
    def test_forms(self):
        text = "AMCR 21.20.001, AMCR Regulation R21.05 and AMCR § R21.20.002"
        assert _norm(text) == ["AMCR 21.20.001", "AMCR 21.05", "AMCR 21.20.002"]

    def test_bare_r_number_in_anchorage_text(self):
        assert _norm("see § R21.20.001") == ["AMCR 21.20.001"]
        assert _norm("see § R21.20.001", "AK") == []


class TestBareFormsOnlyInAnchorageText:
    def test_bare_section_and_chapter(self):
        assert _norm("see chapter 8.35 and § 21.05.010.") == ["AMC 8.35", "AMC 21.05.010"]

    def test_not_in_other_jurisdictions(self):
        for j in ("AK", "NY", "NJ", "NYC", None):
            assert _norm("section 21.05.010 and chapter 8.35", j) == []

    def test_ordinance_history_note_is_not_a_citation(self):
        assert _norm("(AO No. 2018-100(S), § 16, 1-1-2019)") == []


class TestAlaskaStatutesInWords:
    def test_long_form_wins_over_bare_section(self):
        text = "AS 29.35.010 and section 29.35.020 of the Alaska Statutes"
        found = extract_all_matches(text, "ANC")
        assert [(m.ref_type, m.normalized) for m in found] == [
            (RefType.AK_STATUTE, "AS 29.35.010"),
            (RefType.AK_STATUTE, "AS 29.35.020"),
        ]

    def test_one_digit_title_is_zero_padded(self):
        text = "AS 9.45.170, AS 4.16.125(c)(1) and section 8.08.250 of the Alaska Statutes"
        found = extract_all_matches(text, "ANC")
        assert [m.normalized for m in found if m.ref_type == RefType.AK_STATUTE] == [
            "AS 09.45.170", "AS 04.16.125", "AS 08.08.250",
        ]
        assert found[0].raw_text == "AS 9.45.170"


class TestCharterPattern:
    def test_anchorage_named_any_jurisdiction(self):
        text = "section 4.01 of the Anchorage Municipal Charter"
        assert _norm(text, "AK", RefType.ANC_CHARTER) == ["Anchorage Charter 4.01"]

    def test_bare_charter_only_in_anchorage_text(self):
        text = "Charter section 4.01 and section 5.02(a) of the Charter"
        assert _norm(text, "ANC", RefType.ANC_CHARTER) == [
            "Anchorage Charter 4.01", "Anchorage Charter 5.02",
        ]
        assert _norm(text, "NYC", RefType.ANC_CHARTER) == []
