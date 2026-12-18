#!/usr/bin/env python3
"""
anc_code_fetch.py - Download the Anchorage Charter, Municipal Code and Code of
Regulations from the eCode360 API, gently, into a local cache.

This is the only step that talks to eCode360. It is read-only, and it is
deliberately slow and polite:

- One request at a time, never in parallel, with a pause between requests
  (--delay, default 15 seconds).
- Whole chapters are read in one request (the API returns a chapter with its
  sections), so the full code is about 1 + ~700 requests, not ~8,000.
- Every response is saved under data/anc_ecode_cache/. A saved chapter is never
  fetched again unless --refresh is passed, so a stopped run resumes where it
  left off and a rerun costs nothing.
- It stops at once on 401/403 (credentials or the publisher's firewall) and on
  429 (too many requests), after honouring Retry-After once. Server errors are
  retried twice with a growing pause, then the run stops.
- --max-requests caps a run (default 800), so a mistake cannot turn into a flood.

Needs ECODE_API_KEY and ECODE_API_SECRET in the root .env. They are sent only
as the api-key / api-secret headers to api.ecode360.com and are never printed.

Usage:
    python scripts/anc_code_fetch.py --dry-run          # outline only: 1 request
    python scripts/anc_code_fetch.py                    # everything not yet cached
    python scripts/anc_code_fetch.py --part code --limit 5
"""

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import ANC_ECODE_CACHE_DIR  # noqa: E402

API_BASE = "https://api.ecode360.com/v1"
CUSTOMER_ID = "AN6998"            # Municipality of Anchorage
USER_AGENT = "deproceduralizer-anc-loader"
SERVER_RETRIES = 2

# The outline's top-level divisions (Part I Charter, Part II Anchorage
# Municipal Code, Part III Anchorage Municipal Code of Regulations). The
# outline also has "Code History and Adopting Ordinances" and "Tables", which
# are not fetched.
PARTS = ("charter", "code", "regulations")


class StopFetching(Exception):
    """The API said to stop (credentials, firewall, rate limit). Not retried."""


@dataclass
class Chapter:
    """One unit fetched in a single request: a code chapter, a Charter
    article or a Code of Regulations regulation."""
    part: str          # charter | code | regulations
    guid: str
    number: str        # "21.05", "XVII", "R3.70"
    title: str
    parent: str        # the title it sits under: "21", "CHA", ""


def _part_of(node: dict) -> Optional[str]:
    text = (node.get("title") or "").upper()
    if "REGULATIONS" in text:
        return "regulations"
    if "CHARTER" in text:
        return "charter"
    if "MUNICIPAL CODE" in text or text.endswith(": CODE"):
        return "code"
    return None


def chapters_in(toc: dict) -> Iterator[Chapter]:
    """
    The units to fetch, from the /code/toc outline (parts > titles > chapters).
    Code chapters and Charter articles sit under a title; Code of Regulations
    regulations sit directly under their part.
    """
    for division in toc.get("children") or []:
        part = _part_of(division)
        if part is None:
            continue
        for node in division.get("children") or []:
            if part == "charter" and str(node.get("number") or "") != "CHA":
                continue    # the Charter's comparative table of ordinances
            kids = node.get("children") or []
            if node.get("type") == "chapter" and kids:
                for kid in kids:
                    yield Chapter(part, str(kid["guid"]), str(kid.get("number") or ""),
                                  str(kid.get("title") or ""), str(node.get("number") or ""))
            else:
                yield Chapter(part, str(node["guid"]), str(node.get("number") or ""),
                              str(node.get("title") or ""), "")


def _load_env() -> None:
    """Load the root .env; in a git worktree, which has none, the main checkout's."""
    repo = Path(__file__).resolve().parents[2]
    load_dotenv(repo / ".env")
    if os.getenv("ECODE_API_KEY"):
        return
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=repo, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return
    load_dotenv(Path(common).parent / ".env")


class GentleClient:
    """Sequential GETs with a pause between them and a hard request cap."""

    def __init__(self, delay: float, max_requests: int):
        _load_env()
        key, secret = os.getenv("ECODE_API_KEY"), os.getenv("ECODE_API_SECRET")
        if not key or not secret:
            raise SystemExit(
                "ECODE_API_KEY and ECODE_API_SECRET are not set in the root .env. "
                "Add them there (they are never printed) and run again."
            )
        self.delay = delay
        self.max_requests = max_requests
        self.requests = 0
        self._last = 0.0
        self.client = httpx.Client(
            base_url=f"{API_BASE}/customer/{CUSTOMER_ID}",
            headers={"api-key": key, "api-secret": secret, "User-Agent": USER_AGENT},
            timeout=60,
        )

    def get(self, path: str) -> dict:
        for attempt in range(SERVER_RETRIES + 1):
            if self.requests >= self.max_requests:
                raise StopFetching(f"reached --max-requests {self.max_requests}")
            wait = self._last + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.requests += 1
            self._last = time.monotonic()
            try:
                resp = self.client.get(path)
            except httpx.TransportError as e:
                if attempt == SERVER_RETRIES:
                    raise StopFetching(f"network error on {path}: {type(e).__name__}")
                time.sleep(self.delay * 5 * (attempt + 1))
                continue
            status = resp.status_code
            if status == 200:
                return resp.json()
            if status == 429:
                retry_after = resp.headers.get("Retry-After", "")
                if attempt == 0 and retry_after.isdigit() and int(retry_after) <= 300:
                    print(f"  eCode asked us to slow down; waiting {retry_after}s")
                    time.sleep(int(retry_after))
                    continue
                raise StopFetching("HTTP 429: eCode360 asked us to slow down. Try later with a longer --delay.")
            if status in (401, 403):
                raise StopFetching(
                    f"HTTP {status} on {path}: the API refused the request. "
                    "Check ECODE_API_KEY / ECODE_API_SECRET, or wait if the gateway is refusing for a while."
                )
            if status == 404:
                raise FileNotFoundError(path)
            if status >= 500 and attempt < SERVER_RETRIES:
                time.sleep(self.delay * 5 * (attempt + 1))
                continue
            raise StopFetching(f"HTTP {status} on {path}")
        raise StopFetching(f"gave up on {path}")


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--part", choices=PARTS, action="append",
                    help="Fetch only this part (repeatable). Default: all three.")
    ap.add_argument("--limit", type=int, help="Fetch at most this many chapters this run.")
    ap.add_argument("--delay", type=float, default=15.0, help="Seconds between requests (default 15, minimum 1).")
    ap.add_argument("--max-requests", type=int, default=800, help="Hard cap on requests this run (default 800).")
    ap.add_argument("--refresh", action="store_true", help="Fetch again even if cached (outline included).")
    ap.add_argument("--dry-run", action="store_true", help="Fetch the outline only and list what would be fetched.")
    args = ap.parse_args(argv)
    if args.delay < 1:
        ap.error("--delay must be at least 1 second")

    cache = Path(ANC_ECODE_CACHE_DIR)
    (cache / "content").mkdir(parents=True, exist_ok=True)
    toc_path = cache / "toc.json"

    client = GentleClient(args.delay, args.max_requests)
    try:
        if toc_path.exists() and not args.refresh:
            toc = json.loads(toc_path.read_text(encoding="utf-8"))
            print(f"Outline: cached ({toc_path})")
        else:
            toc = client.get("/code/toc")
            _save(toc_path, toc)
            print("Outline: fetched", flush=True)

        parts = set(args.part or PARTS)
        chapters = [c for c in chapters_in(toc) if c.part in parts]
        _save(cache / "chapters.json", {"chapters": [c.__dict__ for c in chapters_in(toc)]})
        todo = [c for c in chapters
                if args.refresh or not (cache / "content" / f"{c.guid}.json").exists()]
        cached = len(chapters) - len(todo)
        if args.limit is not None:
            todo = todo[:args.limit]
        by_part = {p: sum(c.part == p for c in chapters) for p in PARTS if p in parts}
        print(f"Chapters: {len(chapters)} {by_part}; cached {cached}; to fetch {len(todo)}")
        eta = len(todo) * args.delay
        print(f"At one request every {args.delay:g}s this takes about {eta / 60:.0f} min.")
        if args.dry_run:
            for c in todo[:20]:
                print(f"  would fetch {c.part:12} {c.parent:>4} {c.number:10} {c.title[:50]}")
            print("Dry run: nothing else fetched.")
            return 0

        started = time.monotonic()
        missing = []
        for i, c in enumerate(todo, 1):
            try:
                data = client.get(f"/code/content/{quote(c.guid, safe='')}")
            except FileNotFoundError:
                missing.append(c.number)
                continue
            _save(cache / "content" / f"{c.guid}.json", data)
            if i % 10 == 0 or i == len(todo):
                elapsed = time.monotonic() - started
                left = elapsed / i * (len(todo) - i)
                print(f"  Fetched {i}/{len(todo)} chapters ({c.part} {c.number}), "
                      f"{client.requests} requests, ETA: {int(left // 60)}m{int(left % 60):02d}s", flush=True)
        if missing:
            print(f"Not found (404), skipped: {', '.join(missing)}")
        print(f"Done: {client.requests} requests this run.", flush=True)
        return 0
    except StopFetching as e:
        print(f"Stopped: {e}")
        print(f"{client.requests} requests made; everything fetched so far is cached and will not be fetched again.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
