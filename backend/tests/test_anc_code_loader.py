"""
Tests for the Anchorage code loader (scripts/anc_code_loader.py).

The eCode360 cache is a throwaway directory with the same files
anc_code_fetch.py writes. No network or Postgres calls.
"""
import json

import pytest

from scripts.anc_code_loader import (
    build_charter_records,
    attachment_lines,
    build_code_records,
    clean_number,
    render_section,
    section_label,
    split_at_list,
    split_history,
    title_case,
)


def _section(guid, number, title, content, children=None):
    return {'id': guid, 'type': 'section', 'subtype': 'section', 'label': 'Section',
            'number': number, 'title': title, 'content': content,
            'children': children or [], 'images': [], 'attachments': {}}


def _item(number, content, children=None):
    return {'id': '0', 'type': 'subsection', 'subtype': 'litem', 'number': number,
            'title': 'ignored heading', 'content': content, 'children': children or []}


def _write_cache(tmp_path, chapters, contents):
    toc = {'type': 'code', 'children': [
        {'type': 'division', 'title': 'Charter', 'children': [
            {'type': 'chapter', 'guid': '100', 'number': 'CHA', 'title': 'Charter'}]},
        {'type': 'division', 'title': 'Anchorage Municipal Code', 'children': [
            {'type': 'chapter', 'guid': '200', 'number': '1', 'title': 'General Provisions'},
            {'type': 'chapter', 'guid': '300', 'number': '31', 'title': 'Water Utility (Repealed)'}]},
        {'type': 'division', 'title': 'Anchorage Municipal Code of Regulations', 'children': [
            {'type': 'chapter', 'guid': '400', 'number': 'R21', 'title': 'Land Use Planning'}]},
    ]}
    (tmp_path / 'toc.json').write_text(json.dumps(toc), encoding='utf-8')
    (tmp_path / 'chapters.json').write_text(json.dumps({'chapters': chapters}), encoding='utf-8')
    (tmp_path / 'content').mkdir()
    for guid, node in contents.items():
        (tmp_path / 'content' / f'{guid}.json').write_text(json.dumps(node), encoding='utf-8')


class TestTextHelpers:
    def test_clean_number(self):
        assert clean_number('\u00a7\u00a021.05.010') == '21.05.010'
        assert clean_number('Section\u00a04.01') == '4.01'
        assert clean_number('(a)') == '(a)'

    def test_title_case_only_all_caps(self):
        assert title_case('CODE OF ETHICS') == 'Code of Ethics'
        assert title_case('OFFICE OF THE OMBUDSMAN (REPEALED)') == 'Office of the Ombudsman (Repealed)'
        assert title_case('Rule 1, General Provisions') == 'Rule 1, General Provisions'

    def test_split_history_takes_ordinance_note(self):
        body, history = split_history('Text here. (AO No. 2013-93, prop. 8, 4-1-2014)')
        assert body == 'Text here.'
        assert history == 'AO No. 2013-93, prop. 8, 4-1-2014'

    def test_split_history_keeps_plain_parenthetical(self):
        assert split_history('Apply the rule (see section 4.01)') == ('Apply the rule (see section 4.01)', '')

    def test_split_history_nested_parentheses(self):
        body, history = split_history('Text. (AO No. 2012-119(S), prop. 6, 4-2-2013)')
        assert body == 'Text.'
        assert history == 'AO No. 2012-119(S), prop. 6, 4-2-2013'

    def test_reserved_range_label(self):
        assert (section_label('AMC', '3.10.010', 'through \u00a7\u00a03.10.040. (Reserved)')
                == 'AMC 3.10.010 through 3.10.040 (Reserved)')
        assert section_label('AMC', '1.05.010', 'Name') == 'AMC 1.05.010 - Name'


class TestSplitAtList:
    """Where a node's list goes: eCode360 gives the text before and after it as one run."""

    def test_colon_at_the_end(self):
        assert split_at_list('A candidate:') == ('A candidate:', '')

    def test_new_sentence_after_the_colon(self):
        assert split_at_list('Ice cream truck vendors shall: A list is posted.') == (
            'Ice cream truck vendors shall:', 'A list is posted.')

    def test_same_sentence_goes_on_after_the_list(self):
        assert split_at_list('Notice goes to all owners of: whichever is the greater number.') == (
            'Notice goes to all owners of:', 'whichever is the greater number.')

    def test_list_written_out_in_the_sentence(self):
        # AMC 12.40.190A.2: the node's own items follow the whole paragraph
        text = ('The record shall include, at minimum: a statement, the date of sale, '
                'and the price. A receipt shall be provided.')
        assert split_at_list(text) == (text, '')

    def test_label_is_not_a_lead_in(self):
        for text in ('RO: Residential office district.',
                     'Protest: The assembly shall act by resolution.',
                     'Required acknowledgement and certification provisions: To ensure this, each contract says so.'):
            assert split_at_list(text) == (text, '')

    def test_table_caption_is_not_a_lead_in(self):
        text = 'The standards are in Table 21.07-4: Landscaping Specifications. They apply to all sites.'
        assert split_at_list(text) == (text, '')

    def test_first_lead_in_wins(self):
        # AMC 9.28.019F: the bond amounts follow "a minimum of:", not a later colon
        text = ('A bond shall be set at a minimum of: A bond may be set higher. '
                'A seizure is unjustified only if there was: (1) no suspicion.')
        assert split_at_list(text) == (
            'A bond shall be set at a minimum of:',
            'A bond may be set higher. A seizure is unjustified only if there was: (1) no suspicion.')

    def test_label_then_lead_in(self):
        # AMC 15.65.210B.1: "Exception:" is a label, "not less than:" introduces the list
        assert split_at_list('A field shall be not less than: Exception: Refer to section 15.65.355.') == (
            'A field shall be not less than:', 'Exception: Refer to section 15.65.355.')


class TestRenderSection:
    def test_list_goes_after_the_colon(self):
        node = _section('1', 'Section\u00a04.01', 'Power.',
                        'Power. Within two months from: If it is, it acts. (AO No. 2006-154, 4-17-2007)',
                        [_item('(1)', 'Adoption of a plan;'), _item('(2)', 'The census.')])
        body, history = render_section(node)
        assert body.split('\n') == [
            'Within two months from:',
            '(1) Adoption of a plan;',
            '(2) The census.',
            'If it is, it acts.',
        ]
        assert history == 'AO No. 2006-154, 4-17-2007'

    def test_nested_items_indented(self):
        node = _section('1', 'Section\u00a04.02', 'Term.', 'Term. (AO No. 90-86, 10-2-1990)', [
            _item('(a)', 'The term is three years.'),
            _item('(b)', 'A candidate:', [_item('(1)', 'Shall be a voter; and'), _item('(2)', 'Shall reside.')]),
        ])
        body, _ = render_section(node)
        assert body.split('\n') == [
            '(a) The term is three years.',
            '(b) A candidate:',
            '  (1) Shall be a voter; and',
            '  (2) Shall reside.',
        ]

    def test_section_without_children(self):
        node = _section('1', '\u00a7 1.05.010', 'Code designation.', 'Code designation. The ordinances are cited.')
        assert render_section(node) == ('The ordinances are cited.', '')


class TestAttachments:
    ATTACHED = [
        {'name': 'Table 1 Uses', 'match': 'Table 1', 'url': 'https://live.ecode360.com/attachment/1/a.pdf'},
        {'name': 'Exhibit B Maps', 'match': 'Exhibit B', 'url': 'https://live.ecode360.com/attachment/1/b.pdf'},
    ]

    def test_named_attachment_only(self):
        text = "See Table 1. Editor's Note - Table 1 is included as an attachment to this title."
        assert attachment_lines(text, self.ATTACHED) == [
            'Attachment: Table 1 Uses (https://live.ecode360.com/attachment/1/a.pdf)']

    def test_all_when_none_named(self):
        text = "Maps are included as attachments to this title."
        assert len(attachment_lines(text, self.ATTACHED)) == 2

    def test_no_note_no_lines(self):
        assert attachment_lines("Table 1 lists the uses.", self.ATTACHED) == []


class TestBuildRecords:
    @pytest.fixture
    def cache(self, tmp_path):
        chapters = [
            {'part': 'charter', 'guid': '110', 'number': 'IV', 'title': 'THE ASSEMBLY', 'parent': 'CHA'},
            {'part': 'code', 'guid': '210', 'number': '1.05', 'title': 'ANCHORAGE MUNICIPAL CODE', 'parent': '1'},
            {'part': 'code', 'guid': '220', 'number': '1.10', 'title': 'NOT FETCHED YET', 'parent': '1'},
            {'part': 'code', 'guid': '300', 'number': '31', 'title': 'Water Utility (Repealed)', 'parent': ''},
            {'part': 'regulations', 'guid': '410', 'number': 'R21.20', 'title': 'ZONING', 'parent': 'R21'},
        ]
        contents = {
            '110': {'id': '110', 'type': 'container', 'number': 'IV', 'title': 'THE ASSEMBLY', 'children': [
                _section('111', 'Section\u00a04.01', 'Power.', 'Power. The assembly legislates.'),
            ]},
            '210': {'id': '210', 'type': 'container', 'number': '1.05', 'title': 'X', 'children': [
                _section('211', '\u00a7\u00a01.05.010', 'Code designation.', 'Code designation. Cited so.'),
                {'id': '212', 'type': 'container', 'label': 'PART', 'number': '1', 'title': 'RULE 1',
                 'children': [_section('213', '\u00a7\u00a01.05.100', 'Old rule (Repealed).',
                                       'Old rule (Repealed). (AO No. 99-1, 1-1-1999)')]},
            ]},
            '300': {'id': '300', 'type': 'container', 'number': '31', 'title': 'Water Utility (Repealed)',
                    'content': 'Water Utility (Repealed)', 'children': []},
            '410': {'id': '410', 'type': 'container', 'number': 'R21.20', 'title': 'ZONING', 'children': [
                _section('411', '\u00a7\u00a021.20.001', 'Purpose.', 'Purpose. Zoning rules.'),
            ]},
        }
        _write_cache(tmp_path, chapters, contents)
        return tmp_path

    def test_code_records(self, cache):
        records, summary = build_code_records(cache)
        by_index = {r['source_index']: r for r in records}

        assert summary['chapters_listed'] == 4
        assert summary['chapters_cached'] == 3
        assert summary['complete'] is False
        assert summary['placeholders'] == 1

        title = by_index[200]
        assert title['hierarchy_level'] == 'title'
        assert title['title'] == 'AMC Title 1 - General Provisions'

        section = by_index[211]
        assert section['title'] == 'AMC 1.05.010 - Code designation'
        assert section['parent_source_index'] == 210
        assert section['amc_chapter'] == '1.05'
        assert section['amc_chapter_name'] == 'Anchorage Municipal Code'
        assert section['url'] == 'https://ecode360.com/211'

        article = by_index[212]
        assert article['hierarchy_level'] == 'article'
        assert article['parent_source_index'] == 210
        assert by_index[213]['parent_source_index'] == 212
        assert by_index[213]['amc_article'] == '1'
        assert 'History: AO No. 99-1, 1-1-1999' in by_index[213]['content']

        assert by_index[300]['hierarchy_level'] == 'title'
        assert by_index[300]['parent_source_index'] is None

    def test_containers_list_their_contents(self, cache):
        records, _ = build_code_records(cache)
        by_index = {r['source_index']: r for r in records}

        chapter = by_index[210]['content'].split('\n\n')
        assert chapter[0] == by_index[210]['title']
        assert chapter[1].splitlines() == [by_index[211]['title'], by_index[212]['title']]

        article = by_index[212]['content']
        assert article.endswith(by_index[213]['title'])

        assert by_index[200]['content'].endswith(by_index[210]['title'])
        # A repealed title keeps its note and lists nothing
        assert by_index[300]['content'] == by_index[300]['title']

    def test_regulations_keep_r_prefix(self, cache):
        records, _ = build_code_records(cache)
        reg = next(r for r in records if r['source_index'] == 411)
        assert reg['amc_code'] == 'AMCR'
        assert reg['amc_title'] == 'R21'
        assert reg['amc_chapter'] == 'R21.20'
        assert reg['amc_section'] == 'R21.20.001'
        assert reg['title'] == 'AMCR 21.20.001 - Purpose'

    def test_charter_records(self, cache):
        sections, articles = build_charter_records(cache)
        assert [a['citation'] for a in articles] == ['article:IV']
        assert articles[0]['title'] == 'Article IV - The Assembly'
        (section,) = sections
        assert section['citation'] == '4.01'
        assert section['title'] == 'Anchorage Charter 4.01 - Power'
        assert section['anc_article'] == 'IV'
        assert section['content'] == 'The assembly legislates.'


class TestRestoreFractions:
    def test_denominators_go_back_under_their_numerators(self):
        from scripts.anc_code_loader import restore_fractions
        flat = ("C = [( C0 + C1 + C2 + C3 + C4 ) * 5 ]  \u2013 1, where: "
                "\u2014 \u2014 \u2014 \u2014 \u2014 C1 C2 C3 C4 C5")
        assert restore_fractions(flat) == (
            "C = [( C0/C1 + C1/C2 + C2/C3 + C3/C4 + C4/C5 ) * 5 ]  \u2013 1, where:")

    def test_text_is_unchanged_when_the_counts_disagree(self):
        from scripts.anc_code_loader import restore_fractions
        flat = "X = ( A + B + C ), where: \u2014 \u2014 D E"
        assert restore_fractions(flat) == flat

    def test_ordinary_text_is_unchanged(self):
        from scripts.anc_code_loader import restore_fractions
        text = "The fee ( base + surcharge ) is due on filing \u2014 see subsection B."
        assert restore_fractions(text) == text
