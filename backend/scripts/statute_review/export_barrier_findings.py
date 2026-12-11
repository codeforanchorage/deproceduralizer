#!/usr/bin/env python3
"""
Export barrier pipeline findings for statute review.

The barrier pipeline rates each finding without reading the statutes and
without checking our copy of the text against the official one. This script
writes the serious findings into batch files; BARRIER_BRIEF.md in this folder
is the reviewer's instructions; apply_barrier_reviews.py writes the results
back.

Usage (from backend/):
    python -m scripts.statute_review.export_barrier_findings --state ak --out ../data/barrier_review/in
    python -m scripts.statute_review.export_barrier_findings --state ak --out DIR --min-severity 8
    python -m scripts.statute_review.export_barrier_findings --state ak --out DIR --include-reviewed
    python -m scripts.statute_review.export_barrier_findings --state ak --out DIR \\
        --min-severity 1 --max-severity 6 --sample 200

Findings that already carry a review tag are skipped unless --include-reviewed
is given, so a second run picks up where the first stopped. --sample draws a
random sample (repeatable with --seed) to estimate how much of a large pile
holds up without reviewing all of it.
"""

import argparse
import json
import random
from pathlib import Path
from typing import Optional

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER
from scripts.statute_review.export_findings import authority_statutes, shorten

REVIEW_TAG_PREFIX = 'statute_review:'
DEFAULT_MIN_SEVERITY = 7


def fetch_findings(state: str, min_severity: int, include_reviewed: bool,
                   max_severity: int = 10, sample: Optional[int] = None,
                   seed: int = 0) -> list[dict]:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    reviewed_clause = "" if include_reviewed else (
        "AND NOT EXISTS (SELECT 1 FROM unnest(i.tags) AS tag WHERE tag LIKE %s)")
    params: list = [state.upper(), min_severity, max_severity]
    if not include_reviewed:
        params.append(REVIEW_TAG_PREFIX + '%')
    order = "ORDER BY d.citation NULLS LAST, i.category, i.id"
    try:
        with conn.cursor() as cur:
            if sample is not None:
                # Choose the ids first, so the text of the whole pile is not fetched.
                cur.execute(f"""
                    SELECT i.id
                    FROM barrier_issues i
                    JOIN regulatory_documents d ON d.id = i.document_id
                    WHERE d.jurisdiction = %s AND i.severity BETWEEN %s AND %s
                      {reviewed_clause}
                    ORDER BY i.id
                """, params)
                ids = [row[0] for row in cur.fetchall()]
                chosen = random.Random(seed).sample(ids, min(sample, len(ids)))
                print(f"  Sampled {len(chosen)} of {len(ids)} findings (seed {seed})")
                reviewed_clause = "AND i.id = ANY(%s)"
                params = params[:3] + [chosen]
            cur.execute(f"""
                SELECT i.id, i.category, i.severity, i.confidence, i.explanation,
                       i.text_examples, i.matched_phrases, i.implementation_approach,
                       d.id, d.citation, d.title, d.content, d.url
                FROM barrier_issues i
                JOIN regulatory_documents d ON d.id = i.document_id
                WHERE d.jurisdiction = %s AND i.severity BETWEEN %s AND %s
                  {reviewed_clause}
                {order}
            """, params)
            rows = cur.fetchall()
    finally:
        conn.close()

    findings = []
    for row in rows:
        content = row[11] or ''
        findings.append({
            'issue_id': row[0],
            'category': row[1],
            'severity': row[2],
            'confidence': float(row[3]) if row[3] is not None else None,
            'explanation': row[4],
            'text_examples': row[5],
            'matched_phrases': row[6],
            'suggested_fix': row[7],
            'document_id': row[8],
            'citation': row[9],
            'title': row[10],
            'authority_statutes': authority_statutes(content),
            'regulation_text': shorten(content),
            'url': row[12],
        })
    return findings


def main():
    parser = argparse.ArgumentParser(description='Export barrier findings for statute review')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--out', required=True, help='Directory for batch_N.json files')
    parser.add_argument('--batch-size', type=int, default=12, help='Findings per batch (default: 12)')
    parser.add_argument('--min-severity', type=int, default=DEFAULT_MIN_SEVERITY,
                        help=f'Lowest severity to export (default: {DEFAULT_MIN_SEVERITY})')
    parser.add_argument('--max-severity', type=int, default=10,
                        help='Highest severity to export (default: 10)')
    parser.add_argument('--sample', type=int,
                        help='Export a random sample of this many findings instead of all')
    parser.add_argument('--seed', type=int, default=0, help='Seed for --sample (default: 0)')
    parser.add_argument('--include-reviewed', action='store_true',
                        help='Also export findings that already have a review tag')
    args = parser.parse_args()

    findings = fetch_findings(args.state, args.min_severity, args.include_reviewed,
                              args.max_severity, args.sample, args.seed)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob('batch_*.json'):
        stale.unlink()

    # Sorted by citation, so findings on the same section land in the same batch
    # and the reviewer reads each section once.
    batches = [findings[i:i + args.batch_size] for i in range(0, len(findings), args.batch_size)]
    for number, batch in enumerate(batches, 1):
        (out_dir / f'batch_{number}.json').write_text(
            json.dumps(batch, indent=1, default=str), encoding='utf-8')
        print(f"  Wrote batch {number}/{len(batches)}: {len(batch)} findings "
              f"({batch[0]['citation']} to {batch[-1]['citation']})")
    print(f"\nExported {len(findings)} findings in {len(batches)} batches to {out_dir}")
    print("Give each batch and BARRIER_BRIEF.md to a reviewing agent, then run apply_barrier_reviews.py.")


if __name__ == '__main__':
    main()
