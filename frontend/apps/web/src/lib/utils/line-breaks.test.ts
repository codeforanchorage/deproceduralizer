import { describe, it, expect } from 'vitest';
import { isHardWrapped, normalizeLineBreaks } from './line-breaks';

// NY statute text as its source publishes it: wrapped near column 70, with
// sub-sections on lines that start with spaces.
const HARD_WRAPPED = [
  '  § 2803. Commissioner and council; powers and duties. 1. (a) The',
  'commissioner shall have the power to inquire into the operation of',
  'hospitals and to conduct periodic inspections of facilities with respect',
  'to the fitness and adequacy of the premises, equipment, personnel, rules',
  'and by-laws, standards of medical care, hospital service, including',
  'health-related service, system of accounts, records, and the adequacy of',
  'financial resources and sources of future revenues.',
  '  (b) The commissioner shall also have the power to conduct periodic',
  'inspections of facilities with respect to compliance with this article.',
].join('\n');

// Alaska and Anchorage text: one line per paragraph, however short.
const ONE_LINE_PER_PARAGRAPH = [
  '(a) The mayor shall appoint all heads of municipal departments and the chief medical officer of the municipality, subject to confirmation by the assembly.',
  '(b) A candidate for the office of assembly member:',
  '  (1) Shall be a qualified voter of Anchorage; and',
  '  (2) Shall be a resident of the district for at least one year.',
  '',
  'Notes',
  'History: AO No. 2006-154, prop. 10, 4-17-2007',
].join('\n');

const SHORT_LIST = [
  'In this chapter,',
  '(1) "board" means the Board of Pharmacy;',
  '(2) "department" means the department of commerce;',
  '(3) "drug" means an article recognized as a drug;',
  '(4) "pharmacist" means a person licensed here.',
].join('\n');

describe('isHardWrapped', () => {
  it('recognizes text wrapped at a fixed column', () => {
    expect(isHardWrapped(HARD_WRAPPED)).toBe(true);
  });

  it('rejects text with long one-line paragraphs', () => {
    expect(isHardWrapped(ONE_LINE_PER_PARAGRAPH)).toBe(false);
  });

  it('rejects a list of short lines', () => {
    expect(isHardWrapped(SHORT_LIST)).toBe(false);
  });

  it('rejects a single line', () => {
    expect(isHardWrapped('No content available')).toBe(false);
  });
});

describe('normalizeLineBreaks', () => {
  it('rejoins hard-wrapped lines and keeps sub-section breaks', () => {
    const result = normalizeLineBreaks(HARD_WRAPPED);
    expect(result.split('\n')).toHaveLength(2);
    expect(result).toContain('rules and by-laws, standards of medical care');
    expect(result).toContain('\n (b) The commissioner shall also');
  });

  it('keeps the line breaks and indentation of one-line-per-paragraph text', () => {
    expect(normalizeLineBreaks(ONE_LINE_PER_PARAGRAPH)).toBe(ONE_LINE_PER_PARAGRAPH);
    expect(normalizeLineBreaks(SHORT_LIST)).toBe(SHORT_LIST);
  });

  it('turns literal escaped newlines into line breaks', () => {
    expect(normalizeLineBreaks('(a) First.\\n(b) Second.')).toBe('(a) First.\n(b) Second.');
  });

  it('drops trailing spaces and extra blank lines', () => {
    expect(normalizeLineBreaks('First.  \n\n\n\nSecond.\r\n')).toBe('First.\n\nSecond.');
  });
});
