import type { CrossRefMatch } from '@/hooks/useCrossRefHighlighting';

/**
 * Get the target URL for a cross-reference link.
 * Returns null if neither target is set (unresolved ref).
 */
export function getCrossRefTargetUrl(
  state: string,
  crossRef: Pick<CrossRefMatch, 'targetDocumentId' | 'targetGuidanceId'> & { targetStatuteId?: number | null }
): string | null {
  if (crossRef.targetGuidanceId) {
    return `/${state}/guidance/${crossRef.targetGuidanceId}`;
  }
  if (crossRef.targetDocumentId) {
    return `/${state}/regulations/${crossRef.targetDocumentId}`;
  }
  if (crossRef.targetStatuteId) {
    return `/${state}/statutes/${crossRef.targetStatuteId}`;
  }
  return null;
}

/**
 * Get the link text for a cross-reference based on its target type.
 */
export function getCrossRefLinkText(
  crossRef: Pick<CrossRefMatch, 'targetGuidanceId'> & { targetStatuteId?: number | null }
): string {
  if (crossRef.targetGuidanceId) return 'View referenced guidance';
  if (crossRef.targetStatuteId) return 'View referenced statute';
  return 'View referenced document';
}
