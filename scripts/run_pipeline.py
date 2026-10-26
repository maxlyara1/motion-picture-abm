#!/usr/bin/env python3
"""run_pipeline.py — единая точка входа в пайплайн тропов (ИТМО).

Пайплайн: 3 источника -> feature_table -> тропы TMDB (по tconst + добор gap)
-> объединение -> dataset_full_with_tropes.csv.

Запуск:
  python scripts/run_pipeline.py                 проверка (validate) готового датасета
  python scripts/run_pipeline.py --full          полный прогон (нужен ключ TMDB + egress)
  python scripts/run_pipeline.py --smoke 5       проверка API на 5 фильмах (ключ/прокси)
  python scripts/run_pipeline.py --step NAME     один шаг: build_feature_table | fetch_tropes
                                                 | fetch_tropes_fillgap | retry_nomatch
                                                 | correct_fillgap | build_dataset_full

Каждый шаг — отдельный самостоятельный скрипт (см. README).
"""
import argparse, subprocess, sys, csv, io
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
SOURCES = ["bom_weekly_1982_2020.csv", "imdb_movies_1982_2020.csv", "the_numbers_profiles_1982_2020.csv"]
STEPS = ["build_feature_table", "fetch_tropes", "fetch_tropes_fillgap",
         "retry_nomatch", "correct_fillgap", "build_dataset_full"]
TROPE_COLS = ["tmdb_id", "tmdb_title", "n_keywords", "keyword_names"]


def run(step, extra=None):
    cmd = [sys.executable, f"scripts/{step}.py"] + (extra or [])
    print(f"\n=== [{step}] {' '.join(extra or [])} ===", flush=True)
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit(f"[{step}] failed rc={r.returncode}")


def validate():
    ds = PROC / "dataset_full_with_tropes.csv"
    if not ds.exists():
        print("VALIDATE FAIL: dataset_full_with_tropes.csv not found "
              "(запусти --full или собери датасет)")
        return False
    rows = list(csv.DictReader(io.StringIO(ds.read_text(encoding="utf-8"))))
    fields = list(rows[0].keys())
    withkw = sum(1 for r in rows if r.get("n_keywords", "").strip() and int(r["n_keywords"]) > 0)
    matched = sum(1 for r in rows if r.get("tmdb_id", "").strip())
    ok = True
    print(f"\n=== VALIDATE: dataset_full_with_tropes.csv ===")
    print(f"  rows        : {len(rows)}")
    print(f"  columns     : {len(fields)} (features={len(fields) - len(TROPE_COLS)}, tropes={len(TROPE_COLS)})")
    print(f"  matched TMDB: {matched}")
    print(f"  with tropes : {withkw} ({100 * withkw // len(rows)}%)")
    if len(rows) != 3900:
        print("  ✗ rows != 3900"); ok = False
    for c in TROPE_COLS:
        if c not in fields:
            print(f"  ✗ missing column {c}"); ok = False
    if withkw < 0.97 * len(rows):
        print("  ✗ покрытие тропов < 97%"); ok = False
    print("  columns     :", ", ".join(fields[:6]), "...")
    print("VALIDATE:", "OK" if ok else "FAIL")
    return ok


def main():
    ap = argparse.ArgumentParser(description="Пайплайн тропов ИТМО")
    ap.add_argument("--full", action="store_true", help="полный прогон (TMDB)")
    ap.add_argument("--smoke", type=int, default=0, metavar="N", help="проверить API на N фильмах")
    ap.add_argument("--step", help="запустить один шаг из: " + ", ".join(STEPS))
    args = ap.parse_args()

    if args.step:
        if args.step not in STEPS:
            sys.exit(f"--step должен быть одним из: {', '.join(STEPS)}")
        run(args.step)
        return

    if args.smoke:
        print(f"SMOKE: проверка TMDB (ключ + прокси) на {args.smoke} gap-фильмах")
        run("fetch_tropes_fillgap", ["--limit", str(args.smoke)])
        sys.exit(0)

    if args.full:
        missing = [f for f in SOURCES if not (PROC / f).exists()]
        if missing:
            sys.exit(f"--full: отсутствуют источники: {missing}")
        for s in STEPS:
            run(s)
        sys.exit(0 if validate() else 1)

    # default: только проверка готового датасета
    sys.exit(0 if validate() else 1)


if __name__ == "__main__":
    main()
