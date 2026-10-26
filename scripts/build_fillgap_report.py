#!/usr/bin/env python3
"""
build_fillgap_report.py — Render tropes_fillgap.csv as a human eyeball-check table.

For Maxim's manual review of the 319 tconst-less films matched by title+year (25.10.2026).
Groups rows: weak-title / year-off flags first (the ones that need eyes), then clean ok
matches, then no-match. Emits Markdown (Telegram-rich friendly) with a per-row TMDB link,
and saves it next to the CSV as tropes_fillgap_report.md.

Usage: python3 scripts/build_fillgap_report.py [input_csv]
"""
import csv, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_IN = ROOT / "data" / "processed" / "tropes_fillgap.csv"
OUT_MD = ROOT / "data" / "processed" / "tropes_fillgap_report.md"

def main():
    inp = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_IN
    if not inp.exists():
        print(f"no input: {inp}  (run fetch_tropes_fillgap.py first)", file=sys.stderr); sys.exit(2)
    rows = list(csv.DictReader(open(inp, newline="", encoding="utf-8")))

    def flag_of(r):
        if not r.get("tmdb_id"): return "no-match"
        return r.get("flag", "ok") or "ok"

    nomatch = [r for r in rows if flag_of(r) == "no-match"]
    weak = [r for r in rows if flag_of(r) in ("weak-title", "year-off")]
    ok = [r for r in rows if flag_of(r) == "ok"]

    n_kws = lambda r: int(r.get("n_keywords") or 0)
    withkws = sum(1 for r in rows if n_kws(r) > 0)

    def rowline(r, i):
        title = r.get("title", "").strip()
        year = r.get("year", "").strip()
        tm = r.get("tmdb_title", "").strip() or "—"
        my = r.get("match_year", "").strip() or "?"
        d = r.get("year_delta", "").strip() or "?"
        sim = r.get("similarity", "").strip() or "?"
        fl = r.get("flag", "").strip() or "ok"
        url = r.get("tmdb_url", "").strip()
        link = f"[TMDB]({url})" if url else "—"
        return f"| {i} | {title} ({year}) | {tm} ({my}, Δ{d}, sim{sim}, {fl}) | {n_kws(r)} | {link} |"

    lines = []
    lines.append(f"# Добор тропов: 319 фильмов без imdb_tconst — проверка глазами")
    lines.append("")
    lines.append(f"**Всего:** {len(rows)} | **с тропами:** {withkws} | **ok:** {len(ok)} | **weak (требуют внимания):** {len(weak)} | **no-match:** {len(nomatch)}")
    lines.append("")
    lines.append("Столбцы: # | фильм (год из таблицы) | матч TMDB (год матча, Δ лет, схожесть названия, флаг) | кол-во тропов | ссылка.")
    lines.append("Флаги: `ok` — уверенно; `year-off` — год отличается >1 (проверить); `weak-title` — слабое совпадение названия (проверить); `no-match` — не найден.")
    lines.append("")

    def section(title, group):
        lines.append(f"## {title} ({len(group)})")
        lines.append("")
        lines.append("| # | Фильм | Матч TMDB | Тропы | Ссылка |")
        lines.append("|---|-------|-----------|:----:|--------|")
        for i, r in enumerate(group, 1):
            lines.append(rowline(r, i))
        lines.append("")

    section("⚠️ Требует внимания (weak / year-off)", weak)
    section("OK (уверенные матчи)", ok)
    if nomatch:
        section("Не найдены (no-match)", nomatch)

    md = "\n".join(lines)
    OUT_MD.write_text(md, encoding="utf-8")
    print(md)
    print(f"\n[saved] {OUT_MD}", file=sys.stderr)

if __name__ == "__main__":
    main()
