/**
 * A stored context window around a citation is cut at a fixed number of
 * characters, so it usually starts and ends mid-word. Trim it to whole words,
 * collapse the whitespace and mark the cuts with an ellipsis.
 */
export function formatContextSnippet(context: string): string {
  if (!/\s/.test(context.trim())) return context.trim();
  const startsMidWord = /^\S/.test(context);
  const endsMidWord = /\S$/.test(context);
  let text = context;
  if (startsMidWord) text = text.replace(/^\S*\s+/, '');
  if (endsMidWord && !/[.;:)]$/.test(context)) text = text.replace(/\s+\S*$/, '');
  text = text.replace(/\s+/g, ' ').trim();
  if (!text) return context.replace(/\s+/g, ' ').trim();
  const lead = startsMidWord ? '… ' : '';
  const tail = endsMidWord && !/[.;:)]$/.test(context) ? ' …' : '';
  return `${lead}${text}${tail}`;
}

/**
 * For an enabling-authority link the useful part of the window is the section's
 * Authority note ("Authority: AS 44.29.020 AS 47.32.030"); show that alone when
 * the window holds it.
 */
export function formatAuthorityContext(context: string): string {
  const note = context.match(/Authority:[^\n]*(?:\n[^\n]+)*$/);
  return note ? note[0].replace(/\s+/g, ' ').trim() : formatContextSnippet(context);
}
