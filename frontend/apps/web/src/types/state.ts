/**
 * Jurisdiction type definitions for multi-jurisdiction regulatory document support
 */
import type { JurisdictionCode } from '@deproceduralizer/database/schema';
import { VALID_JURISDICTIONS as ALL_JURISDICTIONS } from '@deproceduralizer/database/schema';

export type { JurisdictionCode };

/**
 * Reads the jurisdictions a site offers from its environment setting, a
 * comma-separated list of codes. An unset list, or one with no known code,
 * gives every jurisdiction.
 */
export function resolveSiteJurisdictions(value: string | undefined): JurisdictionCode[] {
  const wanted = (value ?? '').split(',').map((code) => code.trim().toLowerCase());
  const chosen = ALL_JURISDICTIONS.filter((code) => wanted.includes(code));
  return chosen.length > 0 ? chosen : ALL_JURISDICTIONS;
}

/**
 * The jurisdictions this site offers: every list, selector and route uses it.
 * Each deployment can narrow it with NEXT_PUBLIC_SITE_JURISDICTIONS (read at
 * build time); the others then return "not found".
 */
export const VALID_JURISDICTIONS: JurisdictionCode[] = resolveSiteJurisdictions(
  process.env.NEXT_PUBLIC_SITE_JURISDICTIONS,
);

export interface JurisdictionConfig {
  name: string;
  abbrev: string;
  icon: string;
  accentColor: string;
  bgTint: string;
  regulationsLabel: string;
}

/**
 * Per-jurisdiction display configuration. Each entry drives theming (via CSS
 * variables `--color-state-{code}-*` in tokens.css), navigation labels, and
 * the state selector UI. When adding a jurisdiction, also add matching CSS
 * variables and update `formatStateCitation` in `lib/formatters/citations.ts`.
 */
export const JURISDICTION_CONFIG: Record<JurisdictionCode, JurisdictionConfig> = {
  ny: {
    name: 'New York',
    abbrev: 'NY',
    icon: '🗽',
    accentColor: '#1e40af', // blue-800
    bgTint: 'rgba(30, 64, 175, 0.05)',
    regulationsLabel: 'NY State Regulations',
  },
  nj: {
    name: 'New Jersey',
    abbrev: 'NJ',
    icon: '🏛️',
    accentColor: '#b45309', // amber-700
    bgTint: 'rgba(180, 83, 9, 0.05)',
    regulationsLabel: 'NJ State Regulations',
  },
  nyc: {
    name: 'New York City',
    abbrev: 'NYC',
    icon: '🏙️',
    accentColor: '#059669', // emerald-600
    bgTint: 'rgba(5, 150, 105, 0.05)',
    regulationsLabel: 'NYC Regulations (RCNY)',
  },
  ak: {
    name: 'Alaska',
    abbrev: 'AK',
    icon: '🏔️',
    accentColor: '#6d28d9', // violet-700
    bgTint: 'rgba(109, 40, 217, 0.05)',
    regulationsLabel: 'Alaska Administrative Code',
  },
  anc: {
    name: 'Anchorage',
    abbrev: 'ANC',
    icon: '🌉',
    accentColor: '#0e7490', // cyan-700
    bgTint: 'rgba(14, 116, 144, 0.05)',
    regulationsLabel: 'Anchorage Municipal Code',
  },
} as const;

/**
 * Type guard to check if a string is a valid jurisdiction code
 */
export function isValidJurisdiction(jurisdiction: string): jurisdiction is JurisdictionCode {
  return VALID_JURISDICTIONS.includes(jurisdiction as JurisdictionCode);
}

/**
 * Reads a site's default jurisdiction from its environment setting. An unset
 * or unknown value gives 'ny', the default before the setting existed, or the
 * first jurisdiction the site offers when it does not offer 'ny'.
 */
export function resolveDefaultJurisdiction(
  value: string | undefined,
  offered: JurisdictionCode[] = VALID_JURISDICTIONS,
): JurisdictionCode {
  const code = value?.trim().toLowerCase();
  return offered.find((candidate) => candidate === code)
    ?? offered.find((candidate) => candidate === 'ny')
    ?? offered[0];
}

/**
 * Default jurisdiction when none is selected. Each deployment sets its own
 * with NEXT_PUBLIC_DEFAULT_JURISDICTION (read at build time).
 */
export const DEFAULT_JURISDICTION: JurisdictionCode = resolveDefaultJurisdiction(
  process.env.NEXT_PUBLIC_DEFAULT_JURISDICTION,
);

/**
 * Get jurisdiction config with fallback to default jurisdiction
 */
export function getJurisdictionConfig(jurisdiction: string): JurisdictionConfig {
  if (isValidJurisdiction(jurisdiction)) {
    return JURISDICTION_CONFIG[jurisdiction];
  }
  return JURISDICTION_CONFIG[DEFAULT_JURISDICTION];
}

/**
 * localStorage key for persisting selected jurisdiction
 */
export const JURISDICTION_STORAGE_KEY = 'selectedState';
