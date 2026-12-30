# Operations Runbook

Complete guide for running the Deproceduralizer analysis pipeline on a state's regulations.

## Pipeline Overview

```
1. Scrape             →  regulatory_documents table
1b. Exclude           →  marks non-regulatory sections (exec orders, military code, data tables)
2. Regulatory Status  →  marks repealed/reserved/expired sections
3. Definitions        →  definitions table
4. Link Definitions   →  definition_document_occurrences table
5. Cross-References   →  cross_references table (internal citations between documents)
6. Summaries          →  summary, keywords, section_type on regulatory_documents
7. Compliance Scan    →  compliance_issues table (regex matches)
8. Research Pipeline  →  compliance_issue_analyses table (LLM Tier 1-3)
8b. Statute Review    →  Tier 3 columns on compliance_issue_analyses (agents check burdensome findings against statutes; Alaska)
9. IBR Scan           →  incorporations_by_reference table
9b. Fines Scan        →  fines_fees_penalties table (LLM structured extraction)
10. Barrier Pipeline    →  barrier_analyses + barrier_issues tables (LLM single-pass)
11. Refresh Stats     →  precomputed counts on regulatory_documents

Separate pipeline:
12. Guidance Import   →  guidance_documents table (from nys-documents repo)
```

**Step dependencies:**
- Steps 1-4 are sequential prerequisites
- Step 5 (cross-references) can run anytime after Step 1 (only needs scraped documents)
- Steps 6 and 7 can run in parallel (no dependency on each other)
- **Step 8 depends on Steps 5 and 6** — the research pipeline uses document summaries and cross-reference summaries as LLM context
- Steps 9-9b are independent of 8 and can run anytime after Step 1
- **Step 10 depends on Steps 5 and 6** — Barrier uses summaries, cross-refs, and definitions as rich LLM context
- Step 11 should run last (after any step that changes counts)

## Full State Analysis (e.g., NY)

Replace `NY`/`ny` with `NJ`/`nj` for New Jersey, `NYC`/`nyc` for New York City, `AK`/`ak` for Alaska, or `ANC`/`anc` for the Municipality of Anchorage. All commands run from the project root unless noted.

### Step 1: Scrape Regulations

```bash
python backend/scripts/ny_regulations_scraper.py
```

- Scrapes NYCRR from Cornell Law's Legal Information Institute
- Creates JSON cache in `data/scraped_data/`
- Automatically runs `migrate_regulations_to_db()` + `refresh_all_stats()`
- Progress tracked in `progress.json`, `failed_urls.json`, `scraped_from_urls.json`
- Use `--fresh` to clear progress and start over

For Alaska (Alaska Administrative Code, also from Cornell LII):
```bash
python backend/scripts/ak_regulations_scraper.py           # full scrape → DB
python backend/scripts/ak_regulations_scraper.py --test    # first 100 pages only
```

- Cache in `data/ak_scraped_data/`; hierarchy is title → part → chapter → article → section
- After migration it also fills `citation` (`7 AAC 46.021`), `level_identifier` and `short_title`
- LII publishes two pages for a section whose amendment has a delayed effective date (`[Effective until 7/1/2025]` and `[Effective 7/1/2025]`, same citation). After migration the loader sets `exclude_from_analysis` on the version not in force today (`excluded_by = 'ak_regulations_scraper'`); rerunning it restores a version that has since taken effect
- Each section's content ends with a `Notes` block holding its history line and `Authority: AS ...` list; a repealed section is the notes alone
- Requires migration `0089_add_alaska_support.sql`
- Statute mandate checks do not run for AK (they are NY only)

A capped run (`--test`, `--small`, `--max-pages`) skips the stale-document cleanup, so it never deletes documents outside the pages it fetched.

For Alaska Statutes (run after the AK regulations scrape so links can be made):
```bash
python backend/scripts/ak_statutes.py --snapshot /path/to/law.sqlite   # snapshot → JSON → DB → links
python backend/scripts/ak_statutes.py --parse-only                     # snapshot → data/ak_statutes_complete.json only
python backend/scripts/ak_statutes.py --links-only                     # redo regulation → statute links (also removes unreviewed links whose citation is no longer in the text)
python backend/scripts/ak_statutes.py --find 47.25.975                 # look up one statute in the JSON
```

- **Nothing is downloaded.** akleg.gov, the only free publisher of the Alaska Statutes, answers automated clients with a Cloudflare challenge, so the loader reads a local snapshot instead: the `law.sqlite` file built by the Code for Anchorage `alaska-leg-mcp` project (tables `sections` and `chapters`, `kind = 'statutes'`). It is opened read-only.
- Snapshot location, in order: `--snapshot`, `$AK_LAW_SNAPSHOT`, `data/ak_law/law.sqlite`
- Loads sections into `statutes` (`jurisdiction = 'AK'`, citation `47.25.975`), creates title (`title:47`) and chapter (`47.25`) containers, sets `parent_id`
- Repealed, renumbered and not-published sections are loaded too, with a bracketed marker as content when the snapshot has no text
- Links: scans AK regulation sections for `AS` citations and upserts `regulation_statute_links`. Citations in a section's `Authority:` note become `enabling_authority`; a missing section in a known chapter is `obsolete`; reviewed links are never overwritten
- Upserts throughout, so re-running after a snapshot refresh updates rows in place
- Other flags: `--skip-parse`, `--skip-db`, `--hierarchy-only`

To refresh stale Alaska regulation text from the same snapshot (run after the AK scrape):
```bash
python backend/scripts/ak_regulations_refresh.py                             # dry run: report only
python backend/scripts/ak_regulations_refresh.py --execute --reset-analysis  # update text, clear what was derived from it
python backend/scripts/ak_regulations_refresh.py --add-missing               # dry run: list sections Cornell lacks
python backend/scripts/ak_regulations_refresh.py --add-missing --execute     # add them
python backend/scripts/ak_regulations_refresh.py --citation "7 AAC 50.825" --execute  # replace a section whose Cornell text is wrong
```

- **Why:** Cornell LII updates quarterly and lags akleg.gov, so findings were being made on wording that had since been amended. The snapshot is current to the latest monthly Register.
- **Not a wholesale swap.** Each source has flaws (Cornell: stale sections and typos; snapshot: some dropped tables and word spacing). A section is replaced only when the snapshot's Register number is higher than the latest Register in the section's `Notes`, the wording differs, the snapshot marks it active, and no table would be lost. The dry run reports how many sections fell out at each test. In December 2026 this refreshed 378 of 25,603 sections.
- `--reset-analysis` clears each refreshed section's summary and deletes its compliance matches and analyses. Then re-run, in order: summarization (Step 6), cross-references (Step 5), `ak_statutes.py --links-only`, the regex scan (Step 7), and the research pipeline (Step 8, costs money: ask first)
- Writes the list of refreshed sections to `data/ak_regulations_refresh.json`
- `--citation` replaces the named sections even when the snapshot is not at a newer Register, for sections whose Cornell text is wrong at the same Register (garbled words, unfilled `{effective date}` placeholders, old text left in). The other tests still apply. `--citation-file PATH` reads the list from a file, one citation per line. In December 2026 the barrier review found 47 such sections and 46 were replaced. A comparison of all 17,013 active sections with the snapshot then found 2,772 that differ in wording; 2,030 were replaced. The rest were left alone: 477 differ only in word spacing, 86 where the snapshot drops more than 20 words, 79 where it would lose a table, 52 where the Cornell text reads better in every difference, and 48 where the Cornell notes cite a newer Register than the snapshot. The snapshot has typos of its own, so a replaced section is not guaranteed clean
- `--fix-authority` leaves the text alone and corrects Authority notes where Cornell wrote out the official note's shortened citations wrongly ("AS 03.09.076" for AS 03.05.076). A note is replaced only when it names a repealed or nonexistent statute that the official note does not, and the official note names the same number of other statutes in its place (149 notes in December 2026). Run `ak_statutes.py --links-only` afterwards. History notes are not corrected automatically: the snapshot's history is itself wrong for some sections (18 AAC 80 and 20 AAC 05 carry the history of earlier, repealed sections with the same numbers)
- `--add-missing` adds sections the snapshot has in force that Cornell does not have at all (adopted since Cornell's last update). Each goes under the article whose existing section numbers span it; a number outside every article's span may open an article the database lacks, so it goes directly under its chapter. A section whose chapter is not in the database is reported and left out. New rows link to `https://www.akleg.gov/basis/aac.asp#<title>.<chapter>.<section>` and are listed in `data/ak_regulations_added.json`. In December 2026 this added 116 sections (89 directly under a chapter; `11 AAC 98.010` left out). Then run `refresh_hierarchy_stats.py --state ak`, summarization, cross-references, `ak_statutes.py --links-only`, the regex scan, and the research pipeline (ask first)
- A later full Cornell scrape deletes these rows in its stale-document cleanup, because their URLs are not Cornell pages. Run `--add-missing` again afterwards; sections Cornell has picked up by then are no longer missing and are not added twice

For the Municipality of Anchorage (Charter, Anchorage Municipal Code and Anchorage Municipal Code of Regulations, from the publisher's eCode360 API):
```bash
python backend/scripts/anc_code_fetch.py --dry-run           # outline only: 1 request, lists what would be fetched
python backend/scripts/anc_code_fetch.py --limit 30          # the next 30 chapters not yet cached
python backend/scripts/anc_code_fetch.py                     # everything not yet cached
python backend/scripts/anc_code_loader.py --parse-only       # cache → data/anc_*_complete.json, no database
python backend/scripts/anc_code_loader.py                    # cache → DB (regulations, Charter, display columns, exclusions, hierarchy stats)
```

- Needs migration `0095_add_anchorage_support.sql`, and `ECODE_API_KEY` / `ECODE_API_SECRET` in the root `.env` (never printed)
- **Only `anc_code_fetch.py` talks to eCode360, and it is deliberately slow:** one request at a time, 15 seconds apart (`--delay`), one whole chapter per request, capped by `--max-requests` (default 800). It stops at once on 401, 403 or 429. Responses are cached in `data/anc_ecode_cache/` (`toc.json`, `chapters.json`, `content/<guid>.json`), so a stopped run resumes and a rerun fetches nothing; `--refresh` fetches again. Other flags: `--part charter|code|regulations`
- The full download is 425 chapters (about 405 requests). In December 2026 it was done in runs of 30 with pauses between them and was never refused
- `anc_code_loader.py` never talks to eCode360. The AMC and AMCR go into `regulatory_documents` (`jurisdiction = 'ANC'`, `amc_*` columns, `amc_code` `AMC` or `AMCR`) as title > chapter > [article] > section; AMCR keeps the `R` prefix in `amc_title` / `amc_chapter` / `amc_section` (`R21.20.001`) and drops it in the citation (`AMCR 21.20.001`). The Charter goes into `statutes` (`anc_article` / `anc_section`, citation `4.01`, cited "Anchorage Charter 4.01")
- `source_index` is the eCode360 node id, so a partial cache can be loaded and rows keep their analyses as the cache grows. Stale rows are removed only when every chapter in the outline is cached
- List items are put back after the colon that introduces them (a colon followed by a new sentence or by the rest of the same sentence; not a label such as "RO:" or a table caption). When no colon reads as a lead-in, the list follows the paragraph. The trailing history note ("(AO No. 2013-93, ...)") moves to a `Notes` block. Titles, chapters and articles get their heading and the list of what they contain as content, because summarization skips documents with no content
- Sections whose heading ends "(Repealed)" or "(Reserved)" are excluded from analysis (`excluded_by = 'anc_code_loader'`); exclusions from an earlier run are cleared first
- Title 23 (building code) numbers its provisions one level deeper: 30 sections are headings with no text of their own, and their text is in the numbered sections after them (`23.70.708` → `23.70.708.1` ...)
- Images are not loaded (18 sections have them). PDFs attached to a title (the Title 21 use tables, Title 2 exhibits and maps, the Title 12 map) are not in the API responses: `data/anc_ecode_cache/attachments.json` lists them by hand (title → name, match phrase, file), and each section that says something "is included as an attachment to this title" gets an `Attachment: <name> (<url>)` line in its Notes, which the regulation page shows as a link. Without that file no links are added
- Flags: `--skip-code`, `--skip-charter`, `--cache-dir`
- December 2026 load: 5,305 AMC/AMCR documents (48 titles, 395 chapters, 85 articles, 4,777 sections, 260 excluded) and the Charter (21 articles, 112 sections)
- Then run cross-references (Step 5), summarization (Step 6, `--state ANC --all-titles --run-all-phases`), and the barrier pipeline (ask first)

For NJ statutes (separate from NJAC regulations):
```bash
python backend/scripts/nj_statutes.py
```

For NY statutes (from OpenLegislation API):
```bash
# First: get a free API key at https://legislation.nysenate.gov/
# Set NY_OPEN_LEG_API_KEY in .env

# Test with child care-relevant laws first:
python backend/scripts/ny_statutes.py EXC SOS PBH EDN

# All consolidated laws (~95 laws):
python backend/scripts/ny_statutes.py
```

Key flags:
| Flag | Description |
|------|-------------|
| `EXC SOS PBH EDN` | Specific law IDs (positional args) |
| `--fetch-only` | Only cache API data, skip DB |
| `--skip-fetch` | Use cached JSON, skip API calls |
| `--skip-db` | Skip database operations |
| `--hierarchy-only` | Only update parent_id relationships |
| `--fresh` | Clear all caches and re-fetch |
| `--delay 0.5` | Custom delay between API calls (default: 0.2s) |

| Cost | Time |
|------|------|
| Free (API key required) | Hours (network-bound) |

#### Link NY Statutes to Regulations

After ingesting statutes, scan regulation text for statute citations and link them:

```bash
cd backend

# Scan NYCRR for NY state law citations (default):
python3 scripts/link_ny_statutes.py --dry-run
python3 scripts/link_ny_statutes.py

# Scan RCNY for NY state law citations:
python3 scripts/link_ny_statutes.py --source nyc --dry-run
python3 scripts/link_ny_statutes.py --source nyc

# Filter by law or title:
python3 scripts/link_ny_statutes.py --law SOS --title 18
python3 scripts/link_ny_statutes.py --source nyc --title 47
```

| Flag | Description |
|------|-------------|
| `--dry-run` | Preview citations found without writing to DB |
| `--source ny\|nyc` | Which regulations to scan: `ny` (NYCRR, default) or `nyc` (RCNY) |
| `--law SOS` | Only link citations to a specific law |
| `--title 18` | Only scan regulations from a specific title |

| Cost | Time |
|------|------|
| Free | Minutes |

#### NYC Statutes (Charter + Administrative Code)

Parsed from local HTML files:

```bash
cd backend

# Parse HTML and save to JSON (no DB):
python3 scripts/nyc_statutes.py --parse-only

# Full pipeline (parse → JSON → DB → hierarchy):
python3 scripts/nyc_statutes.py

# Use cached JSON (skip re-parsing):
python3 scripts/nyc_statutes.py --skip-parse
```

| Flag | Description |
|------|-------------|
| `--parse-only` | Only parse HTML + save JSON, skip DB |
| `--skip-parse` | Use cached JSON, skip HTML parsing |
| `--skip-db` | Skip database operations |
| `--hierarchy-only` | Only update parent_id relationships |
| `--charter-only` | Only parse Charter sections |
| `--admin-only` | Only parse Administrative Code sections |

| Cost | Time |
|------|------|
| Free (local HTML file) | ~30s parse, ~1min DB ingest |

#### RCNY (Rules of the City of New York)

Parsed from ALP XML export. **Manual download** from American Legal Publishing:
https://codelibrary.amlegal.com/codes/newyorkcity/latest/NYCrules/0-0-0-1
→ "Rules of the City of New York" → "Download" → select XML format

Extract `XML.zip` to `data/rcny_xml/` (the XML files should be at `data/rcny_xml/XML/*.xml`).

```bash
cd backend

# Parse XML and save to JSON (no DB):
python3 scripts/rcny_parser.py --parse-only

# Full pipeline (parse → JSON → DB → hierarchy):
python3 scripts/rcny_parser.py

# Use cached JSON (skip re-parsing):
python3 scripts/rcny_parser.py --skip-parse

# Parse only Title 1 (for testing):
python3 scripts/rcny_parser.py --title 1
```

| Flag | Description |
|------|-------------|
| `--parse-only` | Only parse XML + save JSON, skip DB |
| `--skip-parse` | Use cached JSON, skip XML parsing |
| `--skip-db` | Skip database operations |
| `--hierarchy-only` | Only update parent_id relationships |
| `--title N` | Only parse a specific title number |

| Cost | Time |
|------|------|
| Free (local XML files) | ~4s parse, ~2min DB ingest |

#### NYC Health Code

Parsed from ALP HTML export. The Health Code (Articles 1-205 under Titles I-V) covers child care,
environmental sanitation, vital statistics, etc.

**Manual download** from American Legal Publishing:
https://codelibrary.amlegal.com/codes/newyorkcity/latest/NYCrules/0-0-0-1
→ Navigate to "New York City Health Code" → use browser "Save As" to save the full page HTML.

Save as `newyorkcity-ny-1_health.html` in the project root.

```bash
cd backend

# Parse HTML and save to JSON (no DB):
python3 scripts/health_code_parser.py --parse-only

# Full pipeline (parse → JSON → DB → hierarchy):
python3 scripts/health_code_parser.py

# Use cached JSON (skip re-parsing):
python3 scripts/health_code_parser.py --skip-parse

# Parse only Title III (child care articles):
python3 scripts/health_code_parser.py --title III
```

| Flag | Description |
|------|-------------|
| `--parse-only` | Only parse HTML + save JSON, skip DB |
| `--skip-parse` | Use cached JSON, skip HTML parsing |
| `--skip-db` | Skip database operations |
| `--title ROMAN` | Only parse a specific title (e.g., III) |

| Cost | Time |
|------|------|
| Free (local HTML file) | ~1s parse, ~1min DB ingest |

**Note:** Health Code records use the same `rcny_*` DB fields as RCNY data, with
`source_index` offset at 100,000 to avoid collision. `state='NYC'` for both.

#### Link NYC Statutes to Regulations

```bash
cd backend

# Scan NYCRR for NYC citations (default):
python3 scripts/link_nyc_statutes.py --dry-run
python3 scripts/link_nyc_statutes.py

# Scan RCNY for NYC citations:
python3 scripts/link_nyc_statutes.py --source nyc --dry-run
python3 scripts/link_nyc_statutes.py --source nyc

# Filter by title:
python3 scripts/link_nyc_statutes.py --title 9
python3 scripts/link_nyc_statutes.py --source nyc --title 47
```

| Cost | Time |
|------|------|
| Free | ~15s |

### Step 1b: Exclude Non-Regulatory Sections

```bash
# Preview what would be excluded:
python backend/scripts/batch_exclude_ny_sections.py --dry-run

# Apply exclusions:
python backend/scripts/batch_exclude_ny_sections.py
```

- Batch-excludes NY sections that are not administrative regulations
- Sets `exclude_from_analysis = TRUE` with documented reasons per category
- Categories: executive orders, military code, chemical/hazmat tables, water classification tables, shellfish/geographic enumerations, fee schedules
- Idempotent — safe to re-run (skips already-excluded sections)
- See `.claude/skills/database/schema.md` for full category breakdown

| Cost | Time |
|------|------|
| Free | Seconds |

### Step 2: Detect Regulatory Status

```bash
python backend/scripts/detect_regulatory_status.py --state NY
```

- Parses titles to mark sections as reserved, repealed, recodified, or expired
- Sets `regulatory_status` and `recodified_to` columns on `regulatory_documents`
- Use `--dry-run` to preview, `--reset` to clear all statuses first

| Cost | Time |
|------|------|
| Free | Seconds |

### Step 3: Extract Definitions

```bash
python backend/scripts/batch_definitions.py submit --state NY   # or NJ, NYC
python backend/scripts/batch_definitions.py status              # poll until "ended"
python backend/scripts/batch_definitions.py process --batch-id <id>
```

- Uses Anthropic Batch API (50% cost savings vs realtime)
- Finds sections with "definition", "glossary", "meaning of" in title/content
- Results cached in `data/outputs/batches/`
- Use `--skip-done` to avoid reprocessing, `--title 3A` to filter by title
- Subcommands: `submit`, `status`, `process`, `resume` (retry failed requests), `continue` (extract from truncated sections)
- Resume failed docs: `python backend/scripts/batch_definitions.py resume --batch-id <id>`
- Continue truncated: `python backend/scripts/batch_definitions.py continue --state NY --dry-run`

| Cost | Time |
|------|------|
| ~$ (Haiku) | Hours (batch queue, up to 24h) |

### Step 4: Link Definitions

```bash
python backend/scripts/link_definitions.py run --state NY       # or NJ, NYC
python backend/scripts/backfill_definition_scope.py --state NY
```

- `link_definitions` creates `definition_document_occurrences` — links definitions to documents where terms appear (word-boundary regex matching)
- `backfill_definition_scope` infers `scope_level` and `scope_document_id` for definitions with null scope
- Use `--force` to reprocess ignoring cache, `--dry-run` to preview

| Cost | Time |
|------|------|
| Free | Minutes |

### Step 5: Extract Cross-References

```bash
cd backend/scripts
python3 -m cross_references.run_extraction --state NY --output db
python3 -m cross_references.run_extraction --state NYC --output db   # RCNY → NYCRR links
python3 -m cross_references.run_extraction --state AK --output db    # AAC → AAC links
python3 -m cross_references.run_extraction --state ANC --output db   # AMC/AMCR → AMC, Charter, AAC and Alaska Statutes links (sections only: titles, chapters and articles hold a contents list, not code text)
```

- Extracts internal citations between regulatory documents (e.g., "18 NYCRR 505.14", "section 624.8 of this Part")
- Regex-based detection → resolution to target document IDs
- Reference types: NYCRR, NJAC, AAC, NY short-form, same-section, Alaska Statutes (`AS 47.25.975`: resolved when the statute is in the `statutes` table, so load statutes first; they have no `target_document_id`, and the frontend links them to the statute page by citation. `ak_statutes.py` also links them in `regulation_statute_links`)
- Anchorage: `AMC 21.05.010`, `AMCR 21.20.001`, "Anchorage Charter 4.01", and, in Anchorage text only, the bare forms "section 21.05.010", "chapter 9.28", "title 21" and "Charter section 4.01". Charter references resolve to `statutes` rows with `target_jurisdiction = 'ANC'`; Alaska Statutes and AAC references resolve to the AK rows, so load AK first. A statute title written without its leading zero ("AS 9.45.170") is padded to "AS 09.45.170". December 2026: 7,825 found, 7,683 resolved
- NYC mode: scans RCNY text for NYCRR citations, resolves against NY regulation documents
- Use `--limit 50` to test on a subset, `--dry-run` to preview without writing
- Use `--output json` to save results to file instead of DB, `--output console` for quick summary
- Can filter by title: `--title 18` (NYCRR title for NY, RCNY title for NYC, AAC title for AK, AMC title for ANC)

| Cost | Time |
|------|------|
| Free | Minutes |

### Step 6: Generate Summaries

Runs bottom-up through 5 hierarchy phases (sections → subchapters → chapters → parts → titles).

```bash
cd backend

# Run all phases for a single title (submit → poll → process → import to DB)
python3 -m scripts.summarization.cli --state NY --title 18 --run-all-phases

# NYC (flat hierarchy — only sections phase runs)
python3 -m scripts.summarization.cli --state NYC --title 3 --run-all-phases

# Dry run (preview what would be submitted)
python3 -m scripts.summarization.cli --state NY --title 18 --run-all-phases --dry-run

# Manual phase control (if needed)
python3 -m scripts.summarization.cli --state NY --title 18 --phase sections --submit
python3 -m scripts.summarization.cli --state NY --status --watch
python3 -m scripts.summarization.cli --state NY --phase sections --process
```

- Uses Anthropic Batch API (`claude-haiku-5-5`, 50% savings)
- Sections that are only a history note for a repealed, expired, reserved or relocated rule get a standard summary without an LLM call (`should_skip_content` in `summarization/prompts.py`); containers are never skipped this way because they can still hold live sections
- `--run-all-phases` handles everything: submit, poll, process, import to DB for each phase
- Each parent phase uses child summaries as input — must run in order
- Requires `--title <N>` (or an explicit `--all-titles`) to prevent accidental 50K+ doc submissions
- Use `--dry-run` to preview what would be submitted
- Can also be triggered as a post-pipeline step via the research pipeline CLI:
  ```bash
  python3 -m scripts.research_pipeline.cli --state ny --all-issues --execute --title 18 --summarize
  ```
- Import updates `regulatory_documents` with: `summary`, `section_type`, `keywords`, `applies_to`, `has_form`, `has_ibr`

**IMPORTANT: Step 6 must complete before Step 8.** The research pipeline (Step 8) uses summaries as context at multiple stages:
- **Tier 1** includes each document's summary in the analysis prompt
- **Tier 2** fetches summaries for related documents (siblings, cross-references) to provide broader context
- **Proactive context** pre-fetches sibling and cross-reference summaries for richer LLM analysis

Without summaries, the pipeline falls back to truncated content excerpts or titles, which significantly degrades analysis quality. Steps 6 and 7 can run in parallel since the regex scan (Step 7) doesn't use summaries.

Multiple titles can be summarized concurrently — each `run_phase` call passes its `batch_id` to `process_results`, which uses `batch_mapping.json` for exact directory lookup instead of globbing by phase name.

**Recovery:** If `--run-all-phases` stalls or crashes after batches were submitted (e.g., deadlock on DB import, API throttling), use the recovery script to pull completed results directly from the Anthropic API and import them:

```bash
cd backend

# Recover all missing summaries for a state
python3 -m scripts.summarization.recover_batches --state NY

# Recover for a specific title
python3 -m scripts.summarization.recover_batches --state NY --title 16

# Preview without importing
python3 -m scripts.summarization.recover_batches --state NY --dry-run

# Scan more batches (default: 100, max depends on API history)
python3 -m scripts.summarization.recover_batches --state NY --limit 500
```

**Note:** `--run-all-phases` will **resubmit** batches for any phase without local `results.json` files, even if the batch already completed on Anthropic's side. Use the recovery script first to avoid duplicate submissions.

| Cost | Time |
|------|------|
| ~$100/state, ~$2-5/title (Haiku 4.5 rates); the full Alaska code (20,411 requests) cost ~$3.30 on Haiku 5.5 | Hours per phase (batch queue); Alaska took about 1 hour for all five phases |

### Step 6b: Summarize Guidance Documents

```bash
cd backend

# Dry run — preview what would be submitted
python3 -m scripts.guidance_summarization --dry-run

# Run full pipeline (submit → poll → process → import to DB)
python3 -m scripts.guidance_summarization --run

# Filter by agency or doc type
python3 -m scripts.guidance_summarization --run --agency OCFS
python3 -m scripts.guidance_summarization --run --doc-type ADM --limit 100

# Check status / show progress
python3 -m scripts.guidance_summarization --status
python3 -m scripts.guidance_summarization --stats
```

- Single-phase batch (guidance docs are flat, no hierarchy)
- Uses cross-referenced regulation summaries as context
- Updates `guidance_documents` with: `summary`, `section_type`, `keywords`, `applies_to`, `has_form`, `has_ibr`
- Truncates very long docs (>100K chars) with head+tail strategy

| Cost | Time |
|------|------|
| ~$50-100 for all 12K docs (Haiku) | Hours (batch queue) |

### Step 6c: Readability Metrics (Guidance Documents)

```bash
cd backend
python3 -m scripts.readability_metrics --run
```

- Computes 8 readability indices + word/sentence counts using `textstat` library
- Pure local computation (no LLM, no API costs)
- Resumes automatically (skips docs with `word_count IS NOT NULL`)
- Skips documents with <100 words or <3 sentences

Key flags:
| Flag | Description |
|------|-------------|
| `--run` | Compute and save metrics to the database |
| `--dry-run` | Compute metrics without saving (preview mode) |
| `--stats` | Show current computation status |
| `--agency OCFS` | Filter by agency |
| `--limit N` | Max documents to process |

| Cost | Time |
|------|------|
| $0 (local computation) | ~1 min for 13K docs |

### Step 7: Scan Compliance Issues (Regex)

```bash
python backend/scripts/scan_compliance_issues.py --state ny
```

<!-- metric: ISSUE_TYPE_COUNT=49 -->
- Regex-only scan — finds candidate matches for 49 compliance issue types
- Patterns defined in `prompts/compliance_issues.yaml`
- Use `--issue wet_signature` for a single type, `--dry-run` to search without saving
- Use `--list-issues` to see all available issue types, `--limit N` to cap matches per issue type
- Use `--tag scan:compliance` to only scan documents with that tag (requires `document_tags` table, see migration 0048)
- Supports `--state nyc` for NYC/RCNY regulations

| Cost | Time |
|------|------|
| Free | Minutes |

### Step 8: Research Pipeline (LLM Analysis)

```bash
cd backend
python3 -m scripts.research_pipeline.cli --state ny --all-issues --execute  # or nyc, nj
```

**This is the most expensive step. Always ask before running.**

- 3-tier LLM analysis on regex matches from Step 7:
  - **Tier 1**: Filter false positives
  - **Tier 2**: Classify burden + assign severity (1-10)
  - **Tier 3**: Web search verification (opt-in with `--web-search`)
- Default is **dry-run** — must pass `--execute` to actually run
- Default uses **batch API** (50% savings) — use `--realtime` for immediate results at 2x cost

Key flags:
| Flag | Default | Description |
|------|---------|-------------|
| `--execute` | off | Actually run (default is dry-run preview) |
| `--limit N` | 1000 | Max docs per issue type |
| `--global-limit N` | 100 | Max total docs across all issues |
| `--max-tier 1\|2\|3` | 2 | How far to process |
| `--web-search` | off | Enable Tier 3 web search |
| `--realtime` | off | Use realtime API (2x cost, immediate) |
| `--no-cache` | off | Disable LLM API response cache |
| `--title N` | none | Filter by regulatory title |
| `--force-rerun` | off | Reprocess already-analyzed docs |
| `--source` | `regulation` | `regulation` or `guidance` — analyze sub-regulatory guidance docs |
| `--agency` | none | Filter guidance by agency (e.g., `OCFS`, `NYSDOH`) |
| `--doc-type` | none | Filter guidance by doc type (e.g., `ADM`, `DAL`) |
| `--statute-mandate` | off | Run statute mandate checks after pipeline (NY only) |
| `--run-statute-mandate-only` | off | Run only the statute mandate check step |
| `--generate-summaries` / `--no-generate-summaries` | on with `--execute` | Generate review summaries after pipeline completes |
| `--summaries-only` | off | Standalone: regenerate summaries for existing analyses without re-running the pipeline |

**Guidance Documents** (requires migration 0058):
```bash
cd backend
# OCFS childcare guidance
python3 -m scripts.research_pipeline.cli --state ny --all-issues --source guidance --agency OCFS --execute --limit 10
```

**Review Summary Generation** (post-pipeline, default on with `--execute`):

After the pipeline completes, generates 1-2 sentence plain-language summaries for each analysis using Haiku via Batch API. Cost: ~$0.05-0.10 per 500 analyses. Summaries are saved to the `review_summary` column in `compliance_issue_analyses`.

**Important:** The default `--source` is `regulation`. Guidance analyses require a separate `--source guidance` run. The Anthropic batch API limit is 10,000 requests per batch — if you have more, run with `--global-limit 10000` first, then run again (already-summarized rows are auto-skipped).

```bash
cd backend

# Standalone: generate summaries for all existing regulation analyses
python3 -m scripts.research_pipeline.cli --state ny --all-issues --summaries-only --execute --limit all --global-limit no-limit

# Standalone: generate summaries for guidance analyses (must specify --source guidance)
python3 -m scripts.research_pipeline.cli --state ny --all-issues --summaries-only --execute --source guidance --limit all --global-limit no-limit

# Regenerate existing summaries after prompt changes (--force-rerun overwrites non-null summaries)
python3 -m scripts.research_pipeline.cli --state ny --all-issues --summaries-only --execute --force-rerun --limit all --global-limit no-limit

# Filter by title or agency
python3 -m scripts.research_pipeline.cli --state ny --issue mail_only --summaries-only --execute --title 18
python3 -m scripts.research_pipeline.cli --state ny --all-issues --summaries-only --execute --source guidance --agency OCFS

# All jurisdictions (loops NY, NJ, NYC)
python3 -m scripts.research_pipeline.cli --state dangerously-run-all --all-issues --summaries-only --execute --limit all --global-limit no-limit
```

**Statute Mandate Checks** (NY only, post-pipeline):
```bash
# Preview what would be checked
cd backend
python3 -m scripts.research_pipeline.cli --state ny --all-issues --run-statute-mandate-only

# Run checks on first 10 pairs
python3 -m scripts.research_pipeline.cli --state ny --all-issues --run-statute-mandate-only --execute --limit 10
```

See `.claude/skills/research-pipeline/SKILL.md` for full documentation including state machine, tier triggers, and cost estimates.

| Cost | Time |
|------|------|
| $1-60+ depending on scope | Hours (batch), minutes (realtime) |

### Step 8b: Statute Review of Burdensome Findings (Alaska)

The research pipeline classifies a requirement as burdensome without reading the enabling statutes. The statute review gives each burdensome finding to an agent that can read the statutes (for Alaska, the Code for Anchorage Alaska Law MCP server) and asks whether the conclusion holds.

```bash
cd backend

# 1. Export unreviewed burdensome findings into batches of 15
python3 -m scripts.statute_review.export_findings --state ak --out ../data/statute_review/in

# 2. Give each batch_N.json and scripts/statute_review/BRIEF.md to a reviewing agent.
#    Each agent writes a result file with the same name into ../data/statute_review/out

# 3. Validate and preview, then write the results
python3 -m scripts.statute_review.apply_reviews --state ak --in ../data/statute_review/in --results ../data/statute_review/out
python3 -m scripts.statute_review.apply_reviews --state ak --in ../data/statute_review/in --results ../data/statute_review/out --execute
```

- Each finding is checked four ways: does the regulation say it, is it the agency's choice or the legislature's, is there a federal mandate, and is the severity fair
- Results go in the Tier 3 columns with `tier3_trigger_reason = 'in_session_review'`, so they are distinguishable from the pipeline's own web-search Tier 3. `tier3_flags` holds `statute_mandate` (`required` / `authorized` / `silent` / `not_checked`), the statutes read, factual errors found in the earlier summary, and the evidence gap
- `review_summary` is replaced by the reviewer's reasoning; the original is kept in `tier3_flags.original_review_summary`
- The Tier 3 severity-adjustment column only allows -3..+3; a larger change is stored in `tier3_flags.severity_change` and `final_severity` always holds the reviewed value
- One jurisdiction-wide rule is applied for Alaska: Title 12 licensing-fee findings are `justified` under AS 08.01.065 (fees must recover each occupation's regulatory costs). The reviewer's own call is kept in `tier3_flags.reviewer_classification`
- **First run (December 2026):** all 522 Alaska burdensome findings. 331 stayed burdensome, 148 became justified, 43 were unrelated; no finding kept a severity of 7 or higher. The agents ran inside a Claude Code session, so there was no API charge
- Limits: federal law was checked by web search for only a few findings, and whether an agency already accepts electronic filing in practice was rarely confirmable

| Cost | Time |
|------|------|
| Agent usage only (no pipeline API calls) | ~4 minutes per batch of 15; batches run in parallel |

### Step 9: Scan Incorporations by Reference

```bash
python backend/scripts/ibr_scanner.py --state ny   # or nj, nyc
```

- Detects external standards incorporated by reference (NFPA, ICC, ASTM, CFR, etc.)
- Regex search → LLM confirmation → saves confirmed IBRs
- Use `--batch` for Anthropic Batch API, `--dry-run` to search without saving

| Cost | Time |
|------|------|
| ~$ (Haiku) | Minutes to hours |

### Step 9b: Scan Fines, Fees & Penalties

```bash
# Basic scan (regulations only, async)
python backend/scripts/fines_scanner.py --state ny

# Include guidance documents
python backend/scripts/fines_scanner.py --state ny --include-guidance

# Batch API (recommended for full scans)
python backend/scripts/fines_scanner.py --state ny --include-guidance --batch

# Poll a batch until complete, then auto-process results
python backend/scripts/fines_scanner.py --state ny --include-guidance --poll <batch_id>

# Process a completed batch manually
python backend/scripts/fines_scanner.py --state ny --include-guidance --process-batch <batch_id>

# Filter to specific title/part (useful for targeted scans)
python backend/scripts/fines_scanner.py --state ny --title 18 --part 413

# Dry run (regex only, no LLM)
python backend/scripts/fines_scanner.py --state ny --include-guidance --dry-run
```

- Detects monetary charges (fines, fees, penalties, surcharges, forfeitures)
- Regex search → LLM structured extraction → saves to `fines_fees_penalties` table
- Extracts: amount, type, who pays, responsible agency, violation trigger
- Injects document metadata (NYCRR title agency, guidance doc agency) into LLM prompt for better agency attribution
- Uses Haiku model for cost efficiency
- Resume-safe: skips documents already in the database

| Flag | Description |
|------|-------------|
| `--state` | Jurisdiction (ny, nj, nyc) — required |
| `--include-guidance` | Also scan guidance_documents table |
| `--batch` | Submit to Anthropic Batch API (50% cheaper) |
| `--poll <id>` | Poll batch until complete, then process + save |
| `--process-batch <id>` | Process a completed batch |
| `--title N` | Filter to NYCRR title number |
| `--part N` | Filter to NYCRR part number |
| `--limit N` | Cap number of matches to process |
| `--dry-run` | Regex search only, no LLM calls |

| Cost | Time |
|------|------|
| ~$1-3 (Haiku batch) | ~6 min for 5,500 docs |

### Step 10: Barrier Pipeline (Single-Pass Enriched Analysis)

```bash
# Dry run (default) — shows section count, no execution
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --title 18

# Filter by part (e.g., child care Parts 413-419)
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --title 18 --part 414

# Execute pipeline (limit 20 sections)
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --title 18 --execute --limit 20

# Realtime mode (faster, 2x cost)
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --title 18 --part 414 --execute --realtime

# Re-run specific document(s) by ID
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --document-id 81899 --execute --realtime

# Multiple document IDs
cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --document-id 81899 78696 --execute --realtime
```

- Single-pass enriched LLM pipeline analyzing regulatory sections for implementation complexity
<!-- metric: BARRIER_CATEGORIES=18 -->
- Uses 18-category framework: 15 core problem categories + 2 structural + OTHER catch-all
- Full rich context upfront: ancestor summaries, sibling summaries, cross-ref summaries, full definition text
- Results in `barrier_analyses` (one row per document) + `barrier_issues` (one row per category finding)
- **Depends on:** Step 5 (cross-references) and Step 6 (summaries) for context
- Uses Anthropic Batch API (Sonnet 4.6) for cost efficiency

| Cost | Time |
|------|------|
| ~$15-40/title | Hours (batch processing) |

**CLI flags:**
- `--state ny|nj|nyc` — Jurisdiction to analyze (required)
- `--title N` — Filter by title number
- `--part N` — Filter by part number (e.g., 413 for child care)
- `--limit N` — Max sections (default: 100)
- `--execute` — Actually run (default is dry-run)
- `--include-all-types` — Include reserved, definitions, scope sections (excluded by default)
- `--force` — Re-analyze sections that already have Barrier analyses
- `--skip-topics` — Do not submit the topic classification batch afterwards (the topic list in `prompts/topic_classification.yaml` names New York agencies, so skip it for other states)
- `--realtime` — Use realtime API instead of batch (faster but 2x cost)
- `--no-cache` — Disable LLM API response cache
- `--document-id ID [ID ...]` — Target specific document ID(s) (auto-disables exclude_analyzed)

Environment: `BARRIER_MODEL` overrides the model (default `claude-sonnet-4-6`, from `lib/llm.py`). Alaska was re-run with `BARRIER_MODEL=claude-sonnet-5-5` in December 2026: it cost about half as much as Sonnet 4.6 and, in a 100-section trial, raised more of the findings statute reviewers had upheld and fewer of those they had rejected. Sonnet 5.5 does not accept forced tool use, so `lib/batch.py` sends it a strict tool with every field required instead.

Anchorage was analyzed the same way in December 2026 (`--state anc --limit 2000 --skip-topics --execute`, two rounds): 4,027 sections, 1,758 with findings, 7,281 findings, mean severity 2.04, 48 rated 5 or higher. Sections typed scope, definitions or reserved by summarization and very short sections are skipped by default (490 for Anchorage), so summarize first.

A forced re-run (`--force`) deletes each section's findings, statute reviews included. To keep the reviews, export the reviewed findings first and run `scripts.statute_review.carry_barrier_reviews` afterwards (see the statute review table below).

### Step 11: Refresh Hierarchy Stats

```bash
python backend/scripts/refresh_hierarchy_stats.py --state NY   # or NJ, NYC
```

- Precomputes hierarchy statistics for frontend performance
- Updates: `child_count`, `descendant_count`, `descendant_analyzed_count`, `compliance_issue_count`, `descendant_compliance_issue_count`
- Run after any step that changes document counts or analysis results
- Use `--structure`, `--analysis`, `--compliance`, or `--statute-links` to refresh only specific stat types
- Use `--all-states` to refresh all states at once

| Cost | Time |
|------|------|
| Free | Seconds |

## Guidance Document Pipeline

Separate from the regulation pipeline. Imports sub-regulatory guidance documents (ADMs, LCMs, INFs, GIS, TSBs, etc.) from the `nys-documents` repo into the `guidance_documents` table.

**Prerequisite:** Clone the `nys-documents` repo as a sibling directory (i.e., `../nys-documents` relative to this project root).

```bash
cd backend

# Preview what would be imported
python3 -m scripts.guidance_pipeline --dry-run

# Import all guidance documents
python3 -m scripts.guidance_pipeline --execute

# Import only a specific agency
python3 -m scripts.guidance_pipeline --execute --agency OCFS

# Gap analysis: identify missing docs by agency/year
python3 -m scripts.guidance_pipeline --gap-analysis
python3 -m scripts.guidance_pipeline --gap-analysis --gap-format json
```

| Option | Description |
|--------|-------------|
| `--dry-run` | Preview without inserting |
| `--execute` | Run the import (or execute clean-refs/detect-supersedure) |
| `--gap-analysis` | Run gap analysis on imported data |
| `--clean-refs` | Clean junk canonical_ref values (dry-run by default, add `--execute` to apply) |
| `--detect-supersedure` | Detect supersedure relationships (dry-run by default, add `--execute` to apply) |
| `--supersedure-report` | Print summary of all supersedure relationships in the DB |
| `--agency OCFS` | Filter by agency |
| `--source-project childcare` | Filter by source project |
| `--limit 100` | Limit number of docs |
| `--source-dir PATH` | Path to nys-documents repo (default: `../nys-documents`) |
| `--classify` | Rule-based classification of guidance docs (dry-run by default, add `--execute` to apply) |
| `--regex-scan` | Scan guidance docs for compliance issue regex patterns |
| `--extract-content-refs` | Extract NYCRR + guidance cross-references from document content |
| `--doc-type TYPE` | Filter regex scan to a specific doc_type |

#### Content Cross-Reference Extraction

Extract NYCRR and guidance-to-guidance cross-references from guidance document content:

```bash
cd backend

# Preview what would be extracted
python3 -m scripts.guidance_pipeline --extract-content-refs

# Extract cross-references from guidance document content
python3 -m scripts.guidance_pipeline --execute --extract-content-refs

# Filter by agency
python3 -m scripts.guidance_pipeline --execute --extract-content-refs --agency OCFS
```

#### Classification & Feasibility Analysis

Classify guidance documents by policy category and scan for compliance patterns:

```bash
cd backend

# Preview classification distribution
python3 -m scripts.guidance_pipeline --classify

# Apply classification to DB
python3 -m scripts.guidance_pipeline --classify --execute

# Scan classified docs for compliance issue patterns (preview only, no DB writes)
python3 -m scripts.guidance_pipeline --regex-scan

# Scan and save matches to compliance_issues table
python3 -m scripts.guidance_pipeline --regex-scan --execute

# Filter scan by agency or doc_type
python3 -m scripts.guidance_pipeline --regex-scan --agency OCFS
python3 -m scripts.guidance_pipeline --regex-scan --execute --doc-type ADM
```

#### Supersedure Detection

After importing guidance documents, detect which docs supersede/replace others:

```bash
cd backend

# Step 1: Clean junk canonical_ref values (preview first)
python3 -m scripts.guidance_pipeline --clean-refs
python3 -m scripts.guidance_pipeline --clean-refs --execute

# Step 2: Detect supersedure relationships (preview first)
python3 -m scripts.guidance_pipeline --detect-supersedure
python3 -m scripts.guidance_pipeline --detect-supersedure --execute

# Step 3: View report
python3 -m scripts.guidance_pipeline --supersedure-report
```

Detection uses three strategies (in order):
1. **Revision chains**: Docs with `-R1`/`-R2` suffix linked to base ref
2. **Content regex**: Scans first 3000 chars for "Cancelled", "replaces", "supersedes", "revision of" patterns
3. **Title keywords**: Titles containing "revised", "amended", "cancels" etc.

Sets `supersedes`, `superseded_by`, `revision_of` columns and `status='superseded'` on replaced docs.

| Cost | Time |
|------|------|
| Free (no LLM calls) | ~2-5 minutes for full import |

#### Curated Manifest (Client-Requested Docs)

For specific client-requested documents at known URLs, a manifest-based workflow is used:

**Step 1: Scrape (in nys-documents repo)**
```bash
cd ../nys-documents
npm run scrape -- --scraper=curated-manifest   # reads data/raw/curated-manifest.json
npm run merge                                   # adds to master_catalog.csv
npm run download                                # fetches files (Playwright for sites that need a browser)
npm run extract                                 # extracts text
```

**Step 2: Import (in this repo)**
```bash
cd backend
python3 -m scripts.guidance_pipeline --execute  # imports from enriched_catalog.json
```

**Step 3: Check coverage**
```bash
cd backend
python3 -m scripts.guidance_pipeline --import-manifest data/client_requested_docs.json
python3 -m scripts.guidance_pipeline --import-manifest data/client_requested_docs.json --group H
```

| Option | Description |
|--------|-------------|
| `--import-manifest PATH` | Check DB coverage against a manifest JSON file |
| `--group X` | Filter to a specific group within the manifest (A-H) |

Manifests live in two places:
- `nys-documents/data/raw/curated-manifest.json` — source of truth for scraping (used by `curated-manifest.ts` scraper)
- `backend/data/client_requested_docs.json` — tracking copy for coverage checks

| Group | Agency | Count | Notes |
|-------|--------|-------|-------|
| A | OCFS Policy Statements | 11 PDFs | Needs Playwright |
| B | OCFS CCDBG pages | 5 HTML | Needs Playwright |
| C | OCFS Inspection Tools | 4 PDF/DOCX | Needs Playwright |
| D | OCFS ADMs/INFs | 2 PDF | Needs Playwright |
| E | Justice Center | 2 HTML | New agency |
| F | DOS | 2 HTML | Already in DB |
| G | NYSED | 4 mixed | Partially in DB |
| H | NYC DOHMH | 9 mixed | New agency (NYC jurisdiction) |

| Cost | Time |
|------|------|
| Free (no LLM calls) | ~5-15 minutes for download + extract |

## Running a Single Title End-to-End

To process a single title (e.g., NY Title 18) through the full pipeline:

```bash
# 1. Cross-references (extracts internal citations for pipeline context)
cd backend/scripts && python3 -m cross_references.run_extraction --state NY --title 18 --output db
cd ..

# 2. Summaries (batch API — submit and wait for completion)
python3 -m scripts.summarization.cli --state NY --title 18 --run-all-phases

# 3. Research pipeline through Tier 3 with web search (after summaries complete)
python3 -m scripts.research_pipeline.cli --state ny --all-issues --title 18 \
  --max-tier 3 --web-search --execute \
  --limit all --global-limit no-limit

# 4. Statute mandate checks (NY only, after research pipeline)
python3 -m scripts.research_pipeline.cli --state ny --all-issues --title 18 \
  --run-statute-mandate-only --execute

# 5. Refresh hierarchy stats
python backend/scripts/refresh_hierarchy_stats.py --state NY
```

**Order matters:** Cross-references and summaries must finish before the research pipeline starts (the pipeline uses both as LLM context). The statute mandate check runs after the pipeline since it operates on pipeline results. Refresh stats runs last.

**Estimated cost per title:** ~$10-25 (summaries ~$2-5, pipeline ~$5-15, mandate checks ~$1-3)

### NYC End-to-End Example (Health Code Title III)

NYC pipeline is the same as NY, but note:
- NYC has RCNY + Health Code data (both use `state='NYC'`)
- RCNY hierarchy is flat (title/chapter/section — no subchapter/part)
- Health Code hierarchy is also flat (sections only, no chapter/title rollup in DB)
- Summarization only runs the sections phase for flat hierarchies
- Use `--skip-summary-check` on the research pipeline if many parent stub docs have no content

```bash
cd backend

# 1. Cross-references
(cd scripts && python3 -m cross_references.run_extraction --state NYC --output db)

# 2. Summaries (sections phase only for flat hierarchy)
python3 -m scripts.summarization.cli --state NYC --title 3 --run-all-phases

# 3. Research pipeline through Tier 3
python3 -m scripts.research_pipeline.cli --state nyc --all-issues --title 3 \
  --max-tier 3 --web-search --execute \
  --limit all --global-limit no-limit --skip-summary-check

# 4. Refresh hierarchy stats
python backend/scripts/refresh_hierarchy_stats.py --state NYC
```

**Note:** `--skip-summary-check` is needed because many NYC docs are structural parent stubs with no content, making the summary percentage look low even when all summarizable sections are done.

## Post-Extraction Enrichment

LLM-based classification scripts that add normalized fields to existing data. All use the shared `EnrichmentRunner` (`lib/enrichment.py`) — supports batch API (Haiku, cheaper) and realtime with automatic retry + Sonnet escalation for failures.

| Command | Purpose | Cost |
|---------|---------|------|
| `python3 -m scripts.enrich_who_pays --execute --batch` | Normalize `who_pays` into 15 categories | ~$1-2 |
| `python3 -m scripts.enrich_fines_activity --execute --batch` | Classify fines by 17 activity categories + volume + justification | ~$2-4 |
| `python3 -m scripts.enrich_guidance_audience --execute --batch` | Classify guidance audience direction/expertise/tags | ~$6-7 (full) |

All scripts default to dry-run. Use `--limit N` to test on a subset first.

## Barrier Tournament Pipeline

Filters Barrier findings into actionable recommendations through multi-round LLM evaluation.

| Command | Purpose | Cost |
|---------|---------|------|
| `cd backend && python scripts/barrier_tournament.py --full` | Full pipeline: Pass 1 + Pass 2 + top examples + JSON | ~$15 |
| `cd backend && python scripts/barrier_tournament.py --domain childcare` | Childcare-specific themes + fixes | ~$1 |
| `cd backend && python scripts/barrier_tournament.py --domain permitting` | Permitting-specific themes + fixes | ~$1 |
| `cd backend && python scripts/barrier_tournament.py --verify` | Web search verification on Pass 1 semifinalists | ~$5 |
| `cd backend && python scripts/barrier_tournament.py --build-json` | Rebuild tournament_results.json (no API calls) | $0 |
| `cd backend && python scripts/import_tournament_results.py` | Import tournament_results.json into DB tables | $0 |
| `cd backend && python scripts/classify_topics.py --execute` | Multi-label topic classification (50 topics) | ~$3-5 |
| `cd backend && python scripts/validate_verbatim.py --execute` | Fix is_verbatim flags on text_examples | $0 |
| `cd backend && python scripts/fix_text_examples.py --execute` | Re-extract verbatim text_examples via batch | ~$3 |

**Outputs:**
- `backend/outputs/barrier_strategies/tournament_results.json` — unified results for frontend
- `backend/outputs/barrier_domains/{domain}/analysis.json` — domain-specific analysis
- DB tables: `tournament_patterns`, `tournament_examples`, `tournament_named_findings`

**Prompts:** `prompts/tournament.yaml` (all prompts loaded from YAML)

## Utility & Recovery Scripts

| Command | Purpose |
|---------|---------|
| `cd backend && python3 -m scripts.extract_definitions_regex --state ak` | Extract definitions by pattern, with no LLM call, for codes that write them in a fixed form (Alaska Administrative Code, Anchorage Municipal Code): `"term" means ...` items, Title 21's `"Term." Definition` form, single definitions inside a sentence, and unquoted `Term means` lines in sections titled Definitions. Dry run by default; `--execute` writes rows with `model_version = 'regex-v1'`, replacing its own earlier unreviewed rows. Run `python link_definitions.py run --state AK` (from `backend/scripts/`) afterwards to link terms to the sections that use them |
| `cd backend && python3 scripts/hosted_reviews.py save --database-url-env NAME --out FILE.json` | Before refreshing a hosted database with `pg_restore --clean`: save what people entered on the site (touched barrier findings, compliance analyses, fines and definitions with all review and developer fields; bookmarks, markers, notes, tags, prompt feedback, share links, tier reviews; documents a person excluded). `NAME` is the environment variable holding the connection string. Stops if incorporated standards have reviews, which it does not carry over |
| `cd backend && python3 scripts/hosted_reviews.py apply --database-url-env NAME --in FILE.json` | After the restore: put the saved work back (dry run; add `--execute` to write). Rows are matched by document URL plus category, issue type or penalty, so a finding re-created by a pipeline re-run is found again; the reviewer's version wins on a touched finding. Rows whose finding no longer exists go to `FILE.unmatched.json`. Safe to run twice |
| `cd backend && python3 -m scripts.fix_fabricated_quotes --execute` | Fix remaining fabricated justification_quotes in fines activity classifications |
| `cd backend && python3 -m scripts.research_pipeline.resume_guidance_run` | Resume a guidance research pipeline run safely after a crash (checks in-flight batches, polls to completion, then re-runs pipeline) |
| `cd backend && python3 -m scripts.research_pipeline.resume_guidance_run --check-only` | Check status of in-flight batches without running anything |
| `cd backend && python3 -m scripts.research_pipeline.recover_tier1_batch --batch-id <id> --state NY` | Recover Tier 1 results from Anthropic batch when pipeline crashed before import |

## Planning & Estimation Scripts

These scripts help plan runs without making API calls or writing to the database.

| Command | Purpose |
|---------|---------|
| `python backend/scripts/estimate_compliance_run.py` | Token/cost/time estimates for research pipeline |
| `python backend/scripts/anc_code_fetch.py` | Download the Anchorage Charter, AMC and AMCR from the eCode360 API into `data/anc_ecode_cache/`, one slow request per chapter; `--dry-run` lists what is missing |
| `python backend/scripts/anc_code_loader.py` | Load the eCode360 cache into `regulatory_documents` and `statutes` (`ANC`); `--parse-only` writes JSON only |
| `python backend/scripts/ak_regulations_refresh.py` | Refresh stale AAC sections from the akleg.gov snapshot; `--add-missing` adds sections Cornell lacks; `--citation` replaces named sections whose Cornell text is wrong (dry run by default) |
| `cd backend && python3 -m scripts.statute_review.export_findings --state ak --out DIR` | Export burdensome findings in batches for statute review |
| `cd backend && python3 -m scripts.statute_review.apply_reviews --state ak --in DIR --results DIR` | Validate statute review results and write them to the Tier 3 columns (dry run by default) |
| `cd backend && python3 -m scripts.statute_review.export_barrier_findings --state ak --out DIR` | Export barrier findings rated 7+ in batches for review against the statutes and the official text (brief: `BARRIER_BRIEF.md`; for Anchorage, `--state anc --min-severity 5` with `ANC_BARRIER_BRIEF.md`, whose reviewers read the code from the local database rather than eCode360). `--min-severity`/`--max-severity` set the range; `--sample N` (with `--seed`) exports a random sample, e.g. `--min-severity 1 --max-severity 6 --sample 200` to test the lower ratings |
| `cd backend && python3 -m scripts.statute_review.check_dead_references --out DIR` | Settle Alaska `DEAD_SUPERSEDED_REFERENCES` barrier findings by lookup in the akleg.gov snapshot, with no reviewing agent: dated "repealed" placeholders are not supported, and a repealed section cited in the rule's text is upheld with severity capped at 3. Writes `DIR/in` and `DIR/out` for `apply_barrier_reviews`; findings that need a reader are left unreviewed (in December 2026, 112 of 425 were settled) |
| `cd backend && python3 -m scripts.statute_review.apply_barrier_reviews --state ak --in DIR --results DIR` | Validate barrier review results; set the reviewed severity, add `statute_review:<verdict>` and `original_severity:<n>` tags and a team note (dry run by default) |
| `cd backend && python3 -m scripts.statute_review.carry_barrier_reviews --state ak --reviewed FILE.json` | After a forced barrier re-run, carry the statute reviews over from a JSON export of the reviewed `barrier_issues` rows taken before the re-run (the query is in the script's docstring). Matches on section and category; a re-raised finding gets the review, an upheld or overstated finding the re-run dropped is put back (tag `carried_over_finding`), a dropped not-supported finding stays dropped. Dry run by default; safe to run twice |
| `python backend/scripts/analyze_compliance_coverage.py` | Document overlap across issue types |
| `python backend/scripts/analyze_patterns.py` | Regex pattern coverage analysis (DuckDB) |
| `python backend/scripts/verify_langfuse.py` | Test Langfuse observability integration |

## Data Layout

| Directory | Contents |
|-----------|----------|
| `data/scraped_data/` | NY scrape cache + progress files |
| `data/nj_scraped_data/` | NJ scrape cache + progress files |
| `data/ak_scraped_data/` | AK scrape cache + progress files |
| `data/anc_ecode_cache/` | Anchorage eCode360 cache: outline, one file per chapter, `attachments.json` and the attached PDFs |
| `data/outputs/batches/` | Batch processing results by issue type |
| `backend/summaries_staging/` | Summarization batch results before DB import |

### Progress Files (per scraper)

| File | Purpose |
|------|---------|
| `progress.json` | Visited URLs and total count |
| `failed_urls.json` | URLs that failed to scrape |
| `scraped_from_urls.json` | Maps each URL to its referring page |

### Batch Output (per batch)

| File | Purpose |
|------|---------|
| `batch_info.json` | Batch API ID, status, timestamps, counts |
| `errors.log` | Failed document IDs (for resume) |

## Offline vs Online Architecture

### Offline Pipeline (Python)

- All scripts in `backend/scripts/`
- Writes directly to PostgreSQL via `psycopg`
- No connection to Next.js app
- Uses `backend/lib/` modules for DB, LLM, and parsing utilities

### Online UI (Next.js)

- Server actions in `frontend/apps/web/src/lib/actions/`
- Queries PostgreSQL via Drizzle ORM (`frontend/packages/database/src/client.ts`)
- Does NOT call Python backend
- All data access is read-only (review updates go directly to DB)

## Common Operations

### Re-run a single state from scratch

```bash
python backend/scripts/nj_regulations_scraper.py --fresh
```

### Refresh statistics only

```bash
python backend/scripts/refresh_hierarchy_stats.py --state NJ
# Or refresh specific stat types:
python backend/scripts/refresh_hierarchy_stats.py --structure --state NJ
python backend/scripts/refresh_hierarchy_stats.py --analysis --state NJ
python backend/scripts/refresh_hierarchy_stats.py --compliance --state NJ
```

### Check batch status

```bash
python backend/scripts/batch_definitions.py status
```

### Resume failed batch documents

```bash
python backend/scripts/batch_definitions.py resume --batch-dir data/outputs/batches/NJ_full_20251226
```

### Re-process documents with HTML tables

One-time script to re-fetch HTML from Cornell Law and re-run the improved table converter
for documents whose content contains markdown tables. Needed after the `table_to_markdown()`
rewrite to fix colspan/rowspan handling.

```bash
cd backend

# Preview what would change:
python -m scripts.fix_table_content --dry-run

# Update DB (re-fetches from Cornell, ~1 req/sec):
python -m scripts.fix_table_content --execute

# Filter by state or specific doc:
python -m scripts.fix_table_content --execute --state NY
python -m scripts.fix_table_content --execute --id 200391
```

**Note:** Some source HTML tables on Cornell have inconsistent cell counts (data rows with
fewer `<td>` elements than the header). These render misaligned on Cornell too — our converter
matches the source faithfully. See issue #16 for details.

## Prompts

All prompts live in the `/prompts/` directory:

- Core analysis prompts: `prompts/core.yaml` (definitions)
- Compliance issues: `prompts/compliance_issues.yaml` (49 issue types with patterns + prompts) <!-- metric: ISSUE_TYPE_COUNT=49 -->
- Frontend copy: `frontend/apps/web/src/data/prompts.yaml` (copied from `prompts/core.yaml` via prebuild)

TypeScript types are auto-generated from YAML - run `python scripts/generate_prompt_types.py` after modifying `prompts/compliance_issues.yaml`.

Run `pnpm prebuild` in `frontend/apps/web/` if the `/prompts` page fails in development.

## Cost Summary

Approximate LLM costs per state (as of February 2025):

| Step | Model | Est. Cost |
|------|-------|-----------|
| 3. Definitions | Claude Haiku | ~$10-20 |
| 6. Summaries | Claude Haiku | ~$100 |
| 8. Research Pipeline (full) | Claude Haiku/Sonnet | ~$50-60 (observed, per title) |
| 9. IBR Scan | Claude Haiku | ~$5-10 |
| 9b. Fines Scan | Claude Haiku | ~$1-3 |
| **Total** | | **~$166-193** |

Costs depend on document count and average length. NY and NJ each have ~60K regulatory documents.

## Data Status (as of February 2026)

### Document Counts

| Jurisdiction | Table | Records | Source |
|-------------|-------|---------|--------|
| NY (NYCRR) | `regulatory_documents` | ~61,540 | Cornell Law scraper |
| NJ (NJAC) | `regulatory_documents` | ~60,000 | NJ.gov scraper |
| NYC (RCNY) | `regulatory_documents` | 7,777 | ALP XML export |
| AK (AAC) | `regulatory_documents` | not yet scraped | Cornell Law scraper |
| ANC (AMC + AMCR) | `regulatory_documents` | 5,305 (4,777 sections) | eCode360 API cache |
| ANC Charter | `statutes` | 21 articles, 112 sections | eCode360 API cache |
| NY statutes | `statutes` | 41,348 | OpenLegislation API (94 laws) |
| NJ statutes | `statutes` | ~16,000 | NJ.gov scraper |
| AK statutes | `statutes` | 20,949 sections in the 2025 edition snapshot (not yet loaded) | Local `law.sqlite` snapshot |
| NYC Charter | `statutes` | 850 | Local HTML |
| NYC Admin Code | `statutes` | 10,241 | Local HTML |

### Statute Linking

| Source → Target | Links | Match Rate | Script |
|----------------|-------|------------|--------|
| NYCRR → NY laws | 6,437 | 77% matched to DB | `link_ny_statutes.py` |
| RCNY → NY laws | 398 | 93% matched | `link_ny_statutes.py --source nyc` |
| RCNY → NYCRR | 3,953 | 99.8% resolved | `run_extraction.py --state NYC` |
| RCNY → NYC laws | 1,626 | 92% matched | `link_nyc_statutes.py --source nyc` |

### Compliance Regex Matches

| State | Matches | Issue Types |
|-------|---------|-------------|
| NJ | 11,343 | 41 |
| NY | 9,571 | 41 |
| NYC | 2,008 | 41 |

### Pipeline Run History

| Run | Tier 1 | Tier 2 | Confirmed | Cost |
|-----|--------|--------|-----------|------|
| NY Title 18 (NYCRR) | 100 | 26 → 4 burdensome | 12 mandate checks (all not mandated) | $2.13 |
| NYC Title 24 (RCNY) | 100 | 5 → 2 burdensome | — | ~$0.30 |
| NYC Title 3 (Health Code) | 140 | 53 → 15 burdensome, 25 justified | T3: 6 burdensome, 6 justified | — |

### Definitions

- **28,544** definitions extracted (NY only)
- **89%** linked to source documents (25,724 of 28,544)
- **3,146** unlinked — see [issue #31](../../issues/31)
- NJ extraction: infrastructure ready, not yet run (see `DEFINITIONS_REMAINING_WORK.md`)
