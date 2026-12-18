/**
 * Attachments named in a document's Notes block.
 *
 * The Anchorage loader writes one line per PDF that eCode360 attaches to a
 * title: "Attachment: <name> (<url>)". Only eCode360 links are returned.
 */
export interface DocumentAttachment {
  name: string;
  url: string;
}

const ATTACHMENT_LINE = /^Attachment: (.+) \((https:\/\/(?:live\.)?ecode360\.com\/\S+)\)$/gm;

export function extractAttachments(content: string | null | undefined): DocumentAttachment[] {
  if (!content) return [];
  return Array.from(content.matchAll(ATTACHMENT_LINE), (match) => ({
    name: match[1],
    url: match[2],
  }));
}
