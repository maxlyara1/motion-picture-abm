#!/usr/bin/env python3
"""scripts/build_dataset.py
Linear dataset pipeline and deterministic validator for media-market-abm.
Reads exclusively from data/sources/* in a single pass:
- data/sources/bom_weekly_1981_2020.csv
- data/sources/the_numbers_1982_2020.csv
- data/sources/imdb_movies_1982_2020.csv.gz
- data/sources/imdb_talent_credits_pre1982.csv.gz
- data/sources/tmdb_tropes_1982_2020.csv
- data/sources/tmdb_crew_1982_2020.csv

Outputs:
1. data/processed/movies_1982_2020.csv (3,900 rows, 24 columns)
2. data/processed/movie_id_crosswalk.csv (3,900 rows, 7 columns)
"""

from __future__ import annotations

import argparse
import collections
import csv
import gzip
import math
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
PRE1982_PATH = SOURCES / "imdb_talent_credits_pre1982.csv.gz"
TROPES_PATH = SOURCES / "tmdb_tropes_1982_2020.csv"
CREW_PATH = SOURCES / "tmdb_crew_1982_2020.csv"

MOVIES_OUT = PROCESSED / "movies_1982_2020.csv"
CROSSWALK_OUT = PROCESSED / "movie_id_crosswalk.csv"

CREW_DEPT_FIELDS = [
    "dept_production",
    "dept_sound",
    "dept_crew",
    "dept_art",
    "dept_costume_makeup",
    "dept_visual_effects",
    "dept_camera",
    "dept_writing",
    "dept_editing",
    "dept_directing",
    "dept_lighting",
]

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
    "crew_unique",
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

EXPECTED_SCHEMAS: Dict[str, List[str]] = {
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
    "tmdb_crew_1982_2020.csv": [
        "year",
        "movie_slug",
        "tmdb_id",
        "crew_total",
        "crew_unique",
        *CREW_DEPT_FIELDS,
    ],
    "movies_1982_2020.csv": MOVIES_FIELDS,
    "movie_id_crosswalk.csv": CROSSWALK_FIELDS,
}

CANONICAL_IMDB_GENRES: Set[str] = {
    "Action",
    "Adventure",
    "Animation",
    "Biography",
    "Comedy",
    "Crime",
    "Documentary",
    "Drama",
    "Family",
    "Fantasy",
    "Film-Noir",
    "History",
    "Horror",
    "Music",
    "Musical",
    "Mystery",
    "News",
    "Romance",
    "Sci-Fi",
    "Sport",
    "Thriller",
    "War",
    "Western",
}

TN_GENRE_TO_IMDB: Dict[str, str] = {
    "Action": "Action",
    "Adventure": "Adventure",
    "Black Comedy": "Comedy",
    "Comedy": "Comedy",
    "Concert/Performance": "Music",
    "Documentary": "Documentary",
    "Drama": "Drama",
    "Horror": "Horror",
    "Multiple Genres": "Drama",
    "Musical": "Musical",
    "Reality": "Documentary",
    "Romantic Comedy": "Comedy|Romance",
    "Thriller/Suspense": "Thriller",
    "Western": "Western",
}

# Verified non-feature releases on IMDb (IMAX shorts, TV specials, Met Opera broadcasts, compilations)
UNMATCHED_NON_MOVIE_SLUGS: Set[Tuple[str, int]] = {
    ("Richard-Pryor-Here-and-Now", 1983),
    ("Dream-is-Alive-The", 1985),
    ("To-the-Limit", 1989),
    ("Antarctica-(1991-IMAX)", 1991),
    ("Living-Sea-The", 1995),
    ("Thrill-Ride-The-Science-of-Fun", 1997),
    ("Everest-(1998)", 1998),
    ("Mysteries-of-Egypt", 1998),
    ("Galapagos", 1999),
    ("Dolphins-(2000)", 2000),
    ("Magnificent-Desolation", 2005),
    ("Deep-Sea-3D", 2006),
    ("Sea-Monsters-A-Prehistoric-Adventure", 2007),
    ("Toy-Story-3D-Double-Feature", 2009),
    ("Under-the-Sea-3-D", 2009),
    ("Born-to-be-Wild-3D", 2011),
    ("2020-Oscar-Shorts", 2020),
    ("Met-Opera-Agrippina-(2020)", 2020),
    ("Met-Opera-Wozzeck-(2020)", 2020),
}

# Curated verified titleType=='movie' overrides for cross-market renames, multi-year delays, or subtitle mismatches
VERIFIED_SLUG_TCONST_MAP: Dict[Tuple[str, int], str] = {
    ("Smurfs-and-the-Magic-Flute-The", 1983): "tt0074539",
    ("Mad-Max-2-The-Road-Warrior", 1982): "tt0082694",
    ("Friday-the-13th-Part-IV-The-Final-Chapter", 1984): "tt0087298",
    ("Where-the-Boys-Are-84", 1984): "tt0088395",
    ("Friday-the-13th-Part-V-A-New-Beginning", 1985): "tt0089173",
    ("Sesame-Street-Presents-Follow-That-Bird", 1985): "tt0089994",
    ("Jaws-4-The-Revenge-(1987)", 1987): "tt0093300",
    ("Koneko-monogatari", 1989): "tt0097050",
    ("Interview-with-the-Vampire-(1994)", 1994): "tt0110148",
    ("Frankenstein-(1994)", 1994): "tt0109836",
    ("Candyman-Farewell-to-Flesh-(1995)", 1995): "tt0112625",
    ("Supercop", 1996): "tt0104558",
    ("Halloween-H20", 1998): "tt0120694",
    ("Pokemon-The-First-Movie", 1999): "tt0190641",
    ("Pokemon-2000", 2000): "tt0210234",
    ("Artificial-Intelligence-AI", 2001): "tt0212720",
    ("Peter-Pan-Return-to-Neverland", 2002): "tt0280030",
    ("Space-Station", 2002): "tt0290296",
    ("Spy-Kids-2-The-Island-of-Lost-Dreams", 2002): "tt0287717",
    ("X-Men-2-(2003)", 2003): "tt0290334",
    ("Spy-Kids-3-D-Game-Over", 2003): "tt0338459",
    ("SpongeBob-SquarePants-The-Movie", 2004): "tt0345950",
    ("Zathura", 2005): "tt0406375",
    ("Hannah-Montana-and-Miley-Cyrus-Best-of-Both-Worlds-Concert-Tour-(2008)", 2008): "tt1127884",
    ("Underworld-3-Rise-of-the-Lycans", 2009): "tt0834001",
    ("Prince-of-Persia-Sands-of-Time", 2010): "tt0473075",
    ("Wall-Street-2-Money-Never-Sleeps-(2010)", 2010): "tt1027718",
    ("Mr-Poppers-Penguins", 2011): "tt1396218",
    ("Tyler-Perrys-Temptation", 2013): "tt2070862",
    ("Walking-with-Dinosaurs", 2013): "tt1762399",
    ("Dark-Phoenix-(2019)", 2019): "tt6565702",
    ("Star-Wars-The-Rise-of-Skywalker-(2019)", 2019): "tt2527338",
    ("Boku-no-Hiro-Akademia-The-Movie-Hirozu-Raijingu-(Japan)", 2020): "tt11107074",
    ("Pildoras-De-Mi-Novio-Las-(Mexico)", 2020): "tt8976664",
}

ARTICLES = ("the ", "a ", "an ", "el ", "la ", "les ", "le ", "der ", "die ", "das ")
ROMAN_PATTERNS = (
    (re.compile(r"\bviii\b", re.IGNORECASE), "8"),
    (re.compile(r"\bvii\b", re.IGNORECASE), "7"),
    (re.compile(r"\bvi\b", re.IGNORECASE), "6"),
    (re.compile(r"\biv\b", re.IGNORECASE), "4"),
    (re.compile(r"\biii\b", re.IGNORECASE), "3"),
    (re.compile(r"\bii\b", re.IGNORECASE), "2"),
    (re.compile(r"\bix\b", re.IGNORECASE), "9"),
    (re.compile(r"\b(part|episode|ep|vol|volume|chapter)\s+i\b", re.IGNORECASE), r"\g<1> 1"),
    (re.compile(r"\b(part|episode|ep|vol|volume|chapter)\s+v\b", re.IGNORECASE), r"\g<1> 5"),
    (re.compile(r"\b(part|episode|ep|vol|volume|chapter)\s+x\b", re.IGNORECASE), r"\g<1> 10"),
    (re.compile(r"\s+v$", re.IGNORECASE), " 5"),
)
NUMBER_WORDS: Dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "thir13en": "13",
}


def strip_accents(text: str) -> str:
    for src, dst in (
        ("\u00df", "ss"),
        ("\u1e9e", "ss"),
        ("\u00e6", "ae"),
        ("\u00c6", "AE"),
        ("\u0153", "oe"),
        ("\u0152", "OE"),
        ("\u00f8", "o"),
        ("\u00d8", "O"),
        ("\u0142", "l"),
        ("\u0141", "L"),
    ):
        text = text.replace(src, dst)
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def strip_year_suffix(title: str) -> str:
    text = re.sub(
        r"\s*\((?:\d{4}(?:-[A-Za-z0-9\s]+)?|Based on [^)]+|Canada|Mexico|Japan|UK|France|Australia|Spain|Italy|Germany|India|China|South Korea)\)\s*",
        " ",
        (title or "").strip(),
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*\([^a-zA-Z0-9]*\)\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_title(title: str, strip_article: bool = True) -> str:
    text = strip_year_suffix(title)
    text = strip_accents(text).lower()
    text = text.replace("&", " and ")
    text = re.sub(r"\bh2o\b", "h20", text)
    text = re.sub(r"\bvolume\b", "vol", text)
    text = re.sub(r"\b3\s*-\s*d\b", "3d", text)
    for ch in (".", "'", "\u2019", "\u2018", "`"):
        text = text.replace(ch, "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for pat, rep in ROMAN_PATTERNS:
        text = pat.sub(rep, text)
    text = " ".join(NUMBER_WORDS.get(tok, tok) for tok in text.split())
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


def _expand_variants(variants: List[str], seen: Optional[Set[str]] = None) -> List[str]:
    out: List[str] = []
    used = seen if seen is not None else set()
    for cand in variants:
        if not cand:
            continue
        for strip_art in (False, True):
            key = norm_title(cand, strip_article=strip_art)
            if key and key not in used:
                used.add(key)
                out.append(key)
    return out


def candidate_title_key_tiers(raw_title: str) -> Tuple[List[str], List[str]]:
    clean = strip_year_suffix(raw_title)
    no_3d = re.sub(r"\s+(?:3-?d)\s*$", "", clean, flags=re.IGNORECASE).strip()

    tier1_raw = [
        clean,
        re.sub(r"^Star Wars Ep\.\s*[IVX]+:\s*", "", clean),
        clean.replace("Ep. ", "Episode "),
    ]
    tier2_raw = [no_3d]
    no_disney = re.sub(r"^Disney\s+", "", no_3d, flags=re.IGNORECASE).strip()
    if no_disney != no_3d:
        tier2_raw.append(no_disney)
    if ":" in no_3d:
        before_colon, after_colon = (part.strip() for part in no_3d.split(":", 1))
        if len(before_colon) >= 7:
            tier2_raw.append(before_colon)
        if len(after_colon) >= 4:
            tier2_raw.append(after_colon)
    if "\u2019" in no_3d or "'" in no_3d:
        after_possessive = re.sub(r"^.*?(?:\u2019s?|'s?)\s+", "", no_3d).strip()
        if len(after_possessive) >= 4:
            tier2_raw.append(after_possessive)

    seen: Set[str] = set()
    tier1 = _expand_variants(tier1_raw, seen=seen)
    tier2 = _expand_variants(tier2_raw, seen=seen)
    return tier1, tier2


def candidate_title_keys(raw_title: str) -> List[str]:
    tier1, tier2 = candidate_title_key_tiers(raw_title)
    return tier1 + tier2


def load_imdb_index(
    path: Path,
) -> Tuple[
    Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    Dict[str, Dict[str, str]],
]:
    print(f"[IMDB] Loading and indexing movies from {path}...")
    t0 = time.time()
    by_key: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]] = collections.defaultdict(list)
    by_compact: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]] = collections.defaultdict(list)
    by_tconst: Dict[str, Dict[str, str]] = {}

    with gzip.open(path, mode="rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tc = (row.get("tconst") or "").strip()
            if tc:
                by_tconst[tc] = row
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
    print(f"[IMDB] Indexed {len(by_key):,} title-year keys ({len(by_tconst):,} features) in {elapsed:.2f}s")
    return by_key, by_compact, by_tconst


def _score_imdb_candidate(
    votes: int,
    ir: Dict[str, str],
    target_years: Tuple[int, ...],
) -> Tuple[float, int, int]:
    ir_year = int((ir.get("year") or "0").strip() or "0")
    year_dist = min(abs(ir_year - ty) for ty in target_years)
    exact_bonus = 0.2 if ir_year in target_years else 0.0
    has_genres = 1 if (ir.get("genres") or "").strip() else 0
    has_rating = 1 if (ir.get("imdb_rating") or "").strip() else 0
    score = math.log10(votes + 1) - 1.0 * year_dist + exact_bonus + 0.05 * has_genres
    return (score, votes, has_genres + has_rating)


def _search_imdb_window(
    keys: List[str],
    cand_years: List[int],
    target_years: Tuple[int, ...],
    by_key: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    by_compact: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    used_tconsts: Set[str],
) -> Optional[Dict[str, str]]:
    for use_compact in (False, True):
        pool: Dict[str, Tuple[Tuple[float, int, int], Dict[str, str]]] = {}
        index = by_compact if use_compact else by_key
        for cand_year in cand_years:
            for nt in keys:
                lookup_key = nt.replace(" ", "") if use_compact else nt
                if use_compact and len(lookup_key) < 7:
                    continue
                for votes, ir in index.get((lookup_key, cand_year), []):
                    tc = (ir.get("tconst") or "").strip()
                    if not tc or tc in used_tconsts:
                        continue
                    rank = _score_imdb_candidate(votes, ir, target_years)
                    if tc not in pool or rank > pool[tc][0]:
                        pool[tc] = (rank, ir)
        if pool:
            return max(pool.values(), key=lambda item: item[0])[1]
    return None


def match_imdb_row(
    tn_row: Dict[str, str],
    by_key: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    by_compact: Dict[Tuple[str, int], List[Tuple[int, Dict[str, str]]]],
    by_tconst: Dict[str, Dict[str, str]],
    used_tconsts: Set[str],
) -> Optional[Dict[str, str]]:
    year_str = (tn_row.get("year") or "").strip()
    if not year_str.isdigit():
        return None
    year = int(year_str)
    slug = (tn_row.get("movie_slug") or "").strip()
    raw_title = (tn_row.get("title") or "").strip()

    if (slug, year) in UNMATCHED_NON_MOVIE_SLUGS:
        return None

    curated_tc = VERIFIED_SLUG_TCONST_MAP.get((slug, year))
    if curated_tc:
        ir = by_tconst.get(curated_tc)
        if ir is not None and curated_tc not in used_tconsts:
            return ir
        return None

    m_paren = re.search(r"\((\d{4})(?:-[^)]*)?\)\s*$", raw_title)
    paren_year = int(m_paren.group(1)) if m_paren else year
    target_years = (year, paren_year) if paren_year != year else (year,)

    tier1_keys, tier2_keys = candidate_title_key_tiers(raw_title)
    if not tier1_keys and not tier2_keys:
        return None

    primary_years: List[int] = [year]
    if paren_year != year and 1975 <= paren_year <= 2021:
        primary_years.append(paren_year)
    for ty in target_years:
        for delta in (-1, 1):
            if (ty + delta) not in primary_years:
                primary_years.append(ty + delta)

    extended_years: List[int] = []
    for delta in (-2, -3, -4, 2):
        cand = year + delta
        if cand not in primary_years and cand not in extended_years:
            extended_years.append(cand)

    for keys, window in (
        (tier1_keys, primary_years),
        (tier1_keys, extended_years),
        (tier2_keys, primary_years),
        (tier2_keys, extended_years),
    ):
        if not keys:
            continue
        hit = _search_imdb_window(
            keys, window, target_years, by_key, by_compact, used_tconsts
        )
        if hit is not None:
            return hit
    return None


def load_bom_index(
    path: Path,
) -> Tuple[
    Dict[Tuple[str, int], List[Dict[str, Any]]],
    Dict[Tuple[str, int], List[Dict[str, Any]]],
    Dict[str, Tuple[str, str]],
]:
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


def load_tmdb_crew(path: Path) -> Dict[Tuple[str, int], Dict[str, str]]:
    print(f"[CREW] Loading TMDB crew from {path}...")
    t0 = time.time()
    cache: Dict[Tuple[str, int], Dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            slug = (row.get("movie_slug") or "").strip()
            y_str = (row.get("year") or "").strip()
            if slug and y_str.isdigit():
                cache[(slug, int(y_str))] = row
    elapsed = time.time() - t0
    print(f"[CREW] Loaded {len(cache):,} entries in {elapsed:.2f}s")
    return cache


def normalize_fallback_genre(raw_genre: str) -> str:
    clean = (raw_genre or "").strip()
    if not clean or clean == "Adult":
        return ""
    mapped = TN_GENRE_TO_IMDB.get(clean, clean)
    parts = [p.strip() for p in mapped.split("|") if p.strip() in CANONICAL_IMDB_GENRES]
    return "|".join(dict.fromkeys(parts))


def build_datasets() -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    t0 = time.time()
    imdb_by_key, imdb_by_compact, imdb_by_tconst = load_imdb_index(IMDB_PATH)
    bom_by_key, bom_by_compact, _ = load_bom_index(BOM_PATH)
    tropes_cache = load_tmdb_tropes(TROPES_PATH)
    crew_cache = load_tmdb_crew(CREW_PATH)

    with TN_PATH.open(encoding="utf-8", newline="") as f:
        tn_rows = list(csv.DictReader(f))

    if len(tn_rows) != 3900:
        raise ValueError(f"Expected 3,900 rows in {TN_PATH}, got {len(tn_rows)}")

    indexed_tn = list(enumerate(tn_rows))
    order = sorted(
        indexed_tn,
        key=lambda item: (
            1 if (item[1].get("movie_slug", "").strip(), int(item[1]["year"])) in VERIFIED_SLUG_TCONST_MAP else 0,
            float(clean_num(item[1].get("domestic_gross_usd")) or 0.0),
        ),
        reverse=True,
    )

    used_tconsts: Set[str] = set()
    imdb_matches: Dict[int, Optional[Dict[str, str]]] = {}
    for idx, tn_row in order:
        hit = match_imdb_row(
            tn_row, imdb_by_key, imdb_by_compact, imdb_by_tconst, used_tconsts
        )
        if hit is not None:
            used_tconsts.add((hit.get("tconst") or "").strip())
        imdb_matches[idx] = hit

    movies_rows: List[Dict[str, Any]] = []
    crosswalk_rows: List[Dict[str, str]] = []

    stats = {
        "imdb_matched": 0,
        "bom_matched": 0,
        "crew_matched": 0,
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
            genres_list = [
                g.strip() for g in raw_genres.split("|")
                if g.strip() and g.strip() in CANONICAL_IMDB_GENRES
            ]
            genres = "|".join(dict.fromkeys(genres_list))
            imdb_runtime = clean_num(imdb.get("runtime_minutes"), as_int=True)
            imdb_rating = clean_num(imdb.get("imdb_rating"))
            num_votes = clean_num(imdb.get("num_votes"), as_int=True)
            director_nconsts = (imdb.get("director_nconsts") or "").strip()
            writer_nconsts = (imdb.get("writer_nconsts") or "").strip()
            cast_nconsts = (imdb.get("cast_nconsts") or "").strip()

        if not genres and tn.get("genre"):
            genres = normalize_fallback_genre(tn["genre"])

        if "Adult" in genres.split("|"):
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

        crew_entry = crew_cache.get((slug, year), {})
        crew_unique = clean_num(crew_entry.get("crew_unique"), as_int=True)
        if crew_unique:
            stats["crew_matched"] += 1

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
            "crew_unique": crew_unique,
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
        f"(IMDb matched: {stats['imdb_matched']}/3,900, BOM matched: {stats['bom_matched']}/3,900, "
        f"Crew matched: {stats['crew_matched']}/3,900, Adult: {stats['adult_count']})"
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


def _read_header_and_rows(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, mode="rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    return fields, rows


def validate() -> bool:
    print("=" * 70)
    print("VALIDATION SUITE: MEDIA MARKET ABM DATA LAYER")
    print("=" * 70)
    all_ok = True

    files_to_check = {
        "bom_weekly_1981_2020.csv": BOM_PATH,
        "the_numbers_1982_2020.csv": TN_PATH,
        "imdb_movies_1982_2020.csv.gz": IMDB_PATH,
        "imdb_talent_credits_pre1982.csv.gz": PRE1982_PATH,
        "tmdb_tropes_1982_2020.csv": TROPES_PATH,
        "tmdb_crew_1982_2020.csv": CREW_PATH,
        "movies_1982_2020.csv": MOVIES_OUT,
        "movie_id_crosswalk.csv": CROSSWALK_OUT,
    }

    for _, p in files_to_check.items():
        if not p.exists():
            print(f"[FAIL] Missing file: {p}")
            all_ok = False
    if not all_ok:
        return False

    data_cache: Dict[str, Tuple[List[str], List[Dict[str, str]]]] = {}
    for name, p in files_to_check.items():
        fields, rows = _read_header_and_rows(p)
        data_cache[name] = (fields, rows)
        expected_fields = EXPECTED_SCHEMAS[name]
        size_mb = p.stat().st_size / (1024 * 1024)
        if fields != expected_fields:
            print(f"[FAIL] Schema mismatch in {name}: expected {expected_fields}, got {fields}")
            all_ok = False
        else:
            print(f"[PASS] {name:<35} | {len(rows):>7,} rows | {len(fields):>2} cols | {size_mb:>6.2f} MB")

    tn_rows = data_cache["the_numbers_1982_2020.csv"][1]
    tropes_rows = data_cache["tmdb_tropes_1982_2020.csv"][1]
    crew_rows = data_cache["tmdb_crew_1982_2020.csv"][1]
    imdb_rows = data_cache["imdb_movies_1982_2020.csv.gz"][1]
    movies_rows = data_cache["movies_1982_2020.csv"][1]
    cw_rows = data_cache["movie_id_crosswalk.csv"][1]

    for name, rlist, exp_count in [
        ("the_numbers_1982_2020.csv", tn_rows, 3900),
        ("tmdb_tropes_1982_2020.csv", tropes_rows, 3900),
        ("tmdb_crew_1982_2020.csv", crew_rows, 3900),
        ("movies_1982_2020.csv", movies_rows, 3900),
        ("movie_id_crosswalk.csv", cw_rows, 3900),
    ]:
        if len(rlist) != exp_count:
            print(f"[FAIL] {name} has {len(rlist)} rows (expected {exp_count})")
            all_ok = False
        else:
            print(f"[PASS] {name} exact count: {exp_count:,}")

    movie_ids = [r["movie_id"] for r in movies_rows]
    cw_movie_ids = [r["movie_id"] for r in cw_rows]
    if len(set(movie_ids)) != 3900:
        print(f"[FAIL] Non-unique movie_id count: {len(set(movie_ids))}")
        all_ok = False
    else:
        print("[PASS] movies_1982_2020.csv movie_id uniqueness: 3,900/3,900")

    if movie_ids != cw_movie_ids:
        print("[FAIL] movie_id alignment mismatch between movies_1982_2020.csv and crosswalk")
        all_ok = False
    else:
        print("[PASS] movie_id 1-to-1 alignment between processed movies and crosswalk")

    imdb_tconsts_set = {r["tconst"].strip() for r in imdb_rows if r.get("tconst", "").strip()}
    non_empty_tconsts = [r["imdb_tconst"].strip() for r in movies_rows if r.get("imdb_tconst", "").strip()]
    cw_tconsts = [r["imdb_tconst"].strip() for r in cw_rows if r.get("imdb_tconst", "").strip()]

    if len(non_empty_tconsts) != len(set(non_empty_tconsts)) or non_empty_tconsts != cw_tconsts:
        print("[FAIL] Duplicate or misaligned non-empty imdb_tconst values")
        all_ok = False
    else:
        print(f"[PASS] Unique non-empty imdb_tconst verified: {len(non_empty_tconsts):,}/3,900")

    missing_in_source = [tc for tc in non_empty_tconsts if tc not in imdb_tconsts_set]
    if missing_in_source:
        print(f"[FAIL] {len(missing_in_source)} imdb_tconst values absent from IMDb feature source: {missing_in_source[:5]}")
        all_ok = False
    else:
        print("[PASS] 100% of non-empty imdb_tconst verified against IMDb feature source")

    adult_sources = 0
    for name in [
        "the_numbers_1982_2020.csv",
        "imdb_movies_1982_2020.csv.gz",
        "imdb_talent_credits_pre1982.csv.gz",
        "movies_1982_2020.csv",
    ]:
        _, rlist = data_cache[name]
        g_col = "genre" if "genre" in rlist[0] else "genres"
        for r in rlist:
            if "Adult" in (r.get(g_col) or "").split("|"):
                adult_sources += 1
    if adult_sources > 0:
        print(f"[FAIL] Found {adult_sources} rows with Adult genre")
        all_ok = False
    else:
        print("[PASS] Zero Adult genre occurrences across all datasets: 0 rows")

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
            print(f"[FAIL] Found {violations} delimiter violations in {fname} ({cols})")
            all_ok = False
        else:
            print(f"[PASS] Strict '|' list delimiter verified for {fname} {cols}")

    non_canonical_genres: Set[str] = set()
    for r in movies_rows:
        for g in (r.get("genres") or "").split("|"):
            if g and g not in CANONICAL_IMDB_GENRES:
                non_canonical_genres.add(g)
    if non_canonical_genres:
        print(f"[FAIL] Non-canonical genre strings found in movies_1982_2020.csv: {sorted(non_canonical_genres)}")
        all_ok = False
    else:
        print("[PASS] 100% canonical IMDb genre set verified in movies_1982_2020.csv")

    musical_count = sum(1 for r in movies_rows if "Musical" in (r.get("genres") or "").split("|"))
    western_count = sum(1 for r in movies_rows if "Western" in (r.get("genres") or "").split("|"))
    if musical_count < 27 or western_count < 18:
        print(f"[FAIL] Expected Musical >= 27 and Western >= 18, got Musical={musical_count}, Western={western_count}")
        all_ok = False
    else:
        print(f"[PASS] Preserved genres verified: Musical={musical_count}, Western={western_count}")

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
            val = (r.get(c) or "").strip()
            if val:
                try:
                    if float(val) < 0:
                        num_neg += 1
                except ValueError:
                    num_neg += 1
    if num_neg > 0:
        print(f"[FAIL] Found {num_neg} negative or malformed values in USD/theater metrics")
        all_ok = False
    else:
        print("[PASS] Non-negativity verified for all USD and theater metrics")

    crew_num_cols = ["crew_total", "crew_unique", *CREW_DEPT_FIELDS]
    crew_matched = 0
    crew_bad = 0
    crew_keys_aligned = all(
        (c["movie_slug"].strip(), c["year"].strip()) == (t["movie_slug"].strip(), t["year"].strip())
        for c, t in zip(crew_rows, tn_rows)
    )
    if not crew_keys_aligned:
        print("[FAIL] tmdb_crew_1982_2020.csv row order mismatch with the_numbers_1982_2020.csv")
        all_ok = False
    else:
        print("[PASS] tmdb_crew_1982_2020.csv 1-to-1 row alignment verified")

    for r in crew_rows:
        cu_raw = (r.get("crew_unique") or "").strip()
        ct_raw = (r.get("crew_total") or "").strip()
        if cu_raw:
            crew_matched += 1
        for col in crew_num_cols:
            val = (r.get(col) or "").strip()
            if val:
                if not val.isdigit():
                    crew_bad += 1
        if cu_raw.isdigit() and ct_raw.isdigit() and int(cu_raw) > int(ct_raw):
            crew_bad += 1

    movies_crew_vals = [(r.get("crew_unique") or "").strip() for r in movies_rows]
    source_crew_vals = [(r.get("crew_unique") or "").strip() for r in crew_rows]
    if crew_matched < 3850:
        print(f"[FAIL] tmdb_crew_1982_2020.csv matched crew_unique={crew_matched} (< 3,850)")
        all_ok = False
    elif crew_bad > 0:
        print(f"[FAIL] Found {crew_bad} negative, malformed, or inconsistent crew counts")
        all_ok = False
    elif movies_crew_vals != source_crew_vals:
        print("[FAIL] crew_unique mismatch between tmdb_crew_1982_2020.csv and movies_1982_2020.csv")
        all_ok = False
    else:
        print(f"[PASS] TMDB crew verified: {crew_matched:,}/3,900 matched, all 11 departments non-negative")

    house_m = [r for r in movies_rows if str(r["year"]) == "1986" and r["title"] == "House (1986)"]
    house_cw = [r for r in cw_rows if str(r["year"]) == "1986" and r["the_numbers_slug"] == "House-(1986)"]
    if not house_m or house_m[0]["imdb_tconst"] != "tt0091223" or house_m[0]["movie_id"] != "tt0091223":
        print(f"[FAIL] House (1986) in movies_1982_2020.csv: {house_m}")
        all_ok = False
    elif not house_cw or house_cw[0]["imdb_tconst"] != "tt0091223" or house_cw[0]["tmdb_id"] not in {"11415", "11415.0"}:
        print(f"[FAIL] House (1986) in movie_id_crosswalk.csv: {house_cw}")
        all_ok = False
    else:
        print("[PASS] House (1986) matched correctly: tt0091223 (TMDB 11415)")

    print("=" * 70)
    print("FINAL RESULT:", "ALL CHECKS PASSED (OK)" if all_ok else "VALIDATION FAILED")
    print("=" * 70)
    return all_ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and validate media-market-abm processed dataset.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate existing source and processed datasets without rebuilding.",
    )
    args = parser.parse_args()

    if not args.check:
        movies_rows, crosswalk_rows = build_datasets()
        export_files(movies_rows, crosswalk_rows)

    ok = validate()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
