#!/usr/bin/env python3
"""
anc_code_loader.py - Load the Municipality of Anchorage codes from the eCode360
cache into the database.

anc_code_fetch.py downloads; this script never talks to eCode360. It reads the
cache under data/anc_ecode_cache/ (toc.json, chapters.json, content/<guid>.json)
and writes:

- regulatory_documents (jurisdiction 'ANC'): the Anchorage Municipal Code (AMC)
  and the Anchorage Municipal Code of Regulations (AMCR), as title > chapter >
  [article] > section rows in the amc_* columns. AMCR keeps eCode360's R prefix
  in amc_title / amc_chapter / amc_section ("R21.20.001") so its titles never
  collide with AMC titles; the citation drops it ("AMCR 21.20.001").
- statutes (jurisdiction 'ANC'): the Anchorage Charter, as article > section
  rows in the anc_* columns. citation holds the section ("4.01"), cited
  "Anchorage Charter 4.01".

The cache can be partial: only chapters already fetched are loaded, and a rerun
after more fetching adds the rest. source_index is the eCode360 node id, so a
document keeps its row (and its analyses) across reruns however the cache grows.
Stale-document cleanup runs only when every chapter in the outline is cached.

eCode360 returns a section's own text and its list items separately: the
section text runs on past the place the list belongs ("... within two months
from: If the assembly determines ..."). The list is put back after the colon
that introduces it (see split_at_list); when no colon reads as a lead-in the
list follows the node's text. All the text is kept either way. The history note in parentheses at the end of a section
("(AO No. 2013-93, prop. 8, 4-1-2014)") is moved to a Notes block, as for AK.

Some tables and exhibits are PDFs attached to a title, and the section only
says "is included as an attachment to this title". When attachments.json is in
the cache (titles -> name, match phrase, file), each such section gets one
"Attachment: <name> (<url>)" line per attachment it names, in its Notes block;
the site shows those lines as links.

Needs migration 0095_add_anchorage_support.sql.

Usage:
    python scripts/anc_code_loader.py --parse-only     # cache -> JSON summary, no database
    python scripts/anc_code_loader.py                  # cache -> database
    python scripts/anc_code_loader.py --skip-charter   # only the AMC and AMCR
    python scripts/anc_code_loader.py --skip-code      # only the Charter
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote
from typing import Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import (  # noqa: E402
    ANC_CHARTER_COMPLETE_FILE,
    ANC_ECODE_CACHE_DIR,
    ANC_REGULATIONS_COMPLETE_FILE,
)

JURISDICTION = 'ANC'
ECODE_URL = "https://ecode360.com/{guid}"
NOTES_HEADING = "Notes"   # same heading as the AK loaders, so the site shows it the same way
BATCH_SIZE = 500

# Words left lower case when an ALL-CAPS heading is put in title case
_SMALL_WORDS = {
    'a', 'an', 'and', 'as', 'at', 'but', 'by', 'for', 'from', 'in', 'into', 'nor',
    'of', 'on', 'or', 'per', 'the', 'to', 'upon', 'via', 'with',
}
# History notes name the ordinance or code that made the change
_HISTORY_MARKER = re.compile(
    r'\b(AO|AR|AM|GAAB|CAC|Ord|Ords|Res|Prop|prop|Ch|Code)\b\.?|\d{1,2}-\d{1,2}-\d{2,4}')


# =============================================================================
# TEXT HELPERS
# =============================================================================

def clean_number(number: Optional[str]) -> str:
    """'§\\xa021.05.010' -> '21.05.010', 'Section\\xa04.01' -> '4.01'."""
    text = (number or '').replace('\xa0', ' ')
    text = re.sub(r'^\s*(§+|Section|Sec\.)\s*', '', text, flags=re.IGNORECASE)
    return text.strip()


def clean_heading(heading: Optional[str]) -> str:
    """Drop the trailing period eCode360 puts on section headings."""
    return (heading or '').replace('\xa0', ' ').strip().rstrip('.').strip()


def title_case(name: Optional[str]) -> str:
    """Put an ALL-CAPS heading in title case; leave mixed-case headings alone."""
    text = (name or '').replace('\xa0', ' ').strip()
    if not text or not text.isupper():
        return text
    words = text.lower().split(' ')
    out = []
    for i, word in enumerate(words):
        if i > 0 and word in _SMALL_WORDS:
            out.append(word)
        elif word.startswith('('):
            out.append('(' + word[1:2].upper() + word[2:])
        else:
            out.append(word[:1].upper() + word[1:])
    return ' '.join(out)


def _trailing_parenthetical(text: str) -> Optional[int]:
    """Start index of a balanced parenthetical that ends the text, or None."""
    stripped = text.rstrip()
    if not stripped.endswith(')'):
        return None
    depth = 0
    for i in range(len(stripped) - 1, -1, -1):
        if stripped[i] == ')':
            depth += 1
        elif stripped[i] == '(':
            depth -= 1
            if depth == 0:
                return i
    return None


def split_history(text: str) -> Tuple[str, str]:
    """
    Split the history note off the end of a section's text.

    Returns (body, history). Only a closing parenthetical that names an
    ordinance or a date counts, so "(see section 4.01)" stays in the body.
    """
    start = _trailing_parenthetical(text)
    if start is None:
        return text.strip(), ''
    note = text.rstrip()[start:]
    if not _HISTORY_MARKER.search(note):
        return text.strip(), ''
    return text[:start].strip(), note[1:-1].strip()


# A sum of fractions that eCode360 flattened: the numerators stay in the formula and the
# fraction bars and denominators trail the text, e.g. "( C0 + C1 ) * 5 ] - 1, where: — — C1 C2".
_FLAT_FRACTIONS = re.compile(
    r'\(\s*(?P<tops>\w+(?:\s*\+\s*\w+)+)\s*\)(?P<rest>.*?)\s*(?P<bars>(?:[\u2014\u2013]\s+){2,})(?P<bottoms>\w+(?:\s+\w+)*)\s*$',
    re.DOTALL,
)


def restore_fractions(text: str) -> str:
    """
    Put denominators back under their numerators in a flattened sum of fractions.

    Only when the numerators, the fraction bars and the denominators agree in
    number; anything else is returned unchanged.
    """
    match = _FLAT_FRACTIONS.search(text)
    if not match:
        return text
    tops = [t.strip() for t in match.group('tops').split('+')]
    bottoms = match.group('bottoms').split()
    bars = len(match.group('bars').split())
    if not (len(tops) == len(bottoms) == bars):
        return text
    fractions = ' + '.join(f"{top}/{bottom}" for top, bottom in zip(tops, bottoms))
    return f"{text[:match.start()]}( {fractions} ){match.group('rest')}"


# Where a list stood in a node's own text. eCode360 gives the words before a
# list and the words after it as one run, so the place has to be read from the
# wording. A colon followed by a new sentence is a candidate ("... within two
# months from: If the assembly determines ..."), and so is a colon followed by
# the rest of the same sentence ("... all owners of: whichever is the greater
# ..."). A colon after a short label is not ("RO: Residential office
# district.", "Protest: The assembly shall ...").
_SENTENCE_AFTER_COLON_RE = re.compile(r':\s+(?=["\u201c(]?[A-Z])')
_CLAUSE_AFTER_COLON_RE = re.compile(
    r':\s+(?=(?:whichever|to|unless|provided|except|then|and|or|but|if|shall|may)\b)'
)
# Words a sentence stops on when a list follows ("shall:", "of:", "that:").
_LEAD_IN_WORDS = frozenset((
    'a', 'all', 'among', 'an', 'and', 'any', 'are', 'as', 'at', 'be', 'between',
    'by', 'either', 'except', 'following', 'follows', 'for', 'from', 'if', 'in',
    'include', 'includes', 'including', 'is', 'may', 'means', 'must', 'not', 'of',
    'on', 'only', 'or', 'provided', 'shall', 'than', 'that', 'the', 'to', 'under',
    'unless', 'until', 'upon', 'when', 'where', 'whether', 'which', 'who', 'will',
    'with',
))
LABEL_MAX_WORDS = 6
# "Table 21.07-4: Landscaping Specifications" is a caption, not a lead-in.
_CAPTION_RE = re.compile(r'(?i)^(table|figure|exhibit|appendix)$')


def _clause_before(text: str, colon: int) -> List[str]:
    """Words of the clause a colon closes, back to the sentence before it."""
    start = max(text.rfind('. ', 0, colon), text.rfind(': ', 0, colon))
    return text[start + 1:colon].split()


def _introduces_list(text: str, colon: int, same_sentence: bool) -> bool:
    words = _clause_before(text, colon)
    if not words:
        return False
    if len(words) >= 2 and _CAPTION_RE.match(words[-2]):
        return False
    stops_mid_sentence = words[-1].lower().strip('("\u201c') in _LEAD_IN_WORDS
    if same_sentence:
        return stops_mid_sentence
    return stops_mid_sentence or len(words) > LABEL_MAX_WORDS


def split_at_list(text: str) -> Tuple[str, str]:
    """
    Split a node's own text where its list belongs.

    Returns (before, after). A colon that ends the text introduces the list.
    Otherwise the list goes after the first colon that reads as a lead-in (see
    the patterns above). With none, the colon opens a list written out in the
    sentence itself ("shall include, at minimum: a statement ..., the date of
    sale, ...") or follows a label, and the node's own list follows all of its
    text.
    """
    text = text.strip()
    if not text or text.endswith(':'):
        return text, ''
    cuts = [
        (match.start(), match.end())
        for pattern, same_sentence in (
            (_SENTENCE_AFTER_COLON_RE, False),
            (_CLAUSE_AFTER_COLON_RE, True),
        )
        for match in pattern.finditer(text)
        if _introduces_list(text, match.start(), same_sentence)
    ]
    if not cuts:
        return text, ''
    start, end = min(cuts)
    return text[:start + 1], text[end:].strip()


def _render_children(children: List[Dict], depth: int) -> List[str]:
    """List items, definitions and their sub-items, one per line, indented by depth."""
    lines: List[str] = []
    indent = '  ' * depth
    for child in children:
        number = clean_number(child.get('number'))
        text = restore_fractions((child.get('content') or '').strip())
        kids = child.get('children') or []
        if kids:
            before, after = split_at_list(text)
        else:
            before, after = text, ''
        head = f"{number} {before}".strip() if number else before
        if head:
            lines.append(f"{indent}{head}")
        if kids:
            lines.extend(_render_children(kids, depth + 1))
        if after:
            lines.append(f"{indent}{after}")
    return lines


def render_section(node: Dict) -> Tuple[str, str]:
    """
    Text of one section with its list items put back in place.

    Returns (body, history). eCode360 starts a section's text with its heading,
    which is dropped: the heading is kept in the title instead.
    """
    heading = (node.get('title') or '').strip()
    text = (node.get('content') or '').strip()
    if heading and text.startswith(heading):
        text = text[len(heading):].strip()
    text, history = split_history(text)
    text = restore_fractions(text)

    children = node.get('children') or []
    if not children:
        return text, history

    before, after = split_at_list(text)
    lines = [before] if before else []
    lines.extend(_render_children(children, 0))
    if after:
        lines.append(after)
    return '\n'.join(lines), history


def with_notes(body: str, history: str, attachments: Optional[List[str]] = None) -> str:
    lines = [f"History: {history}"] if history else []
    lines += attachments or []
    if not lines:
        return body
    notes = "\n".join([NOTES_HEADING] + lines)
    return f"{body}\n\n{notes}" if body else notes


ATTACHMENT_NOTE = re.compile(r'included as (?:an )?attachments? to this title', re.IGNORECASE)


def load_attachments(cache_dir: Path) -> Dict[str, List[Dict]]:
    """Title number -> its attached PDFs (name, match, url). Empty without attachments.json."""
    path = cache_dir / 'attachments.json'
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    return {
        title: [{'name': a['name'], 'match': a['match'], 'url': data['base'] + quote(a['file'])}
                for a in items]
        for title, items in data['titles'].items()
    }


def attachment_lines(text: str, attachments: List[Dict]) -> List[str]:
    """
    The "Attachment: name (url)" lines for a section that says something is
    attached to its title: the attachments it names, or all of the title's
    when it names none.
    """
    if not attachments or not ATTACHMENT_NOTE.search(text):
        return []
    named = [a for a in attachments if a['match'].lower() in text.lower()]
    return [f"Attachment: {a['name']} ({a['url']})" for a in named or attachments]


# =============================================================================
# CACHE
# =============================================================================

def load_outline(cache_dir: Path) -> Tuple[Dict, List[Dict]]:
    toc = json.loads((cache_dir / 'toc.json').read_text(encoding='utf-8'))
    chapters = json.loads((cache_dir / 'chapters.json').read_text(encoding='utf-8'))['chapters']
    return toc, chapters


def load_content(cache_dir: Path, guid: str) -> Optional[Dict]:
    path = cache_dir / 'content' / f'{guid}.json'
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def title_nodes(toc: Dict) -> Dict[Tuple[str, str], Dict]:
    """(part, title number) -> the outline's title node, for names and guids."""
    parts = {
        'Charter': 'charter',
        'Anchorage Municipal Code': 'code',
        'Anchorage Municipal Code of Regulations': 'regulations',
    }
    out = {}
    for division in toc.get('children') or []:
        part = parts.get((division.get('title') or '').strip())
        if not part:
            continue
        for node in division.get('children') or []:
            out[(part, node.get('number') or '')] = node
    return out


def iter_sections(node: Dict, article: Optional[Dict] = None) -> Iterator[Tuple[Dict, Optional[Dict]]]:
    """Yield (section, enclosing article container or None) in document order."""
    for child in node.get('children') or []:
        if child.get('type') == 'section':
            yield child, article
        elif child.get('type') == 'container':
            yield from iter_sections(child, child)


# =============================================================================
# MUNICIPAL CODE AND CODE OF REGULATIONS -> regulatory_documents
# =============================================================================

def _amc_value(code: str, number: str) -> str:
    """AMCR values keep (or gain) the R prefix; AMC values never have one."""
    number = number.strip()
    if code == 'AMCR' and not number.startswith('R'):
        return f"R{number}"
    return number


def _plain(value: str) -> str:
    return value.lstrip('R')


def _label(prefix: str, number: str, name: str) -> str:
    return f"{prefix} {number}" + (f" - {name}" if name else "")


def section_label(prefix: str, number: str, heading: str) -> str:
    """
    "AMC 21.05.010 - Heading". A reserved range comes from eCode360 as number
    "§ 3.10.010" and heading "through § 3.10.040. (Reserved)", and is labelled
    "AMC 3.10.010 through 3.10.040 (Reserved)".
    """
    if heading.lower().startswith('through '):
        rest = re.sub(r'§\s*', '', heading.replace('\xa0', ' '))
        rest = re.sub(r'\.\s*\(', ' (', rest)
        return f"{prefix} {number} {rest}"
    return _label(prefix, number, heading)


# A repealed or reserved section is a placeholder: nothing to analyze
PLACEHOLDER_TITLE = re.compile(r'\((Repealed|Reserved)\)\s*$', re.IGNORECASE)
EXCLUDED_BY = 'anc_code_loader'


def fill_container_contents(records: List[Dict]) -> None:
    """
    Give each title, chapter and article the text of its eCode page: its
    heading, any editor's note, and the list of what it contains.

    The summarization pipeline skips documents with no content, and the
    Alaska containers already hold their page text in this form.
    """
    children: Dict[int, List[str]] = {}
    for record in records:
        parent = record.get('parent_source_index')
        if parent is not None:
            children.setdefault(parent, []).append(record['title'])
    for record in records:
        if record['hierarchy_level'] == 'section':
            continue
        parts = [record['title']]
        if record.get('content'):
            parts.append(record['content'])
        listed = children.get(record['source_index'], [])
        if listed:
            parts.append('\n'.join(listed))
        record['content'] = '\n\n'.join(parts)


def build_code_records(cache_dir: Path = ANC_ECODE_CACHE_DIR) -> Tuple[List[Dict], Dict]:
    """
    Build regulatory_documents records for every cached AMC and AMCR chapter.

    Returns (records, summary). Records carry source_index (the eCode360 node
    id) and parent_source_index, as migrate_regulations_to_db expects.
    """
    toc, chapters = load_outline(cache_dir)
    titles = title_nodes(toc)
    attachments = load_attachments(cache_dir)
    records: List[Dict] = []
    title_rows: Dict[str, Dict] = {}
    summary = {'chapters_listed': 0, 'chapters_cached': 0, 'sections': 0,
               'with_images': 0, 'repealed_titles': 0, 'placeholders': 0}

    def title_row(code: str, title_number: str) -> Optional[Dict]:
        part = 'code' if code == 'AMC' else 'regulations'
        key = f"{code}:{title_number}"
        if key in title_rows:
            return title_rows[key]
        node = titles.get((part, title_number))
        if node is None:
            return None
        amc_title = _amc_value(code, title_number)
        name = title_case(node.get('title'))
        label = _label(f"{code} Title", _plain(amc_title), name)
        row = {
            'source_index': int(node['guid']),
            'parent_source_index': None,
            'title': label,
            'content': '',
            'url': ECODE_URL.format(guid=node['guid']),
            'url_type': 'title',
            'hierarchy_level': 'title',
            'hierarchy_path': label,
            'amc_code': code,
            'amc_title': amc_title,
            'amc_title_name': name or None,
        }
        title_rows[key] = row
        records.append(row)
        return row

    for chapter in chapters:
        if chapter['part'] not in ('code', 'regulations'):
            continue
        summary['chapters_listed'] += 1
        node = load_content(cache_dir, chapter['guid'])
        if node is None:
            continue
        summary['chapters_cached'] += 1
        code = 'AMC' if chapter['part'] == 'code' else 'AMCR'

        # A title with no chapters (a repealed title) is listed as its own unit
        if not chapter['parent']:
            row = title_row(code, chapter['number'])
            if row is not None:
                body, history = split_history((node.get('content') or '').strip())
                if body == (node.get('title') or '').strip():
                    body = ''
                row['content'] = with_notes(body, history)
                summary['repealed_titles'] += 1
            continue

        parent = title_row(code, chapter['parent'])
        if parent is None:
            continue
        amc_title = parent['amc_title']
        amc_chapter = _amc_value(code, chapter['number'])
        chapter_name = title_case(chapter.get('title'))
        chapter_label = _label(code, _plain(amc_chapter), chapter_name)
        chapter_path = f"{parent['hierarchy_path']} > {_label('Chapter', _plain(amc_chapter), chapter_name)}"
        base = {
            'amc_code': code,
            'amc_title': amc_title,
            'amc_title_name': parent['amc_title_name'],
            'amc_chapter': amc_chapter,
            'amc_chapter_name': chapter_name or None,
        }
        records.append({
            **base,
            'source_index': int(chapter['guid']),
            'parent_source_index': parent['source_index'],
            'title': chapter_label,
            'content': '',
            'url': ECODE_URL.format(guid=chapter['guid']),
            'url_type': 'chapter',
            'hierarchy_level': 'chapter',
            'hierarchy_path': chapter_path,
        })

        seen_articles = set()
        for section, article in iter_sections(node):
            parent_index = int(chapter['guid'])
            path = chapter_path
            article_fields = {'amc_article': None, 'amc_article_name': None}
            if article is not None:
                article_number = clean_number(article.get('number'))
                article_name = title_case(article.get('title'))
                article_fields = {'amc_article': article_number or None,
                                  'amc_article_name': article_name or None}
                article_label = _label((article.get('label') or 'Article').title(), article_number, article_name)
                path = f"{chapter_path} > {article_label}"
                parent_index = int(article['id'])
                if article['id'] not in seen_articles:
                    seen_articles.add(article['id'])
                    records.append({
                        **base, **article_fields,
                        'source_index': parent_index,
                        'parent_source_index': int(chapter['guid']),
                        'title': f"{code} {_plain(amc_chapter)}, {article_label}",
                        'content': '',
                        'url': ECODE_URL.format(guid=article['id']),
                        'url_type': 'article',
                        'hierarchy_level': 'article',
                        'hierarchy_path': path,
                    })

            amc_section = _amc_value(code, clean_number(section.get('number')))
            heading = clean_heading(section.get('title'))
            label = section_label(code, _plain(amc_section), heading)
            body, history = render_section(section)
            if section.get('images') or section.get('attachments'):
                summary['with_images'] += 1
            summary['sections'] += 1
            if PLACEHOLDER_TITLE.search(label):
                summary['placeholders'] += 1
            records.append({
                **base, **article_fields,
                'source_index': int(section['id']),
                'parent_source_index': parent_index,
                'title': label,
                'content': with_notes(body, history, attachment_lines(
                    body, attachments.get(chapter['parent'], []))),
                'url': ECODE_URL.format(guid=section['id']),
                'url_type': 'section',
                'hierarchy_level': 'section',
                'hierarchy_path': f"{path} > {label}",
                'amc_section': amc_section,
                'amc_section_name': heading or None,
            })

    fill_container_contents(records)
    for record in records:
        for field in ('amc_chapter', 'amc_chapter_name', 'amc_article', 'amc_article_name',
                      'amc_section', 'amc_section_name'):
            record.setdefault(field, None)
        record.setdefault('scraped_from_url', None)
    summary['complete'] = summary['chapters_cached'] == summary['chapters_listed']
    return records, summary


# =============================================================================
# CHARTER -> statutes
# =============================================================================

def build_charter_records(cache_dir: Path = ANC_ECODE_CACHE_DIR) -> Tuple[List[Dict], List[Dict]]:
    """
    Build statutes records for every cached Charter article.

    Returns (sections, articles). Section citations are "4.01"; article
    containers are "article:IV".
    """
    _, chapters = load_outline(cache_dir)
    sections: List[Dict] = []
    articles: List[Dict] = []
    for chapter in chapters:
        if chapter['part'] != 'charter':
            continue
        node = load_content(cache_dir, chapter['guid'])
        if node is None:
            continue
        number = chapter['number']
        name = title_case(chapter.get('title'))
        article_label = _label('Article', number, name)
        articles.append({
            'citation': f"article:{number}",
            'title': article_label,
            'content': '',
            'anc_article': number,
            'anc_article_name': name or None,
            'anc_section': None,
            'anc_section_name': None,
            'hierarchy_level': 'article',
            'hierarchy_path': f"Anchorage Charter > {article_label}",
            'url': ECODE_URL.format(guid=chapter['guid']),
            'source_index': int(chapter['guid']),
        })
        for section, _ in iter_sections(node):
            citation = clean_number(section.get('number'))
            heading = clean_heading(section.get('title'))
            label = section_label("Anchorage Charter", citation, heading)
            body, history = render_section(section)
            sections.append({
                'citation': citation,
                'title': label,
                'content': with_notes(body, history),
                'anc_article': number,
                'anc_article_name': name or None,
                'anc_section': citation,
                'anc_section_name': heading or None,
                'hierarchy_level': 'section',
                'hierarchy_path': f"Anchorage Charter > {article_label} > {label}",
                'url': ECODE_URL.format(guid=section['id']),
                'source_index': int(section['id']),
            })
    return sections, articles


# =============================================================================
# DATABASE
# =============================================================================

def ensure_schema() -> bool:
    """Check that migration 0095 (amc_* / anc_* columns, 'ANC' allowed) is applied."""
    from lib.db import get_db_connection
    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database (DATABASE_URL not set?)")
        return False
    try:
        row = conn.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'regulatory_documents' AND column_name = 'amc_code'
        """).fetchone()
        conn.commit()
        if not row:
            print("ERROR: regulatory_documents.amc_code is missing. "
                  "Apply migration 0095_add_anchorage_support.sql first.")
            return False
        return True
    finally:
        conn.close()


def populate_display_columns() -> int:
    """Fill citation / level_identifier / short_title from the amc_* columns."""
    from lib.db import get_db_connection
    conn = get_db_connection()
    if conn is None:
        print("WARNING: Could not connect to database for display columns")
        return 0
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE regulatory_documents
                SET citation = amc_code || ' ' || ltrim(amc_section, 'R'),
                    level_identifier = amc_section,
                    short_title = COALESCE(amc_section_name, title)
                WHERE jurisdiction = 'ANC' AND type = 'regulation'
                  AND hierarchy_level = 'section' AND amc_section IS NOT NULL
            """)
            updated = cur.rowcount
            for level in ('title', 'chapter', 'article'):
                cur.execute(f"""
                    UPDATE regulatory_documents
                    SET level_identifier = amc_{level},
                        short_title = COALESCE(amc_{level}_name, title)
                    WHERE jurisdiction = 'ANC' AND type = 'regulation'
                      AND hierarchy_level = %s
                """, (level,))
                updated += cur.rowcount
        conn.commit()
        return updated
    finally:
        conn.close()


def mark_placeholders() -> int:
    """
    Exclude repealed and reserved sections from analysis.

    Exclusions made by an earlier run are cleared first, so a section that
    has since been re-enacted is analyzed again. Returns the number excluded.
    """
    from lib.db import get_db_connection
    conn = get_db_connection()
    if conn is None:
        print("WARNING: Could not connect to database for placeholder exclusions")
        return 0
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE regulatory_documents
                SET exclude_from_analysis = FALSE, excluded_at = NULL,
                    excluded_by = NULL, excluded_reason = NULL
                WHERE jurisdiction = 'ANC' AND excluded_by = %s
            """, (EXCLUDED_BY,))
            cur.execute("""
                UPDATE regulatory_documents
                SET exclude_from_analysis = TRUE, excluded_at = NOW(), excluded_by = %s,
                    excluded_reason = 'Placeholder: section repealed or reserved'
                WHERE jurisdiction = 'ANC' AND type = 'regulation'
                  AND hierarchy_level = 'section'
                  AND title ~* '\\((Repealed|Reserved)\\)\\s*$'
                  AND COALESCE(exclude_from_analysis, FALSE) = FALSE
            """, (EXCLUDED_BY,))
            excluded = cur.rowcount
        conn.commit()
        return excluded
    finally:
        conn.close()


def migrate_charter_to_db(sections: List[Dict], articles: List[Dict]) -> int:
    """Upsert Charter sections and article containers, then link section -> article."""
    from lib.db import get_db_connection
    conn = get_db_connection()
    if not conn:
        print("ERROR: Could not connect to database")
        return 0

    upsert_sql = """
        INSERT INTO statutes
        (citation, jurisdiction, title, content,
         anc_article, anc_article_name, anc_section, anc_section_name,
         hierarchy_level, hierarchy_path, url, source_index)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (jurisdiction, citation) DO UPDATE SET
            title = EXCLUDED.title,
            content = EXCLUDED.content,
            anc_article = EXCLUDED.anc_article,
            anc_article_name = EXCLUDED.anc_article_name,
            anc_section = EXCLUDED.anc_section,
            anc_section_name = EXCLUDED.anc_section_name,
            hierarchy_level = EXCLUDED.hierarchy_level,
            hierarchy_path = EXCLUDED.hierarchy_path,
            url = EXCLUDED.url,
            source_index = EXCLUDED.source_index
    """
    rows = articles + sections
    try:
        with conn.cursor() as cur:
            for i in range(0, len(rows), BATCH_SIZE):
                cur.executemany(upsert_sql, [
                    (r['citation'], JURISDICTION, r['title'], r['content'],
                     r['anc_article'], r['anc_article_name'], r['anc_section'], r['anc_section_name'],
                     r['hierarchy_level'], r['hierarchy_path'], r['url'], r['source_index'])
                    for r in rows[i:i + BATCH_SIZE]
                ])
            linked = conn.execute("""
                UPDATE statutes s
                SET parent_id = a.id
                FROM statutes a
                WHERE s.jurisdiction = 'ANC' AND s.hierarchy_level = 'section'
                  AND a.jurisdiction = 'ANC' AND a.hierarchy_level = 'article'
                  AND a.anc_article = s.anc_article
                  AND (s.parent_id IS NULL OR s.parent_id != a.id)
            """).rowcount
        conn.commit()
    finally:
        conn.close()
    print(f"  Upserted {len(articles)} articles and {len(sections)} sections; linked {linked} sections")
    return len(rows)


def load_code_to_db(records: List[Dict], complete: bool) -> bool:
    from lib.db import get_db_connection
    from lib.migration import cleanup_stale_documents, migrate_regulations_to_db, populate_parent_ids
    from lib.stats import refresh_all_stats

    print("\n[1] Upserting AMC / AMCR documents...")
    if migrate_regulations_to_db(JURISDICTION, regulations=records) == 0:
        return False
    print("\n[2] Linking parents...")
    populate_parent_ids(JURISDICTION, regulations=records)
    if complete:
        print("\n[3] Removing documents no longer in the code...")
        cleanup_stale_documents(JURISDICTION, valid_source_indices={r['source_index'] for r in records})
    else:
        print("\n[3] Skipping stale-document cleanup: the cache is partial")
    print("\n[4] Display columns (citation, short title)...")
    print(f"  Updated {populate_display_columns():,} documents")
    print("\n[5] Excluding repealed and reserved sections from analysis...")
    print(f"  Excluded {mark_placeholders():,} sections")
    print("\n[6] Refreshing hierarchy stats...")
    conn = get_db_connection()
    if conn:
        try:
            refresh_all_stats(conn, JURISDICTION)
        finally:
            conn.close()
    return True


# =============================================================================
# MAIN
# =============================================================================

def write_json(path: Path, payload: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding='utf-8')


def main() -> int:
    ap = argparse.ArgumentParser(description="Load the Anchorage Charter, Municipal Code and "
                                             "Code of Regulations from the eCode360 cache.")
    ap.add_argument('--parse-only', action='store_true', help="Build the records and write JSON; no database.")
    ap.add_argument('--skip-code', action='store_true', help="Leave out the AMC and AMCR.")
    ap.add_argument('--skip-charter', action='store_true', help="Leave out the Charter.")
    ap.add_argument('--cache-dir', type=Path, default=ANC_ECODE_CACHE_DIR, help="eCode360 cache directory.")
    args = ap.parse_args()

    if not (args.cache_dir / 'chapters.json').exists():
        print(f"ERROR: no outline in {args.cache_dir}. Run anc_code_fetch.py first.")
        return 1

    start = time.time()
    records, summary, charter_sections, charter_articles = [], {}, [], []

    if not args.skip_code:
        records, summary = build_code_records(args.cache_dir)
        levels = {}
        for r in records:
            levels[r['hierarchy_level']] = levels.get(r['hierarchy_level'], 0) + 1
        print(f"AMC/AMCR: {summary['chapters_cached']}/{summary['chapters_listed']} chapters cached; "
              f"{len(records):,} documents {levels}; "
              f"{summary['placeholders']} repealed or reserved sections (left out of analysis)")
        if summary['with_images']:
            print(f"  {summary['with_images']} sections have images or attachments, which are not loaded")
        write_json(ANC_REGULATIONS_COMPLETE_FILE, {'summary': summary, 'documents': records})

    if not args.skip_charter:
        charter_sections, charter_articles = build_charter_records(args.cache_dir)
        print(f"Charter: {len(charter_articles)} articles, {len(charter_sections)} sections")
        write_json(ANC_CHARTER_COMPLETE_FILE, {'articles': charter_articles, 'sections': charter_sections})

    if args.parse_only:
        print(f"\nWrote {ANC_REGULATIONS_COMPLETE_FILE.name} and {ANC_CHARTER_COMPLETE_FILE.name}; "
              "database untouched.")
        return 0

    from dotenv import load_dotenv
    from config import PROJECT_ROOT
    load_dotenv(PROJECT_ROOT / '.env')
    if not ensure_schema():
        return 1

    if records and not load_code_to_db(records, summary.get('complete', False)):
        return 1
    if charter_sections:
        print("\n[7] Upserting Charter...")
        migrate_charter_to_db(charter_sections, charter_articles)

    print(f"\nDone in {time.time() - start:.1f}s")
    return 0


if __name__ == '__main__':
    sys.exit(main())
