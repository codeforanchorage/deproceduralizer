import {
  pgTable,
  bigserial,
  integer,
  varchar,
  text,
  timestamp,
  bigint,
  boolean,
  unique
} from 'drizzle-orm/pg-core';

export const regulatoryDocuments = pgTable('regulatory_documents', {
  id: bigserial('id', { mode: 'number' }).primaryKey(),
  sourceIndex: integer('source_index'),
  type: varchar('type', { length: 50 }).notNull(),
  jurisdiction: varchar('jurisdiction', { length: 3 }),
  title: text('title').notNull(),
  url: text('url'),
  urlType: varchar('url_type', { length: 50 }),
  content: text('content').notNull(),
  createdAt: timestamp('created_at').defaultNow(),
  parentId: bigint('parent_id', { mode: 'number' }),
  hierarchyLevel: varchar('hierarchy_level', { length: 50 }),
  hierarchyPath: text('hierarchy_path'),

  // NYCRR (New York Codes, Rules and Regulations) columns
  nycrrTitle: integer('nycrr_title'),
  nycrrTitleName: text('nycrr_title_name'),
  nycrrSubtitle: varchar('nycrr_subtitle', { length: 50 }),
  nycrrSubtitleName: text('nycrr_subtitle_name'),
  nycrrChapter: varchar('nycrr_chapter', { length: 50 }),
  nycrrChapterName: text('nycrr_chapter_name'),
  nycrrSubchapter: varchar('nycrr_subchapter', { length: 50 }),
  nycrrSubchapterName: text('nycrr_subchapter_name'),
  nycrrArticle: varchar('nycrr_article', { length: 50 }),
  nycrrArticleName: text('nycrr_article_name'),
  nycrrPart: varchar('nycrr_part', { length: 50 }),
  nycrrPartName: text('nycrr_part_name'),
  nycrrSubpart: varchar('nycrr_subpart', { length: 50 }),
  nycrrSubpartName: text('nycrr_subpart_name'),
  nycrrSection: varchar('nycrr_section', { length: 50 }),
  nycrrSectionName: text('nycrr_section_name'),

  // NJAC (New Jersey Administrative Code) columns
  njacTitle: varchar('njac_title', { length: 50 }),
  njacTitleName: text('njac_title_name'),
  njacSubtitle: varchar('njac_subtitle', { length: 50 }),
  njacSubtitleName: text('njac_subtitle_name'),
  njacChapter: varchar('njac_chapter', { length: 50 }),
  njacChapterName: text('njac_chapter_name'),
  njacSubchapter: varchar('njac_subchapter', { length: 50 }),
  njacSubchapterName: text('njac_subchapter_name'),
  njacArticle: varchar('njac_article', { length: 50 }),
  njacArticleName: text('njac_article_name'),
  njacPart: varchar('njac_part', { length: 50 }),
  njacPartName: text('njac_part_name'),
  njacSubpart: varchar('njac_subpart', { length: 50 }),
  njacSubpartName: text('njac_subpart_name'),
  njacSection: varchar('njac_section', { length: 50 }),
  njacSectionName: text('njac_section_name'),

  // NJSA (New Jersey Statutes) columns
  njsaTitle: varchar('njsa_title', { length: 10 }),
  njsaTitleName: text('njsa_title_name'),
  njsaChapter: varchar('njsa_chapter', { length: 20 }),
  njsaSection: varchar('njsa_section', { length: 20 }),
  njsaSectionName: text('njsa_section_name'),
  njsaCitation: varchar('njsa_citation', { length: 50 }),

  // RCNY (Rules of the City of New York) columns
  rcnyTitle: varchar('rcny_title', { length: 20 }),
  rcnyTitleName: text('rcny_title_name'),
  rcnyChapter: varchar('rcny_chapter', { length: 20 }),
  rcnyChapterName: text('rcny_chapter_name'),
  rcnySection: varchar('rcny_section', { length: 50 }),
  rcnySectionName: text('rcny_section_name'),

  // AAC (Alaska Administrative Code) columns.
  // Hierarchy: title > part (optional) > chapter > article (optional) > section.
  // aacSection holds "46.021" (chapter.section); the citation is "7 AAC 46.021".
  aacTitle: varchar('aac_title', { length: 20 }),
  aacTitleName: text('aac_title_name'),
  aacPart: varchar('aac_part', { length: 20 }),
  aacPartName: text('aac_part_name'),
  aacChapter: varchar('aac_chapter', { length: 20 }),
  aacChapterName: text('aac_chapter_name'),
  aacArticle: varchar('aac_article', { length: 20 }),
  aacArticleName: text('aac_article_name'),
  aacSection: varchar('aac_section', { length: 50 }),
  aacSectionName: text('aac_section_name'),

  // Anchorage (AMC / AMCR) columns. Two codes share them, told apart by amcCode
  // ('AMC' Municipal Code, 'AMCR' Code of Regulations).
  // Hierarchy: title > chapter > article (optional) > section.
  // amcSection holds the full number, "21.05.010"; the Code of Regulations keeps
  // its R prefix in amcTitle/amcChapter/amcSection ("R21.20.001") but its
  // citation drops it ("AMCR 21.20.001").
  amcCode: varchar('amc_code', { length: 10 }),
  amcTitle: varchar('amc_title', { length: 20 }),
  amcTitleName: text('amc_title_name'),
  amcChapter: varchar('amc_chapter', { length: 20 }),
  amcChapterName: text('amc_chapter_name'),
  amcArticle: varchar('amc_article', { length: 20 }),
  amcArticleName: text('amc_article_name'),
  amcSection: varchar('amc_section', { length: 50 }),
  amcSectionName: text('amc_section_name'),

  // Display-optimized fields (populated by backend scripts)
  shortTitle: text('short_title'),
  levelIdentifier: text('level_identifier'),
  citation: text('citation'),

  scrapedFromUrl: text('scraped_from_url'),

  // Precomputed hierarchy stats (for fast browse queries)
  directChildCount: integer('direct_child_count').default(0),
  descendantCount: integer('descendant_count').default(0),
  // Precomputed compliance issue stats
  complianceIssueCount: integer('compliance_issue_count').default(0),
  descendantComplianceIssueCount: integer('descendant_compliance_issue_count').default(0),

  // Precomputed cross-reference count (outgoing refs from this document)
  crossReferenceCount: integer('cross_reference_count').default(0),

  // Regulatory status (for reserved/repealed/recodified sections)
  regulatoryStatus: varchar('regulatory_status', { length: 20 }).default('active'),
  recodifiedTo: varchar('recodified_to', { length: 100 }),

  // Analysis exclusion fields
  excludeFromAnalysis: boolean('exclude_from_analysis').default(false),
  excludedAt: timestamp('excluded_at'),
  excludedBy: varchar('excluded_by', { length: 255 }),
  excludedReason: text('excluded_reason'),

  // AI-generated summary metadata
  summary: text('summary'),
  sectionType: varchar('section_type', { length: 50 }),
  keywords: text('keywords').array().default([]),
  appliesTo: text('applies_to').array().default([]),
  hasForm: boolean('has_form').default(false),
  hasIbr: boolean('has_ibr').default(false),
}, (table) => ({
  uniqueJurisdictionSourceType: unique().on(table.jurisdiction, table.sourceIndex, table.type),
}));

export type RegulatoryDocument = typeof regulatoryDocuments.$inferSelect;
export type NewRegulatoryDocument = typeof regulatoryDocuments.$inferInsert;
