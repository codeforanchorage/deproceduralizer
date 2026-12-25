/** Widest line a hard-wrapped source produces (NY statute text wraps near 70). */
const MAX_WRAP_WIDTH = 80;
/** Fewer wrapped-looking breaks than this is too little evidence to rejoin lines. */
const MIN_WRAP_BREAKS = 3;
/** Share of line breaks that must look like wraps before the text is rejoined. */
const MIN_WRAP_SHARE = 0.8;

/**
 * Whether the text was wrapped at a fixed column by its source, as opposed to
 * having one line per paragraph.
 *
 * A wrapped line is full: the first word of the next line would not have fit
 * on it. A line that ends a paragraph usually has room to spare. Lines that
 * start with a space are sub-sections in hard-wrapped sources and are not
 * counted either way.
 */
export function isHardWrapped(text: string): boolean {
  const lines = text.split('\n');
  const width = Math.max(...lines.map((line) => line.length));
  if (width > MAX_WRAP_WIDTH) return false;

  let breaks = 0;
  let wraps = 0;
  for (let i = 0; i < lines.length - 1; i++) {
    const line = lines[i];
    const next = lines[i + 1];
    if (!line.trim() || !next || next.startsWith(' ')) continue;
    breaks++;
    const firstWord = next.split(' ', 1)[0];
    if (line.length + 1 + firstWord.length > width) wraps++;
  }
  return wraps >= MIN_WRAP_BREAKS && wraps / breaks >= MIN_WRAP_SHARE;
}

/**
 * Prepare statute or regulation text for display in a `whitespace-pre-wrap`
 * block.
 *
 * Content may contain real newlines or literal escaped "\n". Text wrapped at a
 * fixed column (see `isHardWrapped`) is rejoined:
 * - `\n ` (newline + leading space) = structural sub-section (" 2.", " (a)"), kept
 * - `\n` followed by non-space = wrap artifact, collapsed to a space
 * - `\n\n` = paragraph break, kept
 *
 * Any other text already has one line per paragraph, so its line breaks and
 * indentation are kept as they are.
 */
export function normalizeLineBreaks(text: string): string {
  const unescaped = text.replace(/\\n/g, '\n').replace(/\r\n?/g, '\n');

  if (!isHardWrapped(unescaped)) {
    return unescaped.replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim();
  }

  return unescaped
    .split(/\n{2,}/)
    .map((paragraph) =>
      paragraph
        .replace(/\n(?! )/g, ' ')
        .replace(/ {2,}/g, ' ')
        .trim()
    )
    .join('\n\n');
}
