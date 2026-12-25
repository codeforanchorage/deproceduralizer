/**
 * Display label for a statute's citation. Some grouping rows store an internal
 * key as their citation (Alaska titles are "title:29", Anchorage Charter
 * articles "article:IV"); show the title's lead ("Title 29", "Article IV") for
 * those instead.
 */
export function statuteCitationLabel(statute: { citation: string; title: string | null }): string {
  if (!statute.citation.includes(':') || !statute.title) return statute.citation;
  return statute.title.split(' - ')[0];
}
