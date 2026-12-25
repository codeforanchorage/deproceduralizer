import { describe, it, expect } from 'vitest';
import { statuteCitationLabel } from './statute-label';

describe('statuteCitationLabel', () => {
  it('keeps a real citation', () => {
    expect(statuteCitationLabel({ citation: '08.80.480', title: 'AS 08.80.480 - Definitions' })).toBe('08.80.480');
  });

  it('replaces an internal key with the lead of the title', () => {
    expect(statuteCitationLabel({ citation: 'title:29', title: 'Title 29 - Municipal Government' })).toBe('Title 29');
    expect(statuteCitationLabel({ citation: 'article:IV', title: 'Article IV - The Assembly' })).toBe('Article IV');
  });

  it('falls back to the citation when there is no title', () => {
    expect(statuteCitationLabel({ citation: 'title:29', title: null })).toBe('title:29');
  });
});
