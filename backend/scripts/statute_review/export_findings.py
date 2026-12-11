#!/usr/bin/env python3
"""
Export burdensome findings for statute review.

The research pipeline classifies a requirement as burdensome without reading
the enabling statutes. The statute review hands each finding to an agent that
has the statute text (for Alaska, the Alaska Law MCP server) and asks whether
the conclusion survives. This script writes the findings into batch files;
BRIEF.md in this folder is the reviewer's instructions; apply_reviews.py
writes the results back.

Usage (from backend/):
    python -m scripts.statute_review.export_findings --state ak --out ../data/statute_review/in
    python -m scripts.statute_review.export_findings --state ak --out DIR --min-severity 7
    python -m scripts.statute_review.export_findings --state ak --out DIR --include-reviewed

Only findings with no Tier 3 result are exported unless --include-reviewed is
given, so a second run picks up where the first stopped.
"""

import argparse
import json
import re
from pathlib import Path

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER

MAX_TEXT_CHARS = 9000
HEAD_CHARS = 6000
TAIL_CHARS = 2500
MAX_REASONING_CHARS = 3500

_AUTHORITY_PATTERN = re.compile(r'Authority:\s*(.+)$', re.DOTALL)
_STATUTE_PATTERN = re.compile(r'AS \d+\.\d+\.\d+')


def authority_statutes(content: str) -> list[str]:
    """Statutes listed on a section's trailing 'Authority: AS ...' line."""
    match = _AUTHORITY_PATTERN.search(content or '')
    return _STATUTE_PATTERN.findall(match.group(1)) if match else []


def shorten(content: str) -> str:
    """Keep the start and end of a long section; the reviewer can fetch the rest."""
    if len(content) <= MAX_TEXT_CHARS:
        return content
    return (content[:HEAD_CHARS]
            + "\n[... middle omitted; fetch the full section if needed ...]\n"
            + content[-TAIL_CHARS:])


def fetch_findings(state: str, min_severity: int, max_severity: int, include_reviewed: bool) -> list[dict]:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    reviewed_clause = "" if include_reviewed else "AND a.tier3_classification IS NULL"
    try:
        with conn.cursor() as cur:
            cur.execute(f"""
                SELECT a.id, a.issue_type, a.severity, a.tier2_confidence, a.tier2_reasoning,
                       a.verbatim_requirements, a.argument_for_regulation, a.argument_against_regulation,
                       a.review_summary, d.id, d.citation, d.title, d.content, d.url
                FROM compliance_issue_analyses a
                JOIN regulatory_documents d ON d.id = a.document_id
                WHERE a.jurisdiction = %s AND a.tier2_classification = 'burdensome'
                  AND COALESCE(a.severity, 0) BETWEEN %s AND %s
                  {reviewed_clause}
                ORDER BY a.issue_type, d.citation NULLS LAST, a.id
            """, (state.upper(), min_severity, max_severity))
            rows = cur.fetchall()
    finally:
        conn.close()

    findings = []
    for row in rows:
        content = row[12] or ''
        findings.append({
            'analysis_id': row[0],
            'issue_type': row[1],
            'tier2_severity': row[2],
            'tier2_confidence': float(row[3]) if row[3] is not None else None,
            'tier2_reasoning': (row[4] or '')[:MAX_REASONING_CHARS],
            'verbatim_requirements': row[5],
            'argument_for': row[6],
            'argument_against': row[7],
            'review_summary': row[8],
            'document_id': row[9],
            'citation': row[10],
            'title': row[11],
            'authority_statutes': authority_statutes(content),
            'regulation_text': shorten(content),
            'url': row[13],
        })
    return findings


def main():
    parser = argparse.ArgumentParser(description='Export burdensome findings for statute review')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--out', required=True, help='Directory for batch_N.json files')
    parser.add_argument('--batch-size', type=int, default=15, help='Findings per batch (default: 15)')
    parser.add_argument('--min-severity', type=int, default=0)
    parser.add_argument('--max-severity', type=int, default=10)
    parser.add_argument('--include-reviewed', action='store_true',
                        help='Also export findings that already have a Tier 3 result')
    args = parser.parse_args()

    findings = fetch_findings(args.state, args.min_severity, args.max_severity, args.include_reviewed)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob('batch_*.json'):
        stale.unlink()

    batches = [findings[i:i + args.batch_size] for i in range(0, len(findings), args.batch_size)]
    for number, batch in enumerate(batches, 1):
        (out_dir / f'batch_{number}.json').write_text(
            json.dumps(batch, indent=1, default=str), encoding='utf-8')
        print(f"  Wrote batch {number}/{len(batches)}: {len(batch)} findings "
              f"({', '.join(sorted({f['issue_type'] for f in batch}))})")
    print(f"\nExported {len(findings)} findings in {len(batches)} batches to {out_dir}")
    print("Give each batch and BRIEF.md to a reviewing agent, then run apply_reviews.py.")


if __name__ == '__main__':
    main()
