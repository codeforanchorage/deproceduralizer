import { describe, expect, it } from 'vitest';
import { resolveDefaultJurisdiction } from './state';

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
});
