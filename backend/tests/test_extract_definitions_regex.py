"""Unit tests for scripts/extract_definitions_regex.py (no database)."""

from scripts.extract_definitions_regex import body_of, extract_definitions

AAC_SECTION = '''In this chapter, unless the context requires otherwise,
(1) "administrator" means an employee appointed by the governing body;
(2) "ambulatory surgical center" or "ambulatory surgical facility" means a facility described in AS 47.32.900 and 7 AAC 12.350;
(3) "approved laboratory" means a laboratory that is
(A) certified by the
(i) federal government; or
(ii) College of American Pathologists; or
(B) licensed by the state;
(4) repealed 1/1/2000;
(5) "navigable water" has the same meaning as in AS 38.05.365(22);
(6) "CMS" means the Centers for Medicare and Medicaid Services.

Notes
Eff. 12/5/84, Register 92
Authority: AS 08.01.050'''


def by_term(definitions):
    return {definition.term: definition for definition in definitions}


def test_body_stops_at_notes():
    body = body_of(AAC_SECTION)
    assert any(line.startswith('(6)') for line in body)
    assert not any('Authority' in line or line == 'Notes' for line in body)


def test_numbered_aac_definitions():
    found = by_term(extract_definitions(AAC_SECTION, '7 AAC 12.990 - Definitions', 'AK'))
    assert set(found) == {'administrator', 'ambulatory surgical center', 'ambulatory surgical facility',
                          'approved laboratory', 'navigable water', 'CMS'}
    assert found['administrator'].text == '(1) "administrator" means an employee appointed by the governing body;'
    assert found['administrator'].source_location == '(1)'
    assert found['administrator'].scope == 'In this chapter, unless the context requires otherwise,'
    assert found['administrator'].scope_level == 'chapter'


def test_sub_items_stay_with_their_definition():
    found = by_term(extract_definitions(AAC_SECTION, 'Definitions', 'AK'))
    assert found['approved laboratory'].text.endswith('(B) licensed by the state;')
    assert '(4)' not in found['approved laboratory'].text


def test_two_terms_share_one_definition():
    found = by_term(extract_definitions(AAC_SECTION, 'Definitions', 'AK'))
    assert found['ambulatory surgical center'].text == found['ambulatory surgical facility'].text


def test_definition_by_reference_and_abbreviation():
    found = by_term(extract_definitions(AAC_SECTION, 'Definitions', 'AK'))
    pointer = found['navigable water']
    assert pointer.is_cross_reference and pointer.reference_completeness == 'pure_pointer'
    assert pointer.reference_target == 'other'
    assert not found['administrator'].is_cross_reference
    assert found['CMS'].definition_type == 'abbreviation'
    assert found['administrator'].definition_type == 'formal'


def test_amc_subsection_definitions():
    content = '''A. It shall be unlawful to conduct a public concert without a license.
C. As used in sections 10.45.010 through 10.45.025, the following terms shall have the meaning given in this subsection:
  "Person" means individual natural persons, partnerships or corporations.
  "Premises" means all lands, structures and places,
    as well as all equipment connected therewith.
D. A separate license is required.'''
    found = by_term(extract_definitions(content, 'AMC 10.45.010 - Public concerts', 'ANC'))
    assert set(found) == {'Person', 'Premises'}
    assert found['Premises'].text.endswith('as well as all equipment connected therewith.')
    assert found['Person'].scope.startswith('As used in sections 10.45.010')
    assert found['Person'].scope_level == 'section'


def test_title_21_form_with_the_stop_inside_the_quotes():
    content = '''"Abutting." Touching or bordering.
"Abutting lots." Two lots abut when they share a common lot line.'''
    found = by_term(extract_definitions(content, 'AMC 21.15.040 - Definitions', 'ANC'))
    assert set(found) == {'Abutting', 'Abutting lots'}
    assert found['Abutting lots'].text == '"Abutting lots." Two lots abut when they share a common lot line.'


def test_one_definition_inside_a_sentence():
    content = '''4. Solicits or accepts money or other valuable thing in exchange for signing a petition; in this paragraph, "other valuable thing" has the meaning given in AS 15.56.030(d).
B. In this section, the term "supervise" means reasonably monitor the use of.'''
    found = by_term(extract_definitions(content, 'AMC 28.200.140 - Prohibited acts', 'ANC'))
    assert found['other valuable thing'].scope == 'in this paragraph'
    assert found['supervise'].scope == 'In this section'
    assert found['supervise'].scope_level == 'section'


def test_unquoted_terms_only_in_definition_sections():
    content = 'Abandon means to desert an animal without care.\nOwner means a person having title.'
    assert set(by_term(extract_definitions(content, 'AMC 17.05.010 - Definitions', 'ANC'))) == {'Abandon', 'Owner'}
    assert extract_definitions(content, 'AMC 17.10.010 - Licensing', 'ANC') == []


def test_ordinary_rule_text_is_not_a_definition():
    content = '(a) A person may not operate a facility without a license.\n(b) "Approved" stamps must be affixed.'
    assert extract_definitions(content, '7 AAC 12.100 - Licensing', 'AK') == []
