import { describe, it, expect } from 'vitest';
import { getStatuteReview } from '../statute-review';

describe('getStatuteReview', () => {
  it('returns null when the finding was not checked', () => {
    expect(getStatuteReview(null)).toBeNull();
    expect(getStatuteReview(['governance'])).toBeNull();
  });

  it('reads the verdict and the severity before the check', () => {
    expect(getStatuteReview(['x', 'statute_review:overstated', 'original_severity:8'])).toEqual({
      verdict: 'overstated',
      originalSeverity: 8,
    });
  });

  it('keeps the verdict when the original severity is missing or malformed', () => {
    expect(getStatuteReview(['statute_review:upheld'])).toEqual({ verdict: 'upheld', originalSeverity: null });
    expect(getStatuteReview(['statute_review:not_supported', 'original_severity:high'])?.originalSeverity).toBeNull();
  });

  it('ignores an unknown verdict', () => {
    expect(getStatuteReview(['statute_review:maybe'])).toBeNull();
  });
});
