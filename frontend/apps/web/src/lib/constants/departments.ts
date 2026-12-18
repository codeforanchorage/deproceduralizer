/**
 * NYCRR Title Number → Department Name mapping.
 * Source: NY Secretary of State's official NYCRR title list.
 * Falls back to "Title N" if unknown.
 */
export const NYCRR_TITLE_DEPARTMENTS: Record<number, string> = {
  1: 'Dept. of Agriculture and Markets',
  2: 'Dept. of Audit and Control',
  3: 'Banking Dept.',
  4: 'Dept. of Civil Service',
  5: 'Dept. of Correctional Services',
  6: 'Dept. of Economic Development',
  7: 'Dept. of Education',
  8: 'Education Dept. (Professions)',
  9: 'Executive Dept.',
  10: 'Dept. of Financial Services',
  11: 'Dept. of Health',
  12: 'Dept. of Labor',
  13: 'Dept. of Law',
  14: 'Dept. of Mental Hygiene',
  15: 'Dept. of Motor Vehicles',
  16: 'Dept. of Public Service',
  17: 'Dept. of Social Services',
  18: 'Dept. of State',
  19: 'Dept. of Taxation and Finance',
  20: 'Dept. of Transportation',
  21: 'Miscellaneous',
  22: 'Uniform Rules of Court',
  23: 'Division of Homeland Security and Emergency Services',
};

/**
 * NJAC Title Number → Department Name mapping.
 * Source: NJ Office of Administrative Law.
 * Falls back to "Title N" if unknown.
 */
export const NJAC_TITLE_DEPARTMENTS: Record<string, string> = {
  '1': 'Governor / Legislature',
  '2': 'Dept. of Agriculture',
  '3': 'Dept. of Banking and Insurance',
  '4A': 'Dept. of Personnel',
  '5': 'Dept. of Community Affairs',
  '6': 'Dept. of Corrections',
  '6A': 'Dept. of Education',
  '7': 'Dept. of Environmental Protection',
  '8': 'Dept. of Health',
  '9': 'Dept. of Human Services',
  '9A': 'NJ Racing Commission',
  '10': 'Dept. of Human Services (Welfare)',
  '11': 'Dept. of Insurance',
  '12': 'Dept. of Labor and Workforce Development',
  '13': 'Dept. of Law and Public Safety',
  '14': 'Dept. of Children and Families',
  '14A': 'Dept. of Military and Veterans Affairs',
  '15': 'Dept. of State',
  '16': 'Dept. of Transportation',
  '17': 'Dept. of the Treasury',
  '18': 'Dept. of Taxation',
  '19': 'Other Agencies',
};

/**
 * Alaska Administrative Code Title Number → Department Name mapping.
 * Source: the AAC table of contents at akleg.gov (titles 14 and 16 are not in use).
 * Falls back to "Title N" if unknown.
 */
export const AAC_TITLE_DEPARTMENTS: Record<string, string> = {
  '1': 'General Provisions',
  '2': 'Dept. of Administration',
  '3': 'Dept. of Commerce, Community, and Economic Development',
  '4': 'Dept. of Education and Early Development',
  '5': 'Dept. of Fish and Game',
  '6': "Governor's Office",
  '7': 'Dept. of Health and Social Services',
  '8': 'Dept. of Labor and Workforce Development',
  '9': 'Dept. of Law',
  '10': 'Dept. of Military and Veterans Affairs',
  '11': 'Dept. of Natural Resources',
  '12': 'Professional Regulations',
  '13': 'Dept. of Public Safety',
  '15': 'Dept. of Revenue',
  '17': 'Dept. of Transportation and Public Facilities',
  '18': 'Dept. of Environmental Conservation',
  '19': 'Community and Regional Affairs',
  '20': 'Miscellaneous Boards and Commissions',
  '21': 'Ombudsman',
  '22': 'Dept. of Corrections',
  '23': "Office of Victims' Rights",
};

/**
 * Anchorage Municipal Code (AMC) and Code of Regulations (AMCR, "R" titles)
 * title → subject. Anchorage titles are organized by subject, not department.
 * Source: the eCode360 outline of the Anchorage code (2026-12-17).
 */
export const AMC_TITLE_SUBJECTS: Record<string, string> = {
  '1': 'General Provisions',
  '2': 'Legislative Branch',
  '3': 'Administration',
  '4': 'Boards and Commissions',
  '5': 'Equal Rights',
  '6': 'Finance',
  '7': 'Purchasing',
  '8': 'Penal Code',
  '9': 'Vehicles and Traffic',
  '10': 'Business Licenses and Regulations',
  '11': 'Transportation',
  '12': 'Taxation',
  '14': 'Administrative Enforcement',
  '15': 'Environmental Protection',
  '16': 'Health',
  '17': 'Animals',
  '19': 'Special Assessments',
  '21': 'Land Use Planning',
  '23': 'Building Codes',
  '24': 'Streets and Rights-of-Way',
  '25': 'Public Lands',
  '26': 'Utilities',
  '27': 'Service Areas',
  '28': 'Elections',
  '29': 'Schools',
  'R2': 'Legislative Branch (Regulations)',
  'R3': 'Administration (Regulations)',
  'R4': 'Boards and Commissions (Regulations)',
  'R6': 'Finance (Regulations)',
  'R9': 'Vehicles and Traffic (Regulations)',
  'R10': 'Business Licenses (Regulations)',
  'R11': 'Transportation (Regulations)',
  'R14': 'Penalties (Regulations)',
  'R15': 'Environmental Protection (Regulations)',
  'R16': 'Health (Regulations)',
  'R21': 'Planning and Zoning (Regulations)',
  'R23': 'Building Safety (Regulations)',
  'R24': 'Streets and Rights-of-Way (Regulations)',
  'R25': 'Public Grounds (Regulations)',
};

export function getDepartmentName(
  nycrrTitle: number | null,
  njacTitle: string | null,
  aacTitle: string | null = null,
  amcTitle: string | null = null
): string {
  if (nycrrTitle !== null) {
    return NYCRR_TITLE_DEPARTMENTS[nycrrTitle] ?? `Title ${nycrrTitle}`;
  }
  if (njacTitle !== null) {
    return NJAC_TITLE_DEPARTMENTS[njacTitle] ?? `Title ${njacTitle}`;
  }
  if (aacTitle !== null) {
    return AAC_TITLE_DEPARTMENTS[aacTitle] ?? `Title ${aacTitle}`;
  }
  if (amcTitle !== null) {
    return AMC_TITLE_SUBJECTS[amcTitle] ?? `Title ${amcTitle}`;
  }
  return '';
}
