#!/usr/bin/env python3
"""
Write statute review results into the Tier 3 columns.

Reads the batch files written by export_findings.py and the matching result
files the reviewing agents produced (same file names, in another directory),
validates them, and updates compliance_issue_analyses.

Usage (from backend/):
    python -m scripts.statute_review.apply_reviews --state ak \\
        --in ../data/statute_review/in --results ../data/statute_review/out
    python -m scripts.statute_review.apply_reviews ... --execute

Default is a dry run. Results are marked tier3_trigger_reason = 'in_session_review'
so they are never mistaken for the research pipeline's own Tier 3. The earlier
one-line summary is replaced by the reviewer's reasoning and kept in
tier3_flags.original_review_summary.

The Tier 3 severity-adjustment column only allows -3..+3. A larger change is
stored in tier3_flags.severity_change and the column is left NULL;
final_severity always holds the reviewed value.
"""

import argparse
import json
import time
from collections import Counter
from pathlib import Path
from typing import Optional

from psycopg.types.json import Jsonb

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER

TRIGGER_REASON = 'in_session_review'
REVIEW_METHOD = "in_session_review (agent with statute text; not the pipeline's Tier 3 prompt)"
CLASSIFICATIONS = ('burdensome', 'justified', 'unrelated')
STATUTE_MANDATES = ('required', 'authorized', 'silent', 'not_checked')
MAX_COLUMN_ADJUSTMENT = 3

# Alaska: reviewers disagreed on whether a Title 12 licensing fee is the agency's
# choice. AS 08.01.065(a) and (c) settle it, so one rule is applied to all of them.
AK_FEE_ISSUE_TYPES = ('fee_no_waiver', 'disproportionate_fee', 'fines_fees_penalties')
AK_FEE_STATUTE = 'AS 08.01.065'
AK_FEE_NOTE = (
    " Normalized across the review: AS 08.01.065(a) and (c) require the department to charge fees and to set "
    "them so each occupation's total collections approximately equal its regulatory costs. The fee and its "
    "aggregate level are therefore compelled by statute; individual amounts, refundability and waivers are the "
    "department's choice, but any waiver must be recovered from the same occupation's other licensees.")


def load_batches(directory: Path) -> dict[int, dict]:
    records = {}
    for path in sorted(directory.glob('batch_*.json')):
        for record in json.loads(path.read_text(encoding='utf-8')):
            records[record['analysis_id']] = record
    return records


def validate(result: dict) -> Optional[str]:
    """Return what is wrong with a reviewer's result, or None."""
    if result.get('classification') not in CLASSIFICATIONS:
        return f"classification {result.get('classification')!r}"
    severity = result.get('final_severity')
    if severity is not None and not (isinstance(severity, int) and 1 <= severity <= 10):
        return f"final_severity {severity!r}"
    if result.get('statute_mandate') not in STATUTE_MANDATES:
        return f"statute_mandate {result.get('statute_mandate')!r}"
    confidence = result.get('confidence')
    if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        return f"confidence {confidence!r}"
    if not (result.get('reasoning') or '').strip():
        return "empty reasoning"
    return None


def is_ak_licensing_fee(finding: dict, result: dict) -> bool:
    """A Title 12 fee finding governed by the AS 08.01.065 cost-recovery rule."""
    reasoning = (result.get('reasoning') or '').lower()
    return (finding['issue_type'] in AK_FEE_ISSUE_TYPES
            and (finding.get('citation') or '').startswith('12 AAC 02.')
            and AK_FEE_STATUTE in result.get('statutes_checked', [])
            and result['classification'] != 'unrelated'
            # Fingerprint fees and reinstatement back fees have their own statutes.
            and 'fingerprint' not in reasoning and 'back fee' not in reasoning)


def normalize(finding: dict, result: dict, state: str) -> dict:
    """Clean a result and apply jurisdiction-wide rules. Returns a new dict."""
    result = dict(result)
    result['reviewer_classification'] = result['classification']
    result['factual_errors'] = result.get('factual_errors') or []
    result['statutes_checked'] = result.get('statutes_checked') or []
    result['federal_mandate_found'] = bool(result.get('federal_mandate_found'))
    result['state_has_discretion'] = bool(result.get('state_has_discretion', True))
    if result['classification'] == 'unrelated':
        result['final_severity'] = None
    if state == 'ak' and is_ak_licensing_fee(finding, result):
        result.update(classification='justified', statute_mandate='required', state_has_discretion=True,
                      normalized_rule='AS 08.01.065 cost recovery')
        result['reasoning'] = result['reasoning'] + AK_FEE_NOTE
    return result


def severity_change(finding: dict, result: dict) -> Optional[int]:
    if result['final_severity'] is None or finding.get('tier2_severity') is None:
        return None
    return result['final_severity'] - finding['tier2_severity']


def apply(state: str, findings: dict[int, dict], results: dict[int, dict]) -> int:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    updated, start = 0, time.time()
    try:
        with conn.cursor() as cur:
            for done, (analysis_id, result) in enumerate(sorted(results.items()), 1):
                finding = findings[analysis_id]
                change = severity_change(finding, result)
                classification = result['classification']
                flags = {
                    'review_method': REVIEW_METHOD,
                    'severity_change': change,
                    'statute_mandate': result['statute_mandate'],
                    'statutes_checked': result['statutes_checked'],
                    'factual_errors': result['factual_errors'],
                    'evidence_gap': result.get('evidence_gap'),
                    'original_review_summary': finding.get('review_summary'),
                    'reviewer_classification': result['reviewer_classification'],
                    'normalized_rule': result.get('normalized_rule'),
                }
                column_change = change if change is not None and abs(change) <= MAX_COLUMN_ADJUSTMENT else None
                cur.execute("""
                    UPDATE compliance_issue_analyses SET
                        tier3_classification = %s, tier3_confidence = %s, tier3_reasoning = %s,
                        tier3_severity_adjustment = %s, tier3_severity_adjustment_reasoning = %s,
                        final_severity = %s,
                        argument_for_regulation = %s, argument_against_regulation = %s,
                        web_search_summary = %s, federal_mandate_found = %s, state_has_discretion = %s,
                        tier3_flags = %s, tier3_evidence_gap = %s, review_summary = %s,
                        tier3_completed_at = NOW(), tier3_trigger_reason = %s,
                        requirement_found = %s, is_justified = %s, classification_tier = 3,
                        highest_tier_completed = GREATEST(COALESCE(highest_tier_completed, 0), 3),
                        updated_at = NOW()
                    WHERE id = %s AND jurisdiction = %s AND tier2_classification = 'burdensome'
                """, (classification, result['confidence'], result['reasoning'],
                      column_change, result.get('severity_adjustment_reasoning'), result['final_severity'],
                      result.get('argument_for_regulation') or finding.get('argument_for'),
                      result.get('argument_against_regulation') or finding.get('argument_against'),
                      result.get('web_search_summary') or None,
                      result['federal_mandate_found'], result['state_has_discretion'],
                      Jsonb(flags), bool(result.get('evidence_gap')), result['reasoning'],
                      TRIGGER_REASON, classification in ('burdensome', 'justified'),
                      classification == 'justified', analysis_id, state.upper()))
                updated += cur.rowcount
                if done % 100 == 0 or done == len(results):
                    rate = done / max(time.time() - start, 0.001)
                    print(f"  Applied {done}/{len(results)} reviews, ETA: {(len(results) - done) / rate:.0f}s")
        conn.commit()
    finally:
        conn.close()
    return updated


def main():
    parser = argparse.ArgumentParser(description='Write statute review results into the Tier 3 columns')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--in', dest='in_dir', required=True, help='Directory of exported batch files')
    parser.add_argument('--results', required=True, help='Directory of reviewer result files')
    parser.add_argument('--save', help='Also write the normalized results to this JSON file')
    parser.add_argument('--execute', action='store_true', help='Write to the database (default is a dry run)')
    args = parser.parse_args()

    findings = load_batches(Path(args.in_dir))
    raw_results = load_batches(Path(args.results))
    missing = sorted(set(findings) - set(raw_results))
    unknown = sorted(set(raw_results) - set(findings))
    problems = {aid: validate(r) for aid, r in raw_results.items() if aid in findings}
    invalid = {aid: p for aid, p in problems.items() if p}
    print(f"Findings exported: {len(findings)}; results: {len(raw_results)}; "
          f"missing: {len(missing)}; not in export: {len(unknown)}; invalid: {len(invalid)}")
    for aid, problem in list(invalid.items())[:10]:
        print(f"  invalid {aid}: {problem}")
    if missing:
        print(f"  missing e.g. {missing[:10]}")

    results = {aid: normalize(findings[aid], r, args.state)
               for aid, r in raw_results.items() if aid in findings and aid not in invalid}
    print("After normalization:", dict(Counter(r['classification'] for r in results.values())))
    print("  rule applied:", sum(1 for r in results.values() if r.get('normalized_rule')))
    print("  severities:", dict(sorted(Counter(r['final_severity'] for r in results.values()
                                                if r['final_severity'] is not None).items())))

    if args.save:
        Path(args.save).write_text(json.dumps(
            sorted(results.values(), key=lambda r: r['analysis_id']), indent=1), encoding='utf-8')
        print(f"Saved normalized results to {args.save}")

    if not args.execute:
        print("\nDry run. Pass --execute to update the database.")
        return
    print(f"\nUpdated {apply(args.state, findings, results)} analyses")


if __name__ == '__main__':
    main()
