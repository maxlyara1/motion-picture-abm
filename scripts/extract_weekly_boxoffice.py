"""
scripts/extract_weekly_boxoffice.py
Parser for Box Office Mojo weekly box office tables (motion-picture-abm).
Extracts: gross, screen counts, theater change deltas, decay rate, distributor, and release ID.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup


def clean_int(val: str) -> Optional[int]:
    """Parse and clean integer values accounting for negative numbers and Unicode dashes."""
    val = val.replace("\u2212", "-").replace("\u2013", "-").strip()
    if not val or val == "-":
        return None
    negative = val.startswith("-")
    digits = re.sub(r"[^\d]", "", val)
    if not digits:
        return None
    res = int(digits)
    return -res if negative else res


def clean_float(val: str) -> Optional[float]:
    """Parse and clean floating-point values and percentages with Unicode minus signs."""
    val_clean = (
        val.replace("%", "")
        .replace("+", "")
        .replace("$", "")
        .replace(",", "")
        .replace("\u2212", "-")
        .replace("\u2013", "-")
        .strip()
    )
    if not val_clean or val_clean == "-":
        return None
    try:
        return float(val_clean)
    except ValueError:
        return None


def parse_bom_weekly_table(html_content: str) -> List[Dict[str, Any]]:
    """Parse Box Office Mojo weekly chart HTML table into structured records."""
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
        release_id = None
        if release_link:
            match = re.search(r"/release/(rl\d+)/", release_link["href"])
            if match:
                release_id = match.group(1)

        records.append({
            "rank": clean_int(col_texts[0]),
            "rank_last_week": clean_int(col_texts[1]),
            "release_id": release_id,
            "title": col_texts[2],
            "weekly_gross_usd": clean_int(col_texts[3]) or 0,
            "decay_rate_pct": clean_float(col_texts[4]),
            "theaters_count": clean_int(col_texts[5]) or 0,
            "theaters_change": clean_int(col_texts[6]),
            "per_theater_avg_usd": clean_int(col_texts[7]) or 0,
            "total_gross_usd": clean_int(col_texts[8]) or 0,
            "week_in_release": clean_int(col_texts[9]) or 1,
            "distributor": col_texts[10] if col_texts[10] != "-" else "Independent",
        })
    return records


def main():
    parser = argparse.ArgumentParser(description="Box Office Mojo weekly chart parser")
    parser.add_argument("--input-file", type=str, required=True, help="Path to weekly chart HTML file")
    parser.add_argument("--output-json", type=str, help="Destination path for output JSON")
    args = parser.parse_args()

    file_path = Path(args.input_file)
    if not file_path.exists():
        print(f"Error: File {file_path} not found")
        return

    raw_html = file_path.read_text(encoding="utf-8", errors="ignore")
    records = parse_bom_weekly_table(raw_html)
    print(f"Successfully extracted {len(records)} records")

    if args.output_json:
        Path(args.output_json).write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Data saved to {args.output_json}")
    else:
        print(json.dumps(records[:3], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
