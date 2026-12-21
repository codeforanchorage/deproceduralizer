"""Government-level labels on fines items: an unlisted label must not discard the item."""

from scripts.compliance_issues.models import FinesFeePenaltyAnalysis, FineFeePenaltyItem


def _item(**levels):
    return FineFeePenaltyItem(penalty_type='fine', llm_confirmed=True, **levels)


def test_municipal_agency_levels_become_city():
    for label in ('local', 'municipal', 'Municipality'):
        assert _item(agency_level=label).agency_level == 'city'


def test_unlisted_agency_level_becomes_generic():
    assert _item(agency_level='<UNKNOWN>').agency_level == 'generic'


def test_listed_agency_level_kept():
    assert _item(agency_level='state').agency_level == 'state'
    assert _item(agency_level=None).agency_level is None


def test_jurisdiction_levels():
    assert _item(jurisdiction_level='municipal').jurisdiction_level == 'local'
    assert _item(jurisdiction_level='local').jurisdiction_level == 'local'
    assert _item(jurisdiction_level='<UNKNOWN>').jurisdiction_level is None


def test_anchorage_style_response_parses():
    analysis = FinesFeePenaltyAnalysis.model_validate({'items': [
        {'penalty_type': 'fine', 'llm_confirmed': True, 'agency_level': 'local'},
        {'penalty_type': 'fee', 'llm_confirmed': True, 'agency_level': 'local',
         'jurisdiction_level': '<UNKNOWN>'},
    ]})
    assert [i.agency_level for i in analysis.items] == ['city', 'city']
