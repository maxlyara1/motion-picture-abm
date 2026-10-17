"""
scripts/parse_the_numbers.py
Financial profile parser for The Numbers (OpusData) films (motion-picture-abm).
Extracts: production budget, box office gross (Domestic/International/Worldwide),
legs multiplier, theater counts, runtime, and MPAA rating.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, Optional
from bs4 import BeautifulSoup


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


def parse_the_numbers_profile(html_content: str) -> Dict[str, Any]:
    """Parse movie financial profile from The Numbers HTML."""
    soup = BeautifulSoup(html_content, "html.parser")
    
    result = {
        "title": None,
        "production_budget_usd": None,
        "opening_weekend_usd": None,
        "domestic_gross_usd": None,
        "international_gross_usd": None,
        "worldwide_gross_usd": None,
        "domestic_share_pct": None,
        "legs": None,
        "opening_theaters": None,
        "max_theaters": None,
        "mpaa_rating": None,
        "mpaa_reason": None,
        "runtime_minutes": None,
    }

    # Movie title
    h1 = soup.find("h1")
    if h1:
        result["title"] = h1.get_text(strip=True)

    # Box office metrics from tables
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
        tds = tr.find_all("td")
        if len(tds) >= 2:
            k = tds[0].get_text(strip=True).rstrip(":")
            v = tds[1].get_text(strip=True)

            if "Production" in k and "Budget" in k:
                result["production_budget_usd"] = clean_number(v)
            elif "Opening" in k and "Weekend" in k:
                result["opening_weekend_usd"] = clean_number(v)
            elif "Domestic Share" in k:
                result["domestic_share_pct"] = clean_float(v)
            elif "Legs" in k:
                result["legs"] = clean_float(v)
            elif "Theater counts" in k:
                theaters_matches = re.findall(r"([\d,]+)\s*(?:opening|max)", v)
                if len(theaters_matches) >= 1:
                    result["opening_theaters"] = int(theaters_matches[0].replace(",", ""))
                if len(theaters_matches) >= 2:
                    result["max_theaters"] = int(theaters_matches[1].replace(",", ""))
            elif "MPA" in k and "Rating" in k:
                # Extract rating (PG-13 / R / G / PG / NC-17) and reason
                mpaa_match = re.match(r"(G|PG-13|PG|NC-17|R)(?:\s+(?:for\s+)?(.*))?", v)
                if mpaa_match:
                    result["mpaa_rating"] = mpaa_match.group(1)
                    result["mpaa_reason"] = mpaa_match.group(2)
                else:
                    result["mpaa_rating"] = v
            elif "Running Time" in k:
                runtime_match = re.search(r"(\d+)\s*minutes", v)
                if runtime_match:
                    result["runtime_minutes"] = int(runtime_match.group(1))

    return result


def main():
    parser = argparse.ArgumentParser(description="The Numbers movie financial profile parser")
    parser.add_argument("--input-file", type=str, required=True, help="Path to profile HTML file")
    parser.add_argument("--output-json", type=str, help="Destination path for output JSON")
    args = parser.parse_args()

    file_path = Path(args.input_file)
    if not file_path.exists():
        print(f"Error: File {file_path} not found")
        return

    raw_html = file_path.read_text(encoding="utf-8", errors="ignore")
    record = parse_the_numbers_profile(raw_html)

    if args.output_json:
        Path(args.output_json).write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Data saved to {args.output_json}")
    else:
        print(json.dumps(record, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
