"""
Tests for the Alaska Statutes loader (scripts/ak_statutes.py).

The snapshot is a throwaway SQLite file with the same tables as the
alaska-leg-mcp law.sqlite. No network or Postgres calls.
"""
import json
import sqlite3

import pytest


SECTIONS = [
    # kind, key, key_end, citation, title, chapter, title_heading, chapter_heading, heading, text, history, status
    ("statutes", "47.25.975", None, "AS 47.25.975", 47, "47.25", "Welfare, Social Services, and Institutions",
     "Public Assistance", "Food stamp program.", "(a) The department is authorized to implement the food stamp program.",
     "(§ 1 ch 113 SLA 1965)", "active"),
    ("statutes", "1.05.010", None, "AS 01.05.010", 1, "1.05", "General Provisions", "Alaska Statutes",
     "Adoption of revision. [Repealed, § 2 ch 1 SLA 1963.]", "", None, "repealed"),
    ("statutes", "2.10.020", "2.10.030", "AS 02.10.020 – 02.10.030", 2, "2.10", "Aeronautics", "Department Powers",
     "[Repealed, § 6 ch 59 SLA 1982.]", "", None, "repealed"),
    ("statutes", "47.07.030", None, "AS 47.07.030", 47, "47.07", "Welfare, Social Services, and Institutions",
     "Medical Assistance for Needy Persons", "Medical services to be provided.", "", None, "not_published"),
    ("statutes", "bad-key", None, "AS ??", 47, "47.25", None, None, "Broken", "x", None, "active"),
    ("aac", "7.46.021", None, "7 AAC 46.021", 7, "7.46", "Health and Social Services", "Food Stamp Program",
     "State options.", "(a) text", "Eff. 12/26/86", "active"),
]

CHAPTERS = [
    ("statutes", "47.25", 47, "Welfare, Social Services, and Institutions", "Public Assistance", "active"),
    ("statutes", "47.07", 47, "Welfare, Social Services, and Institutions", "Medical Assistance for Needy Persons", "active"),
    ("statutes", "44.62", 44, "State Government", "Administrative Procedure Act", "active"),
    ("aac", "7.46", 7, "Health and Social Services", "Food Stamp Program", "active"),
]


@pytest.fixture
def snapshot(tmp_path):
    path = tmp_path / "law.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE sections (
        id INTEGER PRIMARY KEY, kind TEXT, key TEXT, key_end TEXT, citation TEXT, title INTEGER, chapter TEXT,
        title_heading TEXT, chapter_heading TEXT, heading TEXT, text TEXT, history TEXT, status TEXT)""")
    conn.execute("CREATE TABLE chapters (kind TEXT, chapter TEXT, title INTEGER, title_heading TEXT, heading TEXT, status TEXT)")
    conn.executemany(
        "INSERT INTO sections (kind, key, key_end, citation, title, chapter, title_heading, chapter_heading,"
        " heading, text, history, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", SECTIONS)
    conn.executemany("INSERT INTO chapters VALUES (?,?,?,?,?,?)", CHAPTERS)
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def parsed(snapshot):
    from scripts.ak_statutes import read_snapshot
    statutes, chapters = read_snapshot(snapshot)
    return {s["citation"]: s for s in statutes}, chapters


class TestReadSnapshot:
    def test_only_statutes_with_valid_keys(self, parsed):
        statutes, chapters = parsed
        assert set(statutes) == {"47.25.975", "01.05.010", "02.10.020", "47.07.030"}
        assert {(c["title"], c["chapter"]) for c in chapters} == {("47", "25"), ("47", "07"), ("44", "62")}

    def test_active_section(self, parsed):
        s = parsed[0]["47.25.975"]
        assert s["title"] == "AS 47.25.975 - Food stamp program"
        assert s["aks_title"] == "47" and s["aks_chapter"] == "25" and s["aks_section"] == "975"
        assert s["aks_section_name"] == "Food stamp program"
        assert s["aks_chapter_name"] == "Public Assistance"
        assert s["hierarchy_level"] == "section"
        assert s["hierarchy_path"] == (
            "Title 47 - Welfare, Social Services, and Institutions > Chapter 25 - Public Assistance"
            " > AS 47.25.975 - Food stamp program"
        )
        assert s["content"].endswith("food stamp program.\n\nNotes\nHistory: (§ 1 ch 113 SLA 1965)")
        assert s["url"].endswith("#47.25.975")

    def test_title_is_zero_padded_in_citation_only(self, parsed):
        s = parsed[0]["01.05.010"]
        assert s["aks_title"] == "1"
        assert s["title"].startswith("AS 01.05.010 - Adoption of revision")

    def test_empty_text_gets_a_status_marker(self, parsed):
        statutes, _ = parsed
        assert statutes["01.05.010"]["content"] == "[Repealed]"
        assert statutes["47.07.030"]["content"] == "[Text not published at akleg.gov]"

    def test_range_row_keeps_the_range_in_its_title(self, parsed):
        s = parsed[0]["02.10.020"]
        assert s["title"].startswith("AS 02.10.020 – 02.10.030")
        assert s["aks_section"] == "020"

    def test_source_index_is_dense_and_ordered(self, parsed):
        indices = sorted(s["source_index"] for s in parsed[0].values())
        assert indices == list(range(len(indices)))

    def test_column_widths_fit_the_schema(self, parsed):
        for s in parsed[0].values():
            assert len(s["citation"]) <= 50
            assert len(s["aks_title"]) <= 10 and len(s["aks_chapter"]) <= 20 and len(s["aks_section"]) <= 30


class TestParseSnapshot:
    def test_writes_json(self, snapshot, tmp_path, monkeypatch):
        import scripts.ak_statutes as mod
        out = tmp_path / "out" / "ak_statutes_complete.json"
        monkeypatch.setattr(mod, "AK_STATUTES_COMPLETE_FILE", out)
        payload = mod.parse_snapshot(snapshot)
        assert len(payload["statutes"]) == 4
        assert json.loads(out.read_text(encoding="utf-8")) == payload
        assert mod.load_parsed() == payload

    def test_missing_snapshot(self, tmp_path):
        from scripts.ak_statutes import parse_snapshot
        assert parse_snapshot(tmp_path / "nope.sqlite") is None

    def test_snapshot_is_opened_read_only(self, snapshot):
        from scripts.ak_statutes import read_snapshot
        before = snapshot.read_bytes()
        read_snapshot(snapshot)
        assert snapshot.read_bytes() == before

    def test_resolve_snapshot_path(self, monkeypatch, tmp_path):
        from scripts.ak_statutes import resolve_snapshot_path, SNAPSHOT_ENV_VAR
        from config import AK_LAW_SNAPSHOT_FILE
        monkeypatch.delenv(SNAPSHOT_ENV_VAR, raising=False)
        assert resolve_snapshot_path() == AK_LAW_SNAPSHOT_FILE
        monkeypatch.setenv(SNAPSHOT_ENV_VAR, str(tmp_path / "env.sqlite"))
        assert resolve_snapshot_path() == tmp_path / "env.sqlite"
        assert resolve_snapshot_path(str(tmp_path / "cli.sqlite")) == tmp_path / "cli.sqlite"


class TestContainers:
    def test_titles_and_chapters(self, parsed):
        from scripts.ak_statutes import build_containers
        statutes, chapters = parsed
        titles, chapter_rows = build_containers(statutes.values(), chapters)

        assert [t["citation"] for t in titles] == ["title:1", "title:2", "title:44", "title:47"]
        assert titles[-1]["title"] == "Title 47 - Welfare, Social Services, and Institutions"
        assert all(t["hierarchy_level"] == "title" for t in titles)

        by_citation = {c["citation"]: c for c in chapter_rows}
        # 44.62 has no sections saved; 01.05 and 02.10 appear only on sections
        assert set(by_citation) == {"01.05", "02.10", "44.62", "47.07", "47.25"}
        assert by_citation["47.25"]["title"] == "AS 47.25 - Public Assistance"
        assert by_citation["47.25"]["hierarchy_path"].endswith("> Chapter 25 - Public Assistance")
        assert by_citation["01.05"]["aks_chapter_name"] == "Alaska Statutes"

    def test_every_section_has_a_chapter_and_title(self, parsed):
        from scripts.ak_statutes import build_containers, chapter_citation, title_citation
        statutes, chapters = parsed
        titles, chapter_rows = build_containers(statutes.values(), chapters)
        title_set = {t["citation"] for t in titles}
        chapter_set = {c["citation"] for c in chapter_rows}
        for s in statutes.values():
            assert chapter_citation(s["aks_title"], s["aks_chapter"]) in chapter_set
            assert title_citation(s["aks_title"]) in title_set


class TestExtractCitations:
    def _extract(self, content):
        from scripts.ak_statutes import extract_statute_citations
        return {c["citation"]: c for c in extract_statute_citations(content)}

    def test_authority_note_is_enabling_authority(self):
        found = self._extract(
            "(a) The department will act.\n\nNotes\nEff. 12/26/86, Register 100\nAuthority: AS 47.25.975 AS 47.25.980"
        )
        assert set(found) == {"47.25.975", "47.25.980"}
        assert {c["link_type"] for c in found.values()} == {"enabling_authority"}

    def test_body_mentions_are_classified_from_context(self):
        found = self._extract("In this chapter, \"board\" has the meaning given in AS 08.01.010(a). See also AS 44.62.")
        assert found["08.01.010"]["link_type"] == "definition"
        assert found["08.01.010"]["is_chapter_ref"] is False
        assert found["44.62"]["is_chapter_ref"] is True

    def test_title_is_normalized_to_two_digits(self):
        assert set(self._extract("under AS 8.01.010 and AS 08.01.010")) == {"08.01.010"}

    def test_authority_wins_over_a_body_mention(self):
        found = self._extract("See AS 47.25.975 for details.\n\nNotes\nAuthority: AS 47.25.975")
        assert found["47.25.975"]["link_type"] == "enabling_authority"

    def test_authority_word_in_body_is_not_the_note(self):
        found = self._extract("Authority: the commissioner. See AS 47.25.975.")
        assert found["47.25.975"]["link_type"] != "enabling_authority"

    def test_no_citations(self):
        assert self._extract("as 12.34.567 is prose; 7 AAC 46.021 is a regulation") == {}
        assert self._extract("") == {}


class TestMatchCitation:
    STATUTES = {"47.25.975": 10}
    CHAPTERS = {"47.25": 2, "44.62": 3}

    def _match(self, citation, is_chapter_ref=False):
        from scripts.ak_statutes import match_citation
        return match_citation({"citation": citation, "is_chapter_ref": is_chapter_ref}, self.STATUTES, self.CHAPTERS)

    def test_section(self):
        assert self._match("47.25.975") == (10, "matched", None)

    def test_chapter(self):
        assert self._match("44.62", is_chapter_ref=True) == (3, "matched", None)

    def test_missing_section_in_known_chapter_is_obsolete(self):
        statute_id, status, notes = self._match("47.25.999")
        assert (statute_id, status) == (None, "obsolete")
        assert "AS 47.25" in notes

    def test_unknown_chapter_is_unmatched(self):
        assert self._match("99.01.010") == (None, "unmatched", None)
        assert self._match("99.01", is_chapter_ref=True) == (None, "unmatched", None)
