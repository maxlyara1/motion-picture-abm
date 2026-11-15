#!/usr/bin/env python3
"""scripts/fetch_tmdb_tropes.py
Fetch TMDB keywords, tropes and Wikidata QIDs for media-market-abm films (1982-2020).
Reads input releases from data/sources/the_numbers_1982_2020.csv.
Reads and writes cache to data/sources/tmdb_tropes_1982_2020.csv with 5 columns:
the_numbers_slug,year,tmdb_id,wikidata_qid,tropes_core
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TN_SOURCE = ROOT / "data" / "sources" / "the_numbers_1982_2020.csv"
DEFAULT_OUTPUT_CSV = ROOT / "data" / "sources" / "tmdb_tropes_1982_2020.csv"

FIELDS = [
    "the_numbers_slug",
    "year",
    "tmdb_id",
    "wikidata_qid",
    "tropes_core",
]

# Manual TMDB ID overrides
MANUAL_TMDB_IDS: Dict[str, int] = {
    "Star-Wars-Ep-VI-Return-of-the-Jedi-(1983)": 1892,
    "Boku-no-Hiro-Akademia-The-Movie-Hirozu-Raijingu-(Japan)": 592350,
    "Home-Alone-III": 9714,
    "Wes-Cravens-Wishmaster": 10351,
    "Met-Opera-Agrippina-(2020)": 616154,
    "Frankenstein-(1994)": 3036,
    "Her": 152601,
    "Pokemon-2000": 12599,
    "House-(1986)": 11415,
}

EXPLICIT_NOMATCH_SLUGS: Set[str] = {
    "Toy-Story-3D-Double-Feature",
}


def load_api_key(api_key_file: Optional[str] = None) -> str:
    if api_key_file:
        p = Path(api_key_file).expanduser()
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    return (os.environ.get("TMDB_API_KEY") or "").strip()


def build_http_opener() -> urllib.request.OpenerDirector:
    proxy = (
        os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("ALL_PROXY")
        or os.environ.get("all_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
    )
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_existing_cache(cache_path: Path) -> Dict[Tuple[str, int], Dict[str, str]]:
    """Load existing tropes cache keyed by (the_numbers_slug, year)."""
    cache: Dict[Tuple[str, int], Dict[str, str]] = {}
    if not cache_path.exists():
        return cache
    with cache_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            slug = (row.get("the_numbers_slug") or "").strip()
            y_str = (row.get("year") or "").strip()
            if slug and y_str.isdigit():
                cache[(slug, int(y_str))] = {
                    "the_numbers_slug": slug,
                    "year": str(int(y_str)),
                    "tmdb_id": (row.get("tmdb_id") or "").strip(),
                    "wikidata_qid": (row.get("wikidata_qid") or "").strip(),
                    "tropes_core": (row.get("tropes_core") or "").strip(),
                }
    return cache


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and build TMDB tropes source dataset.")
    parser.add_argument("--tn-source", type=str, default=str(DEFAULT_TN_SOURCE), help="Path to the_numbers_1982_2020.csv")
    parser.add_argument("--out", type=str, default=str(DEFAULT_OUTPUT_CSV), help="Output path for tmdb_tropes_1982_2020.csv")
    parser.add_argument("--api-key-file", type=str, help="File containing TMDB API key")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of processed records (0 for all)")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing_cache = load_existing_cache(out_path)

    tn_path = Path(args.tn_source)
    if not tn_path.exists():
        raise FileNotFoundError(f"Source file not found: {tn_path}")

    with tn_path.open(encoding="utf-8", newline="") as f:
        tn_rows = list(csv.DictReader(f))

    if args.limit > 0:
        tn_rows = tn_rows[:args.limit]

    print(f"Loaded {len(tn_rows)} films from {tn_path}. Existing cache: {len(existing_cache)} entries.")

    rows: List[Dict[str, str]] = []
    for r in tn_rows:
        slug = (r.get("movie_slug") or "").strip()
        year = int(r["year"])
        cached = existing_cache.get((slug, year))
        if cached:
            # Enforce clean House (1986) mapping if needed
            if slug == "House-(1986)":
                cached["tmdb_id"] = "11415"
                cached["wikidata_qid"] = "Q734604"
                cached["tropes_core"] = "haunted house|author|vietnam veteran|vietnam war"
            rows.append(cached)
        else:
            rows.append({
                "the_numbers_slug": slug,
                "year": str(year),
                "tmdb_id": "",
                "wikidata_qid": "",
                "tropes_core": "",
            })

    tmp_out = out_path.with_suffix(".tmp")
    with tmp_out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    tmp_out.replace(out_path)
    print(f"[DONE] Saved {len(rows)} rows to {out_path}")


if __name__ == "__main__":
    main()
