#!/usr/bin/env python3
"""scripts/crawl_imdb.py
Empirical IMDb Open Datasets processor (1982-2020) for media-market-abm.

Processes local dumps from data/raw/imdb/:
- title.basics.tsv.gz
- title.ratings.tsv.gz
- title.crew.tsv.gz
- title.principals.tsv.gz

Exports:
1. data/sources/imdb_movies_1982_2020.csv.gz (11 columns):
   tconst,primary_title,original_title,year,runtime_minutes,genres,imdb_rating,num_votes,director_nconsts,writer_nconsts,cast_nconsts
2. data/sources/imdb_talent_credits_pre1982.csv.gz (7 columns):
   tconst,year,genres,imdb_rating,num_votes,role,nconst

Strict filters:
- isAdult == '0' and no 'Adult' in genres
- Deduplicate nconst within (tconst, role) preserving billing order
- Delimiter '|' for all list columns (genres, director_nconsts, writer_nconsts, cast_nconsts)
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = ROOT / "data" / "raw" / "imdb"
DEFAULT_MOVIES_OUT = ROOT / "data" / "sources" / "imdb_movies_1982_2020.csv.gz"
DEFAULT_PRE1982_OUT = ROOT / "data" / "sources" / "imdb_talent_credits_pre1982.csv.gz"

USER_AGENT = "Mozilla/5.0 (compatible; media-market-abm/1.0; +https://github.com/maxlyara1/motion-picture-abm)"

MOVIES_FIELDS = [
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
]

PRE1982_FIELDS = [
    "tconst",
    "year",
    "genres",
    "imdb_rating",
    "num_votes",
    "role",
    "nconst",
]


class _ClosingStack:
    """Context manager closing the text wrapper, the gzip stream, and raw file in order."""

    def __init__(self, *handles):
        self.handles = handles

    def __enter__(self):
        return self.handles[0]

    def __exit__(self, *exc):
        for h in self.handles:
            h.close()
        return False


def open_text_out(path: Path, compress: bool = True):
    """Text writer for CSV export; gzip with mtime=0 for byte-stability."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if compress:
        raw = open(path, "wb")
        gz = gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0)
        wrapper = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        return _ClosingStack(wrapper, gz, raw)
    return open(path, mode="w", newline="", encoding="utf-8")


def load_ratings_map(ratings_file: Path) -> Dict[str, Tuple[Optional[float], Optional[int]]]:
    """Stream title.ratings.tsv.gz into in-memory dictionary: tconst -> (rating, votes)."""
    print(f"[RATINGS] Parsing ratings from {ratings_file}...")
    start_time = time.time()
    ratings_map: Dict[str, Tuple[Optional[float], Optional[int]]] = {}

    with gzip.open(ratings_file, mode="rt", encoding="utf-8", errors="replace") as f:
        f.readline()  # skip header
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) >= 3:
                tconst = parts[0]
                try:
                    avg_r = float(parts[1]) if parts[1] != "\\N" else None
                except ValueError:
                    avg_r = None

                try:
                    votes = int(parts[2]) if parts[2] != "\\N" else None
                except ValueError:
                    votes = None

                ratings_map[tconst] = (avg_r, votes)

    elapsed = time.time() - start_time
    print(f"[RATINGS] Loaded {len(ratings_map):,} ratings in {elapsed:.2f}s")
    return ratings_map


def stream_matched_movies(
    basics_file: Path,
    ratings_map: Dict[str, Tuple[Optional[float], Optional[int]]],
    min_year: int = 1982,
    max_year: int = 2020,
    collect_pre: bool = True,
) -> Tuple[List[Dict[str, Any]], Counter, Dict[str, Tuple[int, str, Any, Any]]]:
    """Stream title.basics.tsv.gz: filter feature films by isAdult == '0' and no Adult in genres."""
    print(f"[BASICS] Streaming movies ({min_year}-{max_year}) from {basics_file}...")
    start_time = time.time()

    rows: List[Dict[str, Any]] = []
    pre_movies: Dict[str, Tuple[int, str, Any, Any]] = {}
    year_distribution: Counter = Counter()
    total_scanned_lines = 0

    with gzip.open(basics_file, mode="rt", encoding="utf-8", errors="replace") as in_f:
        in_f.readline()  # header

        for line in in_f:
            total_scanned_lines += 1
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
            runtime_raw = parts[7]
            genres_raw = parts[8]

            if title_type != "movie":
                continue

            # Strict filter: isAdult == '0'
            if is_adult_raw != "0":
                continue

            if not start_year_raw.isdigit():
                continue

            year = int(start_year_raw)
            if year > max_year:
                continue
            if year < min_year and not collect_pre:
                continue

            # Genres cleaning & exclusion of Adult
            if genres_raw == "\\N" or not genres_raw.strip():
                genres_clean = ""
            else:
                raw_list = [g.strip() for g in genres_raw.split(",") if g.strip() and g != "\\N"]
                if "Adult" in raw_list:
                    continue
                genres_clean = "|".join(raw_list)

            rating_info = ratings_map.get(tconst)
            if rating_info:
                avg_rating = rating_info[0] if rating_info[0] is not None else ""
                num_votes = rating_info[1] if rating_info[1] is not None else ""
            else:
                avg_rating = ""
                num_votes = ""

            if year < min_year:
                pre_movies[tconst] = (year, genres_clean, avg_rating, num_votes)
                continue

            runtime_minutes = int(runtime_raw) if runtime_raw.isdigit() else ""

            rows.append({
                "tconst": tconst,
                "primary_title": primary_title,
                "original_title": original_title,
                "year": year,
                "runtime_minutes": runtime_minutes,
                "genres": genres_clean,
                "imdb_rating": avg_rating,
                "num_votes": num_votes,
            })
            year_distribution[year] += 1

    elapsed = time.time() - start_time
    print(f"[BASICS] Matched {len(rows):,} movies ({min_year}-{max_year}) and {len(pre_movies):,} pre-{min_year} in {elapsed:.2f}s")
    return rows, year_distribution, pre_movies


def load_crew(crew_file: Path, wanted: set[str]) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    """Stream title.crew.tsv.gz: deduplicate nconsts preserving billing order."""
    print(f"[CREW] Parsing directors and writers from {crew_file}...")
    start_time = time.time()
    directors: Dict[str, List[str]] = {}
    writers: Dict[str, List[str]] = {}

    with gzip.open(crew_file, mode="rt", encoding="utf-8", errors="replace") as f:
        f.readline()  # header
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 3 or parts[0] not in wanted:
                continue
            tc = parts[0]
            if parts[1] != "\\N":
                ds = [n.strip() for n in parts[1].split(",") if n.strip() and n.strip() != "\\N"]
                if ds:
                    seen_d = set()
                    directors[tc] = [n for n in ds if not (n in seen_d or seen_d.add(n))]
            if parts[2] != "\\N":
                ws = [n.strip() for n in parts[2].split(",") if n.strip() and n.strip() != "\\N"]
                if ws:
                    seen_w = set()
                    writers[tc] = [n for n in ws if not (n in seen_w or seen_w.add(n))]

    elapsed = time.time() - start_time
    print(f"[CREW] Loaded directors for {len(directors):,} and writers for {len(writers):,} in {elapsed:.2f}s")
    return directors, writers


def load_cast(principals_file: Path, wanted: set[str], top_actors: int = 5) -> Dict[str, List[str]]:
    """Stream title.principals.tsv.gz: top-5 cast deduplicated preserving billing order."""
    print(f"[PRINCIPALS] Parsing top-{top_actors} cast from {principals_file}...")
    start_time = time.time()
    cast_by_title: Dict[str, List[Tuple[int, str]]] = {}

    with gzip.open(principals_file, mode="rt", encoding="utf-8", errors="replace") as f:
        f.readline()  # header
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 4:
                continue
            tconst, ordering, nconst, category = parts[0], parts[1], parts[2], parts[3]
            if tconst not in wanted or category not in ("actor", "actress"):
                continue
            if not ordering.isdigit() or int(ordering) > top_actors:
                continue
            cast_by_title.setdefault(tconst, []).append((int(ordering), nconst.strip()))

    cast: Dict[str, List[str]] = {}
    for tc, ord_pairs in cast_by_title.items():
        seen = set()
        cast[tc] = [nc for _, nc in sorted(ord_pairs) if not (nc in seen or seen.add(nc))]

    elapsed = time.time() - start_time
    print(f"[PRINCIPALS] Cast found for {len(cast):,} movies in {elapsed:.2f}s")
    return cast


def export_movies_csv(
    rows: List[Dict[str, Any]],
    directors_map: Dict[str, List[str]],
    writers_map: Dict[str, List[str]],
    cast_map: Dict[str, List[str]],
    output_csv: Path,
) -> int:
    """Write data/sources/imdb_movies_1982_2020.csv.gz with 11 columns."""
    print(f"[EXPORT] Writing {output_csv}...")
    start_time = time.time()
    tmp_path = output_csv.with_name(output_csv.name + ".tmp")

    with open_text_out(tmp_path, compress=output_csv.name.endswith(".gz")) as out_f:
        writer = csv.DictWriter(out_f, fieldnames=MOVIES_FIELDS)
        writer.writeheader()

        for row in rows:
            tc = row["tconst"]
            d_list = directors_map.get(tc, [])
            w_list = writers_map.get(tc, [])
            c_list = cast_map.get(tc, [])

            row["director_nconsts"] = "|".join(d_list)
            row["writer_nconsts"] = "|".join(w_list)
            row["cast_nconsts"] = "|".join(c_list)

            writer.writerow(row)

    tmp_path.replace(output_csv)
    elapsed = time.time() - start_time
    size_mb = output_csv.stat().st_size / (1024 * 1024)
    print(f"[EXPORT DONE] Wrote {len(rows):,} rows ({size_mb:.2f} MB) in {elapsed:.2f}s")
    return len(rows)


def export_pre1982_csv(
    pre_movies: Dict[str, Tuple[int, str, Any, Any]],
    directors_map: Dict[str, List[str]],
    writers_map: Dict[str, List[str]],
    cast_map: Dict[str, List[str]],
    target_nconsts: set[str],
    output_csv: Path,
) -> int:
    """Write data/sources/imdb_talent_credits_pre1982.csv.gz with 7 columns."""
    print(f"[EXPORT PRE-1982] Writing {output_csv}...")
    start_time = time.time()
    tmp_path = output_csv.with_name(output_csv.name + ".tmp")
    n_rows = 0

    with open_text_out(tmp_path, compress=output_csv.name.endswith(".gz")) as out_f:
        writer = csv.DictWriter(out_f, fieldnames=PRE1982_FIELDS)
        writer.writeheader()

        for tconst, (year, genres, avg_rating, num_votes) in pre_movies.items():
            for role, lst in (
                ("director", directors_map.get(tconst, [])),
                ("writer", writers_map.get(tconst, [])),
                ("actor", cast_map.get(tconst, [])),
            ):
                seen_nc = set()
                for nc in lst:
                    if nc in target_nconsts and nc not in seen_nc:
                        seen_nc.add(nc)
                        writer.writerow({
                            "tconst": tconst,
                            "year": year,
                            "genres": genres,
                            "imdb_rating": avg_rating,
                            "num_votes": num_votes,
                            "role": role,
                            "nconst": nc,
                        })
                        n_rows += 1

    tmp_path.replace(output_csv)
    elapsed = time.time() - start_time
    size_mb = output_csv.stat().st_size / (1024 * 1024)
    print(f"[EXPORT PRE-1982 DONE] Wrote {n_rows:,} rows ({size_mb:.2f} MB) in {elapsed:.2f}s")
    return n_rows


def process_imdb(
    raw_dir: Path = DEFAULT_RAW_DIR,
    movies_out: Path = DEFAULT_MOVIES_OUT,
    pre1982_out: Path = DEFAULT_PRE1982_OUT,
    min_year: int = 1982,
    max_year: int = 2020,
) -> None:
    basics_path = raw_dir / "title.basics.tsv.gz"
    ratings_path = raw_dir / "title.ratings.tsv.gz"
    crew_path = raw_dir / "title.crew.tsv.gz"
    principals_path = raw_dir / "title.principals.tsv.gz"

    for p in (basics_path, ratings_path, crew_path, principals_path):
        if not p.exists():
            raise FileNotFoundError(f"Required IMDb dump missing: {p}")

    ratings_map = load_ratings_map(ratings_path)
    rows, year_dist, pre_movies = stream_matched_movies(basics_path, ratings_map, min_year, max_year, collect_pre=True)

    wanted = {r["tconst"] for r in rows}
    all_wanted = wanted | set(pre_movies.keys())

    directors_map, writers_map = load_crew(crew_path, all_wanted)
    cast_map = load_cast(principals_path, all_wanted)

    export_movies_csv(rows, directors_map, writers_map, cast_map, movies_out)

    target_nconsts = (
        {n for t in wanted for n in directors_map.get(t, [])}
        | {n for t in wanted for n in writers_map.get(t, [])}
        | {n for t in wanted for n in cast_map.get(t, [])}
    )
    export_pre1982_csv(pre_movies, directors_map, writers_map, cast_map, target_nconsts, pre1982_out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Process IMDb dumps into clean source datasets.")
    parser.add_argument("--raw-dir", type=str, default=str(DEFAULT_RAW_DIR), help="Path to raw IMDb dumps dir")
    parser.add_argument("--movies-out", type=str, default=str(DEFAULT_MOVIES_OUT), help="Path for movies output CSV.GZ")
    parser.add_argument("--pre1982-out", type=str, default=str(DEFAULT_PRE1982_OUT), help="Path for pre-1982 talent output CSV.GZ")
    parser.add_argument("--min-year", type=int, default=1982, help="Min year")
    parser.add_argument("--max-year", type=int, default=2020, help="Max year")
    args = parser.parse_args()

    process_imdb(
        raw_dir=Path(args.raw_dir),
        movies_out=Path(args.movies_out),
        pre1982_out=Path(args.pre1982_out),
        min_year=args.min_year,
        max_year=args.max_year,
    )


if __name__ == "__main__":
    main()
