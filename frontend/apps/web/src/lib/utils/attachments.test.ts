import { describe, expect, it } from 'vitest';
import { extractAttachments } from './attachments';

describe('extractAttachments', () => {
  it('reads attachment lines from the notes', () => {
    const content = [
      'A. Table of allowed uses.',
      '',
      'Notes',
      'History: AO No. 2026-79, 6-23-2026',
      'Attachment: Table 21.05-1 Table of Allowed Uses (https://live.ecode360.com/attachment/343009/AN6998-021a%20Table.pdf)',
      'Attachment: Table 21.05-3 (Accessory) (https://live.ecode360.com/attachment/343009/b.pdf)',
    ].join('\n');
    expect(extractAttachments(content)).toEqual([
      { name: 'Table 21.05-1 Table of Allowed Uses', url: 'https://live.ecode360.com/attachment/343009/AN6998-021a%20Table.pdf' },
      { name: 'Table 21.05-3 (Accessory)', url: 'https://live.ecode360.com/attachment/343009/b.pdf' },
    ]);
  });

  it('ignores other hosts and text without attachments', () => {
    expect(extractAttachments('Attachment: X (https://example.com/x.pdf)')).toEqual([]);
    expect(extractAttachments('No notes here.')).toEqual([]);
    expect(extractAttachments(null)).toEqual([]);
  });
});
