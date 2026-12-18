/**
 * Jurisdiction code. Represents a regulatory jurisdiction, not strictly a US state.
 * - 'ny': New York State (NYCRR regulations, NY Consolidated Laws statutes)
 * - 'nj': New Jersey (NJAC regulations, NJSA statutes)
 * - 'nyc': New York City (RCNY regulations, NYC Charter + Admin Code statutes)
 * - 'ak': Alaska (Alaska Administrative Code regulations, Alaska Statutes)
 * - 'anc': Municipality of Anchorage (Municipal Code and Code of Regulations; Charter as statutes)
 *
 * When adding a new jurisdiction: update this type, VALID_JURISDICTIONS, CHECK constraints
 * on all tables with a jurisdiction column, CSS variables, JURISDICTION_CONFIG, and formatStateCitation.
 */
export type JurisdictionCode = 'ny' | 'nj' | 'nyc' | 'ak' | 'anc';
export const VALID_JURISDICTIONS: JurisdictionCode[] = ['ny', 'nj', 'nyc', 'ak', 'anc'];

/**
 * Normalize a jurisdiction string for DB queries.
 * The DB stores jurisdiction codes as uppercase ('NY', 'NJ', 'NYC', 'AK', 'ANC'),
 * while the app layer uses lowercase JurisdictionCode ('ny', 'nj', 'nyc', 'ak', 'anc').
 */
export function normalizeJurisdiction(jurisdiction: string): string {
  return jurisdiction.toUpperCase();
}

/**
 * Flesch Reading Ease score ranges for readability tiers.
 * Single source of truth used by ReadabilityBadge, repository filters, and analytics queries.
 */
export const READABILITY_TIERS = {
  very_difficult: { min: -Infinity, max: 30 },
  difficult: { min: 30, max: 50 },
  fairly_difficult: { min: 50, max: 60 },
  standard: { min: 60, max: 70 },
  easy: { min: 70, max: Infinity },
} as const;

export type ReadabilityTier = keyof typeof READABILITY_TIERS;


/**
 * Format an Anchorage code citation: the Municipal Code ("AMC") or its Code of
 * Regulations ("AMCR").
 *
 * The Code of Regulations numbers its parts with an R ("R21.20.001"); the
 * citation drops it, since "AMCR" already names the code.
 * Example output: "AMC 21.05.010", "AMC 21.05" for a chapter, "AMC Title 21"
 * for a title, "AMCR 21.20.001".
 */
export function formatAmcCitation(
  amcCode: string | null | undefined,
  amcTitle: string | null | undefined,
  amcChapter: string | null | undefined,
  amcSection: string | null | undefined
): string | null {
  if (!amcTitle) return null;
  const code = amcCode || 'AMC';
  const plain = (value: string) => value.replace(/^R/, '');

  if (amcSection) return `${code} ${plain(amcSection)}`;
  if (amcChapter) return `${code} ${plain(amcChapter)}`;
  return `${code} Title ${plain(amcTitle)}`;
}
