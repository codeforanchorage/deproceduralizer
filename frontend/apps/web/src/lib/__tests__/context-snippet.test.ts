import { describe, it, expect } from 'vitest';
import { formatAuthorityContext, formatContextSnippet } from '../context-snippet';

describe('formatContextSnippet', () => {
  it('drops the partial words at both cuts and marks them', () => {
    expect(formatContextSnippet('ard or other body shall determine policy under AS 47.32 and this chap')).toBe(
      '… or other body shall determine policy under AS 47.32 and this …'
    );
  });

  it('keeps a window that ends at a sentence end', () => {
    expect(formatContextSnippet(' the fee is $25.')).toBe('the fee is $25.');
  });

  it('collapses line breaks', () => {
    expect(formatContextSnippet(' one\n\n  two ')).toBe('one two');
  });

  it('returns a single unbroken word unchanged', () => {
    expect(formatContextSnippet('word')).toBe('word');
  });
});

describe('formatAuthorityContext', () => {
  it('shows only the Authority note when the window holds it', () => {
    expect(
      formatAuthorityContext(
        'the responsibility of the administrator.\n\nNotes\nEff. 1/1/96, Register 136\nAuthority: AS 44.29.020 AS 47.32.030'
      )
    ).toBe('Authority: AS 44.29.020 AS 47.32.030');
  });

  it('falls back to the trimmed window', () => {
    expect(formatAuthorityContext('nder Social Services Law section 20 the departm')).toBe(
      '… Social Services Law section 20 the …'
    );
  });
});
