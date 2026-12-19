#!/usr/bin/env python3
"""
Extract definitions from regulation text by pattern, with no LLM call.

batch_definitions.py asks a model to find definitions. Codes that write them in
a fixed form can be read directly, which costs nothing and quotes the text
exactly. This script reads the forms the Alaska Administrative Code and the
Anchorage Municipal Code use:

    (3) "license" means a license, certificate, permit, ...;        (AAC)
    "Person" means individual natural persons, partnerships, ...     (AMC)
    "Abutting lots." Two lots abut when they share a common lot line. (AMC Title 21)
    In this chapter, "quantity" means the total liquid content ...   (one definition in a sentence)
    Abandon means to desert or leave without care ...                (only in sections titled Definitions)

and stores each as a row in `definitions`, with the scope sentence that
introduces it ("In this chapter, unless the context requires otherwise,").

Usage (from backend/):
    python -m scripts.extract_definitions_regex --state ak            # dry run: counts and samples
    python -m scripts.extract_definitions_regex --state ak --execute
    python -m scripts.extract_definitions_regex --state anc --execute --limit 200

Running it again replaces its own earlier rows for the jurisdiction, except
rows a person has reviewed, which are kept as they are. Rows from other
extractors are never touched, and a term another row already defines in the
same section is not added twice.
"""

import argparse
import re
import time
from collections import Counter
from dataclasses import dataclass
from typing import Optional

from lib.db import get_db_connection
from lib.jurisdictions import VALID_JURISDICTIONS_LOWER

MODEL_VERSION = 'regex-v1'

QUOTE_OPEN = '"\u201c'
QUOTE_CLOSE = '"\u201d'
_Q_OPEN = f'[{QUOTE_OPEN}]'
_Q_CLOSE = f'[{QUOTE_CLOSE}]'
_TERM = f'{_Q_OPEN}(?P<term>[^{QUOTE_OPEN}{QUOTE_CLOSE}\\n]{{1,100}}?){_Q_CLOSE}'
_MORE_TERMS = f'(?P<more>(?:\\s*(?:,|,?\\s*or|,?\\s*and)\\s*{_Q_OPEN}[^{QUOTE_OPEN}{QUOTE_CLOSE}\\n]{{1,100}}{_Q_CLOSE})*)'
_VERB = (r'(?P<verb>means|mean|shall mean|includes|include|shall include|does not include|do not include|'
         r'has the same meaning|have the same meaning|has the meaning|have the meaning|refers to|is defined)')
_MARKER = r'(?P<marker>\(?[0-9A-Za-z]{1,4}[.)])?'

# In this chapter, "quantity" means ...   (the scope sentence and the term share a line)
INLINE_ITEM = re.compile(
    rf'^(?P<indent>\s*){_MARKER}\s*(?P<lead>[^{QUOTE_OPEN}{QUOTE_CLOSE}\n]{{6,220}}?)\s*{_TERM}{_MORE_TERMS}'
    rf'\s*,?\s*(?:[^"\n]{{0,60}}?,\s*)?{_VERB}\b')
# (3) "license" means ...     /     "Person" or "people" means ...
QUOTED_ITEM = re.compile(rf'^(?P<indent>\s*){_MARKER}\s*{_TERM}{_MORE_TERMS}\s*,?\s*(?:[^"\n]{{0,60}}?,\s*)?{_VERB}\b')
# "Abutting lots." Two lots abut ...   (the full stop sits inside the quotation marks)
DOTTED_ITEM = re.compile(rf'^(?P<indent>\s*){_MARKER}\s*{_Q_OPEN}(?P<term>[^{QUOTE_OPEN}{QUOTE_CLOSE}\n]{{1,100}}?)\.{_Q_CLOSE}\s+\S')
# Abandon means ...   (no quotation marks; trusted only in a definitions section)
BARE_ITEM = re.compile(r"^(?P<indent>\s*)(?P<marker>)(?P<term>[A-Z][A-Za-z0-9 ,/'()&-]{1,80}?)\s+"
                       r"(?P<verb>means|shall mean)\b")

ANY_MARKER = re.compile(r'^\s*\(?[0-9A-Za-z]{1,4}[.)]\s')
NUMBER_MARKER = re.compile(r'^\s*\(\d+\)\s')
NOTES_LINE = re.compile(r'^\s*Notes\s*$')
SCOPE_LEAD = re.compile(
    r'\b(in this|as used in|for (?:the )?purposes? of|when used in|wherever used in|unless the context|'
    r'unless otherwise provided|in addition to the definitions|in (?:AS|\d+ AAC) \d|'
    r'the following (?:words|terms|definitions)|shall have the meaning|have the following meanings?)\b', re.I)
SCOPE_LEVEL = re.compile(r'\bthis (title|subtitle|chapter|subchapter|article|part|subpart|section|subsection)\b', re.I)
POINTER = re.compile(r'\b(?:has|have) the (?:same )?meaning\b', re.I)
FEDERAL = re.compile(r'\bU\.?S\.?C\b|\bC\.?F\.?R\b|\bPub(?:lic)?\.? ?L(?:aw)?\b', re.I)
SAME_CORPUS = {
    'AK': re.compile(r'\b\d+ AAC \d'),
    'ANC': re.compile(r'\b(?:AMC|AMCR|section|chapter|title) ?\d+(?:\.\d+)+', re.I),
}
REPEALED = re.compile(r'^\W*(repealed|reserved)\b', re.I)
MAX_BARE_TERM_WORDS = 6


@dataclass
class Definition:
    term: str
    text: str
    scope: Optional[str]
    scope_level: Optional[str]
    source_location: Optional[str]
    definition_type: str
    is_cross_reference: bool
    reference_completeness: Optional[str]
    reference_target: Optional[str]


def body_of(content: str) -> list[str]:
    """The section's own lines, without the trailing Notes block (history, authority)."""
    lines = (content or '').splitlines()
    for index, line in enumerate(lines):
        if NOTES_LINE.match(line):
            return lines[:index]
    return lines


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def match_item(line: str, bare_allowed: bool) -> Optional[re.Match]:
    match = QUOTED_ITEM.match(line) or DOTTED_ITEM.match(line)
    if match is None:
        inline = INLINE_ITEM.match(line)
        if inline and SCOPE_LEAD.search(inline.group('lead')):
            return inline
    if match is None and bare_allowed:
        match = BARE_ITEM.match(line)
        if match and len(match.group('term').split()) > MAX_BARE_TERM_WORDS:
            return None
    return match


def terms_of(match: re.Match) -> list[str]:
    terms = [match.group('term')]
    more = match.groupdict().get('more')
    if more:
        terms += re.findall(f'{_Q_OPEN}([^{QUOTE_OPEN}{QUOTE_CLOSE}]+){_Q_CLOSE}', more)
    cleaned = []
    for term in terms:
        term = term.strip().rstrip('.,;:').strip()
        if term and term not in cleaned:
            cleaned.append(term)
    return cleaned


def scope_from(sentence: str) -> tuple[str, Optional[str]]:
    # "(a) In this chapter," -> "In this chapter,": the paragraph marker is not part of the scope.
    sentence = re.sub(r'^\(?[0-9A-Za-z]{1,4}[.)]\s+', '', sentence)
    level = SCOPE_LEVEL.search(sentence)
    name = level.group(1).lower() if level else None
    return sentence[:300], 'section' if name == 'subsection' else name


def scope_for(lines: list[str], match: re.Match, first_item_index: int) -> tuple[Optional[str], Optional[str]]:
    """The sentence introducing the definitions, and the level it names."""
    lead = match.groupdict().get('lead')
    if lead:
        # Keep the introducing phrase only, not the rule that precedes it on the same line.
        starts = [found.start() for found in SCOPE_LEAD.finditer(lead)]
        phrase = lead[starts[-1]:] if starts else lead
        phrase = re.sub(r',?\s*the (?:term|word|phrase)s?\s*$', '', phrase.strip())
        return scope_from(phrase.rstrip(',:; ').strip())
    for index in range(first_item_index - 1, max(-1, first_item_index - 4), -1):
        line = lines[index].strip()
        # The line just above the first definition introduces the list when it trails off.
        trails_off = index == first_item_index - 1 and line.endswith((',', ':'))
        if line and (SCOPE_LEAD.search(line) or trails_off):
            return scope_from(line)
    return None, None


def classify(text: str, verb: Optional[str], jurisdiction: str) -> tuple[bool, Optional[str], Optional[str]]:
    """(is_cross_reference, reference_completeness, reference_target) for one definition."""
    if not POINTER.search(text):
        return False, None, None
    after = POINTER.split(text, maxsplit=1)[1]
    completeness = 'pure_pointer' if len(after) < 140 and (verb or '').endswith('meaning') else 'hybrid'
    if FEDERAL.search(after):
        target = 'federal'
    elif SAME_CORPUS.get(jurisdiction) and SAME_CORPUS[jurisdiction].search(after):
        target = 'same_corpus'
    else:
        target = 'other'
    return True, completeness, target


def extract_definitions(content: str, title: str, jurisdiction: str) -> list[Definition]:
    lines = body_of(content)
    bare_allowed = 'definition' in (title or '').lower()
    starts = [(index, match) for index, line in enumerate(lines)
              if (match := match_item(line, bare_allowed)) is not None]
    if not starts:
        return []
    start_indexes = {index for index, _ in starts}
    first_item_index = starts[0][0]
    definitions: list[Definition] = []
    seen: set[str] = set()

    for index, match in starts:
        indent = len(match.group('indent'))
        numbered = bool(NUMBER_MARKER.match(lines[index]))
        end = index + 1
        while end < len(lines):
            line = lines[end]
            if not line.strip() or end in start_indexes:
                break
            line_indent = indent_of(line)
            if line_indent < indent:
                break
            if line_indent == indent:
                # A sibling paragraph ends the definition; its own sub-items do not.
                if numbered and NUMBER_MARKER.match(line):
                    break
                if not match.group('marker') and ANY_MARKER.match(line):
                    break
            end += 1
        text = '\n'.join(part.rstrip() for part in lines[index:end]).strip()
        after_term = text[match.end('term'):]
        if REPEALED.match(after_term.lstrip('."\u201d ')) or len(text) < len(match.group('term')) + 8:
            continue
        scope, scope_level = scope_for(lines, match, first_item_index)
        verb = match.groupdict().get('verb')
        is_reference, completeness, target = classify(text, verb, jurisdiction)
        for term in terms_of(match):
            normalized = term.lower()
            if normalized in seen:
                continue
            seen.add(normalized)
            definitions.append(Definition(
                term=term,
                text=text,
                scope=scope,
                scope_level=scope_level,
                source_location=(match.group('marker') or None),
                definition_type='abbreviation' if re.fullmatch(r'[A-Z][A-Z0-9&/-]{1,9}', term) else 'formal',
                is_cross_reference=is_reference,
                reference_completeness=completeness,
                reference_target=target,
            ))
    return definitions


# ---------------------------------------------------------------------------
# database
# ---------------------------------------------------------------------------

def scope_document(cur, document_id: int, level: Optional[str], cache: dict) -> Optional[int]:
    """The id of the section's ancestor at the scope's level (the section itself for 'section')."""
    if level is None:
        return None
    if level == 'section':
        return document_id
    key = (document_id, level)
    if key not in cache:
        cur.execute("""
            WITH RECURSIVE up AS (
                SELECT id, parent_id, hierarchy_level FROM regulatory_documents WHERE id = %s
                UNION ALL
                SELECT p.id, p.parent_id, p.hierarchy_level
                FROM regulatory_documents p JOIN up ON p.id = up.parent_id
            )
            SELECT id FROM up WHERE hierarchy_level = %s LIMIT 1
        """, (document_id, level))
        row = cur.fetchone()
        cache[key] = row[0] if row else None
    return cache[key]


def run(state: str, execute: bool, limit: Optional[int], samples: int) -> Counter:
    jurisdiction = state.upper()
    conn = get_db_connection()
    if conn is None:
        raise RuntimeError("Could not connect to database")
    outcome: Counter = Counter()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, url, title, content FROM regulatory_documents
                WHERE jurisdiction = %s AND hierarchy_level = 'section'
                  AND content IS NOT NULL AND content <> ''
                  AND content ~ '(means|meaning|[.][\u201d"] )'
                ORDER BY id
            """ + (" LIMIT %s" if limit else ""), (jurisdiction, limit) if limit else (jurisdiction,))
            documents = cur.fetchall()
            print(f"{len(documents)} {jurisdiction} sections to read")

            if execute:
                cur.execute("""
                    DELETE FROM definitions d USING regulatory_documents r
                    WHERE r.id = d.document_id AND r.jurisdiction = %s AND d.model_version = %s
                      AND d.review_status = 'unreviewed' AND d.reviewed_at IS NULL
                      AND d.developer_checked_at IS NULL
                """, (jurisdiction, MODEL_VERSION))
                outcome['earlier rows replaced'] = cur.rowcount

            cur.execute("""
                SELECT d.document_id, lower(d.term) FROM definitions d
                JOIN regulatory_documents r ON r.id = d.document_id WHERE r.jurisdiction = %s
            """, (jurisdiction,))
            existing = set(cur.fetchall())

            scope_cache: dict = {}
            started = time.time()
            shown = 0
            for done, (document_id, url, title, content) in enumerate(documents, 1):
                found = extract_definitions(content, title, jurisdiction)
                if found:
                    outcome['sections with definitions'] += 1
                for definition in found:
                    outcome['definitions'] += 1
                    outcome[f"scope level: {definition.scope_level or 'not stated'}"] += 1
                    if definition.is_cross_reference:
                        outcome['defined by reference'] += 1
                    if (document_id, definition.term.lower()) in existing:
                        outcome['already stored (kept)'] += 1
                        continue
                    if shown < samples and outcome['definitions'] % 97 == 1:
                        shown += 1
                        print(f"  sample: {title[:50]} | {definition.term!r} | scope={definition.scope_level} | "
                              f"{definition.text[:110]!r}")
                    if execute:
                        cur.execute("""
                            INSERT INTO definitions
                            (document_id, url, term, verbatim_text, is_verbatim_text_complete,
                             scope, source_location, definition_overlap, model_version, scope_level,
                             scope_document_id, definition_type, is_cross_reference,
                             reference_completeness, reference_target)
                            VALUES (%s, %s, %s, %s, true, %s, %s, 1.0, %s, %s, %s, %s, %s, %s, %s)
                        """, (
                            document_id, url, definition.term, definition.text,
                            definition.scope, definition.source_location, MODEL_VERSION, definition.scope_level,
                            scope_document(cur, document_id, definition.scope_level, scope_cache),
                            definition.definition_type, definition.is_cross_reference,
                            definition.reference_completeness, definition.reference_target,
                        ))
                        outcome['inserted'] += 1
                if done % 2000 == 0 or done == len(documents):
                    rate = done / max(time.time() - started, 0.001)
                    print(f"  Read {done}/{len(documents)} sections, {outcome['definitions']} definitions, "
                          f"ETA: {int((len(documents) - done) / rate)}s")
        if execute:
            conn.commit()
        else:
            conn.rollback()
    finally:
        conn.close()
    return outcome


def main():
    parser = argparse.ArgumentParser(description='Extract definitions by pattern (no LLM)')
    parser.add_argument('--state', required=True, choices=VALID_JURISDICTIONS_LOWER)
    parser.add_argument('--execute', action='store_true', help='Write to the database (default is a dry run)')
    parser.add_argument('--limit', type=int, help='Read only the first N sections')
    parser.add_argument('--samples', type=int, default=12, help='Sample definitions to print (default: 12)')
    args = parser.parse_args()

    outcome = run(args.state, args.execute, args.limit, args.samples)
    print()
    for label, count in sorted(outcome.items()):
        print(f"  {label}: {count}")
    print("\nWritten." if args.execute else "\nDry run. Pass --execute to write.")


if __name__ == '__main__':
    main()
