#!/usr/bin/env python3
"""
Alaska Statutes (AS) - Import, Migrate, and Link

akleg.gov, the only free publisher of the Alaska Statutes, refuses automated
clients, so this loader does not fetch anything. It reads a local snapshot of
the statutes: the `law.sqlite` file built by the Code for Anchorage
alaska-leg-mcp project (tables `sections` and `chapters`, kind = 'statutes').

Pipeline:
1. Read statute sections and chapters from the snapshot
2. Save to JSON (data/ak_statutes_complete.json)
3. Upsert sections into the statutes table
4. Create title and chapter container rows for hierarchy
5. Populate parent_id relationships (section -> chapter -> title)
6. Link Alaska regulations to the statutes they cite (regulation_statute_links)

Citation format: AS Title.Chapter.Section (e.g., AS 47.25.975). The citation
column stores "47.25.975"; chapters are "47.25"; titles are "title:47".

Usage:
    python ak_statutes.py                         # Full pipeline
    python ak_statutes.py --snapshot path/to/law.sqlite
    python ak_statutes.py --parse-only            # Just snapshot -> JSON
    python ak_statutes.py --skip-parse            # Use existing JSON
    python ak_statutes.py --hierarchy-only        # Only containers + parent_id
    python ak_statutes.py --links-only            # Only regulation-statute links
    python ak_statutes.py --find 47.25.975        # Look up one statute in the JSON
"""

import argparse
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from dotenv import load_dotenv

from config import PROJECT_ROOT, AK_LAW_SNAPSHOT_FILE, AK_STATUTES_COMPLETE_FILE
from lib.db import get_db_connection
from lib.link_classification import classify_link_type
from lib.stats import format_time
from scripts.ak_regulations_scraper import AUTHORITY_LABEL, NOTES_HEADING
from scripts.cross_references.patterns import AK_STATUTE_PATTERN

load_dotenv(PROJECT_ROOT / '.env')

JURISDICTION = 'AK'
SNAPSHOT_KIND = 'statutes'
SNAPSHOT_ENV_VAR = 'AK_LAW_SNAPSHOT'
STATUTE_URL = "https://www.akleg.gov/basis/statutes.asp#{key}"

# Shown as content when the snapshot has no text for a section
EMPTY_TEXT_BY_STATUS = {
    'repealed': '[Repealed]',
    'renumbered': '[Renumbered]',
    'not_published': '[Text not published at akleg.gov]',
}

BATCH_SIZE = 500
CONTEXT_CHARS = 150


# =============================================================================
# CITATION HELPERS
# =============================================================================

def chapter_citation(title: str, chapter: str) -> str:
    """Citation of a chapter container: ("47", "25") -> "47.25"."""
    return f"{int(title):02d}.{chapter}"


def title_citation(title: str) -> str:
    """Citation of a title container: "47" -> "title:47"."""
    return f"title:{int(title)}"


def normalize_citation(title: str, chapter: str, section: Optional[str]) -> str:
    """
    Canonical citation used as the lookup key, with the title zero-padded the
    way the statutes print it: ("8", "01", "010") -> "08.01.010".
    """
    base = chapter_citation(title, chapter)
    return f"{base}.{section}" if section else base


def clean_heading(heading: Optional[str]) -> str:
    """Section headings end with a period in the source ("Food stamp program.")."""
    return (heading or '').strip().rstrip('.').strip()


# =============================================================================
# SNAPSHOT READING
# =============================================================================

def resolve_snapshot_path(cli_value: Optional[str] = None) -> Path:
    """Snapshot location: --snapshot, then $AK_LAW_SNAPSHOT, then the default data path."""
    return Path(cli_value or os.getenv(SNAPSHOT_ENV_VAR) or AK_LAW_SNAPSHOT_FILE)


def build_statute_record(row: Dict, source_index: int) -> Optional[Dict]:
    """
    Turn one snapshot `sections` row into a statute record.

    Snapshot keys are "title.chapter.section" without zero-padding of the
    title ("1.05.010"). A row covering a range of repealed sections carries
    `key_end`; it is stored once, under its first section, with the range
    kept in the title. Returns None for a row whose key cannot be parsed.
    """
    parts = (row.get('key') or '').split('.')
    if len(parts) != 3 or not parts[0].isdigit():
        return None

    title, chapter, section = parts
    citation = normalize_citation(title, chapter, section)
    heading = clean_heading(row.get('heading'))
    status = row.get('status') or 'active'

    # "AS 02.10.020 – 02.10.030" for ranges, "AS 47.25.975" otherwise
    display_citation = (row.get('citation') or f"AS {citation}").strip()
    display_title = f"{display_citation} - {heading}" if heading else display_citation

    content = (row.get('text') or '').strip() or EMPTY_TEXT_BY_STATUS.get(status, '')
    history = (row.get('history') or '').strip()
    if history:
        notes = f"{NOTES_HEADING}\nHistory: {history}"
        content = f"{content}\n\n{notes}" if content else notes

    title_name = (row.get('title_heading') or '').strip() or None
    chapter_name = (row.get('chapter_heading') or '').strip() or None

    path = [
        f"Title {int(title)}" + (f" - {title_name}" if title_name else ""),
        f"Chapter {chapter}" + (f" - {chapter_name}" if chapter_name else ""),
        display_title,
    ]

    return {
        'citation': citation,
        'title': display_title,
        'content': content,
        'status': status,
        'aks_title': str(int(title)),
        'aks_title_name': title_name,
        'aks_chapter': chapter,
        'aks_chapter_name': chapter_name,
        'aks_section': section,
        'aks_section_name': heading or None,
        'hierarchy_level': 'section',
        'hierarchy_path': ' > '.join(path),
        'url': STATUTE_URL.format(key=citation),
        'source_index': source_index,
    }


def read_snapshot(snapshot_path: Path) -> Tuple[List[Dict], List[Dict]]:
    """
    Read statute sections and chapters from the snapshot (opened read-only).

    Returns (statutes, chapters). Chapters are dicts with title, chapter,
    title_name and name, and include chapters that have no sections saved.
    """
    conn = sqlite3.connect(f"file:{snapshot_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT key, key_end, citation, heading, text, history, status,
                   title_heading, chapter_heading
            FROM sections
            WHERE kind = ?
            ORDER BY title, chapter, key
            """,
            (SNAPSHOT_KIND,),
        ).fetchall()
        chapter_rows = conn.execute(
            "SELECT chapter, title, title_heading, heading FROM chapters WHERE kind = ?",
            (SNAPSHOT_KIND,),
        ).fetchall()
    finally:
        conn.close()

    statutes: List[Dict] = []
    seen = set()
    skipped = 0
    for row in rows:
        record = build_statute_record(dict(row), source_index=len(statutes))
        if record is None or record['citation'] in seen:
            skipped += 1
            continue
        seen.add(record['citation'])
        statutes.append(record)

    if skipped:
        print(f"  Skipped {skipped:,} rows (unparseable key or duplicate citation)")

    chapters = []
    for row in chapter_rows:
        parts = (row['chapter'] or '').split('.')
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        chapters.append({
            'title': str(int(parts[0])),
            'chapter': parts[1],
            'title_name': (row['title_heading'] or '').strip() or None,
            'name': (row['heading'] or '').strip() or None,
        })

    return statutes, chapters


def parse_snapshot(snapshot_path: Path) -> Optional[Dict]:
    """Step 1-2: read the snapshot and save it as JSON. Returns the saved payload."""
    if not snapshot_path.exists():
        print(f"ERROR: Snapshot not found: {snapshot_path}")
        print(f"  Pass --snapshot, set ${SNAPSHOT_ENV_VAR}, or copy law.sqlite to {AK_LAW_SNAPSHOT_FILE}")
        return None

    print(f"Reading Alaska Statutes from {snapshot_path}...")
    statutes, chapters = read_snapshot(snapshot_path)
    if not statutes:
        print("ERROR: Snapshot holds no statute sections")
        return None

    by_status: Dict[str, int] = {}
    for statute in statutes:
        by_status[statute['status']] = by_status.get(statute['status'], 0) + 1
    print(f"  {len(statutes):,} sections in {len(chapters):,} chapters")
    for status, count in sorted(by_status.items()):
        print(f"    {status}: {count:,}")

    payload = {'statutes': statutes, 'chapters': chapters}
    AK_STATUTES_COMPLETE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(AK_STATUTES_COMPLETE_FILE, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"  Saved to {AK_STATUTES_COMPLETE_FILE}")
    return payload


def load_parsed() -> Optional[Dict]:
    """Load the JSON written by parse_snapshot()."""
    if not AK_STATUTES_COMPLETE_FILE.exists():
        print(f"ERROR: Statutes file not found: {AK_STATUTES_COMPLETE_FILE} (run without --skip-parse)")
        return None
    with open(AK_STATUTES_COMPLETE_FILE, encoding='utf-8') as f:
        return json.load(f)


# =============================================================================
# DATABASE
# =============================================================================

def _progress(done: int, total: int, start_time: float, label: str) -> None:
    elapsed = time.time() - start_time
    eta = (elapsed / done) * (total - done) if done else 0
    print(f"  {label} {done:,}/{total:,}, ETA: {format_time(eta)}")


def ensure_schema() -> bool:
    """Check that migration 0089 (aks_* columns, 'AK' allowed) has been applied."""
    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return False
    try:
        row = conn.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'statutes' AND column_name = 'aks_title'
        """).fetchone()
        conn.commit()  # end the read transaction before the connection goes back
        if not row:
            print("ERROR: statutes.aks_title is missing. Apply migration 0089_add_alaska_support.sql first.")
            return False
        return True
    finally:
        conn.close()


def migrate_statutes_to_db(statutes: List[Dict]) -> int:
    """Step 3: upsert statute sections. Re-running updates rows in place."""
    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return 0

    insert_sql = """
        INSERT INTO statutes
        (citation, jurisdiction, title, content,
         aks_title, aks_title_name, aks_chapter, aks_chapter_name, aks_section, aks_section_name,
         hierarchy_level, hierarchy_path, url, source_index)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (jurisdiction, citation) DO UPDATE SET
            title = EXCLUDED.title,
            content = EXCLUDED.content,
            aks_title = EXCLUDED.aks_title,
            aks_title_name = EXCLUDED.aks_title_name,
            aks_chapter = EXCLUDED.aks_chapter,
            aks_chapter_name = EXCLUDED.aks_chapter_name,
            aks_section = EXCLUDED.aks_section,
            aks_section_name = EXCLUDED.aks_section_name,
            hierarchy_level = EXCLUDED.hierarchy_level,
            hierarchy_path = EXCLUDED.hierarchy_path,
            url = EXCLUDED.url,
            source_index = EXCLUDED.source_index
    """

    print(f"Migrating {len(statutes):,} Alaska statutes to database...")
    start_time = time.time()
    total = 0
    try:
        with conn.cursor() as cur:
            for i in range(0, len(statutes), BATCH_SIZE):
                batch = statutes[i:i + BATCH_SIZE]
                cur.executemany(insert_sql, [
                    (
                        s['citation'], JURISDICTION, s['title'], s['content'],
                        s['aks_title'], s['aks_title_name'], s['aks_chapter'], s['aks_chapter_name'],
                        s['aks_section'], s['aks_section_name'],
                        s['hierarchy_level'], s['hierarchy_path'], s['url'], s['source_index'],
                    )
                    for s in batch
                ])
                conn.commit()
                total += len(batch)
                if total % 5000 < BATCH_SIZE or total == len(statutes):
                    _progress(total, len(statutes), start_time, "Migrated")
    finally:
        conn.close()

    print(f"  Migrated {total:,} statutes in {format_time(time.time() - start_time)}")
    return total


def build_containers(statutes: Iterable[Dict], chapters: Iterable[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """
    Title and chapter container rows for the hierarchy.

    Chapters come from the snapshot's chapter list plus any chapter that only
    appears on a section, so every section has a parent.
    """
    title_names: Dict[str, Optional[str]] = {}
    chapter_names: Dict[Tuple[str, str], Optional[str]] = {}

    for chapter in chapters:
        key = (chapter['title'], chapter['chapter'])
        chapter_names[key] = chapter.get('name')
        title_names[chapter['title']] = title_names.get(chapter['title']) or chapter.get('title_name')

    for statute in statutes:
        key = (statute['aks_title'], statute['aks_chapter'])
        chapter_names[key] = chapter_names.get(key) or statute.get('aks_chapter_name')
        title_names[statute['aks_title']] = title_names.get(statute['aks_title']) or statute.get('aks_title_name')

    def title_label(title: str) -> str:
        name = title_names.get(title)
        return f"Title {int(title)}" + (f" - {name}" if name else "")

    titles = [
        {
            'citation': title_citation(title),
            'title': title_label(title),
            'aks_title': title,
            'aks_title_name': name,
            'aks_chapter': None,
            'aks_chapter_name': None,
            'hierarchy_level': 'title',
            'hierarchy_path': title_label(title),
        }
        for title, name in sorted(title_names.items(), key=lambda item: int(item[0]))
    ]

    chapter_rows = []
    for (title, chapter), name in sorted(chapter_names.items(), key=lambda item: (int(item[0][0]), item[0][1])):
        label = f"Chapter {chapter}" + (f" - {name}" if name else "")
        chapter_rows.append({
            'citation': chapter_citation(title, chapter),
            'title': f"AS {chapter_citation(title, chapter)}" + (f" - {name}" if name else ""),
            'aks_title': title,
            'aks_title_name': title_names.get(title),
            'aks_chapter': chapter,
            'aks_chapter_name': name,
            'hierarchy_level': 'chapter',
            'hierarchy_path': f"{title_label(title)} > {label}",
        })

    return titles, chapter_rows


def create_hierarchy_containers(statutes: List[Dict], chapters: List[Dict]) -> Tuple[int, int]:
    """Step 4: upsert title and chapter container rows. Returns (titles, chapters)."""
    titles, chapter_rows = build_containers(statutes, chapters)

    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return 0, 0

    upsert_sql = """
        INSERT INTO statutes (citation, jurisdiction, title, content,
                              aks_title, aks_title_name, aks_chapter, aks_chapter_name,
                              hierarchy_level, hierarchy_path)
        VALUES (%s, %s, %s, '', %s, %s, %s, %s, %s, %s)
        ON CONFLICT (jurisdiction, citation) DO UPDATE SET
            title = EXCLUDED.title,
            aks_title_name = EXCLUDED.aks_title_name,
            aks_chapter_name = EXCLUDED.aks_chapter_name,
            hierarchy_level = EXCLUDED.hierarchy_level,
            hierarchy_path = EXCLUDED.hierarchy_path
    """

    print(f"\nCreating hierarchy containers ({len(titles)} titles, {len(chapter_rows):,} chapters)...")
    try:
        with conn.cursor() as cur:
            cur.executemany(upsert_sql, [
                (c['citation'], JURISDICTION, c['title'], c['aks_title'], c['aks_title_name'],
                 c['aks_chapter'], c['aks_chapter_name'], c['hierarchy_level'], c['hierarchy_path'])
                for c in titles + chapter_rows
            ])
        conn.commit()
    finally:
        conn.close()

    return len(titles), len(chapter_rows)


def populate_parent_ids() -> int:
    """Step 5: section -> chapter -> title, in bulk SQL. Returns rows updated."""
    print("\nPopulating parent_id relationships...")
    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return 0

    try:
        sections = conn.execute("""
            UPDATE statutes s
            SET parent_id = c.id
            FROM statutes c
            WHERE s.jurisdiction = 'AK' AND s.hierarchy_level = 'section'
              AND c.jurisdiction = 'AK' AND c.hierarchy_level = 'chapter'
              AND c.aks_title = s.aks_title AND c.aks_chapter = s.aks_chapter
              AND (s.parent_id IS NULL OR s.parent_id != c.id)
        """).rowcount
        chapters = conn.execute("""
            UPDATE statutes s
            SET parent_id = t.id
            FROM statutes t
            WHERE s.jurisdiction = 'AK' AND s.hierarchy_level = 'chapter'
              AND t.jurisdiction = 'AK' AND t.hierarchy_level = 'title'
              AND t.aks_title = s.aks_title
              AND (s.parent_id IS NULL OR s.parent_id != t.id)
        """).rowcount
        conn.commit()
    finally:
        conn.close()

    print(f"  Updated {sections:,} sections and {chapters:,} chapters")
    return sections + chapters


# =============================================================================
# REGULATION -> STATUTE LINKS
# =============================================================================

def extract_statute_citations(content: str) -> List[Dict]:
    """
    Find Alaska Statutes citations in regulation text.

    Returns one dict per distinct statute cited: citation ("47.25.975", or
    "44.62" for a whole chapter), is_chapter_ref, context and link_type.
    A citation in the section's Authority note is its enabling authority;
    that wins over any other mention of the same statute.
    """
    if not content:
        return []

    notes_start = content.rfind(f"\n{NOTES_HEADING}\n")
    authority_start = content.find(AUTHORITY_LABEL, notes_start) if notes_start != -1 else -1

    found: Dict[str, Dict] = {}
    for match in AK_STATUTE_PATTERN.finditer(content):
        title, chapter, section, _subsection = match.groups()
        citation = normalize_citation(title, chapter, section)

        in_authority = authority_start != -1 and match.start() > authority_start
        context = content[max(0, match.start() - CONTEXT_CHARS):match.end() + CONTEXT_CHARS].strip()
        link_type = 'enabling_authority' if in_authority else classify_link_type(context)

        existing = found.get(citation)
        if existing and (existing['link_type'] == 'enabling_authority' or not in_authority):
            continue
        found[citation] = {
            'citation': citation,
            'is_chapter_ref': section is None,
            'context': context,
            'link_type': link_type,
        }

    return list(found.values())


def match_citation(citation: Dict, statute_lookup: Dict[str, int], chapter_lookup: Dict[str, int]) -> Tuple[Optional[int], str, Optional[str]]:
    """
    Resolve one extracted citation. Returns (statute_id, match_status, correction_notes).

    - A section or chapter that exists is 'matched'.
    - A section that is missing while its chapter exists is 'obsolete'
      (the statutes list repealed sections, so a miss usually means renumbered).
    - Anything else is 'unmatched'.
    """
    text = citation['citation']
    if citation['is_chapter_ref']:
        statute_id = chapter_lookup.get(text)
        return (statute_id, 'matched', None) if statute_id else (None, 'unmatched', None)

    statute_id = statute_lookup.get(text)
    if statute_id:
        return statute_id, 'matched', None

    chapter = text.rsplit('.', 1)[0]
    if chapter in chapter_lookup:
        return None, 'obsolete', f"Section not found; chapter AS {chapter} exists - likely repealed or renumbered"
    return None, 'unmatched', None


def create_regulation_statute_links() -> Dict[str, int]:
    """Step 6: scan Alaska regulation sections for AS citations and upsert links."""
    stats = {'matched': 0, 'unmatched': 0, 'obsolete': 0, 'enabling_authority': 0, 'removed': 0}
    print("\nCreating regulation-statute links...")

    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return stats

    try:
        regulations = conn.execute("""
            SELECT id, content FROM regulatory_documents
            WHERE jurisdiction = 'AK' AND hierarchy_level = 'section' AND content IS NOT NULL
        """).fetchall()
        print(f"  Found {len(regulations):,} Alaska regulation sections")
        if not regulations:
            print("  Nothing to link. Run ak_regulations_scraper.py first.")
            return stats

        statute_lookup: Dict[str, int] = {}
        chapter_lookup: Dict[str, int] = {}
        for statute_id, citation, level in conn.execute(
            "SELECT id, citation, hierarchy_level FROM statutes WHERE jurisdiction = 'AK'"
        ).fetchall():
            if level == 'section':
                statute_lookup[citation] = statute_id
            elif level == 'chapter':
                chapter_lookup[citation] = statute_id
        print(f"  Loaded {len(statute_lookup):,} statute sections, {len(chapter_lookup):,} chapters")

        rows = []
        start_time = time.time()
        for index, (reg_id, content) in enumerate(regulations, start=1):
            for citation in extract_statute_citations(content):
                statute_id, match_status, notes = match_citation(citation, statute_lookup, chapter_lookup)
                stats[match_status] += 1
                if citation['link_type'] == 'enabling_authority':
                    stats['enabling_authority'] += 1
                rows.append((
                    reg_id, statute_id, citation['citation'], citation['context'],
                    citation['link_type'], match_status, notes,
                ))
            if index % 5000 == 0 or index == len(regulations):
                _progress(index, len(regulations), start_time, "Scanned")

        # Links a reviewer has confirmed or corrected are left alone
        upsert_sql = """
            INSERT INTO regulation_statute_links
                (regulation_id, statute_id, citation, context, link_type, match_status, correction_notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (regulation_id, citation) DO UPDATE SET
                statute_id = EXCLUDED.statute_id,
                context = EXCLUDED.context,
                link_type = EXCLUDED.link_type,
                match_status = EXCLUDED.match_status,
                correction_notes = EXCLUDED.correction_notes
            WHERE regulation_statute_links.reviewed_at IS NULL
        """
        start_time = time.time()
        with conn.cursor() as cur:
            for i in range(0, len(rows), BATCH_SIZE):
                cur.executemany(upsert_sql, rows[i:i + BATCH_SIZE])
                conn.commit()
                done = min(i + BATCH_SIZE, len(rows))
                if done % 10000 < BATCH_SIZE or done == len(rows):
                    _progress(done, len(rows), start_time, "Upserted")

            # A link whose citation is no longer in the section's text is left over
            # from an earlier copy of that text. Reviewed links are kept.
            current = {(row[0], row[2]) for row in rows}
            cur.execute("""
                SELECT l.id, l.regulation_id, l.citation
                FROM regulation_statute_links l
                JOIN regulatory_documents d ON d.id = l.regulation_id
                WHERE d.jurisdiction = 'AK' AND d.hierarchy_level = 'section'
                  AND d.content IS NOT NULL AND l.reviewed_at IS NULL
            """)
            stale = [link_id for link_id, reg_id, citation in cur.fetchall()
                     if (reg_id, citation) not in current]
            if stale:
                cur.execute("DELETE FROM regulation_statute_links WHERE id = ANY(%s)", (stale,))
                conn.commit()
            stats['removed'] = len(stale)
    finally:
        conn.close()

    print(f"  Links: {stats['matched']:,} matched, {stats['obsolete']:,} obsolete, "
          f"{stats['unmatched']:,} unmatched ({stats['enabling_authority']:,} enabling authority); "
          f"{stats['removed']:,} stale links removed")
    return stats


# =============================================================================
# MAIN PIPELINE
# =============================================================================

def find_statute(citation: str) -> None:
    """Print one statute from the parsed JSON (accepts "AS 47.25.975" or "47.25.975")."""
    payload = load_parsed()
    if not payload:
        return
    match = re.fullmatch(r'(?:AS\s+)?(\d{1,2})\.(\d{2})\.(\d{3})', citation.strip(), flags=re.IGNORECASE)
    wanted = normalize_citation(*match.groups()) if match else citation.strip()
    for statute in payload['statutes']:
        if statute['citation'] == wanted:
            print(f"{statute['title']}  [{statute['status']}]")
            print(statute['hierarchy_path'])
            print()
            print(statute['content'])
            return
    print(f"Not found: {citation}")


def run_full_pipeline(snapshot: Optional[str] = None, skip_parse: bool = False, skip_db: bool = False,
                      parse_only: bool = False, hierarchy_only: bool = False, links_only: bool = False) -> bool:
    start_time = time.time()
    print("=" * 60)
    print("ALASKA STATUTES PIPELINE")
    print("=" * 60)

    if links_only:
        if not ensure_schema():
            return False
        create_regulation_statute_links()
        return True

    payload = load_parsed() if (skip_parse or hierarchy_only) else parse_snapshot(resolve_snapshot_path(snapshot))
    if not payload:
        return False

    if parse_only or skip_db:
        print("\n[SKIPPED] Database steps")
        return True

    if not ensure_schema():
        return False

    if not hierarchy_only:
        if migrate_statutes_to_db(payload['statutes']) == 0:
            return False

    create_hierarchy_containers(payload['statutes'], payload['chapters'])
    populate_parent_ids()

    if not hierarchy_only:
        create_regulation_statute_links()

    print(f"\nDone in {format_time(time.time() - start_time)}")
    return True


def main():
    parser = argparse.ArgumentParser(description='Alaska Statutes: import from a local snapshot, migrate, and link')
    parser.add_argument('--snapshot', type=str,
                        help=f'Path to law.sqlite (default: ${SNAPSHOT_ENV_VAR} or {AK_LAW_SNAPSHOT_FILE})')
    parser.add_argument('--parse-only', action='store_true', help='Only read the snapshot into JSON')
    parser.add_argument('--skip-parse', action='store_true', help='Use the existing JSON instead of the snapshot')
    parser.add_argument('--skip-db', action='store_true', help='Skip database operations')
    parser.add_argument('--hierarchy-only', action='store_true', help='Only update containers and parent_id')
    parser.add_argument('--links-only', action='store_true', help='Only create regulation-statute links')
    parser.add_argument('--find', type=str, help='Look up one statute in the parsed JSON, e.g. 47.25.975')
    args = parser.parse_args()

    if args.find:
        find_statute(args.find)
        return

    success = run_full_pipeline(
        snapshot=args.snapshot,
        skip_parse=args.skip_parse,
        skip_db=args.skip_db,
        parse_only=args.parse_only,
        hierarchy_only=args.hierarchy_only,
        links_only=args.links_only,
    )
    if not success:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
