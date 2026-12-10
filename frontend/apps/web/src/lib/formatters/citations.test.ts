import { describe, it, expect } from 'vitest';
import { formatAacCitation } from './aac';
import { formatStateCitation } from './citations';

describe('formatAacCitation', () => {
  it('joins title and section, which already carries the chapter', () => {
    expect(formatAacCitation('7', '46.021')).toBe('7 AAC 46.021');
  });

  it('cites the title alone for a document above section level', () => {
    expect(formatAacCitation('7', null)).toBe('7 AAC');
  });

  it('returns null without a title, since a bare section number is not a citation', () => {
    expect(formatAacCitation(null, '46.021')).toBeNull();
    expect(formatAacCitation(null, null)).toBeNull();
  });
});

describe('formatStateCitation', () => {
  const fields = {
    nycrrTitle: 18,
    nycrrPart: '505',
    nycrrSection: '505.14',
    njacTitle: '7',
    njacChapter: '26',
    njacSubchapter: '1.4',
    rcnyTitle: '24',
    rcnySection: '3-01',
    aacTitle: '7',
    aacSection: '46.021',
  };

  it('picks the formatter for the jurisdiction, ignoring other jurisdictions fields', () => {
    expect(formatStateCitation('ak', fields)).toBe('7 AAC 46.021');
    expect(formatStateCitation('nyc', fields)).toBe('RCNY § 3-01');
    expect(formatStateCitation('nj', fields)).toContain('7:26');
    expect(formatStateCitation('ny', fields)).toContain('NYCRR');
  });

  it('accepts the uppercase codes stored in the database', () => {
    expect(formatStateCitation('AK', fields)).toBe('7 AAC 46.021');
  });

  it('returns null for an Alaska document with no AAC fields', () => {
    expect(formatStateCitation('ak', { nycrrTitle: 18, nycrrSection: '505.14' })).toBeNull();
  });
});
