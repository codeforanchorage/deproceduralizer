#!/usr/bin/env python3
"""
Alaska Administrative Code (AAC) Scraper

Scrapes regulations from Cornell LII's Alaska regulations section.
Extends BaseRegulationsScraper for shared crawling/caching/progress logic.

Hierarchy on LII: Title > Part (optional) > Chapter > Article (optional) > Section

    /regulations/alaska/title-7                      "Title 7 - Health and Social Services"
    /regulations/alaska/title-7/part-3               "Part 3 - Public Assistance and Medical Assistance"
    /regulations/alaska/title-7/part-3/chapter-46    "Chapter 46 - Food Stamp Program"
    /regulations/alaska/7-AAC-46.021                 "7 AAC 46.021 - State options"

Citation format: "7 AAC 46.021" (title, then chapter.section). The aac_section
column stores "46.021".
"""

import json
import logging
import re
from datetime import date, datetime
from typing import Dict, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config import (
    AK_SCRAPED_DATA_DIR,
    AK_INDIVIDUAL_REGULATIONS_DIR,
    AK_REGULATIONS_CACHE_FILE,
    AK_REGULATIONS_COMPLETE_FILE,
)
from scripts.scraper_utils import (
    extract_text_smart,
    clean_regulation_text,
    convert_tables_to_markdown,
)
from scripts.base_regulations_scraper import BaseRegulationsScraper, BaseFullPipeline, run_scraper_main
from lib.db import get_db_connection

logger = logging.getLogger(__name__)

AK_BASE_URL = "https://www.law.cornell.edu/regulations/alaska"
AK_URL_MARKER = "/regulations/alaska/"
INDEX_PAGE_TITLE = "Alaska Administrative Code"

AK_HIERARCHY_FIELDS = [
    'aac_title', 'aac_title_name',
    'aac_part', 'aac_part_name',
    'aac_chapter', 'aac_chapter_name',
    'aac_article', 'aac_article_name',
    'aac_section', 'aac_section_name',
]

# Breadcrumb items that are site navigation, not part of the code's hierarchy
_NAV_BREADCRUMBS = {'LII', 'State Regulations', INDEX_PAGE_TITLE}

# Container levels: "Title 7 - Health and Social Services", "Chapter 05 - Fees", ...
_CONTAINER_PATTERN = re.compile(
    r'^(Title|Part|Chapter|Article)\s+([\dA-Za-z]+)\s*(?:-\s*(.+))?$'
)

# LII labels some containers in abbreviated form instead, e.g. chapters divided
# into articles: "Tit. 7, pt. 3, ch. 43 AAC - Medical Assistance". The deepest
# level named is the level of the item. LII sometimes adds a " v2"-style marker
# of its own before "AAC" ("Tit. 11, pt. 6, ch. 71, art. 5 v2 AAC - Log Brands");
# it is not part of the identifier. A run of reserved or deleted chapters or
# articles shares one page: "Tit. 2, ch. 07, arts. 12 - 18 AAC - Reserved".
_ID = r'[\dA-Za-z]+'
_ID_OR_RANGE = rf'{_ID}(?:\s*(?:-|and)\s*{_ID})?'
_ABBREVIATED_CONTAINER_PATTERN = re.compile(
    rf'^Tit\.\s*(?P<title>{_ID})'
    rf'(?:,\s*pt\.\s*(?P<part>{_ID}))?'
    rf'(?:,\s*chs?\.\s*(?P<chapter>{_ID_OR_RANGE}))?'
    rf'(?:,\s*arts?\.\s*(?P<article>{_ID_OR_RANGE}))?'
    r'(?:\s+v\d+)?'
    r'\s+AAC\s*(?:-\s*(?P<name>.+))?$'
)

# Section: "7 AAC 46.021 - State options" (LII also writes "§ 7 AAC 46.021 - ..." in lists)
# LII also writes "AS 12 AAC 02.105 - Administrative fees" (a stray "AS") and
# "11 AAC 39.261. - 11 AAC 39.291 - Reserved" (a run of reserved sections, filed
# under the first one).
_SECTION_PATTERN = re.compile(
    r'^(?:§\s*|AS\s+)?(\d{1,2})\s+AAC\s+(\d{1,3})\.(\d{3,4})\.?\s*(?:-\s*(.+))?$'
)

# Section URL: /regulations/alaska/7-AAC-46.021
_SECTION_URL_PATTERN = re.compile(r'/\d{1,2}-AAC-\d')
_SECTION_URL_PARTS_PATTERN = re.compile(r'/(\d{1,2})-AAC-(\d{1,3})\.(\d{3,4})(?:_v\d+)?$')

# LII appends "(Chapter 05 to 13)" / "(§ 7 AAC 37.010 to 7 AAC 37.270)" / "(Article 1 to 34)"
# to container names in listings; strip it so names match across pages.
_RANGE_SUFFIX_PATTERN = re.compile(r'\s*\((?:Chapter|Article|§)\s[^()]*\bto\b[^()]*\)\s*$')


# =============================================================================
# BAD SCRAPE DETECTION
# =============================================================================

def is_bad_url(url: str) -> bool:
    """
    Detect malformed URLs where an external domain got embedded in a Cornell path,
    e.g. https://www.law.cornell.edu/regulations/alaska/www.epa.gov/...
    """
    if AK_URL_MARKER not in url:
        return False

    after_ak = url.split(AK_URL_MARKER)[-1].lower()
    return any(p in after_ak for p in ('www.', '.gov/', '.com/', '.org/', '.edu/', '.net/'))


def is_index_page_content(title: str, content: str) -> bool:
    """
    Detect the Alaska Administrative Code index page (table of contents).

    A 404 or redirect can land on the index instead of a regulation; those
    records must not be stored as regulations.
    """
    if not title or not content:
        return False

    content_start = content.strip()[:100]
    return (
        title.strip() == INDEX_PAGE_TITLE
        and INDEX_PAGE_TITLE in content_start
        and "Title 1" in content_start
    )


# =============================================================================
# HIERARCHY PARSING
# =============================================================================

def parse_breadcrumb(soup: BeautifulSoup) -> Dict:
    """
    Parse the breadcrumb navigation into AAC hierarchy fields.

    Reads <ol class="breadcrumb">, whose items look like:
    - "Title 7 - Health and Social Services"
    - "Part 3 - Public Assistance and Medical Assistance"
    - "Chapter 46 - Food Stamp Program", or "Tit. 7, pt. 3, ch. 43 AAC - Medical Assistance"
    - "Article 1 - Administrative Provisions" (only in chapters divided into articles)
    - "7 AAC 46.021 - State options" (section)
    """
    result: Dict = {field: None for field in AK_HIERARCHY_FIELDS}
    result['hierarchy_level'] = None
    result['hierarchy_path'] = None

    breadcrumb = soup.find('ol', class_='breadcrumb')
    if not breadcrumb:
        return result

    # LII's own navigation crumbs ("LII > State Regulations > Alaska Administrative Code")
    # are not part of the code's hierarchy, and the site shows this path to readers.
    texts = [t for t in (item.get_text(strip=True) for item in breadcrumb.find_all('li'))
             if t and t not in _NAV_BREADCRUMBS]
    if texts:
        result['hierarchy_path'] = ' > '.join(texts)

    last_level = None
    for text in texts:
        if text in _NAV_BREADCRUMBS:
            continue

        text = _RANGE_SUFFIX_PATTERN.sub('', text)

        section_match = _SECTION_PATTERN.match(text)
        if section_match:
            title, chapter, section, name = section_match.groups()
            result['aac_title'] = title
            result['aac_section'] = f"{chapter}.{section}"
            if result['aac_chapter'] is None:
                result['aac_chapter'] = chapter
            if name:
                result['aac_section_name'] = name.strip()
            last_level = 'section'
            continue

        container_match = _CONTAINER_PATTERN.match(text)
        if container_match:
            level = container_match.group(1).lower()
            result[f'aac_{level}'] = container_match.group(2)
            if container_match.group(3):
                result[f'aac_{level}_name'] = container_match.group(3).strip()
            last_level = level
            continue

        abbreviated_match = _ABBREVIATED_CONTAINER_PATTERN.match(text)
        if abbreviated_match:
            for level in ('title', 'part', 'chapter', 'article'):
                value = abbreviated_match.group(level)
                if value:
                    result[f'aac_{level}'] = re.sub(r'\s*-\s*', '-', value)
                    last_level = level
            if abbreviated_match.group('name'):
                result[f'aac_{last_level}_name'] = abbreviated_match.group('name').strip()

    result['hierarchy_level'] = last_level
    return result


def apply_section_url_fallback(url: str, hierarchy: Dict) -> None:
    """
    A section page whose own breadcrumb label is mistyped on LII
    ("18 A AC 78.365 AAC - ...") is still a section: take its number from the URL.
    """
    if hierarchy.get('hierarchy_level') == 'section':
        return
    url_match = _SECTION_URL_PARTS_PATTERN.search(url)
    if not url_match:
        return

    title, chapter, section = url_match.groups()
    hierarchy['aac_title'] = hierarchy.get('aac_title') or title
    hierarchy['aac_chapter'] = hierarchy.get('aac_chapter') or chapter
    hierarchy['aac_section'] = f"{chapter}.{section}"
    label = (hierarchy.get('hierarchy_path') or '').split(' > ')[-1]
    if ' - ' in label:
        hierarchy['aac_section_name'] = label.split(' - ', 1)[1].strip()
    hierarchy['hierarchy_level'] = 'section'


NOTES_HEADING = "Notes"
AUTHORITY_LABEL = "Authority:"


def extract_notes(soup: BeautifulSoup) -> str:
    """
    Text of the notes LII prints after a section body: the history line
    ("Eff. 12/26/86, Register 100; ...") and the "Authority: AS ..." list.

    The notes sit in <div class="statereg-notes">, outside the body, one
    <div class="statereg-note"> each. They are kept because the Authority list
    names the statutes the section is adopted under, which ak_statutes.py links
    as enabling authority, and because a repealed section has nothing else.
    """
    notes = soup.find('div', class_='statereg-notes')
    if notes is None:
        return ""

    lines = []
    for note in notes.find_all('div', class_='statereg-note'):
        line = re.sub(r'\s+', ' ', note.get_text(' ', strip=True))
        # The first note only repeats the item's own citation
        if line and not (_SECTION_PATTERN.match(line) or _ABBREVIATED_CONTAINER_PATTERN.match(line)):
            lines.append(re.sub(rf'{AUTHORITY_LABEL}\s*', f'{AUTHORITY_LABEL} ', line))
    return '\n'.join(lines)


def classify_url(url: str) -> str:
    """Classify an LII Alaska URL by the deepest hierarchy level in its path."""
    if _SECTION_URL_PATTERN.search(url):
        return 'regulation'
    if '/app-' in url or '/appendix' in url:
        return 'appendix'
    # Deepest level first: /title-7/part-3/chapter-46 is a chapter
    for level in ('article', 'chapter', 'part', 'title'):
        if f'/{level}-' in url:
            return level
    return 'unknown'


def build_record(url: str, html: str) -> Optional[Dict]:
    """
    Turn one fetched page into a regulation record.

    Returns None for pages that are not regulation content (index page served
    in place of a missing page).
    """
    soup = BeautifulSoup(html, 'html.parser')

    title_elem = soup.find('h1') or soup.find('title')
    title = title_elem.get_text(strip=True) if title_elem else "No title found"

    # Parse the breadcrumb before stripping navigation out of the content
    hierarchy = parse_breadcrumb(soup)
    apply_section_url_fallback(url, hierarchy)

    content = ""
    notes = extract_notes(soup)
    reg_text = soup.find('div', class_='statereg-text')
    # A section page with notes but no body is a repealed section: its content
    # is the notes alone, not the surrounding page chrome.
    container = reg_text or (None if notes else (
        soup.find('div', {'id': 'content'})
        or soup.find('main')
        or soup.find('article')
    ))
    if container:
        for unwanted in container(['nav', 'aside', 'footer', 'script', 'style', 'noscript', 'header']):
            unwanted.decompose()
        convert_tables_to_markdown(container)
        content = extract_text_smart(container)

    if is_index_page_content(title, content):
        return None

    cleaned_content = clean_regulation_text(content)
    if notes:
        # Appended after cleaning so the one-note-per-line layout survives
        suffix = f"{NOTES_HEADING}\n{notes}"
        content = f"{content}\n\n{suffix}" if content else suffix
        cleaned_content = f"{cleaned_content}\n\n{suffix}" if cleaned_content else suffix

    record = {
        'url': url,
        'title': title,
        'content': content,
        'cleaned_content': cleaned_content,
        'url_type': hierarchy.get('hierarchy_level') or classify_url(url),
        'hierarchy_level': hierarchy.get('hierarchy_level'),
        'hierarchy_path': hierarchy.get('hierarchy_path'),
        'parent_source_index': None,
        'scraped_from_url': None,
    }
    for field in AK_HIERARCHY_FIELDS:
        record[field] = hierarchy.get(field)
    return record


def process_cached_file(file_path: str) -> Optional[Dict]:
    """Process a single cached HTML file. Module-level so it can run in a process pool."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            cached_data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Could not read cache file %s: %s", file_path, e)
        return None

    if 'html' not in cached_data or 'url' not in cached_data:
        return None

    return build_record(cached_data['url'], cached_data['html'])


# =============================================================================
# AK SCRAPER (extends base)
# =============================================================================

class AKRegulationsScraper(BaseRegulationsScraper):
    def __init__(self, cache_dir=None):
        super().__init__(
            base_url=AK_BASE_URL,
            default_cache_dir=AK_SCRAPED_DATA_DIR,
            cache_dir=cache_dir,
        )

    def parse_main_page(self):
        html = self.get_page(self.base_url)
        if not html:
            return []

        soup = BeautifulSoup(html, 'html.parser')
        title_links = []
        seen = set()

        for link in soup.find_all('a', href=True):
            href = link['href']
            if f'{AK_URL_MARKER}title-' not in href:
                continue
            full_url = urljoin(self.base_url, href)
            title = link.get_text(strip=True)
            if title and full_url not in self.visited_urls and full_url not in seen:
                seen.add(full_url)
                title_links.append({'title': title, 'url': full_url, 'type': 'title'})

        return title_links

    def find_regulation_links(self, soup, base_url):
        links = []

        for link in soup.find_all('a', href=True):
            href = link['href']
            if href.startswith(('#', 'mailto:', 'javascript:')):
                continue

            # Drop fragments so the same page is not queued twice
            full_url = urljoin(base_url, href).split('#', 1)[0]

            if f'law.cornell.edu{AK_URL_MARKER}' not in full_url:
                continue
            if is_bad_url(full_url) or full_url in self.visited_urls:
                continue

            link_text = link.get_text(strip=True)
            if not link_text:
                continue

            links.append({'title': link_text, 'url': full_url, 'type': classify_url(full_url)})

        return links

    def scrape_regulation_content(self, url):
        html = self.get_page(url)
        if not html:
            return None
        return build_record(url, html)

    def clean_regulation_text(self, content):
        return clean_regulation_text(content)

    def classify_url(self, url):
        return classify_url(url)

    def link_parent_source_indices(self, data):
        """Link each document to its parent via the breadcrumb path."""
        print("Linking parent_source_index for all documents...")

        def normalize_path(path):
            return re.sub(r'\s+', ' ', path).strip()

        # Only documents with a recognised level can be parents; this keeps
        # orphan pages (hierarchy_level=None) out of the tree.
        hierarchy_path_to_idx = {}
        chapter_lookup = {}
        for item in data:
            source_idx = item.get('source_index')
            if source_idx is None or not item.get('hierarchy_level'):
                continue
            if item.get('hierarchy_path'):
                hierarchy_path_to_idx[normalize_path(item['hierarchy_path'])] = source_idx
            if item['hierarchy_level'] == 'chapter' and item.get('aac_title') and item.get('aac_chapter'):
                chapter_lookup[(item['aac_title'], item['aac_chapter'].lstrip('0'))] = source_idx

        print(f"  Found {len(chapter_lookup)} Chapter containers")
        print(f"  Found {len(hierarchy_path_to_idx)} hierarchy paths")

        linked = 0
        for item in data:
            parent_idx = None
            hierarchy_path = item.get('hierarchy_path')

            if hierarchy_path:
                parts = normalize_path(hierarchy_path).rsplit(' > ', 1)
                if len(parts) > 1:
                    parent_idx = hierarchy_path_to_idx.get(parts[0])

            # Fall back to the chapter container when the breadcrumb did not resolve
            if parent_idx is None and item.get('hierarchy_level') == 'section':
                if item.get('aac_title') and item.get('aac_chapter'):
                    parent_idx = chapter_lookup.get((item['aac_title'], item['aac_chapter'].lstrip('0')))

            if parent_idx is not None and parent_idx != item.get('source_index'):
                item['parent_source_index'] = parent_idx
                linked += 1

        print(f"  Linked {linked} documents to parents")
        return data


# =============================================================================
# DISPLAY COLUMNS
# =============================================================================

def populate_display_columns() -> int:
    """
    Fill citation / level_identifier / short_title for Alaska documents.

    These display columns are derived from the aac_* hierarchy columns:
    sections get "7 AAC 46.021"; containers get their number and name.
    Returns the number of rows updated.
    """
    conn = get_db_connection()
    if conn is None:
        print("WARNING: Could not connect to database for display columns")
        return 0

    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE regulatory_documents
                SET citation = aac_title || ' AAC ' || aac_section,
                    level_identifier = aac_section,
                    short_title = COALESCE(aac_section_name, title)
                WHERE jurisdiction = 'AK' AND type = 'regulation'
                  AND hierarchy_level = 'section'
                  AND aac_title IS NOT NULL AND aac_section IS NOT NULL
            """)
            updated = cur.rowcount
            for level in ('title', 'part', 'chapter', 'article'):
                cur.execute(f"""
                    UPDATE regulatory_documents
                    SET level_identifier = aac_{level},
                        short_title = COALESCE(aac_{level}_name, title)
                    WHERE jurisdiction = 'AK' AND type = 'regulation'
                      AND hierarchy_level = %s
                """, (level,))
                updated += cur.rowcount
        conn.commit()
        return updated
    finally:
        conn.close()


# =============================================================================
# SECTION VERSIONS
# =============================================================================

# LII publishes two pages for a section whose amendment has a delayed effective
# date: "12 AAC 19.130 - [Effective until 7/1/2025] Supervised experience" and
# "12 AAC 19.130 - [Effective 7/1/2025] Supervised experience". Both carry the
# same citation, so only the one in force should be analyzed.
_VERSION_MARKER_PATTERN = re.compile(
    r'\[Effective\s+(until\s+)?(\d{1,2}/\d{1,2}/\d{4})\]', re.IGNORECASE)

VERSION_EXCLUDED_BY = 'ak_regulations_scraper'


def version_exclusion_reason(title: str, today: date) -> Optional[str]:
    """
    Say why a section version is not the one in force on `today`, or None if it is.

    "[Effective until D]" is superseded once D arrives; "[Effective D]" is not
    in force before D. Titles without a marker are never excluded.
    """
    match = _VERSION_MARKER_PATTERN.search(title or '')
    if not match:
        return None
    try:
        boundary = datetime.strptime(match.group(2), '%m/%d/%Y').date()
    except ValueError:
        return None
    if match.group(1):
        if today >= boundary:
            return f"Superseded version: in effect only until {match.group(2)}"
        return None
    if today < boundary:
        return f"Future version: not in effect until {match.group(2)}"
    return None


def mark_section_versions(today: Optional[date] = None) -> int:
    """
    Set exclude_from_analysis on Alaska section versions that are not in force.

    Also excludes a "[Reserved]" placeholder page when another page with the
    same citation holds real text. Exclusions made by an earlier run are
    cleared first, so a version that has since come into force is restored.
    Returns the number of documents excluded.
    """
    today = today or date.today()
    conn = get_db_connection()
    if conn is None:
        print("WARNING: Could not connect to database for section versions")
        return 0

    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE regulatory_documents
                SET exclude_from_analysis = FALSE, excluded_at = NULL,
                    excluded_by = NULL, excluded_reason = NULL
                WHERE jurisdiction = 'AK' AND excluded_by = %s
            """, (VERSION_EXCLUDED_BY,))

            cur.execute("""
                SELECT id, title FROM regulatory_documents
                WHERE jurisdiction = 'AK' AND type = 'regulation'
                  AND hierarchy_level = 'section' AND title ~* '\\[Effective'
            """)
            exclusions = []
            for doc_id, title in cur.fetchall():
                reason = version_exclusion_reason(title, today)
                if reason:
                    exclusions.append((reason, doc_id))

            cur.execute("""
                SELECT stub.id FROM regulatory_documents stub
                WHERE stub.jurisdiction = 'AK' AND stub.type = 'regulation'
                  AND stub.hierarchy_level = 'section'
                  AND stub.title ~* '\\[Reserved\\]\\s*$'
                  AND EXISTS (
                      SELECT 1 FROM regulatory_documents live
                      WHERE live.jurisdiction = 'AK' AND live.hierarchy_level = 'section'
                        AND live.citation = stub.citation AND live.id <> stub.id
                        AND live.title !~* '\\[Reserved\\]\\s*$'
                        AND live.title !~* 'Reserved\\s*$'
                  )
            """)
            for (doc_id,) in cur.fetchall():
                exclusions.append(("Reserved placeholder: another page holds this section's text", doc_id))

            for reason, doc_id in exclusions:
                cur.execute("""
                    UPDATE regulatory_documents
                    SET exclude_from_analysis = TRUE, excluded_at = NOW(),
                        excluded_by = %s, excluded_reason = %s
                    WHERE id = %s
                """, (VERSION_EXCLUDED_BY, reason, doc_id))
        conn.commit()
        return len(exclusions)
    finally:
        conn.close()


# =============================================================================
# AK FULL PIPELINE (extends base)
# =============================================================================

class FullPipeline(BaseFullPipeline):
    state_code = 'AK'
    state_name = 'Alaska'
    scraped_data_dir = AK_SCRAPED_DATA_DIR
    individual_dir = AK_INDIVIDUAL_REGULATIONS_DIR
    cache_file = AK_REGULATIONS_CACHE_FILE
    complete_file = AK_REGULATIONS_COMPLETE_FILE
    hierarchy_prefix = 'aac'
    hierarchy_fields = AK_HIERARCHY_FIELDS

    def create_scraper(self):
        return AKRegulationsScraper()

    def process_cached_file_fn(self):
        return process_cached_file

    def step4_migrate_to_database(self):
        if not super().step4_migrate_to_database():
            return False
        print("\n[4.5] Populating display columns (citation, short title)...")
        print(f"  Updated {populate_display_columns()} documents")
        print("\n[4.6] Excluding section versions that are not in force...")
        print(f"  Excluded {mark_section_versions()} documents")
        return True


def main():
    run_scraper_main(FullPipeline, AK_SCRAPED_DATA_DIR, 'AK')


if __name__ == "__main__":
    main()
