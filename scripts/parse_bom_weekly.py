#!/usr/bin/env python3
"""scripts/parse_bom_weekly.py
Parser for Box Office Mojo weekly box office HTML tables (1981-2020).
Outputs data/sources/bom_weekly_1981_2020.csv with 9 columns:
week_id,rank,release_id,title,distributor,weekly_gross_usd,total_gross_usd,theaters_count,week_in_release
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = ROOT / "data" / "raw" / "bom_weekly"
DEFAULT_OUTPUT_CSV = ROOT / "data" / "sources" / "bom_weekly_1981_2020.csv"

FIELDS = [
    "week_id",
    "rank",
    "release_id",
    "title",
    "distributor",
    "weekly_gross_usd",
    "total_gross_usd",
    "theaters_count",
    "week_in_release",
]


def clean_int(val: str) -> Optional[int]:
    """Parse integer value accounting for Unicode dashes and formatting."""
    val = val.replace("\u2212", "-").replace("\u2013", "-").strip()
    if not val or val == "-":
        return None
    negative = val.startswith("-")
    digits = re.sub(r"[^\d]", "", val)
    if not digits:
        return None
    res = int(digits)
    return -res if negative else res


def parse_bom_weekly_table(html_content: str, week_id: str) -> List[Dict[str, Any]]:
    """Parse Box Office Mojo weekly chart HTML table into 9-field structured records."""
    soup = BeautifulSoup(html_content, "html.parser")
    table = soup.find("table", class_=lambda c: c and "mojo-body-table" in c) or soup.find("table")
    if not table:
        return []

    records = []
    rows = table.find_all("tr")
    for tr in rows[1:]:
        tds = tr.find_all("td")
        if len(tds) < 11:
            continue

        col_texts = [td.get_text(strip=True) for td in tds]

        # Extract internal release ID (e.g. rl645367297)
        release_link = tds[2].find("a", href=True)
        release_id = ""
        if release_link:
            match = re.search(r"/release/(rl\d+)/", release_link["href"])
            if match:
                release_id = match.group(1)

        distributor = col_texts[10] if col_texts[10] and col_texts[10] != "-" else "Independent"

        records.append({
            "week_id": week_id,
            "rank": clean_int(col_texts[0]) or 0,
            "release_id": release_id,
            "title": col_texts[2],
            "distributor": distributor,
            "weekly_gross_usd": clean_int(col_texts[3]) or 0,
            "total_gross_usd": clean_int(col_texts[8]) or 0,
            "theaters_count": clean_int(col_texts[5]) or 0,
            "week_in_release": clean_int(col_texts[9]) or 1,
        })
    return records


def parse_all_weekly_files(raw_dir: Path, output_csv: Path) -> int:
    """Parse all cached weekly HTML files in raw_dir into output_csv."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    all_files = sorted(raw_dir.glob("*.html"), key=lambda p: p.stem)
    if not all_files:
        raise FileNotFoundError(f"No HTML files found in {raw_dir}")

    total_records = 0
    t0 = time.time()
    tmp_out = output_csv.with_suffix(".tmp")

    with tmp_out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()

        for idx, file_path in enumerate(all_files):
            week_id = file_path.stem
            html_content = file_path.read_text(encoding="utf-8", errors="ignore")
            records = parse_bom_weekly_table(html_content, week_id)
            if records:
                writer.writerows(records)
                total_records += len(records)

            if (idx + 1) % 250 == 0 or (idx + 1) == len(all_files):
                elapsed = time.time() - t0
                print(
                    f"Parsed {idx + 1}/{len(all_files)} weeks ({total_records:,} rows) in {elapsed:.1f}s",
                    flush=True,
                )

    tmp_out.replace(output_csv)
    elapsed = time.time() - t0
    print(f"[DONE] Successfully written {total_records:,} rows to {output_csv} in {elapsed:.1f}s")
    return total_records


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse Box Office Mojo weekly HTML files into clean CSV.")
    parser.add_argument("--raw-dir", type=str, default=str(DEFAULT_RAW_DIR), help="Path to raw BOM weekly HTML dir")
    parser.add_argument("--output-csv", type=str, default=str(DEFAULT_OUTPUT_CSV), help="Destination path for output CSV")
    args = parser.parse_args()

    parse_all_weekly_files(Path(args.raw_dir), Path(args.output_csv))


if __name__ == "__main__":
    main()
