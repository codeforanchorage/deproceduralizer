"""Unit tests for the pure helpers of scripts/hosted_reviews.py (no database)."""

import json
from datetime import datetime
from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from scripts.hosted_reviews import (
    FINDING_TABLES, adapt, describe, key_text, to_json,
)


def test_to_json_handles_timestamps_and_decimals():
    stored = json.loads(json.dumps(
        {'at': datetime(2026, 12, 18, 20, 5), 'amount': Decimal('12.50')}, default=to_json))
    assert stored == {'at': '2026-12-18T20:05:00', 'amount': 12.5}


def test_to_json_refuses_unknown_types():
    with pytest.raises(TypeError):
        json.dumps({'value': object()}, default=to_json)


def test_adapt_wraps_json_columns_only():
    assert isinstance(adapt({'a': 1}, 'jsonb'), Jsonb)
    assert adapt(None, 'jsonb') is None
    assert adapt(['x'], 'ARRAY') == ['x']
    assert adapt('text', 'text') == 'text'


def test_key_text_names_a_row():
    assert key_text({'jurisdiction': 'AK', 'category': 'OTHER'}) == 'jurisdiction=AK | category=OTHER'


def test_every_finding_is_keyed_by_document():
    for table, spec in FINDING_TABLES.items():
        key = spec['key']
        assert key['jurisdiction'] == 'd.jurisdiction', table
        assert key['document_url'] == 'd.url', table
        assert len(key) >= 3, table


def test_touch_markers_are_saved_with_the_review():
    # apply restores exactly the saved columns, so the two timestamps that mark a
    # finding as touched must be among them or a second save would miss the row.
    for table, spec in FINDING_TABLES.items():
        assert 'reviewed_at' in spec['columns'], table
        assert 'developer_checked_at' in spec['columns'], table


def test_a_renamed_definition_is_still_found_by_its_first_term():
    assert 'original_values' in FINDING_TABLES['definitions']['key']['term']
    assert 'original_values' in FINDING_TABLES['definitions']['columns']


def test_describe_counts_every_part():
    state = {
        'findings': {'barrier_issues': [{}, {}], 'compliance_issue_analyses': [], 'fines_fees_penalties': [],
                     'definitions': []},
        'excluded_documents': [], 'marker_groups': [{}], 'bookmarks': [], 'bookmark_markers': [],
        'document_notes': [], 'document_tags': [], 'prompt_feedback': [], 'share_tokens': [],
        'compliance_issue_analysis_reviews': [],
    }
    lines = describe(state)
    assert '  barrier_issues: 2 touched findings' in lines
    assert '  marker_groups: 1 rows' in lines
    assert len(lines) == 13
