import { describe, it, expect } from 'vitest';
import { VALID_JURISDICTIONS } from '@/types/state';
import { parseJurisdictionFromPathname, stripJurisdictionPrefix } from './jurisdiction-path';

describe('parseJurisdictionFromPathname', () => {
  it('reads every valid jurisdiction from the first path segment', () => {
    for (const code of VALID_JURISDICTIONS) {
      expect(parseJurisdictionFromPathname(`/${code}`)).toBe(code);
      expect(parseJurisdictionFromPathname(`/${code}/browse`)).toBe(code);
    }
  });

  it('reads /nyc as New York City, not as /ny', () => {
    expect(parseJurisdictionFromPathname('/nyc/review')).toBe('nyc');
  });

  it('returns null for pages outside any jurisdiction', () => {
    expect(parseJurisdictionFromPathname('/')).toBeNull();
    expect(parseJurisdictionFromPathname('/prompts')).toBeNull();
    expect(parseJurisdictionFromPathname('/onboarding')).toBeNull();
  });

  it('only looks at the start of the path', () => {
    expect(parseJurisdictionFromPathname('/prompts/ak')).toBeNull();
  });
});

describe('stripJurisdictionPrefix', () => {
  it('removes the jurisdiction segment and keeps the rest', () => {
    expect(stripJurisdictionPrefix('/ak/browse')).toBe('/browse');
    expect(stripJurisdictionPrefix('/nyc/regulations/12')).toBe('/regulations/12');
    expect(stripJurisdictionPrefix('/nj')).toBe('');
  });

  it('leaves a path with no jurisdiction unchanged', () => {
    expect(stripJurisdictionPrefix('/prompts')).toBe('/prompts');
  });
});
