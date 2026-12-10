/**
 * Format an Alaska Administrative Code (AAC) citation.
 *
 * `aacSection` already carries the chapter ("46.021" = chapter 46, section 021),
 * so the citation is title + "AAC" + section.
 * Example output: "7 AAC 46.021", or "7 AAC" for a title-level document.
 */
export function formatAacCitation(
  aacTitle: string | null,
  aacSection: string | null
): string | null {
  if (!aacTitle) return null;

  return aacSection ? `${aacTitle} AAC ${aacSection}` : `${aacTitle} AAC`;
}
