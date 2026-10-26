#!/usr/bin/env python3
"""retry_nomatch.py — второй проход по gap-фильмам без tmdb_id.

Импортирует рабочую логику fetch_tropes_fillgap (ключ читает сам, на диске) и
для каждого фильма без tmdb_id пробует улучшенные запросы: чистое заглавие
(без «Ep. VI:», «(YYYY)», «3D»), поиск без года-фильтра, несколько вариантов.
Выбор — через pick_best того же модуля. Совпадения дозаполняют tropes_fillgap.csv.
"""
import importlib.util, csv, io, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FG = ROOT / "scripts" / "fetch_tropes_fillgap.py"
OUT = ROOT / "data" / "processed" / "tropes_fillgap.csv"


def load_fg():
    spec = importlib.util.spec_from_file_location("fgmod", FG)
    fg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fg)
    return fg


def clean_title(t):
    t = re.sub(r"\(\d{4}\)\s*$", "", t.strip())
    t = re.sub(r"\s*3D\b.*$", "", t, flags=re.I)
    t = re.sub(r"\s+Double Feature.*$", "", t, flags=re.I)
    t = re.sub(r"^.*?:\s*", "", t)  # убрать «Ep. VI:», «Wishmaster:» и т.п.
    return t.strip()


def queries_for(title):
    base = clean_title(title)
    qs = []
    for q in [base, base.split(":")[0].strip(), title.split("(")[0].strip()]:
        q = re.sub(r"\s*\(\d{4}\)\s*$", "", q.strip())
        if q:
            qs.append(q)
    # уникальные, сохраняя порядок
    seen, out = set(), []
    for q in qs:
        if q not in seen:
            seen.add(q); out.append(q)
    if not out:
        out = [base]
    return out


def main():
    fg = load_fg()
    rows = list(csv.DictReader(io.StringIO(OUT.read_text(encoding="utf-8"))))
    fields = rows[0].keys() if rows else []
    done = {r["title"] for r in rows}
    todo = [r for r in rows if not r["tmdb_id"].strip()]
    print(f"todo(no tmdb_id): {len(todo)}  (total rows {len(rows)})", file=sys.stderr)

    added = 0
    for i, g in enumerate(todo):
        title, year = g["title"], g["year"]
        picked = None
        for q in queries_for(title):
            try:
                cands = fg.search_candidates(q, year)
            except Exception as e:
                print(f"  [{i+1}/{len(todo)}] search err {q!r}: {e}", file=sys.stderr)
                cands = []
            if not cands:
                # ещё одна попытка без года
                try:
                    cands = fg.search_candidates(q, "")
                except Exception:
                    cands = []
            if not cands:
                time.sleep(1.5)
                continue
            picked = fg.pick_best(title, cands, year, max_delta=3)
            if picked:
                break
            time.sleep(1.0)
        if not picked:
            print(f"  [{i+1}/{len(todo)}] STILL NO-MATCH: {title} ({year})", file=sys.stderr)
            time.sleep(1.0)
            continue
        cid, ctitle, cry, d, sim, flag = picked
        kws = fg.keywords(cid)
        kw_names = "; ".join(n for n, _ in kws)
        kw_ids = "; ".join(str(i2) for _, i2 in kws)
        rec = {
            "title": title, "year": year, "tmdb_id": str(cid), "tmdb_title": ctitle,
            "match_year": cry or "", "year_delta": str(d),
            "similarity": f"{sim:.2f}", "flag": flag,
            "n_keywords": str(len(kws)), "keyword_names": kw_names, "keyword_ids": kw_ids,
            "tmdb_url": f"https://www.themoviedb.org/movie/{cid}",
        }
        rec = {k: rec[k] for k in fields}
        line = ",".join([str(rec.get(k, "")) for k in fields]) + "\n"
        with OUT.open("a", encoding="utf-8") as f:
            f.write(line)
        added += 1
        print(f"  [{i+1}/{len(todo)}] +{title} ({year}) -> tmdb {cid} '{ctitle}' ({cry}, d{d}, sim{sim:.2f}, {flag}) kws={len(kws)}", file=sys.stderr)
        time.sleep(1.0)

    print(f"DONE. added {added} to {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
