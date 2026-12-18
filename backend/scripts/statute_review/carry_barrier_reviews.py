#!/usr/bin/env python3
"""
Carry statute reviews over to barrier findings after a forced re-run.

A forced barrier re-run (cli --force) deletes each section's findings and writes
new ones, which drops the statute reviews that apply_barrier_reviews.py and
check_dead_references.py stored on the old findings. Export the reviewed
findings before the re-run, then run this script on the export:

    psql ... -At -c "select json_agg(row_to_json(bi)) from barrier_issues bi
                     where exists (select 1 from unnest(bi.tags) t
                                   where t like 'statute_review:%')" > reviewed.json

Findings are matched on (document_id, category); a section has at most one
finding per category. For each reviewed old finding:

- The re-run raised a finding in the same category: the new finding gets the
  review's tags and note, with a line saying the review was of the earlier
  wording. Its severity follows the verdict: upheld takes the reviewed
  severity, overstated takes the lower of the new and reviewed severities,
  not supported drops to 1. 'original_severity:<n>' records the new run's own
  rating.
- The re-run did not raise it and the verdict was upheld or overstated: the old
  finding is put back under the section's new analysis, tagged
  'carried_over_finding', since a reviewer found it valid.
- The re-run did not raise it and the verdict was not supported: nothing to do.

Usage (from backend/):
    python -m scripts.statute_review.carry_barrier_reviews --state ak \\
        --reviewed ../data/barrier_review/pre_s55/reviewed_issues.json
    python -m scripts.statute_review.carry_barrier_reviews ... --execute

Default is a dry run. Findings that already carry a review tag are skipped, so
running it twice changes nothing.
"""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER
from scripts.statute_review.apply_barrier_reviews import (
    ORIGINAL_SEVERITY_TAG_PREFIX,
    UNSUPPORTED_SEVERITY,
)
from scripts.statute_review.export_barrier_findings import REVIEW_TAG_PREFIX

CARRIED_FINDING_TAG = 'carried_over_finding'
TEXT_DIFFERS_TAG = 'text_differs_from_official'
# Columns copied when an old finding is put back; id, analysis_id, updated_at and
# topics are set afresh.
RESTORED_COLUMNS = (
    'document_id', 'category', 'explanation', 'severity', 'complexity', 'confidence',
    'matched_phrases', 'implementation_approach', 'effort_estimate', 'text_examples',
    'review_status', 'reviewed_by', 'reviewed_at', 'justification_notes', 'team_notes',
    'priority', 'impact_type', 'developer_status', 'developer_assigned', 'developer_notes',
    'resolution_type', 'resolution_comments', 'developer_question', 'developer_checked_at',
    'created_at', 'tags', 'is_verbatim', 'guidance_document_id',
)


def verdict_of(tags: list[str]) -> str | None:
    for tag in tags or []:
        if tag.startswith(REVIEW_TAG_PREFIX):
            return tag[len(REVIEW_TAG_PREFIX):]
    return None


def carried_severity(verdict: str, new_severity: int, reviewed_severity: int) -> int:
    if verdict == 'not_supported':
        return UNSUPPORTED_SEVERITY
    if verdict == 'overstated':
        return min(new_severity, reviewed_severity)
    return reviewed_severity


def carried_note(old: dict, new_severity: int) -> str:
    return (
        f"Review carried over from an earlier run of the barrier analysis. The review "
        f"was of that run's finding in this category, which may have been worded differently; the new "
        f"run rated this finding {new_severity}.\n\n{old['team_notes'] or ''}"
    ).rstrip()


def restored_note(old: dict) -> str:
    return (
        "Kept from an earlier run of the barrier analysis: the re-run did not raise "
        "this finding, but the statute review below found it valid.\n\n"
        f"{old['team_notes'] or ''}"
    ).rstrip()


def carry(state: str, old_findings: list[dict], execute: bool) -> Counter:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    outcome: Counter = Counter()
    started = time.time()
    try:
        with conn.cursor() as cur:
            for done, old in enumerate(old_findings, 1):
                verdict = verdict_of(old['tags'])
                if verdict is None:
                    outcome['no review tag'] += 1
                    continue

                cur.execute("""
                    SELECT a.id, a.classification, i.id, i.severity, i.tags, i.team_notes
                    FROM barrier_analyses a
                    LEFT JOIN barrier_issues i ON i.analysis_id = a.id AND i.category = %s
                    WHERE a.document_id = %s AND a.jurisdiction = %s
                """, (old['category'], old['document_id'], state.upper()))
                row = cur.fetchone()
                if row is None:
                    outcome['section has no analysis'] += 1
                    continue
                analysis_id, classification, new_id, new_severity, new_tags, new_notes = row

                if new_id is not None:
                    if verdict_of(new_tags) is not None:
                        outcome['already carried'] += 1
                        continue
                    tags = [t for t in (new_tags or []) if not t.startswith(ORIGINAL_SEVERITY_TAG_PREFIX)]
                    tags += [REVIEW_TAG_PREFIX + verdict, f"{ORIGINAL_SEVERITY_TAG_PREFIX}{new_severity}"]
                    if TEXT_DIFFERS_TAG in (old['tags'] or []):
                        tags.append(TEXT_DIFFERS_TAG)
                    note = carried_note(old, new_severity)
                    if execute:
                        cur.execute("""
                            UPDATE barrier_issues
                            SET severity = %s, tags = %s, team_notes = %s, updated_at = now()
                            WHERE id = %s
                        """, (carried_severity(verdict, new_severity, old['severity']), tags,
                              f"{new_notes}\n\n{note}" if new_notes else note, new_id))
                    outcome[f'carried to new finding ({verdict})'] += 1
                elif verdict == 'not_supported':
                    outcome['not raised again, not supported: dropped'] += 1
                else:
                    values = {c: old.get(c) for c in RESTORED_COLUMNS}
                    values['tags'] = list(old['tags'] or []) + [CARRIED_FINDING_TAG]
                    values['team_notes'] = restored_note(old)
                    if execute:
                        cols = ', '.join(('analysis_id',) + RESTORED_COLUMNS)
                        marks = ', '.join(['%s'] * (len(RESTORED_COLUMNS) + 1))
                        cur.execute(
                            f"INSERT INTO barrier_issues ({cols}) VALUES ({marks})",
                            (analysis_id, *values.values()),
                        )
                        if classification != 'has_issues':
                            cur.execute(
                                "UPDATE barrier_analyses SET classification = 'has_issues', "
                                "updated_at = now() WHERE id = %s", (analysis_id,))
                    outcome[f'old finding put back ({verdict})'] += 1

                if done % 100 == 0 or done == len(old_findings):
                    rate = done / max(time.time() - started, 1e-6)
                    print(f"  Processed {done}/{len(old_findings)} findings, "
                          f"ETA: {int((len(old_findings) - done) / rate)}s")
        if execute:
            conn.commit()
    finally:
        conn.close()
    return outcome


def main():
    parser = argparse.ArgumentParser(description='Carry statute reviews over to re-run barrier findings')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--reviewed', required=True,
                        help='JSON array of the reviewed barrier_issues rows, exported before the re-run')
    parser.add_argument('--execute', action='store_true', help='Write to the database (default is a dry run)')
    args = parser.parse_args()

    old_findings = json.loads(Path(args.reviewed).read_text(encoding='utf-8'))
    print(f"Reviewed findings in export: {len(old_findings)}; "
          f"verdicts: {dict(Counter(verdict_of(f['tags']) for f in old_findings))}")

    outcome = carry(args.state, old_findings, args.execute)
    print(f"\n{dict(sorted(outcome.items()))}")
    if not args.execute:
        print("Dry run. Pass --execute to write.")


if __name__ == '__main__':
    main()
