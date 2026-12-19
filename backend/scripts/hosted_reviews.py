#!/usr/bin/env python3
"""
Keep reviewers' work when a hosted database is refreshed.

A hosted site's database is refreshed by restoring a dump of the local one over
it (pg_restore --clean), which replaces every table, including the reviews,
notes and bookmarks people entered on the site. Run `save` before the restore
and `apply` after it:

    python scripts/hosted_reviews.py save  --database-url-env NEON_DATABASE_URL_DIRECT --out FILE.json
    ... pg_restore --clean the new dump into the same database ...
    python scripts/hosted_reviews.py apply --database-url-env NEON_DATABASE_URL_DIRECT --in FILE.json
    python scripts/hosted_reviews.py apply ... --execute

`apply` is a dry run unless --execute is given, and running it twice changes
nothing the second time. The connection string is read from the named
environment variable (the root .env is loaded), so it never appears on the
command line.

What is saved:

- Findings a person has touched, with every review and developer field:
  barrier findings, compliance analyses, fines and definitions (for a
  definition, the corrected wording too). "Touched" means reviewed_at
  or developer_checked_at is set, which the site sets on every save and the
  pipelines never set. For a touched finding the reviewer's version wins: their
  status, notes, tags and severity replace whatever the refreshed content
  holds, including a newer AI statute-review note. Untouched findings are left
  as the refresh wrote them.
- Whole tables that only people write: bookmarks and their markers, marker
  groups, document notes, document tags, prompt feedback, share links, and
  compliance tier reviews.
- Documents a person excluded from analysis (not those a loader excluded).

Rows are matched by what they are, not by id, so a finding is found again after
a pipeline re-run gave it a new id: a document by jurisdiction and URL, a
barrier finding by document and category, a compliance analysis by document and
issue type, a fine by document, penalty type and quoted requirement, a
definition by document and the term as first extracted. A saved
row whose finding no longer exists is written to FILE.unmatched.json and
reported, never silently dropped.

Not covered: reviews of incorporated standards (`save` stops if it finds any,
so they cannot be lost unnoticed), and the scope document a reviewer picks for
a definition, which the refresh sets again from the scope level.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv(Path(__file__).resolve().parent.parent.parent / '.env', override=False)

FORMAT_VERSION = 1

# Columns people write on a finding. Each table keeps the ones it has.
REVIEW_COLUMNS = (
    'review_status', 'reviewed_by', 'reviewed_at', 'justification_notes', 'team_notes',
    'severity', 'reviewer_severity', 'reviewer_original_severity', 'impact_type', 'priority',
    'tags', 'developer_status', 'developer_assigned', 'developer_notes', 'resolution_type',
    'resolution_comments', 'developer_question', 'developer_checked_at',
)
TOUCHED = "(t.reviewed_at IS NOT NULL OR t.developer_checked_at IS NOT NULL)"

# Everything a reviewer can change on a definition: a correction edits the
# definition itself, not only its review fields.
DEFINITION_COLUMNS = (
    'term', 'verbatim_text', 'is_verbatim_text_complete', 'rephrased_definition', 'scope', 'scope_level',
    'definition_type', 'is_cross_reference', 'reference_completeness', 'reference_target', 'original_values',
    'review_status', 'reviewed_at', 'reviewer_name', 'justification_notes', 'team_notes',
    'developer_status', 'developer_assigned', 'developer_notes', 'resolution_type',
    'resolution_comments', 'developer_question', 'developer_checked_at',
)

# Findings: table -> the SQL expressions (over t = the finding, d = its
# document) that identify a row across re-runs, and the columns people write.
FINDING_TABLES: dict[str, dict] = {
    'barrier_issues': {
        'key': {'jurisdiction': 'd.jurisdiction', 'document_url': 'd.url', 'category': 't.category'},
        'columns': REVIEW_COLUMNS,
    },
    'compliance_issue_analyses': {
        'key': {'jurisdiction': 'd.jurisdiction', 'document_url': 'd.url', 'issue_type': 't.issue_type'},
        'columns': REVIEW_COLUMNS,
    },
    'fines_fees_penalties': {
        'key': {'jurisdiction': 'd.jurisdiction', 'document_url': 'd.url', 'penalty_type': 't.penalty_type',
                'quote_hash': "md5(coalesce(t.requirement_quote, ''))"},
        'columns': REVIEW_COLUMNS,
    },
    'definitions': {
        # A correction may rename the term; the extractor's own term is kept in original_values.
        'key': {'jurisdiction': 'd.jurisdiction', 'document_url': 'd.url',
                'term': "lower(coalesce(t.original_values->>'term', t.term))"},
        'columns': DEFINITION_COLUMNS,
    },
}

# Tables holding reviews this script does not carry over.
UNCOVERED_REVIEW_TABLES = {
    'incorporations_by_reference': "reviewed_at IS NOT NULL OR developer_checked_at IS NOT NULL",
}

# Loaders mark the sections they exclude with their own name.
LOADER_EXCLUSION = "(excluded_by LIKE '%\\_loader' OR excluded_by LIKE '%\\_scraper')"


def connect(env_name: str) -> psycopg.Connection:
    url = os.getenv(env_name)
    if not url:
        sys.exit(f"Environment variable {env_name} is not set (looked in the environment and the root .env).")
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=30)


def to_json(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Cannot store {type(value).__name__}")


def table_columns(cur: psycopg.Cursor, table: str) -> dict[str, str]:
    """Column name -> data type, in table order."""
    cur.execute("""
        SELECT column_name, data_type FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position
    """, (table,))
    return {row['column_name']: row['data_type'] for row in cur.fetchall()}


def adapt(value: Any, data_type: str) -> Any:
    """A saved JSON value in the form psycopg needs for its column."""
    if value is not None and data_type in ('json', 'jsonb'):
        return Jsonb(value)
    return value


def key_text(key: dict[str, Any]) -> str:
    """One line naming a saved row, for reports."""
    return ' | '.join(f"{name}={value}" for name, value in key.items())


# ---------------------------------------------------------------------------
# save
# ---------------------------------------------------------------------------

def save_findings(cur: psycopg.Cursor, table: str) -> list[dict]:
    columns = [c for c in FINDING_TABLES[table]['columns'] if c in table_columns(cur, table)]
    key_exprs = FINDING_TABLES[table]['key']
    select_keys = ', '.join(f"{expr} AS key__{name}" for name, expr in key_exprs.items())
    select_cols = ', '.join(f"t.{c}" for c in columns)
    cur.execute(f"""
        SELECT t.id AS old_id, {select_keys}, {select_cols}
        FROM {table} t JOIN regulatory_documents d ON d.id = t.document_id
        WHERE {TOUCHED}
        ORDER BY t.id
    """)
    rows = []
    for row in cur.fetchall():
        rows.append({
            'old_id': row['old_id'],
            'key': {name: row[f'key__{name}'] for name in key_exprs},
            'values': {c: row[c] for c in columns},
        })
    return rows


def finding_key_of(cur: psycopg.Cursor, table: str, row_id: Optional[int]) -> Optional[dict]:
    """The natural key of one finding, for rows in other tables that point at it."""
    if row_id is None:
        return None
    key_exprs = FINDING_TABLES[table]['key']
    select_keys = ', '.join(f"{expr} AS {name}" for name, expr in key_exprs.items())
    cur.execute(f"""
        SELECT {select_keys} FROM {table} t
        JOIN regulatory_documents d ON d.id = t.document_id WHERE t.id = %s
    """, (row_id,))
    return cur.fetchone()


def document_key_of(cur: psycopg.Cursor, document_id: Optional[int]) -> Optional[dict]:
    if document_id is None:
        return None
    cur.execute("SELECT jurisdiction, url FROM regulatory_documents WHERE id = %s", (document_id,))
    return cur.fetchone()


def guidance_key_of(cur: psycopg.Cursor, guidance_id: Optional[int]) -> Optional[dict]:
    if guidance_id is None:
        return None
    cur.execute("SELECT jurisdiction, url FROM guidance_documents WHERE id = %s", (guidance_id,))
    return cur.fetchone()


def save_plain_table(cur: psycopg.Cursor, table: str) -> list[dict]:
    cur.execute(f"SELECT * FROM {table} ORDER BY id")
    return cur.fetchall()


def save_state(conn: psycopg.Connection) -> dict:
    state: dict[str, Any] = {'format': FORMAT_VERSION, 'saved_at': datetime.now().isoformat(timespec='seconds')}
    with conn.cursor() as cur:
        for table, condition in UNCOVERED_REVIEW_TABLES.items():
            cur.execute(f"SELECT count(*) AS n FROM {table} WHERE {condition}")
            found = cur.fetchone()['n']
            if found:
                sys.exit(f"{table} holds {found} reviewed rows, which this script does not carry over. "
                         "Nothing was saved; do not refresh this database until that is handled.")

        state['findings'] = {table: save_findings(cur, table) for table in FINDING_TABLES}

        cur.execute(f"""
            SELECT jurisdiction, url, excluded_at, excluded_by, excluded_reason
            FROM regulatory_documents
            WHERE exclude_from_analysis AND NOT coalesce({LOADER_EXCLUSION}, false)
            ORDER BY id
        """)
        state['excluded_documents'] = cur.fetchall()

        state['marker_groups'] = save_plain_table(cur, 'marker_groups')
        state['prompt_feedback'] = save_plain_table(cur, 'prompt_feedback')
        state['share_tokens'] = save_plain_table(cur, 'share_tokens')

        notes = save_plain_table(cur, 'document_notes')
        for note in notes:
            note['document'] = document_key_of(cur, note['document_id'])
        state['document_notes'] = notes

        tags = save_plain_table(cur, 'document_tags')
        for tag in tags:
            tag['document'] = document_key_of(cur, tag['document_id'])
        state['document_tags'] = tags

        bookmarks = save_plain_table(cur, 'bookmarks')
        for bookmark in bookmarks:
            bookmark['document'] = document_key_of(cur, bookmark['document_id'])
            bookmark['analysis'] = finding_key_of(cur, 'compliance_issue_analyses', bookmark['analysis_id'])
            bookmark['fine'] = finding_key_of(cur, 'fines_fees_penalties', bookmark['fine_id'])
            bookmark['guidance'] = guidance_key_of(cur, bookmark['guidance_document_id'])
        state['bookmarks'] = bookmarks
        state['bookmark_markers'] = save_plain_table(cur, 'bookmark_markers')

        tier_reviews = save_plain_table(cur, 'compliance_issue_analysis_reviews')
        for review in tier_reviews:
            review['analysis'] = finding_key_of(cur, 'compliance_issue_analyses', review['analysis_id'])
        state['compliance_issue_analysis_reviews'] = tier_reviews
    return state


def describe(state: dict) -> list[str]:
    lines = [f"  {table}: {len(rows)} touched findings" for table, rows in state['findings'].items()]
    for name in ('excluded_documents', 'marker_groups', 'bookmarks', 'bookmark_markers', 'document_notes',
                 'document_tags', 'prompt_feedback', 'share_tokens', 'compliance_issue_analysis_reviews'):
        lines.append(f"  {name}: {len(state[name])} rows")
    return lines


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

class Applier:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn
        self.outcome: Counter = Counter()
        self.unmatched: list[dict] = []
        self._columns: dict[str, dict[str, str]] = {}

    def columns(self, cur: psycopg.Cursor, table: str) -> dict[str, str]:
        if table not in self._columns:
            self._columns[table] = table_columns(cur, table)
        return self._columns[table]

    def miss(self, table: str, row: dict, reason: str) -> None:
        self.outcome[f'{table}: {reason}'] += 1
        self.unmatched.append({'table': table, 'reason': reason, 'row': row})

    # -- lookups -----------------------------------------------------------

    def find_document(self, cur: psycopg.Cursor, key: Optional[dict]) -> Optional[int]:
        if not key:
            return None
        cur.execute("SELECT id FROM regulatory_documents WHERE jurisdiction = %s AND url = %s",
                    (key['jurisdiction'], key['url']))
        rows = cur.fetchall()
        return rows[0]['id'] if len(rows) == 1 else None

    def find_guidance(self, cur: psycopg.Cursor, key: Optional[dict]) -> Optional[int]:
        if not key:
            return None
        cur.execute("SELECT id FROM guidance_documents WHERE jurisdiction = %s AND url = %s",
                    (key['jurisdiction'], key['url']))
        rows = cur.fetchall()
        return rows[0]['id'] if len(rows) == 1 else None

    def find_finding(self, cur: psycopg.Cursor, table: str, key: Optional[dict]) -> Optional[int]:
        """The id of the one finding with this key; None when it is gone or ambiguous."""
        if not key:
            return None
        key_exprs = FINDING_TABLES[table]['key']
        conditions = ' AND '.join(f"{expr} IS NOT DISTINCT FROM %s" for expr in key_exprs.values())
        cur.execute(f"""
            SELECT t.id FROM {table} t JOIN regulatory_documents d ON d.id = t.document_id
            WHERE {conditions}
        """, [key.get(name) for name in key_exprs])
        rows = cur.fetchall()
        return rows[0]['id'] if len(rows) == 1 else None

    # -- writers -----------------------------------------------------------

    def insert(self, cur: psycopg.Cursor, table: str, row: dict, identity: tuple[str, ...]) -> Optional[int]:
        """Insert a saved row unless one with the same identity columns is there. Returns its id."""
        columns = self.columns(cur, table)
        values = {name: row.get(name) for name in columns if name != 'id' and name in row}
        match = sql.SQL(' AND ').join(
            sql.SQL("{} IS NOT DISTINCT FROM {}").format(sql.Identifier(name), sql.Placeholder())
            for name in identity)
        cur.execute(sql.SQL("SELECT id FROM {} WHERE {}").format(sql.Identifier(table), match),
                    [adapt(values.get(name), columns[name]) for name in identity])
        existing = cur.fetchone()
        if existing:
            self.outcome[f'{table}: already there'] += 1
            return existing['id']
        names = list(values)
        cur.execute(
            sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
                sql.Identifier(table),
                sql.SQL(', ').join(map(sql.Identifier, names)),
                sql.SQL(', ').join(sql.Placeholder() * len(names))),
            [adapt(values[name], columns[name]) for name in names])
        self.outcome[f'{table}: restored'] += 1
        return cur.fetchone()['id']

    def apply_findings(self, cur: psycopg.Cursor, table: str, rows: list[dict]) -> None:
        columns = self.columns(cur, table)
        started = time.time()
        for done, row in enumerate(rows, 1):
            target = self.find_finding(cur, table, row['key'])
            if target is None:
                self.miss(table, row, 'finding no longer exists or is ambiguous')
                continue
            values = {name: value for name, value in row['values'].items() if name in columns}
            cur.execute(
                sql.SQL("SELECT {} FROM {} WHERE id = %s").format(
                    sql.SQL(', ').join(map(sql.Identifier, values)), sql.Identifier(table)),
                (target,))
            current = json.loads(json.dumps(cur.fetchone(), default=to_json))
            if current == values:
                self.outcome[f'{table}: already there'] += 1
            else:
                cur.execute(
                    sql.SQL("UPDATE {} SET {} WHERE id = %s").format(
                        sql.Identifier(table),
                        sql.SQL(', ').join(
                            sql.SQL("{} = {}").format(sql.Identifier(name), sql.Placeholder()) for name in values)),
                    [adapt(value, columns[name]) for name, value in values.items()] + [target])
                self.outcome[f'{table}: restored'] += 1
            if done % 200 == 0 or done == len(rows):
                rate = done / max(time.time() - started, 0.001)
                print(f"  {table}: {done}/{len(rows)}, ETA: {int((len(rows) - done) / rate)}s")

    def apply(self, state: dict) -> None:
        with self.conn.cursor() as cur:
            for table, rows in state['findings'].items():
                self.apply_findings(cur, table, rows)

            for row in state['excluded_documents']:
                target = self.find_document(cur, row)
                if target is None:
                    self.miss('regulatory_documents', row, 'document no longer exists')
                    continue
                cur.execute("""
                    UPDATE regulatory_documents
                    SET exclude_from_analysis = true, excluded_at = %s, excluded_by = %s, excluded_reason = %s
                    WHERE id = %s AND NOT exclude_from_analysis
                """, (row['excluded_at'], row['excluded_by'], row['excluded_reason'], target))
                self.outcome['regulatory_documents: ' + ('restored' if cur.rowcount else 'already there')] += 1

            group_ids: dict[int, int] = {}
            for row in state['marker_groups']:
                group_ids[row['id']] = self.insert(cur, 'marker_groups', row, ('name', 'jurisdiction', 'created_by'))

            for row in state['prompt_feedback']:
                self.insert(cur, 'prompt_feedback', row, ('prompt_name', 'author_name', 'created_at'))
            for row in state['share_tokens']:
                self.insert(cur, 'share_tokens', row, ('token',))

            for table, identity in (('document_notes', ('document_id', 'author_name', 'created_at')),
                                    ('document_tags', ('document_id', 'tag'))):
                for row in state[table]:
                    row['document_id'] = self.find_document(cur, row['document'])
                    if row['document_id'] is None:
                        self.miss(table, row, 'document no longer exists')
                        continue
                    self.insert(cur, table, row, identity)

            bookmark_ids: dict[int, int] = {}
            for row in state['bookmarks']:
                links = {
                    'document_id': self.find_document(cur, row['document']),
                    'analysis_id': self.find_finding(cur, 'compliance_issue_analyses', row['analysis']),
                    'fine_id': self.find_finding(cur, 'fines_fees_penalties', row['fine']),
                    'guidance_document_id': self.find_guidance(cur, row['guidance']),
                }
                lost = [name for name, source in (('document_id', 'document'), ('analysis_id', 'analysis'),
                                                  ('fine_id', 'fine'), ('guidance_document_id', 'guidance'))
                        if row[source] and links[name] is None]
                if lost:
                    self.miss('bookmarks', row, f"its {', '.join(lost)} no longer exists")
                    continue
                row.update(links)
                bookmark_ids[row['id']] = self.insert(
                    cur, 'bookmarks', row,
                    ('document_id', 'analysis_id', 'fine_id', 'guidance_document_id', 'issue_type', 'created_by'))

            for row in state['bookmark_markers']:
                bookmark_id = bookmark_ids.get(row['bookmark_id'])
                group_id = group_ids.get(row['marker_group_id'])
                if bookmark_id is None or group_id is None:
                    self.miss('bookmark_markers', row, 'its bookmark or marker group was not restored')
                    continue
                row.update(bookmark_id=bookmark_id, marker_group_id=group_id)
                self.insert(cur, 'bookmark_markers', row, ('bookmark_id', 'marker_group_id'))

            for row in state['compliance_issue_analysis_reviews']:
                row['analysis_id'] = self.find_finding(cur, 'compliance_issue_analyses', row['analysis'])
                if row['analysis_id'] is None:
                    self.miss('compliance_issue_analysis_reviews', row, 'analysis no longer exists')
                    continue
                self.insert(cur, 'compliance_issue_analysis_reviews', row, ('analysis_id', 'tier'))


# ---------------------------------------------------------------------------
# cli
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Save and re-apply reviewers' work around a hosted database refresh")
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('save', 'apply'):
        command = commands.add_parser(name)
        command.add_argument('--database-url-env', required=True,
                             help='Name of the environment variable holding the connection string')
    commands.choices['save'].add_argument('--out', required=True, help='File to write')
    commands.choices['apply'].add_argument('--in', dest='in_file', required=True, help='File written by save')
    commands.choices['apply'].add_argument('--execute', action='store_true',
                                           help='Write to the database (default is a dry run)')
    args = parser.parse_args()

    conn = connect(args.database_url_env)
    try:
        if args.command == 'save':
            state = save_state(conn)
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(state, indent=1, default=to_json), encoding='utf-8')
            print(f"Saved to {out}:")
            print('\n'.join(describe(state)))
            return

        in_file = Path(args.in_file)
        state = json.loads(in_file.read_text(encoding='utf-8'))
        if state.get('format') != FORMAT_VERSION:
            sys.exit(f"{in_file} is not a file this version of the script wrote.")
        print(f"Applying {in_file} (saved {state['saved_at']}):")
        print('\n'.join(describe(state)))
        applier = Applier(conn)
        applier.apply(state)
        for label, count in sorted(applier.outcome.items()):
            print(f"  {label}: {count}")
        if applier.unmatched:
            unmatched_file = in_file.with_suffix('.unmatched.json')
            unmatched_file.write_text(json.dumps(applier.unmatched, indent=1, default=to_json), encoding='utf-8')
            print(f"\n{len(applier.unmatched)} saved rows could not be put back; they are in {unmatched_file}:")
            for item in applier.unmatched[:10]:
                key = item['row'].get('key') or {k: v for k, v in item['row'].items()
                                                 if k in ('id', 'document', 'analysis', 'fine', 'tag', 'jurisdiction', 'url')}
                print(f"  {item['table']}: {item['reason']} ({key_text(key)})")
        if args.execute:
            conn.commit()
            print("\nWritten.")
        else:
            conn.rollback()
            print("\nDry run. Pass --execute to write.")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
