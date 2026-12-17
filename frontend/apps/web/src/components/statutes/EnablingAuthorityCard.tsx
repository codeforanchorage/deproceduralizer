import Link from 'next/link';
import { Scale } from 'lucide-react';
import type { RegulationStatuteLinkWithStatute } from '@deproceduralizer/database';
import { formatAuthorityContext } from '@/lib/context-snippet';

interface EnablingAuthorityCardProps {
  /** Enabling authority statute links */
  links: RegulationStatuteLinkWithStatute[];
  /** State code for constructing links */
  state: string;
}

/**
 * Info-blue card displaying enabling authority statutes for a regulation.
 * Only render when links array has items.
 */
export function EnablingAuthorityCard({ links, state }: EnablingAuthorityCardProps) {
  if (links.length === 0) return null;

  // The note is usually the regulation's own Authority line, the same for every
  // link: show it once under the list rather than repeating it under each statute.
  const notes = links.map((link) => (link.context ? formatAuthorityContext(link.context) : ''));
  const sharedNote = notes.every((note) => note === notes[0]) ? notes[0] : null;

  return (
    <div className="rounded-[var(--radius-lg)] bg-[var(--color-info-bg)] border border-[var(--color-info)] border-opacity-30 p-4">
      <div className="flex items-center gap-2 mb-3">
        <Scale className="w-4 h-4 text-[var(--color-info)]" />
        <h2 className="font-semibold text-[var(--color-text)] text-sm">
          Enabling Authority
        </h2>
      </div>

      <div className="space-y-2">
        {links.map((link, i) => (
          <div key={link.linkId} className="text-sm">
            {/* The statute title carries the full citation ("AS 47.05.010 - ..."); the link's own citation may be bare */}
            {link.statute?.id ? (
              <Link
                href={`/${state}/statutes/${link.statute.id}`}
                className="text-[var(--color-link)] hover:text-[var(--color-link-hover)] font-medium"
              >
                {link.statute.title ?? link.citation}
              </Link>
            ) : (
              <span className="text-[var(--color-text)] font-medium">
                {link.citation}
              </span>
            )}
            {sharedNote === null && notes[i] && (
              <p className="text-[var(--color-text-secondary)] text-xs mt-1 italic">
                {notes[i]}
              </p>
            )}
          </div>
        ))}
      </div>
      {sharedNote && (
        <p className="text-[var(--color-text-secondary)] text-xs mt-3 italic">
          {sharedNote}
        </p>
      )}
    </div>
  );
}

export default EnablingAuthorityCard;
