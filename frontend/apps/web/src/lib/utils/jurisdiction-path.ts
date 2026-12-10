import { VALID_JURISDICTIONS, type JurisdictionCode } from '@/types/state';

/**
 * Matches the jurisdiction segment at the start of a pathname ("/ny/browse", "/ak").
 * Built from VALID_JURISDICTIONS so a new jurisdiction needs no change here; longer
 * codes go first so "/nyc" is not read as "/ny".
 */
const JURISDICTION_PREFIX = new RegExp(
  `^/(${[...VALID_JURISDICTIONS].sort((a, b) => b.length - a.length).join('|')})`
);

/**
 * The jurisdiction code a pathname starts with, or null when it has none
 * (the homepage, /prompts, /onboarding).
 */
export function parseJurisdictionFromPathname(pathname: string): JurisdictionCode | null {
  const segment = pathname.match(JURISDICTION_PREFIX)?.[1];
  return VALID_JURISDICTIONS.find((code) => code === segment) ?? null;
}

/**
 * The pathname without its leading jurisdiction segment: "/ny/browse" -> "/browse".
 * Used to keep the user on the same page when they switch jurisdiction.
 */
export function stripJurisdictionPrefix(pathname: string): string {
  return pathname.replace(JURISDICTION_PREFIX, '');
}
