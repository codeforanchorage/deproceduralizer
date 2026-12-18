"""
patterns.py - Regex patterns for internal cross-references

Phase 1: FULL-FORM citations with explicit prefixes:
- NYCRR: "18 NYCRR 505.14", "18 N.Y.C.R.R. 505.14"
- NJAC: "N.J.A.C. 8:43-1.2", "NJAC 8:43-1.2"
- Same-section: "(a)(1) above", "subdivision (b) of this section"

Phase 2: SHORT-FORM patterns (context-dependent):
- NY: "section 505.14 of this Part", "section 52.13 of this Title"
- These require source document context to resolve
"""

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Tuple, Optional

logger = logging.getLogger(__name__)


class RefType(Enum):
    """Types of internal references we extract."""
    NYCRR = "nycrr"                   # New York Codes, Rules and Regulations (full-form)
    NJAC = "njac"                     # New Jersey Administrative Code (full-form)
    AAC = "aac"                       # Alaska Administrative Code like "7 AAC 46.021"
    AK_STATUTE = "ak_statute"         # Alaska Statutes like "AS 47.25.975"
    NY_SHORT_FORM = "ny_short_form"   # NY short-form like "section 505.14 of this Part"
    SAME_SECTION = "same_section"     # Relative refs like "(a)(1) of this section"
    GUIDANCE = "guidance"             # Guidance-to-guidance refs like "23-OCFS-ADM-15"
    FORM = "form"                     # Government form numbers like "OCFS-5019", "LDSS-2999"
    SSL = "ssl"                       # Social Services Law like "SSL § 366"
    NY_STATUTE = "ny_statute"         # Other NY statutes (PHL, FCA, Exec Law, etc.)
    AMC = "amc"                       # Anchorage Municipal Code "AMC 21.05.010" and its
                                      # Code of Regulations "AMCR 21.20.001"
    ANC_CHARTER = "anc_charter"       # Anchorage Municipal Charter "Anchorage Charter 4.01"
    # Note: SAME_SECTION captured for validation but filtered from final output


@dataclass
class PatternMatch:
    """Result of a pattern match."""
    ref_type: RefType
    raw_text: str              # Full matched text
    normalized: str            # Cleaned citation for lookup
    start: int                 # Start offset in source
    end: int                   # End offset in source
    components: dict           # Parsed parts (title, section, etc.)


# =============================================================================
# NYCRR PATTERNS (New York) - Phase 1: Full-form only
# =============================================================================
#
# Examples we match:
#   "18 NYCRR 505.14"
#   "18 N.Y.C.R.R. § 505.14"
#   "18 NYCRR Part 505"
#   "18 NYCRR 505.14(a)(1)"
#   "6 NYCRR Part 371"
#
# We normalize all to: "{title} NYCRR {section}"

NYCRR_PATTERN = re.compile(
    r'''
    (\d{1,2})                              # (1) Title number (1-2 digits)
    \s*
    (?:NYCRR|N\.Y\.C\.R\.R\.)              # NYCRR identifier (various forms)
    [,\s]*                                 # Optional comma and/or whitespace (e.g., "18 NYCRR, Part")
    (?:(?:Parts?\s+|§§?\s*:?\s*|sections?\s+|Sec\.\s*))?  # Optional prefix (Part/Parts, §/§§, section)
    (\d+                                   # (2) Part/section number
     (?:-\d+)?                             # Optional hyphenated subpart (e.g., 505-1)
     (?:\.\d+)?                            # Optional decimal section (e.g., 505.14)
     (?:\([a-z]\))?                        # Optional subsection letter (a)
     (?:\(\d+\))?                          # Optional paragraph number (1)
     (?:\([ivx]+\))?                       # Optional roman numeral (i)
    )
    ''',
    re.IGNORECASE | re.VERBOSE
)


def parse_nycrr_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a NYCRR regex match into structured data."""
    title = match.group(1)
    section = match.group(2)

    # Normalize: strip trailing subsection markers for lookup
    # Keep the full text as raw_text
    section_base = re.sub(r'\([a-z]\)(?:\(\d+\))?(?:\([ivx]+\))?$', '', section, flags=re.IGNORECASE)
    normalized = f"{title} NYCRR {section_base}"

    return PatternMatch(
        ref_type=RefType.NYCRR,
        raw_text=match.group(0),
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'title': title,
            'section': section,
            'section_base': section_base,
            'state': 'NY'
        }
    )


# =============================================================================
# NJAC PATTERNS (New Jersey) - Phase 1: Full-form only
# =============================================================================
#
# Examples we match:
#   "N.J.A.C. 8:43-1.2"
#   "N.J.A.C. 8:43D-4.6"
#   "NJAC 10:44A-1.1"
#   "N.J.A.C. 8:43-1.2(a)"
#   "N.J.A.C. 7:50-6 et seq."
#
# NJ citation format: [Title]:[Chapter][Suffix]-[Section]
#   Title: 1-19 (can have letter suffix like "10A")
#   Chapter: number, can have letter suffix (like "43D")
#   Section: number with decimals (like "1.2")
#
# We normalize to: "N.J.A.C. {title}:{chapter}-{section}"

NJAC_PATTERN = re.compile(
    r'''
    (?:N\.?J\.?A\.?C\.?|NJAC)              # N.J.A.C. or NJAC (various punctuation)
    \s*
    (\d{1,2}[A-Za-z]?)                     # (1) Title (e.g., "8", "10A")
    :
    (\d+[A-Za-z]?)                         # (2) Chapter (e.g., "43", "43D")
    -
    (\d+(?:\.\d+)?                         # (3) Section (e.g., "1.2", "6")
     (?:[a-z])?                            # Optional subsection letter suffix
     (?:\([a-z]\))?                        # Optional (a) style subsection
     (?:\(\d+\))?                          # Optional (1) style paragraph
     (?:\d+)?                             # Optional trailing paragraph number (e.g., 4 in (c)4)
     (?:[ivx]+)?                          # Optional trailing roman numeral (e.g., vi in (a)1vi)
    )
    (?:\s+et\s+seq\.?)?                    # Optional "et seq." suffix
    ''',
    re.IGNORECASE | re.VERBOSE
)


def _normalize_njac_section(section: str) -> str:
    """Extract the base section number (digits.digits) from a full section string.

    Examples:
        '2.2(c)4' -> '2.2'
        '7.3(a)1vi' -> '7.3'
        '1.2a' -> '1.2'
        '6' -> '6'
    """
    m = re.match(r'(\d+(?:\.\d+)?)', section)
    if m:
        return m.group(1)
    logger.warning("_normalize_njac_section: section %r does not start with digits, returning unchanged", section)
    return section


def parse_njac_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an NJAC regex match into structured data."""
    title = match.group(1)
    chapter = match.group(2)
    section = match.group(3)

    section_base = _normalize_njac_section(section)
    normalized = f"N.J.A.C. {title}:{chapter}-{section_base}"

    return PatternMatch(
        ref_type=RefType.NJAC,
        raw_text=match.group(0),
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'title': title,
            'chapter': chapter,
            'section': section,
            'section_base': section_base,
            'state': 'NJ'
        }
    )


# =============================================================================
# NJAC LIST EXPANSION
# =============================================================================
#
# Handles comma/and/or-separated abbreviated sections after a full NJAC citation.
# Example: "N.J.A.C. 7:1A-3.1, 4.1, 5.1 and 7.4"
#   - Initial match: "N.J.A.C. 7:1A-3.1"
#   - Abbreviated: "4.1", "5.1", "7.4" (inherit title:chapter prefix)
#
# Also detects chapter switches like "N.J.A.C. 7:22-3 and 7:22A-6"
# where "7:22A-6" should NOT inherit the 7:22 prefix.

# Pattern for abbreviated section (just a number like "4.1" or "2.3(i)")
NJAC_ABBREVIATED_SECTION = re.compile(
    r'''
    ^                                      # Start of remaining text
    (?:,\s*|,?\s+and\s+|,?\s+or\s+)        # Separator: comma, "and", or "or"
    (?!N\.?J\.?A\.?C\.?)                   # NOT followed by NJAC prefix
    (?!et\s+seq)                           # NOT followed by "et seq"
    (
        (?:                                # Option A: Chapter switch (e.g., "7:22A-6")
            \d{1,2}[A-Za-z]?               # Title
            :
            \d+[A-Za-z]?                   # Chapter
            -
            \d+(?:\.\d+)?                  # Section
            (?:[a-z])?                     # Optional suffix
            (?:\([a-z]\))?                 # Optional (a)
            (?:\(\d+\))?                   # Optional (1)
            (?:\d+)?                       # Optional trailing paragraph
            (?:[ivx]+)?                    # Optional trailing roman numeral
        )
        |
        (?:                                # Option B: Abbreviated section (e.g., "4.1")
            \d+(?:\.\d+)?                  # Section number
            (?:[a-z])?                     # Optional letter suffix
            (?:\([a-z]\))?                 # Optional (a) subsection
            (?:\(\d+\))?                   # Optional (1) paragraph
            (?:\d+)?                       # Optional trailing paragraph number
            (?:[ivx]+)?                    # Optional trailing roman numeral
        )
    )
    ''',
    re.IGNORECASE | re.VERBOSE
)


# Pattern for range suffix after an NJAC section (e.g., "through 4.5")
NJAC_RANGE_SUFFIX = re.compile(
    r'''
    ^                                      # Start of remaining text
    \s+
    (?:through|to)                         # Range keyword
    \s+
    (\d+(?:\.\d+)?                         # (1) End section
     (?:[a-z])?                            # Optional letter suffix
     (?:\([a-z]\))?                        # Optional (a)
     (?:\(\d+\))?                          # Optional (1)
     (?:\d+)?                             # Optional trailing paragraph
     (?:[ivx]+)?                          # Optional trailing roman
    )
    ''',
    re.IGNORECASE | re.VERBOSE
)


def is_chapter_switch(section_text: str) -> bool:
    """Check if an abbreviated section is actually a full citation with chapter switch."""
    return ':' in section_text and '-' in section_text


def expand_njac_list(content: str, initial_match: PatternMatch) -> List[PatternMatch]:
    """
    Given an initial NJAC match, look for comma/and/or-separated abbreviated sections.

    Example: "N.J.A.C. 7:1A-3.1, 4.1, 5.1 or 7.4"
    Returns matches for: 3.1 (original), 4.1, 5.1, 7.4 (each with full normalized citation)

    For chapter switches like "N.J.A.C. 7:22-3 and 7:22A-6", the second part
    is treated as a new full citation, not abbreviated.
    """
    # Check for range suffix on the initial match (e.g., "N.J.A.C. 7:26J-4.1 through 4.5")
    range_remaining = content[initial_match.end:]
    range_m = NJAC_RANGE_SUFFIX.match(range_remaining)
    if range_m:
        range_end_section = range_m.group(1)
        range_end_base = _normalize_njac_section(range_end_section)
        # Extend the initial match to cover the range
        initial_match = PatternMatch(
            ref_type=initial_match.ref_type,
            raw_text=content[initial_match.start:initial_match.end + range_m.end()],
            normalized=initial_match.normalized,
            start=initial_match.start,
            end=initial_match.end + range_m.end(),
            components={
                **initial_match.components,
                'is_range': True,
                'range_end_section': range_end_section,
                'range_end_base': range_end_base,
            }
        )

    results = [initial_match]  # Always include the original

    # Extract the title:chapter prefix (e.g., "7:1A-")
    title = initial_match.components.get('title', '')
    chapter = initial_match.components.get('chapter', '')
    prefix = f"{title}:{chapter}-"

    # Start looking right after the initial match
    search_start = initial_match.end
    remaining = content[search_start:]

    # Keep matching abbreviated sections
    pos = 0
    max_lookahead = 200  # Don't look too far ahead

    while pos < len(remaining) and pos < max_lookahead:
        m = NJAC_ABBREVIATED_SECTION.match(remaining[pos:])
        if not m:
            break

        section = m.group(1)
        separator_len = m.start(1)  # Length of separator before section

        # Calculate absolute positions for just the section number (not the separator)
        abs_start = search_start + pos + separator_len
        abs_end = search_start + pos + m.end(1)

        # Check if this is a chapter switch (full citation embedded)
        abbrev_range_m = None
        if is_chapter_switch(section):
            # Parse as full NJAC citation
            # Format: "7:22A-6" -> title=7, chapter=22A, section=6
            parts = section.split(':')
            if len(parts) != 2:
                logger.warning("Chapter switch section %r has unexpected colon count (%d), skipping", section, len(parts))
            elif len(parts[1].split('-')) != 2:
                logger.warning("Chapter switch section %r has unexpected dash count, skipping", section)
            else:
                new_title = parts[0]
                new_chapter, new_section = parts[1].split('-')

                section_base = _normalize_njac_section(new_section)

                normalized = f"N.J.A.C. {new_title}:{new_chapter}-{section_base}"

                results.append(PatternMatch(
                    ref_type=RefType.NJAC,
                    raw_text=section,
                    normalized=normalized,
                    start=abs_start,
                    end=abs_end,
                    components={
                        'title': new_title,
                        'chapter': new_chapter,
                        'section': new_section,
                        'section_base': section_base,
                        'is_list_item': True,
                        'inferred_from': initial_match.normalized,
                        'state': 'NJ'
                    }
                ))

                # Update prefix for subsequent items
                title = new_title
                chapter = new_chapter
                prefix = f"{new_title}:{new_chapter}-"
        else:
            # Abbreviated section - inherit title:chapter from parent
            section_base = _normalize_njac_section(section)

            normalized = f"N.J.A.C. {prefix}{section_base}"

            # Check for range suffix on abbreviated match
            abbrev_range_remaining = content[abs_end:]
            abbrev_range_m = NJAC_RANGE_SUFFIX.match(abbrev_range_remaining)
            components = {
                'title': title,
                'chapter': chapter,
                'section': section,
                'section_base': section_base,
                'is_list_item': True,
                'is_abbreviated': True,
                'inferred_from': initial_match.normalized,
                'state': 'NJ'
            }
            raw_text = section
            end_pos = abs_end

            if abbrev_range_m:
                range_end_section = abbrev_range_m.group(1)
                components['is_range'] = True
                components['range_end_section'] = range_end_section
                components['range_end_base'] = _normalize_njac_section(range_end_section)
                raw_text = content[abs_start:abs_end + abbrev_range_m.end()]
                end_pos = abs_end + abbrev_range_m.end()

            results.append(PatternMatch(
                ref_type=RefType.NJAC,
                raw_text=raw_text,
                normalized=normalized,
                start=abs_start,
                end=end_pos,
                components=components
            ))

        advance = m.end()
        # If we consumed a range suffix on the abbreviated match, advance past it
        if not is_chapter_switch(section) and abbrev_range_m:
            advance += abbrev_range_m.end()
        pos += advance

    return results


# =============================================================================
# NY SHORT-FORM PATTERNS (Phase 2)
# =============================================================================
#
# These are context-dependent citations that omit the title/NYCRR prefix.
# They require the source document's nycrr_title to resolve.
#
# Examples:
#   "section 505.14 of this Part"
#   "section 52.13 of this Title"
#   "section 368-1.4 of this Subpart"
#   "§ 624.8 of this Part"
#
# Pattern frequency from database analysis:
#   5,432 docs: "section X.X of this Part"
#   2,544 docs: "Part X of this Title"
#   2,372 docs: "section X.X of this Title"
#
# We normalize to: "{section}" with scope indicator in components

NY_SHORT_FORM_PATTERN = re.compile(
    r'''
    (?:section|§)\s*
    (\d+                           # (1) Part/section number
     (?:-\d+)?                     # Optional hyphenated subpart (e.g., 368-1)
     (?:\.\d+)?                    # Optional decimal section (e.g., .14)
     (?:\([a-z]\))?                # Optional subsection letter (a)
     (?:\(\d+\))?                  # Optional paragraph number (1)
    )
    \s+of\s+this\s+
    (Part|Subpart|Title)           # (2) Scope indicator
    ''',
    re.IGNORECASE | re.VERBOSE
)


def parse_ny_short_form_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a NY short-form regex match into structured data."""
    section = match.group(1)
    scope = match.group(2)

    # Strip subsection markers for lookup
    section_base = re.sub(r'\([a-z]\)(?:\(\d+\))?$', '', section, flags=re.IGNORECASE)

    return PatternMatch(
        ref_type=RefType.NY_SHORT_FORM,
        raw_text=match.group(0),
        normalized=section_base,  # Just the section, will be combined with source context
        start=match.start(),
        end=match.end(),
        components={
            'section': section,
            'section_base': section_base,
            'scope': scope.lower(),  # 'part', 'subpart', or 'title'
            'state': 'NY',
            'requires_context': True
        }
    )


# =============================================================================
# SAME-SECTION RANGE PATTERN
# =============================================================================
#
# Matches range references like "(b) through (f) below" or "(a) to (c) herein".
# Must be registered BEFORE SAME_SECTION_PATTERN so the range is captured as
# one match rather than only capturing the end of the range.
#
# Examples:
#   "(b) through (f) below"
#   "(a) to (d) above"
#   "(c) through (g) herein"

SAME_SECTION_RANGE_PATTERN = re.compile(
    r'''
    (\([a-z]\))                            # (1) Range start, e.g. (b)
    \s+
    (?:through|to)                         # Range keyword
    \s+
    (\([a-z]\))                            # (2) Range end, e.g. (f)
    \s+
    (?:above|below|herein)                 # Direction word (required to avoid matching prose enumerations)
    ''',
    re.IGNORECASE | re.VERBOSE
)


def parse_same_section_range_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a same-section range match like '(b) through (f) below'."""
    range_start = match.group(1)
    range_end = match.group(2)

    return PatternMatch(
        ref_type=RefType.SAME_SECTION,
        raw_text=match.group(0),
        normalized=f"{range_start}-{range_end}",
        start=match.start(),
        end=match.end(),
        components={
            'range_start': range_start,
            'range_end': range_end,
            'is_range': True,
            'is_relative': True
        }
    )


# =============================================================================
# SAME-SECTION PATTERNS (Relative References)
# =============================================================================
#
# These are references within the same document/section.
# We capture them to ensure they don't get misclassified as external refs,
# but filter them from final output (not useful for clickability).
#
# Examples:
#   "paragraph (a) of this section"
#   "subdivision (b)(1) of this section"  (NY terminology)
#   "(a)(1) above"

SAME_SECTION_PATTERN = re.compile(
    r'''
    (?:
        # Format 1: "paragraph/subdivision/subsection (a) of this section/part"
        (?:paragraph|subdivision|subsection|subparagraph|clause)
        \s*
        (\([a-z]\)(?:\(\d+\))?(?:\([ivx]+\))?)   # (1) Reference like (a)(1)(i)
        \s*
        (?:of\s+this\s+(?:section|part|subpart|chapter|rule))?
        (?!\s*of\s+N\.?J\.?A\.?C)                # Not followed by "of N.J.A.C."
        (?!\s*of\s+\d+\s*NYCRR)                  # Not followed by "of 18 NYCRR"
    )
    |
    (?:
        # Format 2: "pursuant to (b)(1) of this section" (NOT "of N.J.A.C.")
        (?:pursuant\s+to|under|in|per|set\s+forth\s+in)
        \s+
        (\([a-z]\)(?:\(\d+\))?)                  # (2) Reference
        \s*
        (?:of\s+this\s+(?:section|part))?
        (?!\s*of\s*N\.?J\.?A\.?C)                # Not "of N.J.A.C."
        (?!\s*of\s*\d+\s*NYCRR)                  # Not "of 18 NYCRR"
    )
    |
    (?:
        # Format 3: "(a)(1) above" or "(b) below"
        (\([a-z]\)(?:\(\d+\))?)                  # (3) Reference
        \s+
        (?:above|below|herein)
    )
    ''',
    re.IGNORECASE | re.VERBOSE
)


def parse_same_section_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a same-section reference match."""
    groups = match.groups()

    # Find which group matched
    ref_text = None
    for g in groups:
        if g:
            ref_text = g
            break

    if not ref_text:
        return None

    return PatternMatch(
        ref_type=RefType.SAME_SECTION,
        raw_text=match.group(0),
        normalized=ref_text,  # Just the (a)(1) part
        start=match.start(),
        end=match.end(),
        components={
            'subsection_ref': ref_text,
            'is_relative': True
        }
    )


# =============================================================================
# NYCRR LIST EXPANSION
# =============================================================================
#
# Handles comma/semicolon/and-separated sections after a full NYCRR citation.
# Example: "18 NYCRR 430.12; 431.8" -> two refs: 430.12, 431.8
# Example: "18 NYCRR Parts 452 and 453" -> two refs: Part 452, Part 453
# Example: "18 NYCRR §§487.10(e), 488.10(e) and 490.10(e)" -> three refs

NYCRR_ABBREVIATED_SECTION = re.compile(
    r'''
    ^                                      # Start of remaining text
    (?:[,;]\s*|,?\s+and\s+|,?\s+or\s+)    # Separator: comma, semicolon, "and", "or"
    (?!\d{1,2}\s*(?:NYCRR|N\.Y\.C\.R\.R))  # NOT followed by new NYCRR prefix
    (?!\d{2}-[A-Z]+-(?:ADM|LCM|INF|GIS))  # NOT followed by guidance ref pattern
    (?!\d{2}\s+(?:ADM|LCM|INF|GIS))       # NOT followed by short-format guidance ref (e.g., "90 ADM-31")
    (
        \d+                                # Part/section number
        (?:-\d+)?                          # Optional hyphenated subpart
        (?:\.\d+)?                         # Optional decimal section
        (?:\([a-z]\))?                     # Optional (a)
        (?:\(\d+\))?                       # Optional (1)
        (?:\([ivx]+\))?                    # Optional (i)
    )
    ''',
    re.IGNORECASE | re.VERBOSE
)


def expand_nycrr_list(content: str, initial_match: PatternMatch) -> List[PatternMatch]:
    """
    Given an initial NYCRR match, look for comma/semicolon/and-separated sections.

    Example: "18 NYCRR 430.12; 431.8" returns matches for both 430.12 and 431.8.
    Example: "18 NYCRR §§487.10(e), 488.10(e)" returns matches for both.
    """
    results = [initial_match]
    title = initial_match.components.get('title', '')

    search_start = initial_match.end
    remaining = content[search_start:]
    pos = 0
    max_lookahead = 200

    while pos < len(remaining) and pos < max_lookahead:
        m = NYCRR_ABBREVIATED_SECTION.match(remaining[pos:])
        if not m:
            break

        section = m.group(1)
        separator_len = m.start(1)
        abs_start = search_start + pos + separator_len
        abs_end = search_start + pos + m.end(1)

        section_base = re.sub(r'\([a-z]\)(?:\(\d+\))?(?:\([ivx]+\))?$', '', section, flags=re.IGNORECASE)
        normalized = f"{title} NYCRR {section_base}"

        results.append(PatternMatch(
            ref_type=RefType.NYCRR,
            raw_text=section,
            normalized=normalized,
            start=abs_start,
            end=abs_end,
            components={
                'title': title,
                'section': section,
                'section_base': section_base,
                'is_list_item': True,
                'is_abbreviated': True,
                'inferred_from': initial_match.normalized,
                'state': 'NY'
            }
        ))

        pos += m.end()

    return results


# =============================================================================
# GUIDANCE REFERENCE PATTERNS
# =============================================================================
#
# Matches guidance-to-guidance references in document content.
# These are agency document references like:
#   "23-OCFS-ADM-15", "07-OCFS-LCM-12", "19-OCFS-INF-06"
#   "90 ADM-31", "04 INF-22" (short format)
#   "GIS-20-MA/10"
#
# Used when scanning guidance document content for cross-references.

GUIDANCE_REF_PATTERN = re.compile(
    r'''
    (?:
        # Format 1: Agency-prefixed with OCR whitespace tolerance:
        # "23-OCFS-ADM-15", "16 - OCFS - ADM - 09", "19-OCFS- ADM-04"
        (?<!\d)(\d{2})\s*-\s*([A-Z]+)\s*-\s*(ADM|LCM|INF|GIS)\s*-\s*(\d+(?:\s*-\s*R\s*\d+)?)
    )
    |
    (?:
        # Format 2: Short format with OCR whitespace tolerance:
        # "90 ADM-31", "04 INF-22", "90 ADM - 31"
        (?<!\d)(\d{2})\s+(ADM|LCM|INF)\s*-\s*(\d+)
    )
    |
    (?:
        # Format 3: GIS format: "GIS-20-MA/10"
        (GIS\s*-\s*\d{2}\s*-\s*[A-Z]{2}/\d+)
    )
    |
    (?:
        # Format 4: TSB-M format: "TSB-M-08(3)S", "TSB-M-83 (12)-I", "TSB-M-05(2.1)C"
        TSB-M-(\d{2})\s*\((\d+(?:\.\d+)?)\)\s*-?\s*([CSIMRcsimrx])
    )
    ''',
    # Case-sensitive for most patterns; TSB-M suffix allows lowercase
    re.VERBOSE
)


def parse_guidance_ref_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a guidance reference match into structured data."""
    raw_text = match.group(0)

    # Format 1: Agency-prefixed
    if match.group(1):
        year = match.group(1)
        agency = match.group(2)
        doc_type = match.group(3)
        # Normalize OCR whitespace in number/revision (e.g., "09 - R 1" -> "09-R1")
        number = re.sub(r'\s+', '', match.group(4))
        normalized = f"{year}-{agency}-{doc_type}-{number}"
        return PatternMatch(
            ref_type=RefType.GUIDANCE,
            raw_text=raw_text,
            normalized=normalized,
            start=match.start(),
            end=match.end(),
            components={
                'year': year,
                'agency': agency,
                'doc_type': doc_type,
                'number': number,
                'format': 'agency_prefixed',
            }
        )

    # Format 2: Short format
    if match.group(5):
        year = match.group(5)
        doc_type = match.group(6)
        number = match.group(7)
        normalized = f"{year} {doc_type}-{number}"
        return PatternMatch(
            ref_type=RefType.GUIDANCE,
            raw_text=raw_text,
            normalized=normalized,
            start=match.start(),
            end=match.end(),
            components={
                'year': year,
                'doc_type': doc_type,
                'number': number,
                'format': 'short',
            }
        )

    # Format 3: GIS format
    if match.group(8):
        normalized = match.group(8)
        return PatternMatch(
            ref_type=RefType.GUIDANCE,
            raw_text=raw_text,
            normalized=normalized,
            start=match.start(),
            end=match.end(),
            components={
                'format': 'gis',
            }
        )

    # Format 4: TSB-M format
    if match.group(9):
        year = match.group(9)
        number = match.group(10)
        tax_type = match.group(11).upper()
        normalized = f"TSB-M-{year}({number}){tax_type}"
        return PatternMatch(
            ref_type=RefType.GUIDANCE,
            raw_text=raw_text,
            normalized=normalized,
            start=match.start(),
            end=match.end(),
            components={
                'year': year,
                'number': number,
                'tax_type': tax_type,
                'format': 'tsb_m',
            }
        )

    logger.warning(
        "parse_guidance_ref_match: matched text %r but no group matched. "
        "This likely indicates a regex/parser group mismatch.",
        raw_text,
    )
    return None


# =============================================================================
# FORM NUMBER PATTERNS
# =============================================================================
#
# Matches government form number references in document content.
# These are form identifiers like:
#   "OCFS-5019", "LDSS-2999", "DSS-4037E"
#   "OCFS - 6000" (OCR whitespace variant)
#   "OCFS 7006" (space, no dash)
#
# Note: Form numbers use 3-5 digit numbers (to avoid matching guidance refs
# which use 1-2 digit numbers like OCFS-ADM-15).

FORM_PATTERN = re.compile(
    r'''
    (?:
        # OCFS, LDSS, or DSS followed by separator and 3-5 digit form number
        # Optional trailing letter suffix (e.g., "LDSS-4148A", "DSS-4037E")
        (OCFS|LDSS|DSS)\s*[-–]\s*(\d{3,5}[A-Z]?)
    )
    ''',
    re.VERBOSE
)


def parse_form_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a form number reference match."""
    raw_text = match.group(0)
    agency = match.group(1)
    form_number = match.group(2)
    # Normalize: strip whitespace around dash
    normalized = f"{agency}-{form_number}"
    return PatternMatch(
        ref_type=RefType.FORM,
        raw_text=raw_text,
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'agency': agency,
            'form_number': form_number,
        }
    )


# =============================================================================
# SSL (SOCIAL SERVICES LAW) PATTERNS
# =============================================================================
#
# Matches Social Services Law references in document content.
# Examples:
#   "SSL § 366", "SSL §366-a", "SSL section 131-o"
#   "SSL 209", "SSL 131"

SSL_PATTERN = re.compile(
    r'''
    SSL\s*
    (?:§+\s*|[Ss]ection\s+)?    # Optional § or "section"
    (\d+(?:-[a-z])?)             # Section number with optional letter suffix
    ''',
    re.VERBOSE
)


def parse_ssl_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an SSL (Social Services Law) reference match."""
    raw_text = match.group(0)
    section = match.group(1)
    normalized = f"SSL {section}"
    return PatternMatch(
        ref_type=RefType.SSL,
        raw_text=raw_text,
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'law': 'SSL',
            'section': section,
        }
    )


# =============================================================================
# NY STATUTE PATTERNS
# =============================================================================
#
# Matches references to other NY state statutes in document content.
# Examples:
#   "Public Health Law § 2803", "PHL § 12"
#   "Executive Law § 296", "Exec. Law § 63"
#   "Family Court Act § 1012", "FCA § 1046"
#   "Education Law § 3214"
#   "Penal Law § 120.05"
#   "Mental Hygiene Law § 81.09"
#   "Labor Law § 240"
#   "General Business Law § 349"
#   "Domestic Relations Law § 75-a"
#   "Insurance Law § 3216"
#   "Tax Law § 606"
#   "CPLR § 7803"

# Map abbreviations and full names to canonical law names
NY_STATUTE_ALIASES = {
    'Public Health Law': 'PHL',
    'PHL': 'PHL',
    'Executive Law': 'Exec Law',
    'Exec Law': 'Exec Law',
    'Exec. Law': 'Exec Law',
    'Family Court Act': 'FCA',
    'FCA': 'FCA',
    'Education Law': 'Educ Law',
    'Educ Law': 'Educ Law',
    'Educ. Law': 'Educ Law',
    'Penal Law': 'Penal Law',
    'Mental Hygiene Law': 'MHL',
    'MHL': 'MHL',
    'Labor Law': 'Labor Law',
    'General Business Law': 'GBL',
    'GBL': 'GBL',
    'Domestic Relations Law': 'DRL',
    'DRL': 'DRL',
    'Insurance Law': 'Ins Law',
    'Ins Law': 'Ins Law',
    'Ins. Law': 'Ins Law',
    'Tax Law': 'Tax Law',
    'CPLR': 'CPLR',
    'Real Property Tax Law': 'RPTL',
    'RPTL': 'RPTL',
    'Vehicle and Traffic Law': 'VTL',
    'VTL': 'VTL',
}

# Build alternation from all alias keys, sorted longest first to avoid partial matches
_statute_names = sorted(NY_STATUTE_ALIASES.keys(), key=len, reverse=True)
_statute_alternation = '|'.join(re.escape(name) for name in _statute_names)

NY_STATUTE_PATTERN = re.compile(
    rf'''
    (?:{_statute_alternation})     # Law name or abbreviation
    \s*§+\s*                       # Section symbol (required for statutes)
    (\d+(?:[.\-][a-z0-9]+)*)      # Section number with optional subsections
    ''',
    re.VERBOSE
)


def parse_ny_statute_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse a NY statute reference match."""
    raw_text = match.group(0)
    section = match.group(1)

    # Extract the law name from the raw text (everything before §)
    law_part = raw_text.split('§')[0].strip()
    canonical_law = NY_STATUTE_ALIASES.get(law_part)
    if not canonical_law:
        # Try stripping trailing dots/spaces
        law_part_clean = law_part.rstrip('. ')
        canonical_law = NY_STATUTE_ALIASES.get(law_part_clean, law_part)

    normalized = f"{canonical_law} § {section}"
    return PatternMatch(
        ref_type=RefType.NY_STATUTE,
        raw_text=raw_text,
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'law': canonical_law,
            'section': section,
        }
    )


# =============================================================================
# ALASKA PATTERNS - Alaska Administrative Code (AAC) and Alaska Statutes (AS)
# =============================================================================
#
# AAC examples we match:
#   "7 AAC 46.021"
#   "7 AAC 46.021(a)(3)"
#   "18 AAC 50.040 - 18 AAC 50.060"   (each end matched separately)
#   "7 AAC 46"                         (whole chapter)
#   "3 AAC 306.705(b)"
#
# AAC citation format: [Title] AAC [Chapter].[Section]
#   Title: 1-23; Chapter: 1-3 digits; Section: 3 digits (sometimes more)
#
# We normalize to: "{title} AAC {chapter}.{section}" (or "{title} AAC {chapter}").
# Case-sensitive on purpose: the code is always written "AAC".

AAC_PATTERN = re.compile(
    r'''
    \b(\d{1,2})                           # (1) Title
    \s+AAC\s+
    (\d{1,3})                              # (2) Chapter
    (?:\.(\d{3,4}))?                       # (3) Section (absent for chapter refs)
    (?![\d.]*\d)                           # do not stop in the middle of a number
    ((?:\([a-zA-Z0-9]{1,4}\))*)            # (4) Subsection markers, e.g. (a)(3)(B)
    ''',
    re.VERBOSE
)


def parse_aac_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an Alaska Administrative Code match into structured data."""
    title, chapter, section, subsection = match.groups()

    section_base = f"{chapter}.{section}" if section else chapter
    normalized = f"{title} AAC {section_base}"

    return PatternMatch(
        ref_type=RefType.AAC,
        raw_text=match.group(0),
        normalized=normalized,
        start=match.start(),
        end=match.end(),
        components={
            'title': title,
            'chapter': chapter,
            'section': section_base + (subsection or ''),
            'section_base': section_base,
            'is_chapter_ref': section is None,
            'state': 'AK',
        }
    )


# Alaska Statutes examples we match:
#   "AS 47.25.975"
#   "AS 47.25.975(b)"
#   "AS 44.62"            (whole chapter, e.g. the Administrative Procedure Act)
#
# Statute citation format: AS [Title].[Chapter].[Section]
# Case-sensitive: lower-case "as 12.34" is ordinary prose, not a citation.

AK_STATUTE_PATTERN = re.compile(
    r'''
    \bAS\s+
    (\d{1,2})                              # (1) Title
    \.(\d{2})                              # (2) Chapter
    (?:\.(\d{3}))?                         # (3) Section (absent for chapter refs)
    (?![\d.]*\d)
    ((?:\([a-zA-Z0-9]{1,4}\))*)            # (4) Subsection markers
    ''',
    re.VERBOSE
)


def parse_ak_statute_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an Alaska Statutes match into structured data."""
    title, chapter, section, subsection = match.groups()
    # The statutes print the title with two digits ("AS 09.45.170"); municipal
    # code often drops the zero ("AS 9.45.170"). Pad it so both resolve.
    title = f"{int(title):02d}"

    base = f"{title}.{chapter}.{section}" if section else f"{title}.{chapter}"

    return PatternMatch(
        ref_type=RefType.AK_STATUTE,
        raw_text=match.group(0),
        normalized=f"AS {base}",
        start=match.start(),
        end=match.end(),
        components={
            'title': title,
            'chapter': chapter,
            'section': section,
            'subsection': subsection or None,
            'is_chapter_ref': section is None,
            'state': 'AK',
        }
    )


# Alaska Statutes cited in words, as municipal code and some regulations do:
#   "section 29.35.010 of the Alaska Statutes"
#   "Alaska Statutes 29.35.010", "Alaska Statute section 29.35.010"
# Registered before the Anchorage bare-section pattern, which would otherwise
# read the number as a municipal code section.

AK_STATUTE_LONG_PATTERN = re.compile(
    r'''
    (?:
        (?:[Ss]ections?|§§?)\s*
        (\d{1,2})\.(\d{2})\.(\d{3})(?!\d)          # (1)(2)(3) title.chapter.section
        ((?:\([a-zA-Z0-9]{1,4}\))*)                # (4) subsection markers
        ,?\s+of\s+(?:the\s+)?Alaska\s+Statutes
    |
        Alaska\s+Statutes?,?\s+(?:[Ss]ections?\s+|§§?\s*)?
        (\d{1,2})\.(\d{2})\.(\d{3})(?!\d)          # (5)(6)(7)
        ((?:\([a-zA-Z0-9]{1,4}\))*)                # (8)
    )
    ''',
    re.VERBOSE
)


def parse_ak_statute_long_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an Alaska Statutes citation written out in words."""
    g = match.groups()
    title, chapter, section, subsection = g[0:4] if g[0] else g[4:8]
    title = f"{int(title):02d}"
    return PatternMatch(
        ref_type=RefType.AK_STATUTE,
        raw_text=match.group(0),
        normalized=f"AS {title}.{chapter}.{section}",
        start=match.start(),
        end=match.end(),
        components={
            'title': title,
            'chapter': chapter,
            'section': section,
            'subsection': subsection or None,
            'is_chapter_ref': False,
            'state': 'AK',
        }
    )


# =============================================================================
# ANCHORAGE PATTERNS - Municipal Code (AMC), Code of Regulations (AMCR), Charter
# =============================================================================
#
# Anchorage Municipal Code numbers are title.chapter.section, with subsections
# written straight after the number: "21.05.010", "10.20.041B", "9.28.019B.1".
# Examples we match anywhere:
#   "AMC 8.20.050", "AMC section 10.20.041B", "AMC § 10.40.015A"
#   "AMC Chapter 10.55", "AMC Title 21"
#   "section 21.25.030B of the Anchorage Municipal Code"
#   "Anchorage Municipal Code Chapter 21.05"
#   "AMCR 21.20.001", "AMCR Regulation R21.05", "AMCR § R21.20.001"
#   "Anchorage Charter section 4.01", "section 5.02 of the Anchorage Municipal Charter"
# And, only in Anchorage's own text, where nothing else could be meant:
#   "section 10.50.010", "sections 10.50.010 and 10.50.020", "§ 21.05.010"
#   "chapter 8.35", "§ R21.20.001", "Regulation R21.20", "Charter section 4.01"
#
# We normalize to "AMC 21.05.010", "AMC 21.05", "AMC Title 21",
# "AMCR 21.20.001", "AMCR 21.20" and "Anchorage Charter 4.01".
# The Code of Regulations numbers its parts with an R ("R21.20.001"); the R
# is dropped in the normalized citation, since "AMCR" already says which code.

_AMC_SUB = r'(?:([A-Z](?:\.\d{1,2})?(?:\.[a-z])?)(?![A-Za-z]))?'   # "B", "B.1", "F.3.b"
_AMC_SECTION = r'(\d{1,2})\.(\d{2})\.(\d{3})(?!\d)' + _AMC_SUB
_AMC_NUMBER = r'(\d{1,2})\.(\d{2})(?:\.(\d{3}))?(?![\d])' + _AMC_SUB
_AMC_KEYWORD = r'(?:[Ss]ections?|[Ss]ecs?\.|[Cc]hapters?|§§?)'

AMC_PATTERN = re.compile(
    r'\bAMC\s*(?:' + _AMC_KEYWORD + r'\s*)?' + _AMC_NUMBER
)

AMC_TITLE_PATTERN = re.compile(
    r'\b(AMCR?)\s+[Tt]itle\s+R?(\d{1,2})\b'
)

AMC_LONG_PATTERN = re.compile(
    r'(?:' + _AMC_KEYWORD + r'\s*' + _AMC_NUMBER +
    r',?\s+of\s+the\s+Anchorage\s+Municipal\s+Code(?!\s+of\s+Regulations)'
    r'|Anchorage\s+Municipal\s+Code(?!\s+of\s+Regulations),?\s+'
    + _AMC_KEYWORD + r'\s*' + _AMC_NUMBER + r')'
)

AMCR_PATTERN = re.compile(
    r'\bAMCR\s*(?:(?:[Rr]egulations?|[Ss]ections?|§§?)\s*)?'
    r'R?(\d{1,2})\.(\d{2})(?:\.(\d{3}))?(?!\d)' + _AMC_SUB
)

# Anchorage-only bare forms
ANC_BARE_SECTION_PATTERN = re.compile(
    r'(?:\b[Ss]ections?|\b[Ss]ecs?\.|§§?)\s*' + _AMC_SECTION
)
ANC_BARE_CHAPTER_PATTERN = re.compile(
    r'\b[Cc]hapters?\s+(\d{1,2})\.(\d{2})(?![\d.]*\d)'
)
ANC_BARE_AMCR_PATTERN = re.compile(
    r'(?:§§?\s*|\b[Rr]egulations?\s+|\b)R(\d{1,2})\.(\d{2})(?:\.(\d{3}))?(?!\d)' + _AMC_SUB
)

_CHARTER_NUMBER = r'(\d{1,2}\.\d{2})(?![\d.]*\d)((?:\([a-z0-9]{1,4}\))*)'
_ANCHORAGE_CHARTER = r'Anchorage\s+(?:Municipal\s+|Home\s+Rule\s+)?Charter'
ANC_CHARTER_PATTERN = re.compile(
    r'(?:' + _ANCHORAGE_CHARTER + r',?\s+(?:[Ss]ections?|§§?)\s*' + _CHARTER_NUMBER +
    r'|(?:[Ss]ections?|§§?)\s*' + _CHARTER_NUMBER + r',?\s+of\s+the\s+' + _ANCHORAGE_CHARTER + r')'
)
ANC_BARE_CHARTER_PATTERN = re.compile(
    r'(?:\b(?:Municipal\s+)?Charter,?\s+(?:[Ss]ections?|§§?)\s*' + _CHARTER_NUMBER +
    r'|(?:\b[Ss]ections?|§§?)\s*' + _CHARTER_NUMBER + r',?\s+of\s+the\s+(?:Municipal\s+)?Charter)'
)

# Further numbers of a list: "sections 21.05.010, 21.05.020 and 21.05.030"
_AMC_LIST_ITEM = re.compile(
    r'(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|through|to)\s+)'
    r'(?:§\s*)?R?' + _AMC_SECTION
)


def _first_groups(match: re.Match, size: int) -> tuple:
    """The groups of whichever alternative matched, for patterns written as A|B."""
    groups = match.groups()
    for i in range(0, len(groups), size):
        if any(groups[i:i + size]):
            return groups[i:i + size]
    return groups[:size]


def _amc_match(code: str, match: re.Match, title, chapter, section, subsection) -> PatternMatch:
    base = f"{title}.{chapter}.{section}" if section else f"{title}.{chapter}"
    return PatternMatch(
        ref_type=RefType.AMC,
        raw_text=match.group(0),
        normalized=f"{code} {base}",
        start=match.start(),
        end=match.end(),
        components={
            'code': code,
            'title': title,
            'chapter': f"{title}.{chapter}",
            'section': base + (subsection or ''),
            'section_base': base,
            'is_chapter_ref': section is None,
            'state': 'ANC',
        }
    )


def parse_amc_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse "AMC 21.05.010B" and the long and bare Anchorage Municipal Code forms."""
    return _amc_match('AMC', match, *_first_groups(match, 4))


def parse_anc_bare_chapter_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse "chapter 8.35" in Anchorage text."""
    title, chapter = match.groups()
    return _amc_match('AMC', match, title, chapter, None, None)


def parse_amcr_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an Anchorage Municipal Code of Regulations citation."""
    return _amc_match('AMCR', match, *match.groups())


def parse_amc_title_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse "AMC Title 21" / "AMCR Title R21"."""
    code, title = match.groups()
    return PatternMatch(
        ref_type=RefType.AMC,
        raw_text=match.group(0),
        normalized=f"{code} Title {title}",
        start=match.start(),
        end=match.end(),
        components={'code': code, 'title': title, 'is_title_ref': True, 'state': 'ANC'},
    )


def parse_anc_charter_match(match: re.Match) -> Optional[PatternMatch]:
    """Parse an Anchorage Charter section citation."""
    section, subsection = _first_groups(match, 2)
    return PatternMatch(
        ref_type=RefType.ANC_CHARTER,
        raw_text=match.group(0),
        normalized=f"Anchorage Charter {section}",
        start=match.start(),
        end=match.end(),
        components={
            'section': section,
            'subsection': subsection or None,
            'state': 'ANC',
        }
    )


def expand_amc_list(content: str, first: PatternMatch) -> List[PatternMatch]:
    """
    The first match plus the further sections of a list that follows it:
    "AMC 21.05.010, 21.05.020 and 21.05.030" gives three matches. Each further
    number takes the first match's code (AMC or AMCR).
    """
    matches = [first]
    if first.components.get('is_chapter_ref') or first.components.get('is_title_ref'):
        return matches
    pos = first.end
    while True:
        item = _AMC_LIST_ITEM.match(content, pos)
        if not item:
            return matches
        title, chapter, section, subsection = item.group(1, 2, 3, 4)
        number_start = item.start(1)
        base = f"{title}.{chapter}.{section}"
        matches.append(PatternMatch(
            ref_type=RefType.AMC,
            raw_text=content[number_start:item.end()],
            normalized=f"{first.components['code']} {base}",
            start=number_start,
            end=item.end(),
            components={
                'code': first.components['code'],
                'title': title,
                'chapter': f"{title}.{chapter}",
                'section': base + (subsection or ''),
                'section_base': base,
                'is_chapter_ref': False,
                'is_list_item': True,
                'state': 'ANC',
            }
        ))
        pos = item.end()


# =============================================================================
# PATTERN REGISTRY
# =============================================================================

PATTERNS: List[Tuple[re.Pattern, callable]] = [
    (NYCRR_PATTERN, parse_nycrr_match),
    (NJAC_PATTERN, parse_njac_match),
    (AAC_PATTERN, parse_aac_match),
    (AK_STATUTE_PATTERN, parse_ak_statute_match),
    (AK_STATUTE_LONG_PATTERN, parse_ak_statute_long_match),
    (AMC_TITLE_PATTERN, parse_amc_title_match),
    (AMCR_PATTERN, parse_amcr_match),
    (AMC_PATTERN, parse_amc_match),
    (AMC_LONG_PATTERN, parse_amc_match),
    (ANC_CHARTER_PATTERN, parse_anc_charter_match),
    (GUIDANCE_REF_PATTERN, parse_guidance_ref_match),
    (SSL_PATTERN, parse_ssl_match),
    (NY_STATUTE_PATTERN, parse_ny_statute_match),
    (FORM_PATTERN, parse_form_match),
    (NY_SHORT_FORM_PATTERN, parse_ny_short_form_match),
    (SAME_SECTION_RANGE_PATTERN, parse_same_section_range_match),
    (SAME_SECTION_PATTERN, parse_same_section_match),
]

# Patterns that would misread other jurisdictions' text, run only on documents
# of the jurisdiction named, after every pattern above.
JURISDICTION_PATTERNS: Dict[str, List[Tuple[re.Pattern, callable]]] = {
    'ANC': [
        (ANC_BARE_CHARTER_PATTERN, parse_anc_charter_match),
        (ANC_BARE_AMCR_PATTERN, parse_amcr_match),
        (ANC_BARE_SECTION_PATTERN, parse_amc_match),
        (ANC_BARE_CHAPTER_PATTERN, parse_anc_bare_chapter_match),
    ],
}


def extract_all_matches(content: str, jurisdiction: Optional[str] = None) -> List[PatternMatch]:
    """
    Extract all internal references from content.

    Returns matches in order of appearance, avoiding overlaps.
    For NJAC, NYCRR and Anchorage code matches, also expands lists.

    Args:
        content: The text to search.
        jurisdiction: The jurisdiction of the document the text comes from.
            Adds that jurisdiction's JURISDICTION_PATTERNS, such as Anchorage's
            bare "section 21.05.010"; without it only the patterns that are
            safe in any text run.
    """
    all_matches: List[PatternMatch] = []
    matched_spans: List[Tuple[int, int]] = []
    patterns = PATTERNS + JURISDICTION_PATTERNS.get((jurisdiction or '').upper(), [])

    for pattern, parser in patterns:
        for match in pattern.finditer(content):
            # Skip if this span overlaps with an existing match
            start, end = match.span()
            overlaps = any(
                not (end <= existing_start or start >= existing_end)
                for existing_start, existing_end in matched_spans
            )

            if overlaps:
                continue

            # Parse the match
            parsed = parser(match)
            if parsed:
                # For NJAC matches, expand comma/and-separated lists
                if parsed.ref_type == RefType.NJAC:
                    expanded = expand_njac_list(content, parsed)
                    for exp_match in expanded:
                        exp_overlaps = any(
                            not (exp_match.end <= existing_start or exp_match.start >= existing_end)
                            for existing_start, existing_end in matched_spans
                        )
                        if not exp_overlaps:
                            all_matches.append(exp_match)
                            matched_spans.append((exp_match.start, exp_match.end))
                # For NYCRR and Anchorage code matches, expand lists
                elif parsed.ref_type in (RefType.NYCRR, RefType.AMC):
                    expanded = (expand_nycrr_list(content, parsed)
                                if parsed.ref_type == RefType.NYCRR
                                else expand_amc_list(content, parsed))
                    for exp_match in expanded:
                        exp_overlaps = any(
                            not (exp_match.end <= existing_start or exp_match.start >= existing_end)
                            for existing_start, existing_end in matched_spans
                        )
                        if not exp_overlaps:
                            all_matches.append(exp_match)
                            matched_spans.append((exp_match.start, exp_match.end))
                else:
                    all_matches.append(parsed)
                    matched_spans.append((start, end))

    # Sort by position in document
    all_matches.sort(key=lambda m: m.start)

    return all_matches


# =============================================================================
# TESTING
# =============================================================================

if __name__ == "__main__":
    # Test 1: Comma-separated list expansion
    print("=" * 60)
    print("TEST 1: Comma-separated list expansion")
    print("=" * 60)

    list_test = "See N.J.A.C. 7:1A-3.1, 4.1, 5.1 and 7.4 for details."
    matches = extract_all_matches(list_test)

    print(f"Input: {list_test}")
    print(f"Found {len(matches)} references:\n")
    for m in matches:
        print(f"  Raw: '{m.raw_text}' -> Normalized: '{m.normalized}'")
        print(f"  Position: {m.start}-{m.end}, Text at position: '{list_test[m.start:m.end]}'")
        if m.components.get('is_abbreviated'):
            print(f"  (Abbreviated, inferred from: {m.components.get('inferred_from')})")
        print()

    # Test 2: Chapter switch detection
    print("=" * 60)
    print("TEST 2: Chapter switch detection")
    print("=" * 60)

    switch_test = "N.J.A.C. 7:22-3 and 7:22A-6 and 7"
    matches = extract_all_matches(switch_test)

    print(f"Input: {switch_test}")
    print(f"Found {len(matches)} references:\n")
    for m in matches:
        print(f"  Raw: '{m.raw_text}' -> Normalized: '{m.normalized}'")
        print()

    # Test 3: Original patterns still work
    print("=" * 60)
    print("TEST 3: Original patterns")
    print("=" * 60)

    test_text = """
    This regulation is pursuant to 18 NYCRR 505.14 and requires compliance
    with N.J.A.C. 8:43-1.2(a). See also paragraph (b)(1) of this section
    for exceptions. Additional requirements are found in 10 NYCRR 405.3
    and N.J.A.C. 7:50-6 et seq. Reference subdivision (a) above for details.

    The rules at 6 NYCRR Part 371 also apply. Per (c) of this section,
    providers must follow NJAC 10:44A-1.1 standards.

    Phase 2 short-form examples:
    See section 624.8 of this Part for emission limits.
    Refer to section 52.13 of this Title for definitions.
    Requirements in section 368-1.4 of this Subpart apply.
    As defined in § 405.3 of this Part.
    """

    matches = extract_all_matches(test_text)

    print(f"Found {len(matches)} references:\n")
    for m in matches:
        print(f"  Type: {m.ref_type.value}")
        print(f"  Raw:  '{m.raw_text}'")
        print(f"  Norm: '{m.normalized}'")
        print(f"  Pos:  {m.start}-{m.end}")
        print()
