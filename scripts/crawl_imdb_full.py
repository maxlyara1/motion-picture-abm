"""
scripts/crawl_imdb_full.py
Complete empirical IMDb Open Datasets crawler and pipeline (1982-2020) for media-market-abm.

Downloads official IMDb dumps from datasets.imdbws.com:
- title.basics.tsv.gz      -> data/raw/imdb/title.basics.tsv.gz
- title.ratings.tsv.gz     -> data/raw/imdb/title.ratings.tsv.gz
- title.crew.tsv.gz        -> data/raw/imdb/title.crew.tsv.gz
- title.principals.tsv.gz  -> data/raw/imdb/title.principals.tsv.gz
- name.basics.tsv.gz       -> data/raw/imdb/name.basics.tsv.gz

Processes and joins records:
- Stream title.ratings.tsv.gz into memory mapping: tconst -> (averageRating, numVotes)
- Stream title.basics.tsv.gz filtering by:
  * titleType == 'movie' (feature films only)
  * startYear in range [min_year, max_year] (default: 1982-2020 inclusive)
- Stream title.crew.tsv.gz: tconst -> director nconsts (for matched movies only)
- Stream title.principals.tsv.gz: tconst -> top-N actor/actress nconsts by ordering
- Stream name.basics.tsv.gz: resolve only the collected nconsts to primary names
- Left joins everything by tconst
- Exports to data/processed/imdb_movies_1982_2020.csv with columns:
  tconst, primary_title, original_title, year, runtime_minutes, genres, is_adult,
  average_rating, num_votes, directors, top5_cast
- Validates data quality: movie count >= 20,000, directors coverage >= 50%, year distribution, sample records.

Use --skip-augment to run the old basics+ratings-only pipeline (no crew/principals/names).
"""

import argparse
import csv
import gzip
import json
import os
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_RAW_DIR = Path("data/raw/imdb")
DEFAULT_PROCESSED_FILE = Path("data/processed/imdb_movies_1982_2020.csv")

IMDB_BASICS_URL = "https://datasets.imdbws.com/title.basics.tsv.gz"
IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_CREW_URL = "https://datasets.imdbws.com/title.crew.tsv.gz"
IMDB_PRINCIPALS_URL = "https://datasets.imdbws.com/title.principals.tsv.gz"
IMDB_NAME_BASICS_URL = "https://datasets.imdbws.com/name.basics.tsv.gz"

MIN_VALID_BASICS_BYTES = 100_000_000      # ~228 MB expected
MIN_VALID_RATINGS_BYTES = 5_000_000       # ~8.7 MB expected
MIN_VALID_CREW_BYTES = 60_000_000         # ~80 MB expected
MIN_VALID_PRINCIPALS_BYTES = 600_000_000  # ~750 MB expected
MIN_VALID_NAME_BASICS_BYTES = 200_000_000 # ~297 MB expected

TOP_ACTORS = 5


def download_dump_if_needed(
    url: str,
    target_path: Path,
    min_valid_bytes: int,
    force_download: bool = False,
    timeout: int = 120,
) -> Path:
    """Download an IMDb TSV GZ dump if missing, incomplete, or forced."""
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if not force_download and target_path.exists():
        existing_size = target_path.stat().st_size
        if existing_size >= min_valid_bytes:
            print(f"[CACHE] {target_path} exists and is valid ({existing_size / (1024 * 1024):.2f} MB). Skipping download.")
            return target_path
        else:
            print(f"[WARN] {target_path} exists but size ({existing_size} bytes) < expected ({min_valid_bytes} bytes). Re-downloading...")

    tmp_path = target_path.with_suffix(target_path.suffix + ".download.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    print(f"[DOWNLOAD] Downloading {url} -> {target_path}...")
    headers = {"User-Agent": "Mozilla/5.0 (compatible; media-market-abm/1.0; +https://github.com/maxlyara1/media-market-abm)"}
    req = urllib.request.Request(url, headers=headers)

    start_time = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content_length_hdr = resp.headers.get("Content-Length")
        total_size = int(content_length_hdr) if content_length_hdr and content_length_hdr.isdigit() else 0
        downloaded = 0
        chunk_size = 1024 * 1024  # 1 MB chunk

        with open(tmp_path, "wb") as out_f:
            while True:
                chunk = resp.read(chunk_size)
                if not chunk:
                    break
                out_f.write(chunk)
                downloaded += len(chunk)
                if total_size > 0:
                    pct = (downloaded / total_size) * 100
                    speed = (downloaded / (1024 * 1024)) / max(time.time() - start_time, 0.001)
                    print(
                        f"\r  Progress: {downloaded / (1024 * 1024):.1f} / {total_size / (1024 * 1024):.1f} MB ({pct:.1f}%) at {speed:.2f} MB/s",
                        end="",
                        flush=True,
                    )
                else:
                    speed = (downloaded / (1024 * 1024)) / max(time.time() - start_time, 0.001)
                    print(
                        f"\r  Progress: {downloaded / (1024 * 1024):.1f} MB at {speed:.2f} MB/s",
                        end="",
                        flush=True,
                    )
        print()

    # Atomically replace target
    tmp_path.replace(target_path)
    final_size = target_path.stat().st_size
    elapsed = time.time() - start_time
    print(f"[DONE] Downloaded {target_path.name} ({final_size / (1024 * 1024):.2f} MB in {elapsed:.2f}s, {final_size / (1024 * 1024) / max(elapsed, 0.001):.2f} MB/s)")
    return target_path


def load_ratings_map(ratings_file: Path) -> Dict[str, Tuple[Optional[float], Optional[int]]]:
    """
    Stream title.ratings.tsv.gz into in-memory dictionary:
    tconst -> (averageRating, numVotes)
    """
    print(f"[RATINGS] Parsing ratings from {ratings_file}...")
    start_time = time.time()
    ratings_map: Dict[str, Tuple[Optional[float], Optional[int]]] = {}

    with gzip.open(ratings_file, mode="rt", encoding="utf-8", errors="replace") as f:
        # First row is header: tconst \t averageRating \t numVotes
        header = f.readline()
        line_count = 0
        for line in f:
            line_count += 1
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) >= 3:
                tconst = parts[0]
                avg_r_str = parts[1]
                votes_str = parts[2]

                try:
                    avg_r = float(avg_r_str) if avg_r_str != "\\N" else None
                except ValueError:
                    avg_r = None

                try:
                    votes = int(votes_str) if votes_str != "\\N" else None
                except ValueError:
                    votes = None

                ratings_map[tconst] = (avg_r, votes)

    elapsed = time.time() - start_time
    print(f"[RATINGS] Loaded {len(ratings_map):,} ratings records in {elapsed:.2f}s ({line_count:,} lines scanned)")
    return ratings_map


def stream_matched_movies(
    basics_file: Path,
    ratings_map: Dict[str, Tuple[Optional[float], Optional[int]]],
    min_year: int,
    max_year: int,
) -> Tuple[List[Dict[str, Any]], Counter]:
    """
    Stream title.basics.tsv.gz, filter movies (min_year-max_year), left-join ratings.
    Returns matched rows in memory (feature films for the window: ~350k rows).
    """
    print(f"[BASICS] Streaming and filtering movies ({min_year}-{max_year}) from {basics_file}...")
    start_time = time.time()

    rows: List[Dict[str, Any]] = []
    year_distribution: Counter = Counter()
    total_scanned_lines = 0

    with gzip.open(basics_file, mode="rt", encoding="utf-8", errors="replace") as in_f:
        # Read header
        header_line = in_f.readline()
        # Header: tconst \t titleType \t primaryTitle \t originalTitle \t isAdult \t startYear \t endYear \t runtimeMinutes \t genres

        for line in in_f:
            total_scanned_lines += 1

            # Ultra-fast substring pre-check: titleType == 'movie' is enclosed in tabs
            if "\tmovie\t" not in line:
                continue

            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 9:
                continue

            tconst = parts[0]
            title_type = parts[1]
            primary_title = parts[2]
            original_title = parts[3]
            is_adult_raw = parts[4]
            start_year_raw = parts[5]
            # end_year = parts[6]
            runtime_raw = parts[7]
            genres_raw = parts[8]

            if title_type != "movie":
                continue

            if not start_year_raw.isdigit():
                continue

            year = int(start_year_raw)
            if year < min_year or year > max_year:
                continue

            # Runtime parsing
            runtime_minutes = int(runtime_raw) if runtime_raw.isdigit() else ""

            # Genres cleaning
            if genres_raw == "\\N" or not genres_raw.strip():
                genres_clean = ""
            else:
                genres_clean = ",".join(g.strip() for g in genres_raw.split(",") if g.strip() and g != "\\N")

            # Adult flag: 0 or 1
            is_adult = 1 if is_adult_raw == "1" else 0

            # Ratings lookup
            rating_info = ratings_map.get(tconst)
            if rating_info:
                avg_rating = rating_info[0] if rating_info[0] is not None else ""
                num_votes = rating_info[1] if rating_info[1] is not None else ""
            else:
                avg_rating = ""
                num_votes = ""

            rows.append(
                {
                    "tconst": tconst,
                    "primary_title": primary_title,
                    "original_title": original_title,
                    "year": year,
                    "runtime_minutes": runtime_minutes,
                    "genres": genres_clean,
                    "is_adult": is_adult,
                    "average_rating": avg_rating,
                    "num_votes": num_votes,
                }
            )
            year_distribution[year] += 1

            if total_scanned_lines % 1_000_000 == 0:
                print(
                    f"  Scanned {total_scanned_lines // 1_000_000:,}M lines... Matched {len(rows):,} movies",
                    end="\r",
                    flush=True,
                )

    elapsed = time.time() - start_time
    print()
    print(f"[BASICS] Matched {len(rows):,} movies in {elapsed:.2f}s (scanned {total_scanned_lines:,} lines)")
    return rows, year_distribution


def load_directors(crew_file: Path, wanted: set) -> Dict[str, List[str]]:
    """Stream title.crew.tsv.gz: tconst -> director nconsts (matched movies only)."""
    print(f"[CREW] Parsing directors from {crew_file}...")
    start_time = time.time()
    directors: Dict[str, List[str]] = {}

    with gzip.open(crew_file, mode="rt", encoding="utf-8", errors="replace") as f:
        # Header: tconst \t directors \t writers
        f.readline()
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 2 or parts[0] not in wanted or parts[1] == "\\N":
                continue
            directors[parts[0]] = [n for n in parts[1].split(",") if n and n != "\\N"]

    elapsed = time.time() - start_time
    print(f"[CREW] Directors found for {len(directors):,} movies in {elapsed:.2f}s")
    return directors


def load_cast(principals_file: Path, wanted: set, top_actors: int = TOP_ACTORS) -> Dict[str, List[str]]:
    """Stream title.principals.tsv.gz: tconst -> top-N actor/actress nconsts by ordering."""
    print(f"[PRINCIPALS] Parsing top-{top_actors} cast from {principals_file}...")
    start_time = time.time()
    cast_by_title: Dict[str, List[Tuple[int, str]]] = {}

    with gzip.open(principals_file, mode="rt", encoding="utf-8", errors="replace") as f:
        # Header: tconst \t ordering \t nconst \t category \t job \t characters
        f.readline()
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 4:
                continue
            tconst, ordering, nconst, category = parts[0], parts[1], parts[2], parts[3]
            if tconst not in wanted or category not in ("actor", "actress"):
                continue
            if not ordering.isdigit() or int(ordering) > top_actors:
                continue
            cast_by_title.setdefault(tconst, []).append((int(ordering), nconst))

    cast = {t: [n for _, n in sorted(v)] for t, v in cast_by_title.items()}
    elapsed = time.time() - start_time
    print(f"[PRINCIPALS] Cast found for {len(cast):,} movies in {elapsed:.2f}s")
    return cast


def load_names(names_file: Path, wanted_nconsts: set) -> Dict[str, str]:
    """Stream name.basics.tsv.gz: nconst -> primaryName (only the collected nconsts)."""
    print(f"[NAMES] Resolving {len(wanted_nconsts):,} names from {names_file}...")
    start_time = time.time()
    names: Dict[str, str] = {}

    with gzip.open(names_file, mode="rt", encoding="utf-8", errors="replace") as f:
        # Header: nconst \t primaryName \t birthName \t ...
        f.readline()
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) >= 2 and parts[0] in wanted_nconsts:
                names[parts[0]] = parts[1]
                if len(names) == len(wanted_nconsts):
                    break

    elapsed = time.time() - start_time
    print(f"[NAMES] Resolved {len(names):,} names in {elapsed:.2f}s")
    return names


def export_csv(
    rows: List[Dict[str, Any]],
    directors_map: Dict[str, List[str]],
    cast_map: Dict[str, List[str]],
    names_map: Dict[str, str],
    output_csv: Path,
) -> Dict[str, Any]:
    """Write the final CSV, joining director/cast nconsts to primary names."""
    print(f"[EXPORT] Writing {output_csv}...")
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    csv_fields = [
        "tconst",
        "primary_title",
        "original_title",
        "year",
        "runtime_minutes",
        "genres",
        "is_adult",
        "average_rating",
        "num_votes",
        "directors",
        "top5_cast",
    ]

    movies_with_ratings = 0
    movies_with_directors = 0
    movies_with_cast = 0
    sample_records: List[Dict[str, Any]] = []

    tmp_path = output_csv.with_suffix(".tmp.csv")
    with open(tmp_path, mode="w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=csv_fields)
        writer.writeheader()

        for row in rows:
            tconst = row["tconst"]
            if row["average_rating"] != "" or row["num_votes"] != "":
                movies_with_ratings += 1

            d_names = [names_map[n] for n in directors_map.get(tconst, []) if n in names_map]
            c_names = [names_map[n] for n in cast_map.get(tconst, []) if n in names_map]
            row["directors"] = "; ".join(d_names)
            row["top5_cast"] = "; ".join(c_names)
            movies_with_directors += bool(d_names)
            movies_with_cast += bool(c_names)

            writer.writerow(row)
            if len(sample_records) < 5:
                sample_records.append(dict(row))

    tmp_path.replace(output_csv)

    total = len(rows)
    print(
        f"[EXPORT COMPLETE] {total:,} movies | ratings {movies_with_ratings:,} "
        f"({movies_with_ratings / max(total, 1) * 100:.1f}%) | directors {movies_with_directors:,} "
        f"({movies_with_directors / max(total, 1) * 100:.1f}%) | cast {movies_with_cast:,} "
        f"({movies_with_cast / max(total, 1) * 100:.1f}%)"
    )
    return {
        "output_csv": str(output_csv),
        "total_movies": total,
        "movies_with_ratings": movies_with_ratings,
        "movies_with_directors": movies_with_directors,
        "movies_with_cast": movies_with_cast,
        "sample_records": sample_records,
    }


def main():
    parser = argparse.ArgumentParser(description="Full IMDb Movies Dataset Crawler & Processor (1982-2020)")
    parser.add_argument("--min-year", type=int, default=1982, help="Minimum release year (default: 1982)")
    parser.add_argument("--max-year", type=int, default=2020, help="Maximum release year (default: 2020)")
    parser.add_argument("--raw-dir", type=str, default=str(DEFAULT_RAW_DIR), help="Directory for raw IMDb dumps")
    parser.add_argument("--output-csv", type=str, default=str(DEFAULT_PROCESSED_FILE), help="Output path for processed CSV")
    parser.add_argument("--force-download", action="store_true", help="Force re-download even if files exist")
    parser.add_argument(
        "--skip-augment",
        action="store_true",
        help="Basics+ratings only (no crew/principals/name.basics, no directors/top5_cast columns)",
    )
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    output_csv = Path(args.output_csv)

    basics_path = raw_dir / "title.basics.tsv.gz"
    ratings_path = raw_dir / "title.ratings.tsv.gz"

    # Step 1: Download dumps
    download_dump_if_needed(IMDB_RATINGS_URL, ratings_path, MIN_VALID_RATINGS_BYTES, args.force_download)
    download_dump_if_needed(IMDB_BASICS_URL, basics_path, MIN_VALID_BASICS_BYTES, args.force_download)

    crew_path = principals_path = names_path = None
    if not args.skip_augment:
        download_dump_if_needed(IMDB_CREW_URL, raw_dir / "title.crew.tsv.gz", MIN_VALID_CREW_BYTES, args.force_download)
        download_dump_if_needed(IMDB_PRINCIPALS_URL, raw_dir / "title.principals.tsv.gz", MIN_VALID_PRINCIPALS_BYTES, args.force_download)
        download_dump_if_needed(IMDB_NAME_BASICS_URL, raw_dir / "name.basics.tsv.gz", MIN_VALID_NAME_BASICS_BYTES, args.force_download)
        crew_path = raw_dir / "title.crew.tsv.gz"
        principals_path = raw_dir / "title.principals.tsv.gz"
        names_path = raw_dir / "name.basics.tsv.gz"

    # Step 2: Load ratings
    ratings_map = load_ratings_map(ratings_path)

    # Step 3: Stream, filter, join ratings
    rows, year_distribution = stream_matched_movies(basics_path, ratings_map, args.min_year, args.max_year)
    wanted = {row["tconst"] for row in rows}

    # Step 4: Crew + cast + names
    if args.skip_augment:
        directors_map: Dict[str, List[str]] = {}
        cast_map: Dict[str, List[str]] = {}
        names_map: Dict[str, str] = {}
    else:
        directors_map = load_directors(crew_path, wanted)
        cast_map = load_cast(principals_path, wanted)
        needed_nconsts = {n for v in directors_map.values() for n in v} | {n for v in cast_map.values() for n in v}
        names_map = load_names(names_path, needed_nconsts)

    # Step 5: Export
    stats = export_csv(rows, directors_map, cast_map, names_map, output_csv)

    # Step 6: Quality assertions
    total = stats["total_movies"]
    print("\n" + "=" * 60)
    print("QUALITY CHECK REPORT:")
    print(f"Total movies processed: {total:,}")
    if total < 20_000:
        print(f"FAILED: Movie count {total:,} < 20,000 threshold!")
        sys.exit(1)
    else:
        print(f"PASSED: Movie count {total:,} >= 20,000 threshold.")

    if not args.skip_augment:
        coverage = stats["movies_with_directors"] / max(total, 1)
        if coverage < 0.5:
            print(f"FAILED: directors coverage {coverage * 100:.1f}% < 50% (corrupt dumps?)")
            sys.exit(1)
        else:
            print(f"PASSED: directors coverage {coverage * 100:.1f}% >= 50%.")

    years_sorted = sorted(year_distribution.keys())
    min_matched_year = years_sorted[0] if years_sorted else None
    max_matched_year = years_sorted[-1] if years_sorted else None

    print(f"Year coverage: {min_matched_year} - {max_matched_year}")
    print(f"\nYear Distribution ({args.min_year}-{args.max_year}):")
    for yr in years_sorted:
        print(f"  {yr}: {year_distribution[yr]:>6,} movies")

    print("\nSample Records:")
    print(json.dumps(stats["sample_records"][:3], indent=2, ensure_ascii=False))
    print("=" * 60)


if __name__ == "__main__":
    main()
