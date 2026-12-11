/**
 * The statute review of a barrier finding, as backend/scripts/statute_review
 * records it in the finding's tags: `statute_review:<verdict>` and
 * `original_severity:<n>`. It is a check by an AI agent or a snapshot lookup,
 * not a human review, so it is shown beside the human review status.
 */
export type StatuteReviewVerdict = 'upheld' | 'overstated' | 'not_supported';

export const STATUTE_REVIEW_LABELS: Record<StatuteReviewVerdict, string> = {
  upheld: 'Statute check: upheld',
  overstated: 'Statute check: overstated',
  not_supported: 'Statute check: not supported',
};

const VERDICTS: StatuteReviewVerdict[] = ['upheld', 'overstated', 'not_supported'];

export interface StatuteReview {
  verdict: StatuteReviewVerdict;
  /** Severity before the review changed it; null when the tag is absent. */
  originalSeverity: number | null;
}

export function getStatuteReview(tags: string[] | null | undefined): StatuteReview | null {
  if (!tags) return null;
  const verdict = VERDICTS.find((v) => tags.includes(`statute_review:${v}`));
  if (!verdict) return null;
  const original = tags.find((tag) => tag.startsWith('original_severity:'));
  const severity = original ? Number(original.slice('original_severity:'.length)) : NaN;
  return { verdict, originalSeverity: Number.isInteger(severity) ? severity : null };
}
