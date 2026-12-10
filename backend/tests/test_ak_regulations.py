"""
Tests for Alaska (AK) support: the Alaska Administrative Code scraper,
the AAC / Alaska Statutes citation patterns, and the shared jurisdiction helpers.

No network or database calls.
"""
import json

import pytest
from bs4 import BeautifulSoup


def _page(breadcrumbs, h1, body="<p>(a) The department will administer the program.</p>"):
    items = "".join(f"<li>{b}</li>" for b in breadcrumbs)
    return (
        f"<html><body><ol class='breadcrumb'>{items}</ol><h1>{h1}</h1>"
        f"<div class='statereg-text'>{body}</div></body></html>"
    )


NAV = ["LII", "State Regulations", "Alaska Administrative Code"]
TITLE = "Title 7 - Health and Social Services"
PART = "Part 3 - Public Assistance and Medical Assistance"
CHAPTER = "Chapter 46 - Food Stamp Program"
SECTION = "7 AAC 46.021 - State options"


# ---------------------------------------------------------------------------
# Shared jurisdiction helpers
# ---------------------------------------------------------------------------

class TestJurisdictionHelpers:
    def test_ak_is_valid(self):
        from lib.jurisdictions import VALID_JURISDICTIONS, VALID_JURISDICTIONS_LOWER
        assert "AK" in VALID_JURISDICTIONS
        assert "ak" in VALID_JURISDICTIONS_LOWER

    def test_prefix_and_title_column(self):
        from lib.jurisdictions import jurisdiction_prefix, title_column_for_jurisdiction
        assert jurisdiction_prefix("ak") == "aac"
        assert title_column_for_jurisdiction("AK") == "aac_title"

    def test_validator_accepts_ak(self):
        from lib.jurisdictions import jurisdiction_validator
        assert jurisdiction_validator("AK") == "ak"

    def test_migration_config_matches_scraper_fields(self):
        from lib.migration import get_jurisdiction_config
        from scripts.ak_regulations_scraper import AK_HIERARCHY_FIELDS
        config = get_jurisdiction_config("AK")
        assert config["prefix"] == "aac"
        assert config["fields"] == AK_HIERARCHY_FIELDS

    def test_every_jurisdiction_is_fully_configured(self):
        """Adding a code to VALID_JURISDICTIONS must come with its config."""
        from config import HIERARCHY_ORDER
        from lib.jurisdictions import VALID_JURISDICTIONS, _JURISDICTION_PREFIX_MAP
        from lib.migration import get_jurisdiction_config
        from scripts.compliance_issues.config import JURISDICTIONS
        for code in VALID_JURISDICTIONS:
            assert code in _JURISDICTION_PREFIX_MAP
            assert code in HIERARCHY_ORDER
            assert JURISDICTIONS[code.lower()].citation_prefix == _JURISDICTION_PREFIX_MAP[code]
            assert get_jurisdiction_config(code)["prefix"] == _JURISDICTION_PREFIX_MAP[code]


# ---------------------------------------------------------------------------
# Scraper: breadcrumb parsing
# ---------------------------------------------------------------------------

class TestParseBreadcrumb:
    def _parse(self, breadcrumbs):
        from scripts.ak_regulations_scraper import parse_breadcrumb
        return parse_breadcrumb(BeautifulSoup(_page(breadcrumbs, "x"), "html.parser"))

    def test_section(self):
        result = self._parse(NAV + [TITLE, PART, CHAPTER, SECTION])
        assert result["hierarchy_level"] == "section"
        assert result["aac_title"] == "7"
        assert result["aac_title_name"] == "Health and Social Services"
        assert result["aac_part"] == "3"
        assert result["aac_chapter"] == "46"
        assert result["aac_chapter_name"] == "Food Stamp Program"
        assert result["aac_section"] == "46.021"
        assert result["aac_section_name"] == "State options"
        assert result["aac_article"] is None
        assert result["hierarchy_path"].endswith(f"{CHAPTER} > {SECTION}")

    def test_chapter_without_part(self):
        result = self._parse(NAV + [TITLE, "Chapter 36 - Relocated"])
        assert result["hierarchy_level"] == "chapter"
        assert result["aac_part"] is None
        assert result["aac_chapter"] == "36"

    def test_article_under_abbreviated_chapter(self):
        """Breadcrumbs as LII serves them for 7 AAC 43.005."""
        result = self._parse(NAV + [
            TITLE, PART, "Tit. 7, pt. 3, ch. 43 AAC - Medical Assistance",
            "Article 1 - Administrative Provisions", "7 AAC 43.005 - Scope (Repealed)",
        ])
        assert result["hierarchy_level"] == "section"
        assert result["aac_part"] == "3"
        assert result["aac_chapter"] == "43"
        assert result["aac_chapter_name"] == "Medical Assistance"
        assert result["aac_article"] == "1"
        assert result["aac_article_name"] == "Administrative Provisions"
        assert result["aac_section"] == "43.005"

    def test_abbreviated_chapter_page(self):
        result = self._parse(NAV + [TITLE, PART, "Tit. 7, pt. 3, ch. 36 AAC - Administration (Relocated)"])
        assert result["hierarchy_level"] == "chapter"
        assert result["aac_chapter"] == "36"
        assert result["aac_chapter_name"] == "Administration (Relocated)"

    def test_abbreviated_chapter_without_part(self):
        result = self._parse(NAV + ["Title 18 - Environmental Conservation", "Tit. 18, ch. 15 AAC - Administrative Procedures"])
        assert result["hierarchy_level"] == "chapter"
        assert result["aac_title"] == "18"
        assert result["aac_part"] is None
        assert result["aac_chapter"] == "15"

    def test_version_marker_on_article_label(self):
        """LII labels some articles "art. 5 v2 AAC"; the marker is not part of the number."""
        result = self._parse(NAV + [
            "Tit. 11 AAC - Natural Resources", "Part 6 - Lands", "Chapter 71 - Timber and Material Sales",
            "Tit. 11, pt. 6, ch. 71, art. 5 v2 AAC - Log Brands",
        ])
        assert result["hierarchy_level"] == "article"
        assert result["aac_title"] == "11"
        assert result["aac_title_name"] == "Natural Resources"
        assert result["aac_chapter"] == "71"
        assert result["aac_chapter_name"] == "Timber and Material Sales"
        assert result["aac_article"] == "5"
        assert result["aac_article_name"] == "Log Brands"

    def test_version_marker_on_part_label(self):
        result = self._parse(NAV + ["Title 6 - Governor's Office", "Tit. 6, pt. 10 v1 AAC - Election Precincts"])
        assert result["hierarchy_level"] == "part"
        assert result["aac_part"] == "10"
        assert result["aac_part_name"] == "Election Precincts"

    def test_run_of_reserved_articles(self):
        result = self._parse(NAV + ["Title 2 - Administration", "Chapter 07 - Personnel",
                                    "Tit. 2, ch. 07, arts. 12 - 18 AAC - Reserved"])
        assert result["hierarchy_level"] == "article"
        assert result["aac_chapter"] == "07"
        assert result["aac_chapter_name"] == "Personnel"
        assert result["aac_article"] == "12-18"
        assert result["aac_article_name"] == "Reserved"

    def test_run_of_deleted_chapters(self):
        result = self._parse(NAV + ["Tit. 3 AAC - Commerce", "Part 9 - Banking",
                                    "Tit. 3, pt. 9, chs. 60 - 70 AAC - Deleted"])
        assert result["hierarchy_level"] == "chapter"
        assert result["aac_part"] == "9"
        assert result["aac_part_name"] == "Banking"
        assert result["aac_chapter"] == "60-70"

    def test_section_label_with_stray_as_prefix(self):
        result = self._parse(NAV + [TITLE, PART, CHAPTER, "AS 7 AAC 46.105 - Administrative fees"])
        assert result["hierarchy_level"] == "section"
        assert result["aac_section"] == "46.105"
        assert result["aac_section_name"] == "Administrative fees"

    def test_run_of_reserved_sections_is_filed_under_the_first(self):
        result = self._parse(NAV + [TITLE, PART, CHAPTER, "7 AAC 46.261. - 7 AAC 46.291 - Reserved"])
        assert result["hierarchy_level"] == "section"
        assert result["aac_section"] == "46.261"
        assert result["aac_section_name"] == "7 AAC 46.291 - Reserved"

    def test_mistyped_section_label_falls_back_to_the_url(self):
        from scripts.ak_regulations_scraper import apply_section_url_fallback
        hierarchy = self._parse(NAV + ["Title 18 - Environmental Conservation", "Chapter 78 - Underground Storage Tanks",
                                       "Article 3 - Operators", "18 A AC 78.365 AAC - Requirements for operator training"])
        assert hierarchy["hierarchy_level"] == "article"
        apply_section_url_fallback("https://www.law.cornell.edu/regulations/alaska/18-AAC-78.365", hierarchy)
        assert hierarchy["hierarchy_level"] == "section"
        assert hierarchy["aac_section"] == "78.365"
        assert hierarchy["aac_section_name"] == "Requirements for operator training"
        assert hierarchy["aac_article"] == "3"

    def test_zero_padded_chapter_is_kept_as_written(self):
        result = self._parse(NAV + [TITLE, "Part 1 - Administration", "Chapter 05 - Fees", "7 AAC 05.010 - Fees"])
        assert result["aac_chapter"] == "05"
        assert result["aac_section"] == "05.010"

    def test_range_suffix_is_stripped_from_names(self):
        result = self._parse(NAV + [TITLE, "Part 1 - Administration (Chapter 05 to 13)"])
        assert result["aac_part_name"] == "Administration"

    def test_section_symbol_prefix(self):
        result = self._parse(NAV + [TITLE, CHAPTER, "§ 7 AAC 46.990 - Definitions"])
        assert result["aac_section"] == "46.990"

    def test_index_page_has_no_level(self):
        result = self._parse(NAV)
        assert result["hierarchy_level"] is None
        assert result["aac_title"] is None

    def test_no_breadcrumb(self):
        from scripts.ak_regulations_scraper import parse_breadcrumb
        result = parse_breadcrumb(BeautifulSoup("<html><body><h1>x</h1></body></html>", "html.parser"))
        assert result["hierarchy_level"] is None
        assert result["hierarchy_path"] is None


# ---------------------------------------------------------------------------
# Scraper: URL handling and records
# ---------------------------------------------------------------------------

BASE = "https://www.law.cornell.edu/regulations/alaska"


class TestClassifyUrl:
    @pytest.mark.parametrize("path,expected", [
        ("/title-7", "title"),
        ("/title-7/part-3", "part"),
        ("/title-7/part-3/chapter-46", "chapter"),
        ("/title-7/chapter-36", "chapter"),
        ("/title-7/part-3/chapter-43/article-1", "article"),
        ("/7-AAC-46.021", "regulation"),
        ("/18-AAC-50.040", "regulation"),
        ("", "unknown"),
    ])
    def test_classify(self, path, expected):
        from scripts.ak_regulations_scraper import classify_url
        assert classify_url(BASE + path) == expected


class TestBadContent:
    def test_bad_url(self):
        from scripts.ak_regulations_scraper import is_bad_url
        assert is_bad_url(BASE + "/www.epa.gov/something")
        assert not is_bad_url(BASE + "/7-AAC-46.021")
        assert not is_bad_url("https://www.epa.gov/x")

    def test_index_page(self):
        from scripts.ak_regulations_scraper import is_index_page_content
        assert is_index_page_content("Alaska Administrative Code", "Alaska Administrative Code\nTitle 1 - General")
        assert not is_index_page_content("7 AAC 46.021 - State options", "(a) The department")
        assert not is_index_page_content("", "")


class TestBuildRecord:
    def test_section_record(self):
        from scripts.ak_regulations_scraper import build_record, AK_HIERARCHY_FIELDS
        record = build_record(BASE + "/7-AAC-46.021", _page(NAV + [TITLE, PART, CHAPTER, SECTION], SECTION))
        assert record["title"] == SECTION
        assert record["url_type"] == "section"
        assert record["hierarchy_level"] == "section"
        assert "administer the program" in record["cleaned_content"]
        assert set(AK_HIERARCHY_FIELDS) <= set(record)

    def test_index_page_is_dropped(self):
        from scripts.ak_regulations_scraper import build_record
        html = _page(NAV, "Alaska Administrative Code", "<p>Alaska Administrative Code</p><p>Title 1 - General Provisions</p>")
        assert build_record(BASE + "/missing", html) is None

    def test_process_cached_file(self, tmp_path):
        from scripts.ak_regulations_scraper import process_cached_file
        good = tmp_path / "good.json"
        good.write_text(json.dumps({
            "url": BASE + "/7-AAC-46.021",
            "html": _page(NAV + [TITLE, PART, CHAPTER, SECTION], SECTION),
        }), encoding="utf-8")
        assert process_cached_file(str(good))["aac_section"] == "46.021"

        progress = tmp_path / "progress.json"
        progress.write_text(json.dumps({"visited_urls": []}), encoding="utf-8")
        assert process_cached_file(str(progress)) is None

        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        assert process_cached_file(str(broken)) is None


class TestScraper:
    @pytest.fixture
    def scraper(self, tmp_path):
        from scripts.ak_regulations_scraper import AKRegulationsScraper
        return AKRegulationsScraper(cache_dir=str(tmp_path))

    def test_find_regulation_links(self, scraper):
        html = """
        <a href="/regulations/alaska/7-AAC-46.010">§ 7 AAC 46.010 - Administration</a>
        <a href="/regulations/alaska/7-AAC-46.010#notes">notes</a>
        <a href="/regulations/alaska/title-7/part-3/chapter-46">Chapter 46</a>
        <a href="/regulations/new-jersey/title-8">NJ</a>
        <a href="/cfr/text/7/273.1">7 CFR 273.1</a>
        <a href="https://www.epa.gov/x">EPA</a>
        <a href="#top">Top</a>
        <a href="/regulations/alaska/title-9"></a>
        """
        links = scraper.find_regulation_links(BeautifulSoup(html, "html.parser"), BASE + "/title-7")
        urls = [link["url"] for link in links]
        assert BASE + "/7-AAC-46.010" in urls
        assert BASE + "/title-7/part-3/chapter-46" in urls
        assert all("/regulations/alaska/" in u and "#" not in u for u in urls)
        assert not any("new-jersey" in u or "cfr" in u or "epa.gov" in u for u in urls)
        assert {link["type"] for link in links} == {"regulation", "chapter"}

    def test_visited_links_are_skipped(self, scraper):
        scraper.visited_urls.add(BASE + "/7-AAC-46.010")
        soup = BeautifulSoup('<a href="/regulations/alaska/7-AAC-46.010">x</a>', "html.parser")
        assert scraper.find_regulation_links(soup, BASE) == []

    def test_link_parents_by_breadcrumb(self, scraper):
        prefix = " > ".join(NAV)
        data = [
            {"source_index": 0, "hierarchy_level": "title", "hierarchy_path": f"{prefix} > {TITLE}", "aac_title": "7"},
            {"source_index": 1, "hierarchy_level": "part", "hierarchy_path": f"{prefix} > {TITLE} > {PART}", "aac_title": "7"},
            {"source_index": 2, "hierarchy_level": "chapter", "hierarchy_path": f"{prefix} > {TITLE} > {PART} > {CHAPTER}",
             "aac_title": "7", "aac_chapter": "46"},
            {"source_index": 3, "hierarchy_level": "section",
             "hierarchy_path": f"{prefix} > {TITLE} > {PART} > {CHAPTER} > {SECTION}", "aac_title": "7", "aac_chapter": "46"},
        ]
        linked = {d["source_index"]: d.get("parent_source_index") for d in scraper.link_parent_source_indices(data)}
        assert linked == {0: None, 1: 0, 2: 1, 3: 2}

    def test_section_falls_back_to_chapter(self, scraper):
        data = [
            {"source_index": 5, "hierarchy_level": "chapter", "hierarchy_path": "A > Chapter 05 - Fees",
             "aac_title": "7", "aac_chapter": "05"},
            {"source_index": 6, "hierarchy_level": "section", "hierarchy_path": "Unmatched > 7 AAC 05.010 - Fees",
             "aac_title": "7", "aac_chapter": "5"},
        ]
        assert scraper.link_parent_source_indices(data)[1]["parent_source_index"] == 5

    def test_pipeline_config(self):
        from scripts.ak_regulations_scraper import FullPipeline, AK_HIERARCHY_FIELDS
        assert FullPipeline.state_code == "AK"
        assert FullPipeline.hierarchy_prefix == "aac"
        assert FullPipeline.hierarchy_fields == AK_HIERARCHY_FIELDS


# ---------------------------------------------------------------------------
# Cross-reference patterns
# ---------------------------------------------------------------------------

def _matches(text, ref_type):
    from scripts.cross_references.patterns import extract_all_matches
    return [m for m in extract_all_matches(text) if m.ref_type == ref_type]


class TestAacPattern:
    @pytest.fixture
    def aac(self):
        from scripts.cross_references.patterns import RefType
        return RefType.AAC

    def test_section(self, aac):
        (m,) = _matches("as required by 7 AAC 46.021.", aac)
        assert m.normalized == "7 AAC 46.021"
        assert m.raw_text == "7 AAC 46.021"
        assert m.components["state"] == "AK"

    def test_subsection_is_stripped_from_normalized(self, aac):
        (m,) = _matches("under 3 AAC 306.705(b)(2)(A), the board", aac)
        assert m.normalized == "3 AAC 306.705"
        assert m.raw_text == "3 AAC 306.705(b)(2)(A)"

    def test_chapter_reference(self, aac):
        (m,) = _matches("the requirements of 18 AAC 50 apply", aac)
        assert m.normalized == "18 AAC 50"
        assert m.components["is_chapter_ref"] is True

    def test_range_gives_both_ends(self, aac):
        found = _matches("18 AAC 50.040 - 18 AAC 50.060", aac)
        assert [m.normalized for m in found] == ["18 AAC 50.040", "18 AAC 50.060"]

    def test_lowercase_is_not_a_citation(self, aac):
        assert _matches("7 aac 46.021", aac) == []

    def test_other_states_unaffected(self, aac):
        assert _matches("See N.J.A.C. 8:43-1.2 and 18 NYCRR 505.14.", aac) == []


class TestAlaskaStatutePattern:
    @pytest.fixture
    def stat(self):
        from scripts.cross_references.patterns import RefType
        return RefType.AK_STATUTE

    def test_section(self, stat):
        (m,) = _matches("Authority: AS 47.25.975", stat)
        assert m.normalized == "AS 47.25.975"
        assert m.components == {
            "title": "47", "chapter": "25", "section": "975",
            "subsection": None, "is_chapter_ref": False, "state": "AK",
        }

    def test_subsection(self, stat):
        (m,) = _matches("under AS 47.25.975(b),", stat)
        assert m.normalized == "AS 47.25.975"
        assert m.components["subsection"] == "(b)"

    def test_chapter_reference(self, stat):
        (m,) = _matches("AS 44.62 (Administrative Procedure Act)", stat)
        assert m.normalized == "AS 44.62"
        assert m.components["is_chapter_ref"] is True

    def test_prose_as_is_not_a_citation(self, stat):
        assert _matches("as 12.34.567 units, and as much AS possible", stat) == []


# ---------------------------------------------------------------------------
# Section notes (History / Authority)
# ---------------------------------------------------------------------------

NOTES_HTML = """
<div class="statereg-notes"><h2>Notes</h2>
<div class="statereg-note"><note><span>7
   AAC 46.021</span></note></div>
<div class="statereg-note"><note>Eff. 12/26/86, Register
   100; am 4/10/91, Register 118</note></div>
<div class="statereg-note"><note><p><strong>Authority:</strong><span>AS
   <span>47.25.975</span></span></p><p>AS 47.25.980</p></note></div>
</div>
"""


class TestNotes:
    def _record(self, body_html):
        from scripts.ak_regulations_scraper import build_record
        html = (
            "<html><body><ol class='breadcrumb'>"
            + "".join(f"<li>{b}</li>" for b in NAV + [TITLE, PART, CHAPTER, SECTION])
            + f"</ol><h1>{SECTION}</h1><div id='content'><p>Site chrome</p>{body_html}{NOTES_HTML}</div></body></html>"
        )
        return build_record(BASE + "/7-AAC-46.021", html)

    def test_notes_are_appended_after_the_body(self):
        content = self._record("<div class='statereg-text'><p>(a) The department will act.</p></div>")["cleaned_content"]
        body, notes = content.split("\n\nNotes\n")
        assert body == "(a) The department will act."
        assert notes.splitlines() == [
            "Eff. 12/26/86, Register 100; am 4/10/91, Register 118",
            "Authority: AS 47.25.975 AS 47.25.980",
        ]

    def test_repealed_section_is_notes_only(self):
        """A section page with no body must not fall back to page chrome."""
        content = self._record("")["cleaned_content"]
        assert content.startswith("Notes\nEff. 12/26/86")
        assert "Site chrome" not in content

    def test_page_without_notes_is_unchanged(self):
        from scripts.ak_regulations_scraper import build_record
        record = build_record(BASE + "/7-AAC-46.021", _page(NAV + [TITLE, PART, CHAPTER, SECTION], SECTION))
        assert "Notes" not in record["cleaned_content"]


class TestSectionVersions:
    """LII publishes two pages when an amendment has a delayed effective date."""

    OLD = "12 AAC 19.130 - [Effective until 7/1/2025] Supervised experience"
    NEW = "12 AAC 19.130 - [Effective 7/1/2025] Supervised experience"

    def test_old_version_is_superseded_from_the_boundary_date(self):
        from datetime import date
        from scripts.ak_regulations_scraper import version_exclusion_reason
        assert version_exclusion_reason(self.OLD, date(2025, 6, 30)) is None
        assert "Superseded" in version_exclusion_reason(self.OLD, date(2025, 7, 1))
        assert "Superseded" in version_exclusion_reason(self.OLD, date(2026, 12, 10))

    def test_new_version_is_excluded_until_it_takes_effect(self):
        from datetime import date
        from scripts.ak_regulations_scraper import version_exclusion_reason
        assert "Future" in version_exclusion_reason(self.NEW, date(2025, 6, 30))
        assert version_exclusion_reason(self.NEW, date(2025, 7, 1)) is None

    def test_exactly_one_version_is_in_force_on_any_day(self):
        from datetime import date
        from scripts.ak_regulations_scraper import version_exclusion_reason
        for day in (date(2025, 6, 30), date(2025, 7, 1), date(2025, 7, 2)):
            in_force = [t for t in (self.OLD, self.NEW) if version_exclusion_reason(t, day) is None]
            assert len(in_force) == 1

    def test_unmarked_and_malformed_titles_are_kept(self):
        from datetime import date
        from scripts.ak_regulations_scraper import version_exclusion_reason
        today = date(2026, 12, 10)
        assert version_exclusion_reason("7 AAC 46.021 - State options", today) is None
        assert version_exclusion_reason("7 AAC 46.020 - Head of household [Repealed]", today) is None
        assert version_exclusion_reason("1 AAC 1.1 - [Effective until 13/45/2025] X", today) is None
        assert version_exclusion_reason(None, today) is None
