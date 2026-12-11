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

_NOTES_SPLIT_PATTERN = re.compile(r'\n?Notes\n')
_REGISTER_PATTERN = re.compile(r'Register (\d{1,3})\b')
_WORD_PATTERN = re.compile(r'[a-z0-9$%]+')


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


def refresh_reason(db_content: str, snapshot_row: Dict) -> Optional[str]:
    """
    Say why a section should NOT be refreshed, or None if it should.

    Returning the reason (rather than a bool) lets the dry run report how many
    sections fell out at each test.
    """
    if snapshot_row.get('status') != 'active':
        return 'snapshot not active'
    body, notes = split_notes(db_content)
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


def find_stale_sections(snapshot: Dict[str, Dict]) -> tuple[List[Dict], Dict[str, int]]:
    """Compare every analyzable AK section with the snapshot."""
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
        row = snapshot.get(citation)
        reason = 'not in snapshot' if row is None else refresh_reason(content or '', row)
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
    args = parser.parse_args()

    snapshot_path = resolve_snapshot_path(args.snapshot)
    if not snapshot_path.exists():
        print(f"Snapshot not found: {snapshot_path}")
        print("  Pass --snapshot, set $AK_LAW_SNAPSHOT, or copy law.sqlite to the default path")
        sys.exit(1)

    print(f"Reading AAC sections from {snapshot_path} ...")
    snapshot = read_snapshot(snapshot_path)
    print(f"  {len(snapshot)} sections in snapshot")

    stale, skipped = find_stale_sections(snapshot)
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
