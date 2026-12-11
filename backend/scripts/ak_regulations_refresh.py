#!/usr/bin/env python3
"""
Refresh stale Alaska Administrative Code sections from the akleg.gov snapshot.

The AAC is scraped from Cornell LII (ak_regulations_scraper.py), which updates
quarterly and so lags the official code. The `law.sqlite` snapshot used for the
Alaska Statutes (see ak_statutes.py) also holds the AAC as published at
akleg.gov, current to the latest monthly Register.

This script does NOT replace the Cornell text wholesale. Each source has its own
flaws: Cornell has stale sections and the odd typo, while the snapshot drops
some tables and word spacing. It replaces a section only when the snapshot is
demonstrably newer:

  - the snapshot's Register number is higher than the latest Register in the
    section's Notes block, and
  - the wording differs (ignoring case, spacing and punctuation), and
  - the snapshot marks the section active, and
  - the replacement would not lose a table the Cornell text has.

Usage:
    python ak_regulations_refresh.py                       # dry run: report only
    python ak_regulations_refresh.py --execute             # update section text
    python ak_regulations_refresh.py --execute --reset-analysis
    python ak_regulations_refresh.py --snapshot path/to/law.sqlite
    python ak_regulations_refresh.py --citation "7 AAC 50.825" "12 AAC 52.430" --execute
    python ak_regulations_refresh.py --citation-file citations.txt --execute

    python ak_regulations_refresh.py --add-missing         # dry run: list sections to add
    python ak_regulations_refresh.py --add-missing --execute

    python ak_regulations_refresh.py --fix-authority       # dry run: list notes to correct
    python ak_regulations_refresh.py --fix-authority --execute

--citation refreshes the named sections even when the snapshot is not at a
newer Register. Use it for sections whose Cornell text is known to be wrong
(garbled words, unfilled "{effective date}" placeholders, old text left in).
The other three tests still apply.

--add-missing adds sections the snapshot has in force that Cornell does not have
at all (new sections adopted since Cornell's last update). A new section goes
under the article whose existing section numbers span it; when no article
does, it goes directly under its chapter. Sections whose chapter is not in the
database are reported and left out.

--fix-authority leaves the text alone and corrects Authority notes. Cornell
writes out the official note's shortened citations and sometimes gets them
wrong ("AS 03.09.076" for AS 03.05.076). A note is replaced only when it names
a statute that is repealed, renumbered or not in the snapshot, the official
note does not, and the official note names the same number of other statutes
in its place. Follow it with ak_statutes.py --links-only.

--reset-analysis also clears each refreshed section's summary and deletes its
compliance matches and analyses, so the next summarization, regex scan and
research pipeline runs redo them against the new text. Without it the old
summary and findings stay attached to text they no longer describe.
"""

import argparse
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from config import DATA_DIR
from lib.db import get_db_connection
from scripts.ak_statutes import resolve_snapshot_path

SNAPSHOT_KIND = 'aac'
REFRESH_REPORT_FILE = DATA_DIR / 'ak_regulations_refresh.json'
MISSING_REPORT_FILE = DATA_DIR / 'ak_regulations_added.json'

_NOTES_SPLIT_PATTERN = re.compile(r'\n?Notes\n')
_REGISTER_PATTERN = re.compile(r'Register (\d{1,3})\b')
_WORD_PATTERN = re.compile(r'[a-z0-9$%]+')
_STATUTE_PATTERN = re.compile(r'AS \d{2}\.\d{2}\.\d{3}')
_STATUTE_TOKEN_PATTERN = re.compile(r'AS \d{2}\.\d{2}\.\d{3}(?:\([^)\s]+\))*')
_AUTHORITY_PREFIX = 'Authority:'
_DEAD_STATUTE_STATUSES = ('repealed', 'renumbered', None)
_CITATION_PATTERN = re.compile(r'^(\d+) AAC (\d+)\.(\d+)$')
AKLEG_SECTION_URL = 'https://www.akleg.gov/basis/aac.asp#{title}.{chapter}.{number}'
_PARENT_COLUMNS = ('aac_title', 'aac_title_name', 'aac_part', 'aac_part_name', 'aac_chapter',
                   'aac_chapter_name', 'aac_article', 'aac_article_name')


def split_notes(content: Optional[str]) -> tuple[str, str]:
    """Split a section's content into (body, notes). Notes is '' when absent."""
    parts = _NOTES_SPLIT_PATTERN.split(content or '', maxsplit=1)
    return parts[0], (parts[1] if len(parts) > 1 else '')


def latest_register(notes: str) -> Optional[int]:
    """Highest Alaska Administrative Register number in a history note."""
    registers = [int(n) for n in _REGISTER_PATTERN.findall(notes or '')]
    return max(registers) if registers else None


def wording(text: Optional[str]) -> List[str]:
    """The words of a text, ignoring case, spacing and punctuation."""
    return _WORD_PATTERN.findall((text or '').lower())


def parse_authority(raw: Optional[str]) -> List[str]:
    """The snapshot stores authority as a JSON list of 'AS 08.01.065' strings."""
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(v) for v in values] if isinstance(values, list) else []


def build_content(text: str, history: Optional[str], authority: List[str]) -> str:
    """Section content in the scraper's layout: body, then a Notes block."""
    notes = []
    if history and history.strip():
        notes.append(history.strip())
    if authority:
        notes.append('Authority: ' + ' '.join(authority))
    body = (text or '').strip()
    return f"{body}\n\nNotes\n" + '\n'.join(notes) if notes else body


def corrected_authority(notes: str, official: List[str],
                        statute_status: Dict[str, str]) -> Optional[tuple[str, str]]:
    """
    (old line, new line) when a section's Authority note should be replaced.

    official is the snapshot's list of statutes. The new line follows its
    order and keeps a subsection our note gives, such as "AS 36.30.015(f)",
    which the snapshot leaves off.
    """
    old_line = next((line for line in (notes or '').split('\n')
                     if line.startswith(_AUTHORITY_PREFIX)), None)
    theirs = _STATUTE_PATTERN.findall(' '.join(official))
    if old_line is None or not theirs:
        return None
    our_tokens = {_STATUTE_PATTERN.match(token).group(): token
                  for token in _STATUTE_TOKEN_PATTERN.findall(old_line)}
    only_ours = [s for s in our_tokens if s not in theirs]
    only_theirs = [s for s in theirs if s not in our_tokens]
    if not only_ours or len(only_ours) != len(only_theirs):
        return None
    if not any(statute_status.get(s) in _DEAD_STATUTE_STATUSES for s in only_ours):
        return None
    if any(statute_status.get(s) in _DEAD_STATUTE_STATUSES for s in only_theirs):
        return None
    new_line = f"{_AUTHORITY_PREFIX} " + ' '.join(our_tokens.get(s, s) for s in dict.fromkeys(theirs))
    return old_line, new_line


def find_authority_fixes(snapshot: Dict[str, Dict], statute_status: Dict[str, str]) -> List[Dict]:
    """Sections in force whose Authority note Cornell wrote out wrongly."""
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, citation, content FROM regulatory_documents
                WHERE jurisdiction = 'AK' AND type = 'regulation' AND hierarchy_level = 'section'
                ORDER BY id
            """)
            documents = cur.fetchall()
    finally:
        conn.close()

    fixes = []
    for doc_id, citation, content in documents:
        row = snapshot.get(citation)
        if row is None or row.get('status') != 'active':
            continue
        _, notes = split_notes(content)
        lines = corrected_authority(notes, parse_authority(row.get('authority')), statute_status)
        if lines:
            fixes.append({'id': doc_id, 'citation': citation, 'old': lines[0], 'new': lines[1]})
    return fixes


def apply_authority_fixes(fixes: List[Dict]) -> int:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    updated, start = 0, time.time()
    try:
        with conn.cursor() as cur:
            for done, fix in enumerate(fixes, 1):
                cur.execute("""
                    UPDATE regulatory_documents SET content = replace(content, %s, %s)
                    WHERE id = %s AND jurisdiction = 'AK'
                """, (fix['old'], fix['new'], fix['id']))
                updated += cur.rowcount
                if done % 100 == 0 or done == len(fixes):
                    rate = done / max(time.time() - start, 0.001)
                    print(f"  Corrected {done}/{len(fixes)} notes, ETA: {(len(fixes) - done) / rate:.0f}s")
        conn.commit()
    finally:
        conn.close()
    return updated


def read_statute_status(snapshot_path: Path) -> Dict[str, str]:
    """Status of every Alaska Statutes section in the snapshot ('AS 08.01.065')."""
    conn = sqlite3.connect(f"file:{snapshot_path.as_posix()}?mode=ro", uri=True)
    try:
        return {citation: status for citation, status in conn.execute(
            "SELECT citation, status FROM sections WHERE kind = 'statutes'")}
    finally:
        conn.close()


def refresh_reason(db_content: str, snapshot_row: Dict, require_newer: bool = True) -> Optional[str]:
    """
    Say why a section should NOT be refreshed, or None if it should.

    Returning the reason (rather than a bool) lets the dry run report how many
    sections fell out at each test. require_newer=False skips the Register
    comparison, for sections named with --citation because the Cornell text is
    known to be wrong at the same Register (garbled words, leftover old text).
    """
    if snapshot_row.get('status') != 'active':
        return 'snapshot not active'
    body, notes = split_notes(db_content)
    if require_newer:
        db_register = latest_register(notes)
        snapshot_register = snapshot_row.get('register')
        if db_register is None or snapshot_register is None:
            return 'no register to compare'
        if snapshot_register <= db_register:
            return 'not newer'
    if wording(body) == wording(snapshot_row.get('text')):
        return 'same wording'
    if '|' in body and '|' not in (snapshot_row.get('text') or ''):
        return 'would lose a table'
    return None


def read_snapshot(snapshot_path: Path) -> Dict[str, Dict]:
    """AAC sections from the snapshot, keyed by citation ('7 AAC 46.021')."""
    conn = sqlite3.connect(f"file:{snapshot_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT citation, heading, text, history, status, authority, register "
            "FROM sections WHERE kind = ?", (SNAPSHOT_KIND,)).fetchall()
    finally:
        conn.close()
    return {row['citation']: dict(row) for row in rows}


def find_stale_sections(snapshot: Dict[str, Dict],
                        citations: Optional[List[str]] = None) -> tuple[List[Dict], Dict[str, int]]:
    """
    Compare every analyzable AK section with the snapshot.

    With citations, compare only those sections and do not require the
    snapshot to carry a newer Register.
    """
    wanted = set(citations) if citations else None
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, citation, content FROM regulatory_documents
                WHERE jurisdiction = 'AK' AND type = 'regulation' AND hierarchy_level = 'section'
                  AND (exclude_from_analysis = FALSE OR exclude_from_analysis IS NULL)
                ORDER BY id
            """)
            documents = cur.fetchall()
    finally:
        conn.close()

    stale, skipped = [], {}
    for doc_id, citation, content in documents:
        if wanted is not None and citation not in wanted:
            continue
        row = snapshot.get(citation)
        reason = 'not in snapshot' if row is None else refresh_reason(
            content or '', row, require_newer=wanted is None)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        _, notes = split_notes(content)
        stale.append({
            'id': doc_id,
            'citation': citation,
            'db_register': latest_register(notes),
            'snapshot_register': row['register'],
            'heading': (row.get('heading') or '').strip().rstrip('.'),
            'content': build_content(row['text'], row.get('history'), parse_authority(row.get('authority'))),
        })
    return stale, skipped


def parse_citation(citation: str) -> Optional[tuple[str, str, str]]:
    """'20 AAC 25.1000' -> ('20', '25', '1000'). None for any other form."""
    match = _CITATION_PATTERN.match(citation or '')
    return (match.group(1), match.group(2), match.group(3)) if match else None


def choose_parent(number: int, articles: List[Dict], chapter_id: int) -> int:
    """
    The document a new section belongs under.

    `articles` holds, for each article of the chapter, its id and the lowest
    and highest section numbers already in it. A number inside one article's
    span goes to that article. A number outside every span may open an article
    the database does not have, so it goes under the chapter rather than into
    a neighbouring article it may not belong to.
    """
    for article in articles:
        if article['low'] <= number <= article['high']:
            return article['id']
    return chapter_id


def find_missing_sections(snapshot: Dict[str, Dict]) -> tuple[List[Dict], List[str]]:
    """
    Sections in force in the snapshot that the database does not have.

    Returns (sections ready to insert, citations left out because their
    chapter is not in the database or the citation could not be parsed).
    """
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.citation, s.parent_id, p.hierarchy_level, s.aac_title, s.aac_chapter
                FROM regulatory_documents s
                JOIN regulatory_documents p ON p.id = s.parent_id
                WHERE s.jurisdiction = 'AK' AND s.type = 'regulation' AND s.hierarchy_level = 'section'
            """)
            sections = cur.fetchall()
            cur.execute(f"""
                SELECT id, hierarchy_level, hierarchy_path, {', '.join(_PARENT_COLUMNS)}
                FROM regulatory_documents
                WHERE jurisdiction = 'AK' AND type = 'regulation' AND hierarchy_level IN ('chapter', 'article')
            """)
            columns = [d[0] for d in cur.description]
            parents = {row[0]: dict(zip(columns, row)) for row in cur.fetchall()}
            cur.execute("SELECT COALESCE(MAX(source_index), 0) FROM regulatory_documents "
                        "WHERE jurisdiction = 'AK' AND type = 'regulation'")
            next_index = cur.fetchone()[0] + 1
    finally:
        conn.close()

    existing = {row[0] for row in sections}
    chapters = {(p['aac_title'], p['aac_chapter']): p['id']
                for p in parents.values() if p['hierarchy_level'] == 'chapter'}
    spans: Dict[tuple, Dict[int, Dict]] = {}
    for citation, parent_id, parent_level, title, chapter in sections:
        parsed = parse_citation(citation)
        if parent_level != 'article' or parsed is None:
            continue
        number = int(parsed[2])
        span = spans.setdefault((title, chapter), {}).setdefault(
            parent_id, {'id': parent_id, 'low': number, 'high': number})
        span['low'], span['high'] = min(span['low'], number), max(span['high'], number)

    missing, left_out = [], []
    for citation in sorted(snapshot):
        row = snapshot[citation]
        if citation in existing or row.get('status') != 'active' or not (row.get('text') or '').strip():
            continue
        parsed = parse_citation(citation)
        chapter_id = chapters.get(parsed[:2]) if parsed else None
        if parsed is None or chapter_id is None:
            left_out.append(citation)
            continue
        title, chapter, number = parsed
        parent = parents[choose_parent(int(number), list(spans.get((title, chapter), {}).values()), chapter_id)]
        heading = (row.get('heading') or '').strip().rstrip('.')
        doc_title = f"{citation} - {heading}" if heading else citation
        missing.append({
            'source_index': next_index + len(missing),
            'citation': citation,
            'title': doc_title,
            'heading': heading,
            'url': AKLEG_SECTION_URL.format(title=title, chapter=chapter, number=number),
            'content': build_content(row['text'], row.get('history'), parse_authority(row.get('authority'))),
            'parent_id': parent['id'],
            'parent_level': parent['hierarchy_level'],
            'hierarchy_path': f"{parent['hierarchy_path']} > {doc_title}",
            'aac_section': f"{chapter}.{number}",
            **{column: parent[column] for column in _PARENT_COLUMNS},
        })
    return missing, left_out


def insert_missing(missing: List[Dict]) -> int:
    """Insert the new sections. Safe to re-run: a URL already present is skipped."""
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    inserted = 0
    start = time.time()
    try:
        with conn.cursor() as cur:
            for done, section in enumerate(missing, 1):
                cur.execute(f"""
                    INSERT INTO regulatory_documents
                        (source_index, type, jurisdiction, title, url, url_type, content, parent_id,
                         hierarchy_level, hierarchy_path, short_title, level_identifier, citation,
                         regulatory_status, aac_section, aac_section_name, {', '.join(_PARENT_COLUMNS)})
                    VALUES (%s, 'regulation', 'AK', %s, %s, 'section', %s, %s,
                            'section', %s, %s, %s, %s,
                            'active', %s, %s, {', '.join(['%s'] * len(_PARENT_COLUMNS))})
                    ON CONFLICT (url) DO NOTHING
                """, (section['source_index'], section['title'], section['url'], section['content'],
                      section['parent_id'], section['hierarchy_path'], section['heading'] or None,
                      section['aac_section'], section['citation'], section['aac_section'],
                      section['heading'] or None, *[section[column] for column in _PARENT_COLUMNS]))
                inserted += cur.rowcount
                if done % 50 == 0 or done == len(missing):
                    rate = done / max(time.time() - start, 0.001)
                    print(f"  Added {done}/{len(missing)} sections, ETA: {(len(missing) - done) / rate:.0f}s")
        conn.commit()
    finally:
        conn.close()
    return inserted


def apply_refresh(stale: List[Dict], reset_analysis: bool) -> Dict[str, int]:
    """Write the new text. Optionally clear what was derived from the old text."""
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    counts = {'updated': 0, 'matches_deleted': 0, 'analyses_deleted': 0}
    start = time.time()
    try:
        with conn.cursor() as cur:
            for done, section in enumerate(stale, 1):
                reset = ", summary = NULL, section_type = NULL, keywords = NULL, applies_to = NULL" if reset_analysis else ""
                cur.execute(f"""
                    UPDATE regulatory_documents
                    SET content = %s,
                        title = CASE WHEN %s <> '' THEN %s ELSE title END,
                        aac_section_name = CASE WHEN %s <> '' THEN %s ELSE aac_section_name END,
                        short_title = CASE WHEN %s <> '' THEN %s ELSE short_title END
                        {reset}
                    WHERE id = %s AND jurisdiction = 'AK'
                """, (section['content'],
                      section['heading'], f"{section['citation']} - {section['heading']}",
                      section['heading'], section['heading'],
                      section['heading'], section['heading'],
                      section['id']))
                counts['updated'] += cur.rowcount
                if done % 100 == 0 or done == len(stale):
                    rate = done / max(time.time() - start, 0.001)
                    print(f"  Updated {done}/{len(stale)} sections, ETA: {(len(stale) - done) / rate:.0f}s")
            if reset_analysis:
                ids = [s['id'] for s in stale]
                cur.execute("DELETE FROM compliance_issues WHERE document_id = ANY(%s)", (ids,))
                counts['matches_deleted'] = cur.rowcount
                cur.execute("DELETE FROM compliance_issue_analyses WHERE document_id = ANY(%s)", (ids,))
                counts['analyses_deleted'] = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return counts


def main():
    parser = argparse.ArgumentParser(description='Refresh stale AAC sections from the akleg.gov snapshot')
    parser.add_argument('--snapshot', type=str, help='Path to law.sqlite (default: same as ak_statutes.py)')
    parser.add_argument('--execute', action='store_true', help='Write changes (default is a dry run)')
    parser.add_argument('--reset-analysis', action='store_true',
                        help='Also clear summaries and delete compliance matches and analyses for refreshed sections')
    parser.add_argument('--citation', nargs='+', metavar='CITATION',
                        help='Refresh only these sections (e.g. "7 AAC 50.825"), even when the snapshot '
                             'is not at a newer Register. For sections whose Cornell text is known to be wrong')
    parser.add_argument('--citation-file', type=str, metavar='PATH',
                        help='Like --citation, reading one citation per line from a file')
    parser.add_argument('--fix-authority', action='store_true',
                        help='Correct Authority notes that name a statute the official note does not, '
                             'instead of refreshing')
    parser.add_argument('--add-missing', action='store_true',
                        help='Add sections in force at akleg.gov that the database lacks, instead of refreshing')
    args = parser.parse_args()

    snapshot_path = resolve_snapshot_path(args.snapshot)
    if not snapshot_path.exists():
        print(f"Snapshot not found: {snapshot_path}")
        print("  Pass --snapshot, set $AK_LAW_SNAPSHOT, or copy law.sqlite to the default path")
        sys.exit(1)

    print(f"Reading AAC sections from {snapshot_path} ...")
    snapshot = read_snapshot(snapshot_path)
    print(f"  {len(snapshot)} sections in snapshot")

    if args.fix_authority:
        fixes = find_authority_fixes(snapshot, read_statute_status(snapshot_path))
        print(f"\nAuthority notes to correct: {len(fixes)}")
        for fix in fixes[:5]:
            print(f"  e.g. {fix['citation']}: {fix['old']}\n       -> {fix['new']}")
        if not args.execute:
            print("\nDry run. Pass --execute to update the database.")
            return
        print(f"\nCorrected {apply_authority_fixes(fixes)} notes.")
        print("Next: ak_statutes.py --links-only, so the statute links follow the corrected notes.")
        return

    if args.add_missing:
        missing, left_out = find_missing_sections(snapshot)
        under_chapter = sum(1 for m in missing if m['parent_level'] == 'chapter')
        print(f"\nSections to add: {len(missing)} ({under_chapter} directly under a chapter)")
        for section in missing[:5]:
            print(f"  e.g. {section['title']}")
        if left_out:
            print(f"  left out (chapter not in database): {', '.join(left_out)}")
        if not args.execute:
            print("\nDry run. Pass --execute to update the database.")
            return
        inserted = insert_missing(missing)
        MISSING_REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        MISSING_REPORT_FILE.write_text(json.dumps(
            [{k: m[k] for k in ('citation', 'parent_id', 'parent_level', 'url')} for m in missing], indent=1))
        print(f"\nAdded {inserted} sections; report written to {MISSING_REPORT_FILE}")
        print("Next: refresh_hierarchy_stats.py --state ak, summarization, cross-reference extraction,")
        print("      ak_statutes.py --links-only, scan_compliance_issues.py --state ak, then the research")
        print("      pipeline (ask before running it).")
        return

    named = list(args.citation or [])
    if args.citation_file:
        named += [line.strip() for line in Path(args.citation_file).read_text(encoding='utf-8').splitlines()
                  if line.strip()]
    stale, skipped = find_stale_sections(snapshot, named or None)
    print(f"\nStale sections to refresh: {len(stale)}")
    for reason, count in sorted(skipped.items(), key=lambda item: -item[1]):
        print(f"  left alone ({reason}): {count}")
    for section in stale[:5]:
        print(f"  e.g. {section['citation']}: Register {section['db_register']} -> {section['snapshot_register']}")

    if not args.execute:
        print("\nDry run. Pass --execute to update the database.")
        return

    counts = apply_refresh(stale, args.reset_analysis)
    REFRESH_REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REFRESH_REPORT_FILE.write_text(json.dumps(
        [{k: s[k] for k in ('id', 'citation', 'db_register', 'snapshot_register')} for s in stale], indent=1))
    print(f"\nUpdated {counts['updated']} sections; report written to {REFRESH_REPORT_FILE}")
    if args.reset_analysis:
        print(f"Deleted {counts['matches_deleted']} compliance matches and {counts['analyses_deleted']} analyses")
        print("Next: re-run summarization, cross-reference extraction, ak_statutes.py --links-only,")
        print("      scan_compliance_issues.py --state ak, then the research pipeline (ask before running it).")


if __name__ == "__main__":
    main()
