#!/usr/bin/env python3
"""scripts/validate_dataset.py
Deterministic data layer validator for media-market-abm.
Validates schemas, constraints, counts, delimiters, and key mappings across:
- data/sources/bom_weekly_1981_2020.csv
- data/sources/the_numbers_1982_2020.csv
- data/sources/imdb_movies_1982_2020.csv.gz
- data/sources/imdb_talent_credits_pre1982.csv.gz
- data/sources/tmdb_tropes_1982_2020.csv
- data/processed/movies_1982_2020.csv
- data/processed/movie_id_crosswalk.csv
"""

from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"
PROCESSED = ROOT / "data" / "processed"

EXPECTED_SCHEMAS = {
    "bom_weekly_1981_2020.csv": [
        "week_id",
        "rank",
        "release_id",
        "title",
        "distributor",
        "weekly_gross_usd",
        "total_gross_usd",
        "theaters_count",
        "week_in_release",
    ],
    "the_numbers_1982_2020.csv": [
        "year",
        "title",
        "movie_slug",
        "release_date",
        "distributor",
        "genre",
        "mpaa_rating",
        "production_budget_usd",
        "opening_weekend_usd",
        "domestic_gross_usd",
        "international_gross_usd",
        "worldwide_gross_usd",
        "legs",
    ],
    "imdb_movies_1982_2020.csv.gz": [
        "tconst",
        "primary_title",
        "original_title",
        "year",
        "runtime_minutes",
        "genres",
        "imdb_rating",
        "num_votes",
        "director_nconsts",
        "writer_nconsts",
        "cast_nconsts",
    ],
    "imdb_talent_credits_pre1982.csv.gz": [
        "tconst",
        "year",
        "genres",
        "imdb_rating",
        "num_votes",
        "role",
        "nconst",
    ],
    "tmdb_tropes_1982_2020.csv": [
        "the_numbers_slug",
        "year",
        "tmdb_id",
        "wikidata_qid",
        "tropes_core",
    ],
    "movies_1982_2020.csv": [
        "movie_id",
        "imdb_tconst",
        "release_id",
        "year",
        "title",
        "distributor",
        "mpaa_rating",
        "runtime_minutes",
        "genres",
        "production_budget_usd",
        "opening_weekend_usd",
        "domestic_gross_usd",
        "international_gross_usd",
        "worldwide_gross_usd",
        "legs",
        "opening_theaters",
        "max_theaters",
        "imdb_rating",
        "num_votes",
        "tropes_core",
        "director_nconsts",
        "writer_nconsts",
        "cast_nconsts",
    ],
    "movie_id_crosswalk.csv": [
        "movie_id",
        "imdb_tconst",
        "release_id",
        "the_numbers_slug",
        "tmdb_id",
        "wikidata_qid",
        "year",
    ],
}


def read_header_and_rows(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, mode="rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    return fields, rows


def validate() -> bool:
    print("=" * 70)
    print("VALIDATION SUITE: MEDIA MARKET ABM DATA LAYER (STAGE 1)")
    print("=" * 70)
    all_ok = True

    # 1. Verify all files exist
    files_to_check = {
        "bom_weekly_1981_2020.csv": SOURCES / "bom_weekly_1981_2020.csv",
        "the_numbers_1982_2020.csv": SOURCES / "the_numbers_1982_2020.csv",
        "imdb_movies_1982_2020.csv.gz": SOURCES / "imdb_movies_1982_2020.csv.gz",
        "imdb_talent_credits_pre1982.csv.gz": SOURCES / "imdb_talent_credits_pre1982.csv.gz",
        "tmdb_tropes_1982_2020.csv": SOURCES / "tmdb_tropes_1982_2020.csv",
        "movies_1982_2020.csv": PROCESSED / "movies_1982_2020.csv",
        "movie_id_crosswalk.csv": PROCESSED / "movie_id_crosswalk.csv",
    }

    for name, p in files_to_check.items():
        if not p.exists():
            print(f"[FAIL] Missing file: {p}")
            all_ok = False

    if not all_ok:
        return False

    # 2. Check schemas and records
    data_cache: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    for name, p in files_to_check.items():
        fields, rows = read_header_and_rows(p)
        data_cache[name] = (fields, rows)
        expected_fields = EXPECTED_SCHEMAS[name]
        size_mb = p.stat().st_size / (1024 * 1024)

        if fields != expected_fields:
            print(f"[FAIL] Schema mismatch in {name}!")
            print(f"  Expected ({len(expected_fields)}): {expected_fields}")
            print(f"  Got ({len(fields)}): {fields}")
            all_ok = False
        else:
            print(f"[PASS] {name:<35} | {len(rows):>7,} rows | {len(fields):>2} cols | {size_mb:>6.2f} MB")

    # 3. Check exact row counts
    tn_rows = data_cache["the_numbers_1982_2020.csv"][1]
    tropes_rows = data_cache["tmdb_tropes_1982_2020.csv"][1]
    movies_rows = data_cache["movies_1982_2020.csv"][1]
    cw_rows = data_cache["movie_id_crosswalk.csv"][1]

    for name, rlist, exp_count in [
        ("the_numbers_1982_2020.csv", tn_rows, 3900),
        ("tmdb_tropes_1982_2020.csv", tropes_rows, 3900),
        ("movies_1982_2020.csv", movies_rows, 3900),
        ("movie_id_crosswalk.csv", cw_rows, 3900),
    ]:
        if len(rlist) != exp_count:
            print(f"[FAIL] {name} has {len(rlist)} rows (expected {exp_count})")
            all_ok = False
        else:
            print(f"[PASS] {name} exact count: {exp_count:,}")

    # 4. Check uniqueness of movie_id
    movie_ids = [r["movie_id"] for r in movies_rows]
    cw_movie_ids = [r["movie_id"] for r in cw_rows]

    if len(set(movie_ids)) != 3900:
        print(f"[FAIL] movies_1982_2020.csv has non-unique movie_id ({len(set(movie_ids))} unique)")
        all_ok = False
    else:
        print("[PASS] movies_1982_2020.csv movie_id uniqueness: 3,900/3,900")

    if movie_ids != cw_movie_ids:
        print("[FAIL] movie_id alignment mismatch between movies_1982_2020.csv and crosswalk")
        all_ok = False
    else:
        print("[PASS] movie_id 1-to-1 alignment between processed movies and crosswalk")

    # 5. Check 0 rows with Adult
    adult_sources = 0
    for name in ["the_numbers_1982_2020.csv", "imdb_movies_1982_2020.csv.gz", "imdb_talent_credits_pre1982.csv.gz", "movies_1982_2020.csv"]:
        _, rlist = data_cache[name]
        g_col = "genre" if "genre" in rlist[0] else "genres"
        for r in rlist:
            if "Adult" in r.get(g_col, "").split("|"):
                adult_sources += 1

    if adult_sources > 0:
        print(f"[FAIL] Found {adult_sources} rows with Adult genre!")
        all_ok = False
    else:
        print("[PASS] Zero Adult genre occurrences across all datasets: 0 rows")

    # 6. Check list delimiter '|' and absence of ',' and ';' in list columns
    list_col_checks = [
        ("imdb_movies_1982_2020.csv.gz", ["genres", "director_nconsts", "writer_nconsts", "cast_nconsts"]),
        ("imdb_talent_credits_pre1982.csv.gz", ["genres"]),
        ("movies_1982_2020.csv", ["genres", "director_nconsts", "writer_nconsts", "cast_nconsts"]),
    ]

    for fname, cols in list_col_checks:
        _, rlist = data_cache[fname]
        violations = 0
        for r in rlist:
            for col in cols:
                val = r.get(col, "")
                if "," in val or ";" in val:
                    violations += 1
        if violations > 0:
            print(f"[FAIL] Found {violations} comma/semicolon delimiter violations in {fname} ({cols})")
            all_ok = False
        else:
            print(f"[PASS] Strict '|' list delimiter verified for {fname} {cols}")

    # 7. Check preservation of Musical and Western genres
    musical_count = sum(1 for r in movies_rows if "Musical" in r["genres"].split("|"))
    western_count = sum(1 for r in movies_rows if "Western" in r["genres"].split("|"))

    if musical_count != 27 or western_count != 18:
        print(f"[FAIL] Expected 27 Musical and 18 Western films, got Musical={musical_count}, Western={western_count}")
        all_ok = False
    else:
        print(f"[PASS] Preserved genres verified: Musical={musical_count}, Western={western_count}")

    # 8. Check non-negativity of USD metrics and theater counts
    num_neg = 0
    usd_theater_cols = [
        "production_budget_usd",
        "opening_weekend_usd",
        "domestic_gross_usd",
        "international_gross_usd",
        "worldwide_gross_usd",
        "opening_theaters",
        "max_theaters",
    ]
    for r in movies_rows:
        for c in usd_theater_cols:
            val = r.get(c, "").strip()
            if val:
                try:
                    num = float(val)
                    if num < 0:
                        num_neg += 1
                except ValueError:
                    num_neg += 1

    if num_neg > 0:
        print(f"[FAIL] Found {num_neg} negative/malformed values in USD/theater metrics")
        all_ok = False
    else:
        print("[PASS] Non-negativity verified for all USD and theater metrics")

    # 9. Verify House (1986) == tt0091223
    house_m = [r for r in movies_rows if str(r["year"]) == "1986" and r["title"] == "House (1986)"]
    house_cw = [r for r in cw_rows if str(r["year"]) == "1986" and r["the_numbers_slug"] == "House-(1986)"]

    if not house_m or house_m[0]["imdb_tconst"] != "tt0091223" or house_m[0]["movie_id"] != "tt0091223":
        print(f"[FAIL] House (1986) in movies_1982_2020.csv: {house_m}")
        all_ok = False
    elif not house_cw or house_cw[0]["imdb_tconst"] != "tt0091223" or house_cw[0]["tmdb_id"] != "11415.0" and house_cw[0]["tmdb_id"] != "11415":
        print(f"[FAIL] House (1986) in movie_id_crosswalk.csv: {house_cw}")
        all_ok = False
    else:
        print(f"[PASS] House (1986) matched correctly: tt0091223 (Steve Miner comedy-horror, TMDB 11415, Q734604)")

    print("=" * 70)
    print("FINAL RESULT:", "ALL CHECKS PASSED (OK)" if all_ok else "VALIDATION FAILED")
    print("=" * 70)
    return all_ok


def main() -> None:
    ok = validate()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
