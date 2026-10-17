#!/usr/bin/env python3
"""Crawl Box Office Mojo weekly charts (1981-2020) into data/processed/bom_weekly_1981_2020.csv.

Raw HTML is cached under data/raw/bom_weekly/ so reruns resume where they stopped.
"""

import csv
import pathlib
import random
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from extract_weekly_boxoffice import parse_bom_weekly_table  # noqa: E402

BASE = pathlib.Path(__file__).resolve().parent.parent
RAW = BASE / "data" / "raw" / "bom_weekly"
RAW.mkdir(parents=True, exist_ok=True)
OUT = BASE / "data" / "processed" / "bom_weekly_1981_2020.csv"
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
    )
}

WEEKS = [f"{y}W{w:02d}" for y in range(1981, 2021) for w in range(1, 54)]
FIELDS = [
    "week_id", "rank", "rank_last_week", "release_id", "title",
    "weekly_gross_usd", "decay_rate_pct", "theaters_count", "theaters_change",
    "per_theater_avg_usd", "total_gross_usd", "week_in_release", "distributor",
]


def fetch(url: str) -> Tuple[int, str]:
    for attempt in range(3):
        proc = subprocess.run(
            [
                "curl", "-s", "--compressed", "--max-time", "12",
                "-A", UA["User-Agent"], "-w", "\n%{http_code}", url,
            ],
            capture_output=True,
            text=True,
        )
        body, _, code = proc.stdout.rpartition("\n")
        if code == "200":
            return 200, body
        if code == "404":
            return 404, ""
        time.sleep(5 * (attempt + 1))
    return 0, ""


def main() -> None:
    rows: List[Dict[str, Any]] = []
    stats = {"ok": 0, "empty": 0, "404": 0, "err": 0}
    first_data_week: str | None = None
    consecutive_notable = 0

    for wk in WEEKS:
        cache = RAW / f"{wk}.html"
        if cache.exists() and cache.stat().st_size > 5000:
            status, html = 200, cache.read_text(errors="replace")
        else:
            status, html = fetch(f"https://www.boxofficemojo.com/weekly/{wk}/")
            if status == 200:
                cache.write_text(html)
            elif status == 404:
                stats["404"] += 1
                continue
            else:
                stats["err"] += 1
                continue

        records = parse_bom_weekly_table(html)
        if records:
            stats["ok"] += 1
            consecutive_notable = 0
            if first_data_week is None:
                first_data_week = wk
            for rec in records:
                rec["week_id"] = wk
                rows.append(rec)
        else:
            stats["empty"] += 1
            consecutive_notable += 1
            if consecutive_notable >= 15 and first_data_week is None:
                print(
                    f"BLOCKED: 15 consecutive weeks without table since {WEEKS[0]} "
                    f"(bot wall or site degraded); aborting without writing {OUT.name}",
                    flush=True,
                )
                sys.exit(2)

        time.sleep(random.uniform(0.8, 1.6))
        done = sum(stats.values())
        if done % 25 == 0:
            print(
                f"progress {done}/{len(WEEKS)} ok={stats['ok']} empty={stats['empty']} "
                f"404={stats['404']} err={stats['err']} rows={len(rows)} first={first_data_week}",
                flush=True,
            )

    with OUT.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(
        f"DONE weeks_ok={stats['ok']} empty={stats['empty']} 404={stats['404']} "
        f"err={stats['err']} rows={len(rows)} first_data_week={first_data_week} out={OUT}",
        flush=True,
    )


if __name__ == "__main__":
    main()
