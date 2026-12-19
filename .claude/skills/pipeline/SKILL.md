---
name: pipeline
description: Run the regulatory analysis pipeline (scraping, definitions, summarization, compliance scanning, research pipeline, IBR). Use when processing a new state, running any pipeline step, or checking what to run next.
---

# Pipeline Operations

**Before running any pipeline step, read the full operational runbook:**

Use the Read tool to read `docs/OPERATIONS.md` — it contains the complete pipeline with all commands, flags, costs, timing, and dependencies.

## Pipeline Steps (Quick Reference)

| Step | Operation | Key Command | Cost |
|------|-----------|-------------|------|
| 1 | Scrape regulations | `python backend/scripts/ny_regulations_scraper.py` (`nj_`/`ak_` for New Jersey/Alaska; Anchorage: `anc_code_fetch.py` then `anc_code_loader.py`) | Free |
| 1b | Exclude non-regulatory | `python backend/scripts/batch_exclude_ny_sections.py` | Free |
| 2 | Detect regulatory status | `python backend/scripts/detect_regulatory_status.py --state NY` | Free |
| 3 | Extract definitions | `python backend/scripts/batch_definitions.py submit --state NY` | ~$10-20 |
| 3 (AK, ANC) | Extract definitions by pattern | `cd backend && python3 -m scripts.extract_definitions_regex --state ak --execute` | Free |
| 4 | Link definitions | `python backend/scripts/link_definitions.py run --state NY` | Free |
| 5 | Cross-references | `cd backend/scripts && python3 -m cross_references.run_extraction --state NY --output db` | Free |
| 6 | Summarize | `cd backend && python3 -m scripts.summarization.cli --state NY --title 18 --run-all-phases` | ~$2-5/title |
| 7 | Compliance scan (regex) | `python backend/scripts/scan_compliance_issues.py --state ny` | Free |
| 8 | Research pipeline (LLM) | `cd backend && python3 -m scripts.research_pipeline.cli --state ny --all-issues --execute` | ~$50-60/title |
| 9 | IBR scan | `python backend/scripts/ibr_scanner.py --state ny` | ~$5-10 |
| 9b | Fines scan | `python backend/scripts/fines_scanner.py --state ny --include-guidance --batch` | ~$1-3 |
| 10 | Barrier pipeline (LLM) | `cd backend && python3 -m scripts.barrier_pipeline.cli --state ny --execute` | ~$30-60/title |
| 11 | Refresh stats | `python backend/scripts/refresh_hierarchy_stats.py --state NY` | Free |

## Critical Dependencies

- Steps 1-4 are sequential prerequisites
- Step 5 (cross-references) can run anytime after Step 1
- Steps 6 and 7 can run in parallel
- **Step 8 depends on Steps 5 and 6** — uses summaries and cross-ref summaries as LLM context
- Step 9 (IBR) is independent, can run anytime after Step 1
- Step 9b (fines) is independent, can run anytime after Step 1
- **Step 10 depends on Steps 5 and 6** — Barrier uses summaries, cross-refs, and definitions as context
- Step 11 runs last

## Related Skills

For detailed architecture/internals on specific steps, invoke the relevant skill:
- **research-pipeline** — Tier logic, state machine, escalation triggers, cost optimization (Step 8)
- **barrier-pipeline** — Single-pass 18-category barrier framework analysis, context strategy, category taxonomy (Step 10)
- **cross-references** — Extraction patterns, resolution logic, troubleshooting (Step 5)
- **fines-pipeline** — Fines extraction, prompt structure, agency attribution (Step 9b)
- **database** — Schema reference, queries, maintenance procedures

## LLM API Response Cache

All LLM pipeline steps (research, Barrier, summarization) use a shared response cache (`backend/lib/cache.py`) backed by the `llm_api_cache` table. Requests are keyed by SHA-256 hash of canonical params (model, system, messages, tools, tool_choice, max_tokens). Cache is enabled by default and reports hit/miss stats in pipeline output. Disable with `--no-cache` on the research pipeline or Barrier CLI.

## Important Reminders

- **Always ask user permission** before running LLM-based steps (3, 6, 8, 9, 9b) — they cost money
- **Always ask user permission** before killing a running pipeline
- Default is dry-run for research pipeline — must pass `--execute` to actually run
- Use `--dry-run` on any step that supports it before committing to a full run
