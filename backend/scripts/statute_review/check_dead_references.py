#!/usr/bin/env python3
"""
Check Alaska DEAD_SUPERSEDED_REFERENCES barrier findings against the akleg.gov
snapshot, without a reviewing agent.

The barrier pipeline files many different things under this category, and
only two kinds can be settled by looking sections up:

  stub          every quoted phrase is a dated "repealed" placeholder, e.g.
                "(c) Repealed 4/6/2002.". That is how the AAC keeps its
                numbering after a repeal; nothing dead is cited.
                -> not_supported
  dead          the regulation's own text cites a section the snapshot marks
                repealed or renumbered. The defect is real, but a reader loses
                little, so the severity is capped at CONFIRMED_SEVERITY_CAP.
                -> upheld, or overstated when the cap lowers it by 2 or more

Everything else (old editions adopted by reference, past dates, renamed
bodies, repealed sections named only in a history or authority note, sections
the snapshot does not publish) needs a reader and is left unreviewed.

The script writes batch files in the layout apply_barrier_reviews.py reads:

    python -m scripts.statute_review.check_dead_references --out ../data/barrier_review/dead
    python -m scripts.statute_review.apply_barrier_reviews --state ak \\
        --in ../data/barrier_review/dead/in --results ../data/barrier_review/dead/out --execute

Findings that already carry a review tag are skipped.
"""

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from lib.db import get_db_connection
from scripts.ak_statutes import resolve_snapshot_path
from scripts.statute_review.export_barrier_findings import REVIEW_TAG_PREFIX

CATEGORY = 'DEAD_SUPERSEDED_REFERENCES'
CONFIRMED_SEVERITY_CAP = 3
DEAD_STATUSES = ('repealed', 'renumbered')
REVIEWER = 'snapshot_check'
BATCH_SIZE = 100

_AAC_PATTERN = re.compile(r'\b(\d{1,2}) AAC (\d{1,3})\.(\d{3,4})\b')
_AS_PATTERN = re.compile(r'\bAS (\d{2})\.(\d{2})\.(\d{3})\b')
_STUB_PATTERN = re.compile(r'^\s*(\([^)]{1,4}\)\s*)*\[?repealed\b[^a-z]{0,40}$', re.IGNORECASE)
# "the former AS 08.72.175", "formerly located at 7 AAC 72.400" and the notes
# under a section point at repealed law on purpose, or are not part of the rule.
_HISTORY_PATTERN = re.compile(
    r'\bformer(ly)?\b|\boriginally\b|\bemergency amendments?\b|\beditor|^\s*authority:|^\s*eff\.|\bregister \d',
    re.IGNORECASE)


def citations_in(text: Optional[str]) -> List[str]:
    """Section-level AS and AAC citations in a text, in order, without repeats."""
    text = text or ''
    found = [(m.start(), f"{m[1]} AAC {m[2]}.{m[3]}") for m in _AAC_PATTERN.finditer(text)]
    found += [(m.start(), f"AS {m[1]}.{m[2]}.{m[3]}") for m in _AS_PATTERN.finditer(text)]
    return list(dict.fromkeys(citation for _, citation in sorted(found)))


def is_stub(phrases: Iterable[str]) -> bool:
    """True when every quoted phrase is a dated 'repealed' placeholder."""
    phrases = [p for p in phrases if p and p.strip()]
    return bool(phrases) and all(_STUB_PATTERN.match(p) for p in phrases)


def check_finding(finding: Dict, status: Dict[str, str]) -> Optional[Dict]:
    """A review result for one finding, or None when it needs a reader."""
    own = finding['citation']
    phrases = list(finding.get('matched_phrases') or [])
    quoted = phrases + list(finding.get('text_examples') or [])
    base = {'issue_id': finding['issue_id'], 'reviewer': REVIEWER, 'statute_mandate': 'not_applicable',
            'text_differs_from_official': False, 'evidence_gap': None}

    if is_stub(phrases):
        return {**base, 'rule': 'stub', 'verdict': 'not_supported', 'final_severity': 1,
                'statutes_checked': [], 'factual_errors': [],
                'reasoning': ('The finding quotes only dated "repealed" placeholders. The AAC leaves these '
                              'in place so the remaining subsections keep their numbers; they cite nothing '
                              'that is dead or superseded.')}

    historical = {c for phrase in quoted if _HISTORY_PATTERN.search(phrase) for c in citations_in(phrase)}
    dead_quoted = []
    for phrase in quoted:
        if _HISTORY_PATTERN.search(phrase):
            continue
        dead_quoted += [c for c in citations_in(phrase)
                        if c != own and c not in historical
                        and status.get(c) in DEAD_STATUSES and c not in dead_quoted]
    if dead_quoted:
        listed = ', '.join(f"{c} ({status[c]})" for c in dead_quoted)
        return {**base, 'rule': 'dead', 'verdict': 'upheld',
                'final_severity': min(finding['severity'], CONFIRMED_SEVERITY_CAP),
                'statutes_checked': dead_quoted, 'factual_errors': [],
                'reasoning': (f"The section's text cites {listed} in the akleg.gov snapshot, so the "
                              "reference is dead as the finding says. A reader is sent to a section with "
                              f"no text, which is a drafting defect; the severity is capped at "
                              f"{CONFIRMED_SEVERITY_CAP} because no reviewer weighed what is lost."),
                'evidence_gap': 'Checked by lookup only: nobody read what the repealed section used to provide.'}

    return None


def read_status(snapshot_path: Path) -> Dict[str, str]:
    """Status of every AS and AAC section in the snapshot, keyed by citation."""
    conn = sqlite3.connect(f"file:{snapshot_path.as_posix()}?mode=ro", uri=True)
    try:
        return {citation: status for citation, status in
                conn.execute("SELECT citation, status FROM sections")}
    finally:
        conn.close()


def fetch_findings() -> List[Dict]:
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT i.id, i.severity, d.citation, i.explanation, i.matched_phrases, i.text_examples
                FROM barrier_issues i
                JOIN regulatory_documents d ON d.id = i.document_id
                WHERE d.jurisdiction = 'AK' AND i.category = %s
                  AND NOT EXISTS (SELECT 1 FROM unnest(i.tags) AS tag WHERE tag LIKE %s)
                ORDER BY i.id
            """, (CATEGORY, REVIEW_TAG_PREFIX + '%'))
            rows = cur.fetchall()
    finally:
        conn.close()
    return [{'issue_id': r[0], 'severity': r[1], 'citation': r[2], 'explanation': r[3],
             'matched_phrases': r[4] or [], 'text_examples': r[5] or []} for r in rows]


def main():
    parser = argparse.ArgumentParser(description='Check Alaska dead-reference barrier findings against the snapshot')
    parser.add_argument('--out', required=True, help='Directory; batch files go in its in/ and out/ folders')
    parser.add_argument('--snapshot', type=str, help='Path to law.sqlite (default: same as ak_statutes.py)')
    args = parser.parse_args()

    snapshot_path = resolve_snapshot_path(args.snapshot)
    if not snapshot_path.exists():
        raise SystemExit(f"Snapshot not found: {snapshot_path}")
    status = read_status(snapshot_path)
    findings = fetch_findings()
    print(f"Unreviewed {CATEGORY} findings: {len(findings)}; snapshot sections: {len(status)}")

    checked, results, rules = [], [], Counter()
    for done, finding in enumerate(findings, 1):
        result = check_finding(finding, status)
        if result is None:
            rules['left for a reader'] += 1
        else:
            rules[result.pop('rule')] += 1
            checked.append(finding)
            results.append(result)
        if done % 200 == 0 or done == len(findings):
            print(f"  Checked {done}/{len(findings)} findings")

    for name, records in (('in', checked), ('out', results)):
        directory = Path(args.out) / name
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob('batch_*.json'):
            stale.unlink()
        for number, start in enumerate(range(0, len(records), BATCH_SIZE), 1):
            (directory / f'batch_{number}.json').write_text(
                json.dumps(records[start:start + BATCH_SIZE], indent=1), encoding='utf-8')

    for rule, count in rules.most_common():
        print(f"  {rule}: {count}")
    print(f"\nWrote {len(results)} results to {Path(args.out)}. Apply them with apply_barrier_reviews.py "
          "(--in <out>/in --results <out>/out).")


if __name__ == '__main__':
    main()
