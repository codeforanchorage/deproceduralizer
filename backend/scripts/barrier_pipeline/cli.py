#!/usr/bin/env python3
"""
CLI for the Barrier pipeline.

Runs regulatory sections or guidance documents through the single-pass
enriched analysis pipeline. Defaults are cost-safe: dry-run mode by default.

Usage:
    cd backend && python3 -m scripts.barrier_pipeline --help

    # Preview what would run (default is dry-run)
    python3 -m scripts.barrier_pipeline --state nj

    # Run with execution
    python3 -m scripts.barrier_pipeline --state nj --execute

    # Filter by title, limit sections
    python3 -m scripts.barrier_pipeline --state nj --title 3 --limit 50 --execute

    # Realtime mode (faster but 2x cost)
    python3 -m scripts.barrier_pipeline --state ny --document-id 81899 --execute --realtime

    # Guidance documents
    python3 -m scripts.barrier_pipeline --state ny --source guidance --agency OCFS --limit 5
    python3 -m scripts.barrier_pipeline --state ny --source guidance --agency OCFS --doc-type ADM --execute
"""

import argparse
import os
import sys
from dotenv import load_dotenv


from lib.jurisdictions import jurisdiction_validator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Barrier single-pass regulatory implementation analysis pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--state', type=jurisdiction_validator, required=True,
        help="State to analyze: 'nj', 'ny', or 'nyc'",
    )
    parser.add_argument(
        '--title', type=int, default=None,
        help="Filter by title number (e.g., 18 for Title 18)",
    )
    parser.add_argument(
        '--part', type=str, default=None,
        help="Filter by part number (e.g., 413 for child care)",
    )
    parser.add_argument(
        '--limit', type=int, default=None,
        help="Max sections to analyze (default: 100)",
    )
    parser.add_argument(
        '--execute', action='store_true',
        help="Actually run the pipeline (default is dry-run)",
    )
    parser.add_argument(
        '--include-all-types', action='store_true',
        help="Include reserved, definitions, scope, and very short sections (excluded by default)",
    )
    parser.add_argument(
        '--force', action='store_true',
        help="Re-analyze sections that already have Barrier analyses",
    )
    parser.add_argument(
        '--document-id', type=int, nargs='+', default=None,
        help="Specific document ID(s) to analyze",
    )
    parser.add_argument(
        '--realtime', action='store_true',
        help="Use realtime API instead of batch (faster but 2x cost, no batch discount)",
    )
    parser.add_argument(
        '--no-cache', action='store_true',
        help="Disable LLM API response cache (forces fresh API calls)",
    )
    parser.add_argument(
        '--retry-verbatim', action='store_true',
        help="Run a retry batch for non-verbatim text_examples (costs money)",
    )
    parser.add_argument(
        '--skip-topics', action='store_true',
        help="Do not submit the topic classification batch after the analysis "
             "(the topic list is written for New York agencies)",
    )

    # Guidance document support
    parser.add_argument(
        '--source', choices=['regulation', 'guidance'], default='regulation',
        help="Source type: 'regulation' (default) or 'guidance'",
    )
    parser.add_argument(
        '--agency', type=str, default=None,
        help="Agency filter for guidance docs (e.g., 'OCFS')",
    )
    parser.add_argument(
        '--doc-type', type=str, default=None,
        help="Document type filter for guidance docs (e.g., 'ADM')",
    )

    return parser


def main():
    # Force unbuffered stdout so progress appears in real time when piped
    os.environ['PYTHONUNBUFFERED'] = '1'
    sys.stdout.reconfigure(line_buffering=True)

    load_dotenv()

    parser = build_parser()
    args = parser.parse_args()

    from .pipeline_runner import run_pipeline

    # Validate guidance-only args
    if args.source == 'guidance':
        if args.title is not None or args.part is not None:
            parser.error("--title and --part are only valid for --source regulation")
        if args.include_all_types:
            parser.error("--include-all-types is only valid for --source regulation")
    else:
        if args.agency is not None or args.doc_type is not None:
            parser.error("--agency and --doc-type are only valid for --source guidance")

    dry_run = not args.execute

    if not dry_run:
        mode = "REALTIME" if args.realtime else "BATCH"
        source_label = f", Source: {args.source}" if args.source != "regulation" else ""
        print("=" * 60)
        print(f"  Barrier Pipeline - LIVE EXECUTION ({mode}{source_label})")
        print("  This will make API calls and write to the database.")
        if args.realtime:
            print("  Realtime mode: 2x cost, no batch discount.")
        print("=" * 60)

    summary = run_pipeline(
        jurisdiction=args.state,
        title=args.title,
        part=args.part,
        limit=args.limit,
        dry_run=dry_run,
        include_all_types=args.include_all_types,
        force=args.force,
        realtime=args.realtime,
        document_ids=args.document_id,
        no_cache=args.no_cache,
        retry_verbatim=args.retry_verbatim,
        skip_topics=args.skip_topics,
        source_type=args.source,
        agency=args.agency,
        doc_type=args.doc_type,
    )

    print(f"\n{'=' * 40}")
    print("Pipeline Summary:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print(f"{'=' * 40}")


if __name__ == '__main__':
    main()
