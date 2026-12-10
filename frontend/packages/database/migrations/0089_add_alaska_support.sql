-- Add Alaska (AK) as a jurisdiction.
--   Regulations: Alaska Administrative Code (AAC), cited "7 AAC 46.021"
--   Statutes:    Alaska Statutes (AS), cited "AS 47.25.975"
-- 'AK' fits the existing varchar(3) jurisdiction columns, so no widening is needed.

-- Step 1: AAC hierarchy columns (title > part > chapter > article > section;
-- part and article are optional levels). aac_section holds "46.021" (chapter.section).
ALTER TABLE regulatory_documents
    ADD COLUMN IF NOT EXISTS aac_title varchar(20),
    ADD COLUMN IF NOT EXISTS aac_title_name text,
    ADD COLUMN IF NOT EXISTS aac_part varchar(20),
    ADD COLUMN IF NOT EXISTS aac_part_name text,
    ADD COLUMN IF NOT EXISTS aac_chapter varchar(20),
    ADD COLUMN IF NOT EXISTS aac_chapter_name text,
    ADD COLUMN IF NOT EXISTS aac_article varchar(20),
    ADD COLUMN IF NOT EXISTS aac_article_name text,
    ADD COLUMN IF NOT EXISTS aac_section varchar(50),
    ADD COLUMN IF NOT EXISTS aac_section_name text;

-- Step 2: Alaska Statutes columns (title.chapter.section)
ALTER TABLE statutes
    ADD COLUMN IF NOT EXISTS aks_title varchar(10),
    ADD COLUMN IF NOT EXISTS aks_title_name text,
    ADD COLUMN IF NOT EXISTS aks_chapter varchar(20),
    ADD COLUMN IF NOT EXISTS aks_chapter_name text,
    ADD COLUMN IF NOT EXISTS aks_section varchar(30),
    ADD COLUMN IF NOT EXISTS aks_section_name text;

-- Step 3: Indexes
CREATE INDEX IF NOT EXISTS idx_rd_aac_title ON regulatory_documents(aac_title) WHERE jurisdiction = 'AK';
CREATE INDEX IF NOT EXISTS idx_statutes_aks_title ON statutes(aks_title) WHERE aks_title IS NOT NULL;

-- Step 4: Allow 'AK' in every jurisdiction CHECK constraint
ALTER TABLE agencies DROP CONSTRAINT IF EXISTS chk_agencies_jurisdiction;
ALTER TABLE agencies ADD CONSTRAINT chk_agencies_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE bookmarks DROP CONSTRAINT IF EXISTS chk_bookmarks_jurisdiction;
ALTER TABLE bookmarks ADD CONSTRAINT chk_bookmarks_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE compliance_issue_analyses DROP CONSTRAINT IF EXISTS chk_cia_jurisdiction;
ALTER TABLE compliance_issue_analyses ADD CONSTRAINT chk_cia_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE compliance_issues DROP CONSTRAINT IF EXISTS chk_ci_jurisdiction;
ALTER TABLE compliance_issues ADD CONSTRAINT chk_ci_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_cr_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_cr_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_crossref_source_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_crossref_source_jurisdiction
    CHECK (source_jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE cross_references DROP CONSTRAINT IF EXISTS chk_crossref_target_jurisdiction;
ALTER TABLE cross_references ADD CONSTRAINT chk_crossref_target_jurisdiction
    CHECK (target_jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE regulatory_documents DROP CONSTRAINT IF EXISTS chk_rd_jurisdiction;
ALTER TABLE regulatory_documents ADD CONSTRAINT chk_rd_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE document_notes DROP CONSTRAINT IF EXISTS chk_document_notes_jurisdiction;
ALTER TABLE document_notes ADD CONSTRAINT chk_document_notes_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE fines_fees_penalties DROP CONSTRAINT IF EXISTS chk_fines_jurisdiction;
ALTER TABLE fines_fees_penalties ADD CONSTRAINT chk_fines_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE guidance_documents DROP CONSTRAINT IF EXISTS chk_gd_jurisdiction;
ALTER TABLE guidance_documents ADD CONSTRAINT chk_gd_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE incorporations_by_reference DROP CONSTRAINT IF EXISTS chk_ibr_jurisdiction;
ALTER TABLE incorporations_by_reference ADD CONSTRAINT chk_ibr_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE barrier_analyses DROP CONSTRAINT IF EXISTS chk_barrier_jurisdiction;
ALTER TABLE barrier_analyses ADD CONSTRAINT chk_barrier_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));

ALTER TABLE statutes DROP CONSTRAINT IF EXISTS chk_statutes_jurisdiction;
ALTER TABLE statutes ADD CONSTRAINT chk_statutes_jurisdiction
    CHECK (jurisdiction IN ('NY', 'NJ', 'NYC', 'AK'));
