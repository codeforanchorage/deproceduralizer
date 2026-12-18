import { describe, expect, it } from 'vitest';
import { formatAmcCitation } from './amc';
import { formatStateCitation } from './citations';

describe('formatAmcCitation', () => {
  it('formats sections, chapters and titles of the Municipal Code', () => {
    expect(formatAmcCitation('AMC', '21', '21.05', '21.05.010')).toBe('AMC 21.05.010');
    expect(formatAmcCitation('AMC', '21', '21.05', null)).toBe('AMC 21.05');
    expect(formatAmcCitation('AMC', '21', null, null)).toBe('AMC Title 21');
  });

  it('drops the R of the Code of Regulations', () => {
    expect(formatAmcCitation('AMCR', 'R21', 'R21.20', 'R21.20.001')).toBe('AMCR 21.20.001');
    expect(formatAmcCitation('AMCR', 'R21', null, null)).toBe('AMCR Title 21');
  });

  it('needs a title', () => {
    expect(formatAmcCitation('AMC', null, null, '21.05.010')).toBeNull();
  });

  it('is what formatStateCitation gives for Anchorage', () => {
    expect(formatStateCitation('ANC', { amcCode: 'AMC', amcTitle: '9', amcChapter: '9.28', amcSection: '9.28.019' }))
      .toBe('AMC 9.28.019');
  });
});
