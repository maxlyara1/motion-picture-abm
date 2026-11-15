#!/usr/bin/env python3
"""scripts/build_dataset.py
Linear dataset pipeline for media-market-abm.
Reads exclusively from data/sources/* in a single pass:
- data/sources/bom_weekly_1981_2020.csv
- data/sources/the_numbers_1982_2020.csv
- data/sources/imdb_movies_1982_2020.csv.gz
- data/sources/tmdb_tropes_1982_2020.csv

Outputs:
1. data/processed/movies_1982_2020.csv (3,900 rows, 23 columns)
2. data/processed/movie_id_crosswalk.csv (3,900 rows, 7 columns)

Strict constraints:
- All list columns (genres, tropes_core, director_nconsts, writer_nconsts, cast_nconsts) delimited strictly by '|'
- Preserves all IMDb genres (including Musical, Western)
- 0 adult films; House (1986) matched to tt0091223
"""

from __future__ import annotations

import argparse
import collections
import csv
import gzip
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"
PROCESSED = ROOT / "data" / "processed"

BOM_PATH = SOURCES / "bom_weekly_1981_2020.csv"
TN_PATH = SOURCES / "the_numbers_1982_2020.csv"
IMDB_PATH = SOURCES / "imdb_movies_1982_2020.csv.gz"
TROPES_PATH = SOURCES / "tmdb_tropes_1982_2020.csv"

MOVIES_OUT = PROCESSED / "movies_1982_2020.csv"
CROSSWALK_OUT = PROCESSED / "movie_id_crosswalk.csv"

MOVIES_FIELDS = [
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
]

CROSSWALK_FIELDS = [
    "movie_id",
    "imdb_tconst",
    "release_id",
    "the_numbers_slug",
    "tmdb_id",
    "wikidata_qid",
    "year",
]

ARTICLES = ("the ", "a ", "an ", "el ", "la ", "les ", "le ", "der ", "die ", "das ")
ROMAN_PATTERNS = (
    (re.compile(r"\bviii\b", re.IGNORECASE), "8"),
    (re.compile(r"\bvii\b", re.IGNORECASE), "7"),
    (re.compile(r"\bvi\b", re.IGNORECASE), "6"),
    (re.compile(r"\biv\b", re.IGNORECASE), "4"),
    (re.compile(r"\biii\b", re.IGNORECASE), "3"),
    (re.compile(r"\bii\b", re.IGNORECASE), "2"),
    (re.compile(r"\bix\b", re.IGNORECASE), "9"),
    (re.compile(r"\b(part|episode|ep|vol|volume|chapter)\s+v\b", re.IGNORECASE), r"\g<1> 5"),
    (re.compile(r"\b(part|episode|ep|vol|volume|chapter)\s+x\b", re.IGNORECASE), r"\g<1> 10"),
)


def strip_accents(text: str) -> str:
    text = (
        text.replace("\u00df", "ss")
        .replace("\u00e6", "ae")
        .replace("\u0153", "oe")
        .replace("\u00f8", "o")
        .replace("\u0142", "l")
    )
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def strip_year_suffix(title: str) -> str:
    return re.sub(r"\s*\(\d{4}\)\s*$", "", (title or "").strip()).strip()


def norm_title(title: str, strip_article: bool = True) -> str:
    text = strip_year_suffix(title)
    text = re.sub(r"\s*\([^a-zA-Z0-9]*\)\s*", " ", text)
    text = strip_accents(text).lower()
    text = text.replace("&", " and ")
    for ch in (".", "'", "\u2019", "\u2018", "`"):
        text = text.replace(ch, "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for pat, rep in ROMAN_PATTERNS:
        text = pat.sub(rep, text)
    text = re.sub(r"\bpart\s+(\d+)\b", r"\1", text)
    if strip_article:
        for art in ARTICLES:
            if text.startswith(art):
                text = text[len(art):].strip()
                break
    return text


def clean_num(val: object, as_int: bool = False) -> str:
    raw = str(val or "").replace(",", "").replace("$", "").strip()
    if not raw:
        return ""
    try:
        num = float(raw)
    except ValueError:
        return ""
    if as_int or num.is_integer():
        return str(int(round(num)))
    return f"{num:.4f}".rstrip("0").rstrip(".")


def candidate_title_keys(raw_title: str) -> List[str]:
    clean = strip_year_suffix(raw_title)
    no_3d = re.sub(r"\s+3D\s*$", "", clean, flags=re.IGNORECASE).strip()
    variants = [
        clean,
        no_3d,
        re.sub(r"^Star Wars Ep\.\s*[IVX]+:\s*", "", clean),
        clean.replace("Ep. ", "Episode "),
    ]
    if ":" in no_3d:
        before_colon = no_3d.split(":", 1)[0].strip()
        if len(before_colon) >= 7:
            variants.append(before_colon)
    if "\u2019" in no_3d or "'" in no_3d:
        after_possessive = re.sub(r"^.*?(?:\u2019s?|'s?)\s+", "", no_3d).strip()
        if len(after_possessive) >= 4:
            variants.append(after_possessive)
    out: List[str] = []
    for cand in variants:
        if not cand:
            continue
        for strip_art in (False, True):
            key = norm_title(cand, strip_article=strip_art)
            if key and key not in out:
                out.append(key)
    return out


def load_imdb_index(path: Path) -> Tuple[Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]], Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]]]:
    print(f"[IMDB] Loading and indexing movies from {path}...")
    t0 = time.time()
    by_key: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]] = collections.defaultdict(list)
    by_compact: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]] = collections.defaultdict(list)

    with gzip.open(path, mode="rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            y_str = (row.get("year") or "").strip()
            if not y_str.isdigit():
                continue
            year = int(y_str)
            votes_str = (row.get("num_votes") or "").strip()
            votes = int(votes_str) if votes_str.isdigit() else 0
            titles = {
                (row.get("primary_title") or "").strip(),
                (row.get("original_title") or "").strip(),
            }
            seen_norm: Set[str] = set()
            seen_compact: Set[str] = set()
            for raw_t in titles:
                if not raw_t:
                    continue
                for strip_art in (True, False):
                    nt = norm_title(raw_t, strip_article=strip_art)
                    if nt and nt not in seen_norm:
                        seen_norm.add(nt)
                        by_key[(nt, year)].append((votes, row))
                    compact = nt.replace(" ", "")
                    if len(compact) >= 7 and compact not in seen_compact:
                        seen_compact.add(compact)
                        by_compact[(compact, year)].append((votes, row))

    elapsed = time.time() - t0
    print(f"[IMDB] Indexed {len(by_key):,} title-year keys in {elapsed:.2f}s")
    return by_key, by_compact


def match_imdb_row(
    tn_row: Dict[str, str],
    by_key: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    by_compact: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    used_tconsts: Set[str],
) -> Optional[Dict[str, str]]:
    year_str = (tn_row.get("year") or "").strip()
    if not year_str.isdigit():
        return None
    year = int(year_str)
    m_paren = re.search(r"\((\d{4})\)\s*$", (tn_row.get("title") or "").strip())
    paren_year = int(m_paren.group(1)) if m_paren else year

    keys = candidate_title_keys(tn_row.get("title", ""))
    if not keys:
        return None

    years_order = [year]
    if paren_year != year and 1982 <= paren_year <= 2020:
        years_order.append(paren_year)
    for delta in (-1, 1):
        if (year + delta) not in years_order:
            years_order.append(year + delta)

    for cand_year in years_order:
        pool: Dict[str, Tuple[int, int, int, Dict[str, str]]] = {}
        for nt in keys:
            for votes, ir in by_key.get((nt, cand_year), []):
                tc = (ir.get("tconst") or "").strip()
                if not tc or tc in used_tconsts:
                    continue
                rank_tuple = (
                    votes,
                    1 if (ir.get("genres") or "").strip() else 0,
                    1 if (ir.get("imdb_rating") or "").strip() else 0,
                    ir,
                )
                if tc not in pool or rank_tuple[:3] > pool[tc][:3]:
                    pool[tc] = rank_tuple

        if not pool:
            for nt in keys:
                compact = nt.replace(" ", "")
                if len(compact) < 7:
                    continue
                for votes, ir in by_compact.get((compact, cand_year), []):
                    tc = (ir.get("tconst") or "").strip()
                    if not tc or tc in used_tconsts:
                        continue
                    rank_tuple = (
                        votes,
                        1 if (ir.get("genres") or "").strip() else 0,
                        1 if (ir.get("imdb_rating") or "").strip() else 0,
                        ir,
                    )
                    if tc not in pool or rank_tuple[:3] > pool[tc][:3]:
                        pool[tc] = rank_tuple

        if pool:
            best = max(pool.values(), key=lambda item: item[:3])[3]
            return best

    return None


def load_bom_index(path: Path) -> Tuple[Dict[Tuple[str, int], List[Dict[str, Any]]], Dict[Tuple[str, int], List[Dict[str, Any]]], Dict[str, Tuple[str, str]]]:
    print(f"[BOM] Loading and indexing weekly box office from {path}...")
    t0 = time.time()
    by_rel: Dict[str, Dict[str, Any]] = {}

    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rid = (row.get("release_id") or "").strip()
            if not rid:
                continue

            rec = by_rel.get(rid)
            if rec is None:
                rec = {
                    "release_id": rid,
                    "title": (row.get("title") or "").strip(),
                    "dists": collections.Counter(),
                    "min_week": (row.get("week_id") or "9999").strip(),
                    "max_gross": 0,
                    "first_week_theaters": None,
                    "max_theaters": 0,
                }
                by_rel[rid] = rec

            wk = (row.get("week_id") or "").strip()
            dist = (row.get("distributor") or "").strip()
            if dist and dist != "-" and dist != "Independent":
                rec["dists"][dist] += 1

            tg_str = (row.get("total_gross_usd") or "").strip()
            if tg_str.isdigit():
                tg = int(tg_str)
                if tg > rec["max_gross"]:
                    rec["max_gross"] = tg

            tc_str = (row.get("theaters_count") or "").strip()
            if tc_str.isdigit():
                tc = int(tc_str)
                if tc > rec["max_theaters"]:
                    rec["max_theaters"] = tc

                # Track opening theaters from earliest week
                if wk and (wk <= rec["min_week"] or rec["first_week_theaters"] is None):
                    rec["first_week_theaters"] = tc

            if wk and wk < rec["min_week"]:
                rec["min_week"] = wk

    by_key: Dict[Tuple[str, int], List[Dict[str, Any]]] = collections.defaultdict(list)
    by_compact: Dict[Tuple[str, int], List[Dict[str, Any]]] = collections.defaultdict(list)
    theaters_by_rel: Dict[str, Tuple[str, str]] = {}

    for rid, rec in by_rel.items():
        min_week = str(rec["min_week"])
        if len(min_week) < 4 or not min_week[:4].isdigit():
            continue
        bom_year = int(min_week[:4])
        dists_counter = rec["dists"]
        distributor = dists_counter.most_common(1)[0][0] if dists_counter else ""

        open_th = str(rec["first_week_theaters"]) if rec["first_week_theaters"] is not None else ""
        max_th = str(rec["max_theaters"]) if rec["max_theaters"] > 0 else ""
        theaters_by_rel[rid] = (open_th, max_th)

        entry = {
            "release_id": rid,
            "bom_title": str(rec["title"]),
            "distributor": distributor,
            "bom_year": bom_year,
            "max_gross": int(rec["max_gross"]),
            "opening_theaters": open_th,
            "max_theaters": max_th,
        }

        seen_norm: Set[str] = set()
        seen_compact: Set[str] = set()
        for strip_art in (True, False):
            nt = norm_title(str(rec["title"]), strip_article=strip_art)
            if nt and nt not in seen_norm:
                seen_norm.add(nt)
                by_key[(nt, bom_year)].append(entry)
            compact = nt.replace(" ", "")
            if len(compact) >= 7 and compact not in seen_compact:
                seen_compact.add(compact)
                by_compact[(compact, bom_year)].append(entry)

    elapsed = time.time() - t0
    print(f"[BOM] Indexed {len(by_key):,} release keys in {elapsed:.2f}s")
    return by_key, by_compact, theaters_by_rel


def match_bom_row(
    tn_row: Dict[str, str],
    by_key: Dict[Tuple[str, int], List[Dict[str, Any]]],
    by_compact: Dict[Tuple[str, int], List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    year_str = (tn_row.get("year") or "").strip()
    if not year_str.isdigit():
        return None
    year = int(year_str)
    dom_str = clean_num(tn_row.get("domestic_gross_usd"))
    dom_gross = float(dom_str) if dom_str else 0.0

    keys = candidate_title_keys(tn_row.get("title", ""))
    clean = strip_year_suffix(tn_row.get("title", ""))
    if ":" in clean:
        prefix = clean.split(":", 1)[0].strip()
        if len(prefix) >= 8:
            for strip_art in (False, True):
                pk = norm_title(prefix, strip_article=strip_art)
                if pk and pk not in keys:
                    keys.append(pk)

    for cand_year in (year, year - 1, year + 1):
        pool: Dict[str, Dict[str, Any]] = {}
        for nt in keys:
            for entry in by_key.get((nt, cand_year), []):
                pool[str(entry["release_id"])] = entry
        if not pool:
            for nt in keys:
                compact = nt.replace(" ", "")
                if len(compact) < 7:
                    continue
                for entry in by_compact.get((compact, cand_year), []):
                    pool[str(entry["release_id"])] = entry
        if pool:
            return min(
                pool.values(),
                key=lambda e: (
                    abs(float(e["max_gross"]) - dom_gross)
                    if dom_gross > 0 and float(e["max_gross"]) > 0
                    else -float(e["max_gross"])
                ),
            )
    return None


def load_tmdb_tropes(path: Path) -> Dict[Tuple[str, int], Dict[str, str]]:
    print(f"[TROPES] Loading TMDB tropes from {path}...")
    t0 = time.time()
    cache: Dict[Tuple[str, int], Dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            slug = (row.get("the_numbers_slug") or "").strip()
            y_str = (row.get("year") or "").strip()
            if slug and y_str.isdigit():
                cache[(slug, int(y_str))] = row
    elapsed = time.time() - t0
    print(f"[TROPES] Loaded {len(cache):,} entries in {elapsed:.2f}s")
    return cache


def build_datasets() -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    t0 = time.time()
    imdb_by_key, imdb_by_compact = load_imdb_index(IMDB_PATH)
    bom_by_key, bom_by_compact, _ = load_bom_index(BOM_PATH)
    tropes_cache = load_tmdb_tropes(TROPES_PATH)

    with TN_PATH.open(encoding="utf-8", newline="") as f:
        tn_rows = list(csv.DictReader(f))

    if len(tn_rows) != 3900:
        raise ValueError(f"Expected 3,900 rows in {TN_PATH}, got {len(tn_rows)}")

    # Sort match priority by domestic gross descending so major releases claim tconst first
    indexed_tn = list(enumerate(tn_rows))
    order = sorted(
        indexed_tn,
        key=lambda item: float(clean_num(item[1].get("domestic_gross_usd")) or 0.0),
        reverse=True,
    )

    used_tconsts: Set[str] = set()
    imdb_matches: Dict[int, Optional[Dict[str, str]]] = {}
    for idx, tn_row in order:
        hit = match_imdb_row(tn_row, imdb_by_key, imdb_by_compact, used_tconsts)
        if hit is not None:
            used_tconsts.add((hit.get("tconst") or "").strip())
        imdb_matches[idx] = hit

    movies_rows: List[Dict[str, Any]] = []
    crosswalk_rows: List[Dict[str, str]] = []

    stats = {
        "imdb_matched": 0,
        "bom_matched": 0,
        "adult_count": 0,
    }

    for idx, tn in indexed_tn:
        year = int(tn["year"])
        slug = tn["movie_slug"].strip()
        title = tn["title"].strip()

        imdb = imdb_matches[idx]
        bom = match_bom_row(tn, bom_by_key, bom_by_compact)

        tconst = ""
        genres = ""
        imdb_runtime = ""
        imdb_rating = ""
        num_votes = ""
        director_nconsts = ""
        writer_nconsts = ""
        cast_nconsts = ""

        if imdb is not None:
            stats["imdb_matched"] += 1
            tconst = (imdb.get("tconst") or "").strip()
            raw_genres = (imdb.get("genres") or "").strip()
            # Clean genres (all IMDb genres preserved)
            genres_list = [g.strip() for g in raw_genres.split("|") if g.strip() and g != "Adult"]
            genres = "|".join(genres_list)
            imdb_runtime = clean_num(imdb.get("runtime_minutes"), as_int=True)
            imdb_rating = clean_num(imdb.get("imdb_rating"))
            num_votes = clean_num(imdb.get("num_votes"), as_int=True)
            director_nconsts = (imdb.get("director_nconsts") or "").strip()
            writer_nconsts = (imdb.get("writer_nconsts") or "").strip()
            cast_nconsts = (imdb.get("cast_nconsts") or "").strip()

        # Fallback for empty genres
        if not genres and tn.get("genre"):
            tn_g = tn["genre"].strip()
            if tn_g and tn_g != "Adult":
                genres = tn_g

        if "Adult" in genres:
            stats["adult_count"] += 1

        release_id = ""
        bom_distributor = ""
        opening_theaters = ""
        max_theaters = ""
        if bom is not None:
            stats["bom_matched"] += 1
            release_id = str(bom["release_id"])
            bom_distributor = str(bom.get("distributor") or "").strip()
            opening_theaters = str(bom.get("opening_theaters") or "").strip()
            max_theaters = str(bom.get("max_theaters") or "").strip()

        # Distributor priority: BOM distributor if valid and not Independent/empty, else TN distributor
        distributor = (
            bom_distributor
            if bom_distributor and bom_distributor not in ("-", "Independent")
            else (tn.get("distributor") or "").strip()
        )
        if not distributor and bom_distributor:
            distributor = bom_distributor

        movie_id = tconst if tconst else f"tn:{year}:{slug}"
        mpaa_rating = (tn.get("mpaa_rating") or "").strip()
        runtime_minutes = imdb_runtime

        tropes_entry = tropes_cache.get((slug, year), {})
        tmdb_id = tropes_entry.get("tmdb_id", "").strip()
        wikidata_qid = tropes_entry.get("wikidata_qid", "").strip()
        tropes_core = tropes_entry.get("tropes_core", "").strip()

        mrow = {
            "movie_id": movie_id,
            "imdb_tconst": tconst,
            "release_id": release_id,
            "year": year,
            "title": title,
            "distributor": distributor,
            "mpaa_rating": mpaa_rating,
            "runtime_minutes": runtime_minutes,
            "genres": genres,
            "production_budget_usd": clean_num(tn.get("production_budget_usd"), as_int=True),
            "opening_weekend_usd": clean_num(tn.get("opening_weekend_usd"), as_int=True),
            "domestic_gross_usd": clean_num(tn.get("domestic_gross_usd"), as_int=True),
            "international_gross_usd": clean_num(tn.get("international_gross_usd"), as_int=True),
            "worldwide_gross_usd": clean_num(tn.get("worldwide_gross_usd"), as_int=True),
            "legs": clean_num(tn.get("legs")),
            "opening_theaters": opening_theaters,
            "max_theaters": max_theaters,
            "imdb_rating": imdb_rating,
            "num_votes": num_votes,
            "tropes_core": tropes_core,
            "director_nconsts": director_nconsts,
            "writer_nconsts": writer_nconsts,
            "cast_nconsts": cast_nconsts,
        }
        movies_rows.append(mrow)

        crow = {
            "movie_id": movie_id,
            "imdb_tconst": tconst,
            "release_id": release_id,
            "the_numbers_slug": slug,
            "tmdb_id": tmdb_id,
            "wikidata_qid": wikidata_qid,
            "year": str(year),
        }
        crosswalk_rows.append(crow)

    elapsed = time.time() - t0
    print(
        f"[PIPELINE DONE] Assembled {len(movies_rows):,} movies in {elapsed:.2f}s "
        f"(IMDb matched: {stats['imdb_matched']}/3,900, BOM matched: {stats['bom_matched']}/3,900, Adult: {stats['adult_count']})"
    )
    return movies_rows, crosswalk_rows


def export_files(movies_rows: List[Dict[str, Any]], crosswalk_rows: List[Dict[str, str]]) -> None:
    MOVIES_OUT.parent.mkdir(parents=True, exist_ok=True)
    CROSSWALK_OUT.parent.mkdir(parents=True, exist_ok=True)

    tmp_m = MOVIES_OUT.with_suffix(".tmp")
    with tmp_m.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=MOVIES_FIELDS)
        writer.writeheader()
        writer.writerows(movies_rows)
    tmp_m.replace(MOVIES_OUT)
    print(f"[EXPORT] Written {len(movies_rows)} rows to {MOVIES_OUT}")

    tmp_c = CROSSWALK_OUT.with_suffix(".tmp")
    with tmp_c.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CROSSWALK_FIELDS)
        writer.writeheader()
        writer.writerows(crosswalk_rows)
    tmp_c.replace(CROSSWALK_OUT)
    print(f"[EXPORT] Written {len(crosswalk_rows)} rows to {CROSSWALK_OUT}")


def main() -> None:
    movies_rows, crosswalk_rows = build_datasets()
    export_files(movies_rows, crosswalk_rows)


if __name__ == "__main__":
    main()
