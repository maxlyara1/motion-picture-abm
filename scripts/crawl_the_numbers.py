"""
scripts/crawl_the_numbers.py
Empirical dataset crawler for The Numbers (1982-2020).
Fetches annual domestic box office rankings (top 100 movies per year)
and financial profiles for each film using parse_the_numbers_profile.
"""

import argparse
import csv
import logging
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

# Ensure workspace root is in sys.path
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

try:
    from scripts.parse_the_numbers import parse_the_numbers_profile
except ImportError:
    from parse_the_numbers import parse_the_numbers_profile

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("the_numbers_crawler")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_thread_local = threading.local()


def get_session() -> requests.Session:
    """Return a thread-local requests.Session configured with retries and pool."""
    if not hasattr(_thread_local, "session"):
        session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=20,
            pool_maxsize=20,
            max_retries=3,
        )
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update(HEADERS)
        _thread_local.session = session
    return _thread_local.session


def fetch_url(
    url: str,
    timeout: int = 30,
    retries: int = 5,
    delay: float = 0.1,
) -> Optional[str]:
    """Fetch URL with retries, exponential backoff, and polite delays."""
    session = get_session()
    for attempt in range(1, retries + 1):
        try:
            if delay > 0:
                time.sleep(delay)
            resp = session.get(url, timeout=timeout)
            if resp.status_code == 200:
                return resp.text
            elif resp.status_code == 429:
                wait_sec = attempt * 4.0
                logger.warning("HTTP 429 rate limit on %s. Backoff %ss (attempt %d/%d)", url, wait_sec, attempt, retries)
                time.sleep(wait_sec)
            elif resp.status_code == 404:
                logger.warning("HTTP 404 not found for %s", url)
                return None
            elif resp.status_code in (403, 500, 502, 503, 504):
                wait_sec = attempt * 2.5
                logger.warning("HTTP %d on %s. Backoff %ss (attempt %d/%d)", resp.status_code, url, wait_sec, attempt, retries)
                time.sleep(wait_sec)
            else:
                resp.raise_for_status()
        except requests.exceptions.RequestException as exc:
            if attempt == retries:
                logger.error("Failed to fetch %s after %d attempts: %s", url, retries, exc)
                return None
            wait_sec = attempt * 2.0
            time.sleep(wait_sec)
    return None


def extract_slug_from_href(href: str) -> Tuple[str, str]:
    """
    Extract clean slug and sanitized filename from an href link.
    Returns (clean_slug, safe_filename_slug).
    """
    clean = href.split("#")[0].split("?")[0].strip()
    if "/movie/" in clean:
        clean = clean.split("/movie/")[-1]
    clean = clean.strip("/")
    safe = re.sub(r'[\\/*?:"<>|]', "_", clean)
    return clean, safe


def download_or_load_rankings(
    year: int,
    raw_dir: Path,
    timeout: int = 30,
) -> Optional[str]:
    """Download rankings HTML or load from cache."""
    cache_file = raw_dir / f"rankings_{year}.html"
    if cache_file.exists() and cache_file.stat().st_size > 1000:
        content = cache_file.read_text(encoding="utf-8", errors="ignore")
        if "<table" in content.lower():
            return content

    url = f"https://www.the-numbers.com/box-office-records/domestic/all-movies/cumulative/released-in-{year}"
    logger.info("Downloading rankings for year %d from %s", year, url)
    content = fetch_url(url, timeout=timeout)
    if content and "<table" in content.lower():
        cache_file.write_text(content, encoding="utf-8")
        return content
    else:
        logger.error("Could not obtain valid rankings HTML for year %d", year)
        return None


def parse_rankings_page(
    html_content: str,
    year: int,
    top_n: int = 100,
) -> List[Dict[str, Any]]:
    """Parse movie rows from rankings page HTML (up to top_n movies)."""
    soup = BeautifulSoup(html_content, "html.parser")
    table = soup.find("table")
    if not table:
        logger.error("No table found in rankings for year %d", year)
        return []

    results = []
    rows = table.find_all("tr")[1:]  # skip header
    for tr in rows:
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue

        rank_text = tds[0].get_text(strip=True).replace(",", "")
        try:
            rank = int(rank_text)
        except ValueError:
            rank = len(results) + 1

        a_tag = tds[1].find("a")
        if not a_tag or not a_tag.get("href"):
            continue

        href = a_tag.get("href")
        if "/movie/" not in href:
            continue

        clean_slug, safe_slug = extract_slug_from_href(href)
        table_title = a_tag.get_text(strip=True)

        results.append({
            "year": year,
            "rank_in_year": rank,
            "movie_slug": clean_slug,
            "safe_slug": safe_slug,
            "url": f"https://www.the-numbers.com/movie/{clean_slug}",
            "table_title": table_title,
        })

        if len(results) >= top_n:
            break

    return results


def fetch_movie_profile_task(
    item: Dict[str, Any],
    raw_dir: Path,
    timeout: int = 30,
    delay: float = 0.1,
) -> Tuple[str, bool, Optional[str]]:
    """Worker task to download a single movie profile if not already cached."""
    safe_slug = item["safe_slug"]
    clean_slug = item["movie_slug"]
    cache_file = raw_dir / f"{safe_slug}.html"

    if cache_file.exists() and cache_file.stat().st_size > 1000:
        return safe_slug, True, cache_file.read_text(encoding="utf-8", errors="ignore")

    content = fetch_url(item["url"], timeout=timeout, delay=delay)
    if content and len(content) > 1000:
        cache_file.write_text(content, encoding="utf-8")
        return safe_slug, True, content
    else:
        return safe_slug, False, None


def crawl_the_numbers(
    start_year: int = 1982,
    end_year: int = 2020,
    top_n: int = 100,
    workers: int = 6,
    delay: float = 0.1,
    raw_dir_path: str = "data/raw/the_numbers",
    output_csv_path: str = "data/processed/the_numbers_profiles_1982_2020.csv",
) -> Path:
    """Main crawler entry point."""
    raw_dir = Path(raw_dir_path)
    raw_dir.mkdir(parents=True, exist_ok=True)

    output_csv = Path(output_csv_path)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Step 1: Downloading/caching rankings for years %d-%d...", start_year, end_year)
    all_ranking_items: List[Dict[str, Any]] = []

    for year in range(start_year, end_year + 1):
        html = download_or_load_rankings(year, raw_dir)
        if not html:
            logger.error("Skipping year %d due to download failure", year)
            continue
        items = parse_rankings_page(html, year, top_n=top_n)
        logger.info("Year %d: parsed %d ranking items", year, len(items))
        all_ranking_items.extend(items)

    logger.info("Total ranking items collected across all years: %d", len(all_ranking_items))

    # Identify unique movies to download
    unique_movies: Dict[str, Dict[str, Any]] = {}
    for item in all_ranking_items:
        slug = item["safe_slug"]
        if slug not in unique_movies:
            unique_movies[slug] = item

    logger.info("Unique movie profiles to fetch/verify: %d", len(unique_movies))

    # Check cache status
    cached_count = sum(
        1 for slug in unique_movies
        if (raw_dir / f"{slug}.html").exists() and (raw_dir / f"{slug}.html").stat().st_size > 500
    )
    needed_count = len(unique_movies) - cached_count
    logger.info("Cached profiles: %d, needing download: %d", cached_count, needed_count)

    # Concurrently fetch uncached profiles
    html_cache: Dict[str, str] = {}
    # First load all already cached
    for slug in unique_movies:
        cache_file = raw_dir / f"{slug}.html"
        if cache_file.exists() and cache_file.stat().st_size > 500:
            html_cache[slug] = cache_file.read_text(encoding="utf-8", errors="ignore")

    uncached_items = [item for slug, item in unique_movies.items() if slug not in html_cache]

    if uncached_items:
        logger.info("Starting concurrent download with %d workers (delay=%0.2fs)...", workers, delay)
        completed = 0
        total = len(uncached_items)
        t0 = time.time()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_to_slug = {
                executor.submit(fetch_movie_profile_task, item, raw_dir, 30, delay): item["safe_slug"]
                for item in uncached_items
            }
            for future in as_completed(future_to_slug):
                safe_slug = future_to_slug[future]
                try:
                    s_slug, success, content = future.result()
                    if success and content:
                        html_cache[s_slug] = content
                    else:
                        logger.warning("Profile not obtained for %s", safe_slug)
                except Exception as exc:
                    logger.error("Error processing %s: %s", safe_slug, exc)

                completed += 1
                if completed % 100 == 0 or completed == total:
                    elapsed = time.time() - t0
                    rate = completed / elapsed if elapsed > 0 else 0
                    logger.info("Progress: %d/%d (%0.1f%%) in %0.1fs (%0.1f req/s)",
                                completed, total, 100.0 * completed / total, elapsed, rate)

    # Step 3: Parse profiles and assemble dataset rows
    logger.info("Step 3: Parsing movie profiles using parse_the_numbers_profile...")
    fieldnames = [
        "year",
        "rank_in_year",
        "movie_slug",
        "title",
        "production_budget_usd",
        "opening_weekend_usd",
        "domestic_gross_usd",
        "international_gross_usd",
        "worldwide_gross_usd",
        "domestic_share_pct",
        "legs",
        "opening_theaters",
        "max_theaters",
        "mpaa_rating",
        "mpaa_reason",
        "runtime_minutes",
    ]

    records: List[Dict[str, Any]] = []
    missing_profiles = 0

    for item in all_ranking_items:
        safe_slug = item["safe_slug"]
        clean_slug = item["movie_slug"]
        html_content = html_cache.get(safe_slug)

        if not html_content:
            missing_profiles += 1
            parsed = {}
        else:
            parsed = parse_the_numbers_profile(html_content)

        title = parsed.get("title") or item["table_title"]

        row = {
            "year": item["year"],
            "rank_in_year": item["rank_in_year"],
            "movie_slug": clean_slug,
            "title": title,
            "production_budget_usd": parsed.get("production_budget_usd"),
            "opening_weekend_usd": parsed.get("opening_weekend_usd"),
            "domestic_gross_usd": parsed.get("domestic_gross_usd"),
            "international_gross_usd": parsed.get("international_gross_usd"),
            "worldwide_gross_usd": parsed.get("worldwide_gross_usd"),
            "domestic_share_pct": parsed.get("domestic_share_pct"),
            "legs": parsed.get("legs"),
            "opening_theaters": parsed.get("opening_theaters"),
            "max_theaters": parsed.get("max_theaters"),
            "mpaa_rating": parsed.get("mpaa_rating"),
            "mpaa_reason": parsed.get("mpaa_reason"),
            "runtime_minutes": parsed.get("runtime_minutes"),
        }
        records.append(row)

    logger.info("Total records assembled: %d (missing profiles: %d)", len(records), missing_profiles)

    # Step 4: Write to CSV
    logger.info("Writing output dataset to %s...", output_csv)
    with output_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    logger.info("Successfully exported %d records to %s", len(records), output_csv)
    return output_csv


def print_quality_report(csv_path: Path):
    """Compute and display quality statistics for the collected dataset."""
    from collections import Counter

    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    total_rows = len(rows)
    unique_slugs = len(set(r["movie_slug"] for r in rows))

    print("=" * 70)
    print("QUALITY REPORT: THE NUMBERS 1982-2020 PROFILES DATASET")
    print("=" * 70)
    print(f"Dataset path: {csv_path}")
    print(f"Total records in CSV: {total_rows:,}")
    print(f"Unique movie slugs: {unique_slugs:,}")
    print(f"Acceptance threshold (>= 2,000): {'PASSED' if total_rows >= 2000 else 'FAILED'}")

    # Year distribution
    year_counts = Counter(r["year"] for r in rows)
    print("\n--- Distribution of Profiles by Year (1982-2020) ---")
    for y in sorted(year_counts.keys(), key=lambda x: int(x) if x.isdigit() else x):
        print(f"  {y}: {year_counts[y]} movies")

    # Metrics coverage
    print("\n--- Financial & Metadata Completeness ---")
    for col in [
        "production_budget_usd",
        "opening_weekend_usd",
        "domestic_gross_usd",
        "international_gross_usd",
        "worldwide_gross_usd",
        "domestic_share_pct",
        "legs",
        "opening_theaters",
        "max_theaters",
        "mpaa_rating",
        "runtime_minutes",
    ]:
        known = sum(1 for r in rows if r.get(col) and r[col].strip() != "")
        pct = 100.0 * known / total_rows if total_rows > 0 else 0
        print(f"Known {col}: {known:,} / {total_rows:,} ({pct:.1f}%)")

    # Sample Profiles
    print("\n--- Sample Parsed Profiles ---")
    sample_indices = [0, total_rows // 2, total_rows - 1]
    for idx in sorted(set(sample_indices)):
        if 0 <= idx < total_rows:
            print(f"\n[Sample Row #{idx + 1}]")
            for k, v in rows[idx].items():
                print(f"  {k}: {v}")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="The Numbers Box Office Crawler (1982-2020)")
    parser.add_argument("--start-year", type=int, default=1982, help="Start release year (default: 1982)")
    parser.add_argument("--end-year", type=int, default=2020, help="End release year (default: 2020)")
    parser.add_argument("--top-n", type=int, default=100, help="Top N movies per year (default: 100)")
    parser.add_argument("--workers", type=int, default=7, help="Parallel download workers (default: 7)")
    parser.add_argument("--delay", type=float, default=0.1, help="Polite delay between requests (default: 0.1s)")
    parser.add_argument("--raw-dir", type=str, default="data/raw/the_numbers", help="Raw HTML cache dir")
    parser.add_argument("--output-csv", type=str, default="data/processed/the_numbers_profiles_1982_2020.csv", help="Processed CSV path")
    args = parser.parse_args()

    csv_path = crawl_the_numbers(
        start_year=args.start_year,
        end_year=args.end_year,
        top_n=args.top_n,
        workers=args.workers,
        delay=args.delay,
        raw_dir_path=args.raw_dir,
        output_csv_path=args.output_csv,
    )

    print_quality_report(csv_path)


if __name__ == "__main__":
    main()
