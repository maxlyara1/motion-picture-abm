#!/usr/bin/env python3
"""scripts/parse_the_numbers.py
Financial profile and box office parser for The Numbers (OpusData) films (1982-2020).
Parses data/raw/the_numbers/ into data/sources/the_numbers_1982_2020.csv with 13 columns:
year,title,movie_slug,release_date,distributor,genre,mpaa_rating,production_budget_usd,opening_weekend_usd,domestic_gross_usd,international_gross_usd,worldwide_gross_usd,legs
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = ROOT / "data" / "raw" / "the_numbers"
DEFAULT_OUTPUT_CSV = ROOT / "data" / "sources" / "the_numbers_1982_2020.csv"

FIELDS = [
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
]


def clean_number(val: str) -> Optional[int]:
    """Extract integer from currency or formatted string ($237,000,000 -> 237000000)."""
    if not val:
        return None
    match = re.search(r"\$([\d,]+)", val)
    if match:
        digits = match.group(1).replace(",", "")
        return int(digits)
    digits = re.sub(r"[^\d]", "", val)
    return int(digits) if digits else None


def clean_float(val: str) -> Optional[float]:
    """Extract floating-point number from string (10.19 -> 10.19, 26.9% -> 26.9)."""
    if not val:
        return None
    match = re.search(r"([\d\.]+)", val)
    return float(match.group(1)) if match else None


def extract_slug_from_href(href: str) -> Tuple[str, str]:
    """Extract clean slug and sanitized filename from href link."""
    clean = href.split("#")[0].split("?")[0].strip()
    if "/movie/" in clean:
        clean = clean.split("/movie/")[-1]
    clean = clean.strip("/")
    safe = re.sub(r'[\\/*?:"<>|]', "_", clean)
    return clean, safe


def parse_the_numbers_profile(html_content: str) -> Dict[str, Any]:
    """Parse movie financial profile from The Numbers HTML."""
    soup = BeautifulSoup(html_content, "html.parser")

    result: Dict[str, Any] = {
        "title": None,
        "production_budget_usd": None,
        "opening_weekend_usd": None,
        "domestic_gross_usd": None,
        "international_gross_usd": None,
        "worldwide_gross_usd": None,
        "legs": None,
        "mpaa_rating": None,
    }

    h1 = soup.find("h1")
    if h1:
        result["title"] = h1.get_text(strip=True)

    # Box office metrics table
    for tr in soup.find_all("tr"):
        text = tr.get_text()
        tds = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(tds) >= 2:
            if "Domestic Box Office" in text:
                result["domestic_gross_usd"] = clean_number(tds[1])
            elif "International Box Office" in text:
                result["international_gross_usd"] = clean_number(tds[1])
            elif "Worldwide Box Office" in text:
                result["worldwide_gross_usd"] = clean_number(tds[1])

    # Movie metrics table
    for tr in soup.find_all("tr"):
        tds = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(tds) >= 2:
            k = tds[0].rstrip(":")
            v = tds[1]
            if "Production" in k and "Budget" in k:
                result["production_budget_usd"] = clean_number(v)
            elif "Opening" in k and "Weekend" in k:
                result["opening_weekend_usd"] = clean_number(v)
            elif "Legs" in k:
                result["legs"] = clean_float(v)
            elif "MPA" in k and "Rating" in k:
                mpaa_match = re.match(r"(G|PG-13|PG|NC-17|R)(?:\s+(?:for\s+)?(.*))?", v)
                if mpaa_match:
                    result["mpaa_rating"] = mpaa_match.group(1)
                else:
                    result["mpaa_rating"] = v

    return result


def parse_the_numbers_dataset(raw_dir: Path, output_csv: Path, start_year: int = 1982, end_year: int = 2020) -> int:
    """Parse all top 100 movies per year for start_year-end_year into clean 13-column CSV."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    records: List[Dict[str, Any]] = []
    t0 = time.time()

    for year in range(start_year, end_year + 1):
        rankings_file = raw_dir / f"rankings_{year}.html"
        if not rankings_file.exists():
            raise FileNotFoundError(f"Rankings file not found: {rankings_file}")

        soup = BeautifulSoup(rankings_file.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        table = soup.find("table")
        if not table:
            raise ValueError(f"Table not found in rankings for year {year}")

        rows = table.find_all("tr")[1:101]
        for tr in rows:
            tds = tr.find_all("td")
            if len(tds) < 5:
                continue

            a_tag = tds[1].find("a")
            if not a_tag or not a_tag.get("href"):
                continue

            clean_slug, safe_slug = extract_slug_from_href(a_tag["href"])
            table_title = a_tag.get_text(strip=True)
            release_date = tds[2].get_text(strip=True).replace("\xa0", " ")
            distributor = tds[3].get_text(strip=True).replace("\xa0", " ")
            genre = tds[4].get_text(strip=True).replace("\xa0", " ")

            profile_file = raw_dir / f"{safe_slug}.html"
            if profile_file.exists():
                parsed = parse_the_numbers_profile(profile_file.read_text(encoding="utf-8", errors="ignore"))
            else:
                parsed = {}

            title = parsed.get("title") or table_title

            row = {
                "year": year,
                "title": title,
                "movie_slug": clean_slug,
                "release_date": release_date,
                "distributor": distributor,
                "genre": genre,
                "mpaa_rating": parsed.get("mpaa_rating") or "",
                "production_budget_usd": parsed.get("production_budget_usd") if parsed.get("production_budget_usd") is not None else "",
                "opening_weekend_usd": parsed.get("opening_weekend_usd") if parsed.get("opening_weekend_usd") is not None else "",
                "domestic_gross_usd": parsed.get("domestic_gross_usd") if parsed.get("domestic_gross_usd") is not None else "",
                "international_gross_usd": parsed.get("international_gross_usd") if parsed.get("international_gross_usd") is not None else "",
                "worldwide_gross_usd": parsed.get("worldwide_gross_usd") if parsed.get("worldwide_gross_usd") is not None else "",
                "legs": f"{parsed['legs']:.2f}" if parsed.get("legs") is not None else "",
            }
            records.append(row)

    tmp_out = output_csv.with_suffix(".tmp")
    with tmp_out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)

    tmp_out.replace(output_csv)
    elapsed = time.time() - t0
    print(f"[DONE] Successfully written {len(records):,} records to {output_csv} in {elapsed:.1f}s")
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse The Numbers profiles and rankings into clean CSV.")
    parser.add_argument("--raw-dir", type=str, default=str(DEFAULT_RAW_DIR), help="Path to raw The Numbers HTML dir")
    parser.add_argument("--output-csv", type=str, default=str(DEFAULT_OUTPUT_CSV), help="Path for output CSV")
    parser.add_argument("--start-year", type=int, default=1982, help="Start release year")
    parser.add_argument("--end-year", type=int, default=2020, help="End release year")
    args = parser.parse_args()

    parse_the_numbers_dataset(Path(args.raw_dir), Path(args.output_csv), args.start_year, args.end_year)


if __name__ == "__main__":
    main()
