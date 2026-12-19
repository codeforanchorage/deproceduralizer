import { describe, expect, it } from 'vitest';
import { resolveDefaultJurisdiction, resolveSiteJurisdictions } from './state';

describe('resolveSiteJurisdictions', () => {
  it('offers every jurisdiction when unset', () => {
    expect(resolveSiteJurisdictions(undefined)).toEqual(['ny', 'nj', 'nyc', 'ak', 'anc']);
    expect(resolveSiteJurisdictions('')).toEqual(['ny', 'nj', 'nyc', 'ak', 'anc']);
  });

  it('narrows to the listed codes, in the usual order', () => {
    expect(resolveSiteJurisdictions('anc, AK')).toEqual(['ak', 'anc']);
  });

  it('ignores unknown codes, and offers everything when none is known', () => {
    expect(resolveSiteJurisdictions('ak,tx')).toEqual(['ak']);
    expect(resolveSiteJurisdictions('tx')).toEqual(['ny', 'nj', 'nyc', 'ak', 'anc']);
  });
});

describe('resolveDefaultJurisdiction', () => {
  it('uses the configured jurisdiction', () => {
    expect(resolveDefaultJurisdiction('ak')).toBe('ak');
    expect(resolveDefaultJurisdiction('anc')).toBe('anc');
  });

  it('accepts upper case and surrounding spaces', () => {
    expect(resolveDefaultJurisdiction(' ANC ')).toBe('anc');
  });

  it('falls back to ny when unset or unknown', () => {
    expect(resolveDefaultJurisdiction(undefined)).toBe('ny');
    expect(resolveDefaultJurisdiction('')).toBe('ny');
    expect(resolveDefaultJurisdiction('tx')).toBe('ny');
  });

  it('stays within the jurisdictions the site offers', () => {
    expect(resolveDefaultJurisdiction(undefined, ['ak', 'anc'])).toBe('ak');
    expect(resolveDefaultJurisdiction('ny', ['ak', 'anc'])).toBe('ak');
    expect(resolveDefaultJurisdiction('anc', ['ak', 'anc'])).toBe('anc');
  });
});
