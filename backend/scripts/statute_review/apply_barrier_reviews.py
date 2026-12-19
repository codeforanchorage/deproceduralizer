#!/usr/bin/env python3
"""
Write barrier review results back to barrier_issues.

Reads the batch files written by export_barrier_findings.py and the matching
result files the reviewing agents produced (same file names, in another
directory), validates them, and updates each finding:

- severity becomes the reviewed severity;
- tags gain 'statute_review:<verdict>' and 'original_severity:<n>', so the
  pipeline's own rating is never lost;
- team_notes gains a dated note with the reviewer's reasoning.

review_status and reviewed_by are left alone: they record human review, and
this is not one.

Usage (from backend/):
    python -m scripts.statute_review.apply_barrier_reviews --state ak \\
        --in ../data/barrier_review/in --results ../data/barrier_review/out
    python -m scripts.statute_review.apply_barrier_reviews ... --execute

Default is a dry run. A finding that already has a review tag is skipped.
"""

import argparse
import json
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Optional

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER
from scripts.statute_review.export_barrier_findings import REVIEW_TAG_PREFIX

VERDICTS = ('upheld', 'overstated', 'not_supported')
STATUTE_MANDATES = ('required', 'authorized', 'silent', 'not_applicable', 'not_checked')
ORIGINAL_SEVERITY_TAG_PREFIX = 'original_severity:'
NOTE_HEADING = 'Statute review (AI agent with statute text, not a human review)'
# check_dead_references.py marks its results with this reviewer: no agent read anything.
SNAPSHOT_CHECK_REVIEWER = 'snapshot_check'
SNAPSHOT_CHECK_HEADING = 'Statute review (automatic lookup in the akleg.gov snapshot, not a human review)'
# severity is NOT NULL with a 1-10 check, so an unsupported finding is stored at the floor.
UNSUPPORTED_SEVERITY = 1


def load_records(directory: Path, key: str) -> dict[int, dict]:
    records = {}
    for path in sorted(directory.glob('batch_*.json')):
        for record in json.loads(path.read_text(encoding='utf-8')):
            if isinstance(record, dict) and isinstance(record.get(key), int):
                records[record[key]] = record
    return records


def normalize(result: dict, original_severity: int) -> Optional[dict]:
    """Return a cleaned result, or None when it cannot be used."""
    verdict = result.get('verdict')
    reasoning = (result.get('reasoning') or '').strip()
    if verdict not in VERDICTS or not reasoning:
        return None

    severity = result.get('final_severity')
    if verdict == 'not_supported':
        severity = UNSUPPORTED_SEVERITY
    elif not isinstance(severity, int) or isinstance(severity, bool) or not 1 <= severity <= 10:
        return None
    elif verdict == 'upheld' and severity < original_severity - 1:
        # "Upheld" with a large drop is really "overstated".
        verdict = 'overstated'

    mandate = result.get('statute_mandate')
    return {
        'verdict': verdict,
        'final_severity': severity,
        'reasoning': reasoning,
        'statute_mandate': mandate if mandate in STATUTE_MANDATES else 'not_checked',
        'statutes_checked': [s for s in result.get('statutes_checked') or [] if isinstance(s, str)],
        'factual_errors': [e for e in result.get('factual_errors') or [] if isinstance(e, str)],
        'text_differs_from_official': result.get('text_differs_from_official') is True,
        'evidence_gap': result.get('evidence_gap') if isinstance(result.get('evidence_gap'), str) else None,
        'snapshot_check': result.get('reviewer') == SNAPSHOT_CHECK_REVIEWER,
    }


def build_note(review: dict, original_severity: int, review_date: date) -> str:
    lines = [
        f"{SNAPSHOT_CHECK_HEADING if review.get('snapshot_check') else NOTE_HEADING}, {review_date.isoformat()}: {review['verdict'].replace('_', ' ')}. "
        f"Severity {original_severity} -> {review['final_severity']}.",
        review['reasoning'],
    ]
    if review['statutes_checked']:
        lines.append(f"Read: {', '.join(review['statutes_checked'])}. "
                     f"Statute mandate: {review['statute_mandate'].replace('_', ' ')}.")
    if review['text_differs_from_official']:
        lines.append("Our copy of this section differs from the official text; "
                     "the finding rests at least partly on that difference.")
    if review['factual_errors']:
        lines.append("Errors in the finding: " + ' | '.join(review['factual_errors']))
    if review['evidence_gap']:
        lines.append(f"Not verified: {review['evidence_gap']}")
    return '\n'.join(lines)


def apply_reviews(state: str, reviews: dict[int, dict], execute: bool) -> Counter:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    outcome: Counter = Counter()
    today = date.today()
    started = time.time()
    try:
        with conn.cursor() as cur:
            for done, (issue_id, review) in enumerate(reviews.items(), 1):
                cur.execute("""
                    SELECT i.severity, i.tags, i.team_notes
                    FROM barrier_issues i JOIN regulatory_documents d ON d.id = i.document_id
                    WHERE i.id = %s AND d.jurisdiction = %s
                """, (issue_id, state.upper()))
                row = cur.fetchone()
                if row is None:
                    outcome['not in database'] += 1
                    continue
                severity, tags, team_notes = row[0], list(row[1] or []), row[2]
                if any(tag.startswith(REVIEW_TAG_PREFIX) for tag in tags):
                    outcome['already reviewed'] += 1
                    continue

                note = build_note(review, severity, today)
                new_tags = tags + [REVIEW_TAG_PREFIX + review['verdict'],
                                   f"{ORIGINAL_SEVERITY_TAG_PREFIX}{severity}"]
                if review['text_differs_from_official']:
                    new_tags.append('text_differs_from_official')
                if execute:
                    cur.execute("""
                        UPDATE barrier_issues
                        SET severity = %s, tags = %s, team_notes = %s, updated_at = now()
                        WHERE id = %s
                    """, (review['final_severity'], new_tags,
                          f"{team_notes}\n\n{note}" if team_notes else note, issue_id))
                outcome['updated' if execute else 'would update'] += 1

                if done % 50 == 0 or done == len(reviews):
                    rate = done / max(time.time() - started, 1e-6)
                    print(f"  Applied {done}/{len(reviews)} reviews, "
                          f"ETA: {int((len(reviews) - done) / rate)}s")
        if execute:
            conn.commit()
    finally:
        conn.close()
    return outcome


def main():
    parser = argparse.ArgumentParser(description='Write barrier review results to barrier_issues')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--in', dest='in_dir', required=True, help='Directory of exported batch files')
    parser.add_argument('--results', required=True, help='Directory of reviewer result files')
    parser.add_argument('--execute', action='store_true', help='Write to the database (default is a dry run)')
    args = parser.parse_args()

    exported = load_records(Path(args.in_dir), 'issue_id')
    results = load_records(Path(args.results), 'issue_id')

    reviews, invalid = {}, []
    for issue_id, result in results.items():
        if issue_id not in exported:
            continue
        review = normalize(result, exported[issue_id]['severity'])
        if review is None:
            invalid.append(issue_id)
        else:
            reviews[issue_id] = review

    missing = sorted(set(exported) - set(results))
    print(f"Findings exported: {len(exported)}; results: {len(results)}; "
          f"missing: {len(missing)}; not in export: {len(set(results) - set(exported))}; "
          f"invalid: {len(invalid)}")
    if missing:
        print(f"  Missing issue ids (first 20): {missing[:20]}")
    if invalid:
        print(f"  Invalid issue ids (first 20): {invalid[:20]}")
    print(f"Verdicts: {dict(Counter(r['verdict'] for r in reviews.values()))}")
    print(f"Reviewed severities: {dict(sorted(Counter(r['final_severity'] for r in reviews.values()).items()))}")
    print(f"Text differs from the official text: {sum(r['text_differs_from_official'] for r in reviews.values())}")

    outcome = apply_reviews(args.state, reviews, args.execute)
    print(f"\n{dict(outcome)}")
    if not args.execute:
        print("Dry run. Pass --execute to write.")


if __name__ == '__main__':
    main()
