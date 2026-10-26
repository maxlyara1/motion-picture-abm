#!/usr/bin/env python3
"""correct_fillgap.py — чистая сборка tropes_fillgap.csv из всех проходов.

Проблема: исходный fillgap записал 319 рядов (15 с пустым tmdb), а 2-й проход
(retry_nomatch) ДОБАВИЛ 11 дублей. Этот скрипт:
  1. группирует все ряды по точному title, оставляя ЛУЧШИЙ (есть tmdb + больше кванков);
  2. применяет 5 ручных исправлений (неправильные совпадения → верные ID + живые ключи);
  3. Toy Story 3D Double Feature оставляет честным no-match (двойной репрокат, не один фильм);
  4. пишет ровно 319 рядов (по одному на фильм).
"""
import importlib.util, csv, io, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FG = ROOT / "scripts" / "fetch_tropes_fillgap.py"
OUT = ROOT / "data" / "processed" / "tropes_fillgap.csv"

# (title, tmdb_id, tmdb_title, match_year, delta, sim, flag) — ручные правильные совпадения
FIX = [
    ("Star Wars Ep. VI: Return of the Jedi (1983)",                     1892,  "Return of the Jedi",                             "1983", 0, 0.98, "ok"),
    ("Boku no Hīrō Akademia The Movie Hīrōzu: Raijingu (2019)",         592350, "My Hero Academia: Heroes Rising",              "2019", 0, 0.80, "ok"),
    ("Home Alone III (1997)",                                           9714,  "Home Alone 3",                                   "1997", 0, 0.70, "ok"),
    ("Wes Craven's Wishmaster (1997)",                                  10351, "Wishmaster",                                     "1997", 0, 0.72, "ok"),
    ("Met Opera — Agrippina (2020)",                                    616154, "The Metropolitan Opera: Agrippina",            "2020", 0, 0.75, "ok"),
    # eye-review 26.10: три реальных ошибки (низкий sim / wrong-id)
    ("Frankenstein (1994)",                                             3036,  "Mary Shelley's Frankenstein",                  "1994", 0, 0.95, "ok"),
    ("Her (2014)",                                                      152601, "Her",                                          "2013", 0, 0.95, "ok"),
    ("Pokemon 2000 (2000)",                                             12599, "Pokémon the Movie 2000",                        "1999", 0, 0.95, "ok"),
]
FIX_IDS = {t: cid for t, cid, *_ in FIX}
NOMATCH_TITLES = {"Toy Story 3D Double Feature (2009)"}  # оставить как no-match


def load_fg():
    spec = importlib.util.spec_from_file_location("fgmod", FG)
    fg = importlib.util.module_from_spec(spec); spec.loader.exec_module(fg)
    return fg


def year_of(title):
    m = re.search(r"\((\d{4})\)\s*$", title)
    return m.group(1) if m else ""


def best_row(rows):
    """Из дублей выбрать: есть tmdb_id -> больше n_keywords -> первый."""
    def score(r):
        nk = 0
        try: nk = int(r["n_keywords"])
        except Exception: nk = 0
        return (1 if r["tmdb_id"].strip() else 0, nk)
    return sorted(rows, key=score, reverse=True)[0]


def main():
    fg = load_fg()
    allrows = list(csv.DictReader(io.StringIO(OUT.read_text(encoding="utf-8"))))
    fields = list(allrows[0].keys())

    groups = {}
    for r in allrows:
        groups.setdefault(r["title"], []).append(r)
    print(f"raw rows: {len(allrows)}  unique titles: {len(groups)}", file=sys.stderr)

    out = []
    fixed_applied, dropped_bad = set(), 0
    for title, rows in groups.items():
        if title in NOMATCH_TITLES:
            out.append({k: "" for k in fields} | {"title": title, "year": year_of(title)})
            continue
        if title in FIX_IDS:
            cid = FIX_IDS[title]
            meta = next(f for f in FIX if f[0] == title)
            _, _, ct, my, d, sim, flag = meta
            kws = fg.keywords(cid)
            rec = {
                "title": title, "year": year_of(title), "tmdb_id": str(cid), "tmdb_title": ct,
                "match_year": my, "year_delta": str(d), "similarity": f"{sim:.2f}", "flag": flag,
                "n_keywords": str(len(kws)),
                "keyword_names": "; ".join(n for n, _ in kws),
                "keyword_ids": "; ".join(str(i2) for _, i2 in kws),
                "tmdb_url": f"https://www.themoviedb.org/movie/{cid}",
            }
            out.append({k: rec[k] for k in fields})
            fixed_applied.add(title)
            continue
        out.append({k: best_row(rows)[k] for k in fields})

    # проверка: все FIX применены
    missing = set(FIX_IDS) - fixed_applied
    if missing:
        print(f"WARN FIX не применён для: {missing}", file=sys.stderr)

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(out)

    total = len(out)
    withkw = [r for r in out if r["n_keywords"].strip() and int(r["n_keywords"]) > 0]
    nomatch = [r for r in out if not r["tmdb_id"].strip()]
    flags = {}
    for r in out:
        flags[r["flag"] or "empty"] = flags.get(r["flag"] or "empty", 0) + 1
    print(f"\nTOTAL rows: {total}  with-kws: {len(withkw)}  no-tmdb: {len(nomatch)}")
    print("flags:", flags)
    print("no-match titles:", [r["title"] for r in nomatch])


if __name__ == "__main__":
    main()
