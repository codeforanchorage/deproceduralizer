-- Add the Municipality of Anchorage (ANC) as a jurisdiction.
--   Regulations: Anchorage Municipal Code (AMC), cited "AMC 21.05.010", and the
--                Anchorage Municipal Code of Regulations (AMCR), cited "AMCR 21.20.001".
--                Both go in regulatory_documents, so the barrier analysis covers them.
--   Statutes:    Anchorage Municipal Charter, cited "Anchorage Charter 4.01".
-- 'ANC' fits the existing varchar(3) jurisdiction columns, so no widening is needed.

-- Step 1: AMC/AMCR hierarchy columns (title > chapter > [article] > section).
-- amc_code is 'AMC' or 'AMCR'. AMCR keeps eCode360's R prefix in amc_title
-- ('R21'), amc_chapter ('R21.20') and amc_section ('R21.20.001') so that its
-- titles never collide with AMC titles of the same number; the citation drops it.
ALTER TABLE regulatory_documents
    ADD COLUMN IF NOT EXISTS amc_code varchar(10),
    ADD COLUMN IF NOT EXISTS amc_title varchar(20),
    ADD COLUMN IF NOT EXISTS amc_title_name text,
    ADD COLUMN IF NOT EXISTS amc_chapter varchar(20),
    ADD COLUMN IF NOT EXISTS amc_chapter_name text,
    ADD COLUMN IF NOT EXISTS amc_article varchar(20),
    ADD COLUMN IF NOT EXISTS amc_article_name text,
    ADD COLUMN IF NOT EXISTS amc_section varchar(50),
    ADD COLUMN IF NOT EXISTS amc_section_name text;

-- Step 2: Anchorage Charter columns (article > section)
ALTER TABLE statutes
    ADD COLUMN IF NOT EXISTS anc_article varchar(10),
    ADD COLUMN IF NOT EXISTS anc_article_name text,
    ADD COLUMN IF NOT EXISTS anc_section varchar(20),
    ADD COLUMN IF NOT EXISTS anc_section_name text;

-- Step 3: Indexes
CREATE INDEX IF NOT EXISTS idx_rd_amc_title ON regulatory_documents(amc_title) WHERE jurisdiction = 'ANC';
CREATE INDEX IF NOT EXISTS idx_statutes_anc_article ON statutes(anc_article) WHERE anc_article IS NOT NULL;

-- Step 4: Allow 'ANC' in every jurisdiction CHECK constraint
ALTER TABLE agencies DROP CONSTRAINT IF EXISTS chk_agencies_jurisdiction;
ALTER TABLE agencies ADD CONSTRAINT chk_agencies_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE bookmarks DROP CONSTRAINT IF EXISTS chk_bookmarks_jurisdiction;
ALTER TABLE bookmarks ADD CONSTRAINT chk_bookmarks_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE compliance_issue_analyses DROP CONSTRAINT IF EXISTS chk_cia_jurisdiction;
ALTER TABLE compliance_issue_analyses ADD CONSTRAINT chk_cia_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE compliance_issues DROP CONSTRAINT IF EXISTS chk_ci_jurisdiction;
ALTER TABLE compliance_issues ADD CONSTRAINT chk_ci_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_cr_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_cr_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_crossref_source_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_crossref_source_jurisdiction
    CHECK (source_jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_crossref_target_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_crossref_target_jurisdiction
    CHECK (target_jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE regulatory_documents DROP CONSTRAINT IF EXISTS chk_rd_jurisdiction;
ALTER TABLE regulatory_documents ADD CONSTRAINT chk_rd_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE document_notes DROP CONSTRAINT IF EXISTS chk_document_notes_jurisdiction;
ALTER TABLE document_notes ADD CONSTRAINT chk_document_notes_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE fines_fees_penalties DROP CONSTRAINT IF EXISTS chk_fines_jurisdiction;
ALTER TABLE fines_fees_penalties ADD CONSTRAINT chk_fines_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE guidance_documents DROP CONSTRAINT IF EXISTS chk_gd_jurisdiction;
ALTER TABLE guidance_documents ADD CONSTRAINT chk_gd_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE incorporations_by_reference DROP CONSTRAINT IF EXISTS chk_ibr_jurisdiction;
ALTER TABLE incorporations_by_reference ADD CONSTRAINT chk_ibr_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE barrier_analyses DROP CONSTRAINT IF EXISTS chk_barrier_jurisdiction;
ALTER TABLE barrier_analyses ADD CONSTRAINT chk_barrier_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));

ALTER TABLE statutes DROP CONSTRAINT IF EXISTS chk_statutes_jurisdiction;
ALTER TABLE statutes ADD CONSTRAINT chk_statutes_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK', 'ANC'));
