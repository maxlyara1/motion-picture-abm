"""Сборка единого датасета: feature_table (3900 фильмов) + тропы TMDB.

Join:
  - 3581 фильм с imdb_tconst -> tropes.csv по imdb_tconst
  - 319 gap-фильмов (пустой tconst) -> tropes_fillgap.csv по (title, year)
Результат: все 33 колонки feature_table + tmdb_id, n_keywords, keyword_names, tmdb_title.
"""
import csv, io
from pathlib import Path

DATA = Path("data/processed")
FT = DATA / "feature_table_1982_2020.csv"
TROPES = DATA / "tropes.csv"
FILLGAP = DATA / "tropes_fillgap.csv"
OUT = DATA / "dataset_full_with_tropes.csv"

ft = list(csv.DictReader(io.StringIO(FT.read_text(encoding="utf-8"))))
ft_fields = list(ft[0].keys())

# index tropes by tconst
by_tconst = {}
for r in csv.DictReader(io.StringIO(TROPES.read_text(encoding="utf-8"))):
    by_tconst[r["imdb_tconst"].strip()] = r

# index fillgap: by (title, year) primary, by title-only fallback
by_key = {}
by_title = {}
for r in csv.DictReader(io.StringIO(FILLGAP.read_text(encoding="utf-8"))):
    by_key[(r["title"].strip(), r["year"].strip())] = r
    by_title.setdefault(r["title"].strip(), r)

extra = ["tmdb_id", "tmdb_title", "n_keywords", "keyword_names"]
out_fields = ft_fields + extra
matched = withkw = 0
nomatch = []
for r in ft:
    tconst = r.get("imdb_tconst", "").strip()
    src = by_tconst.get(tconst) if tconst else None
    if src is None:
        src = by_key.get((r["title"].strip(), r["year"].strip()))
    if src is None:
        src = by_title.get(r["title"].strip())
    if src:
        r["tmdb_id"] = src.get("tmdb_id", "").strip()
        r["tmdb_title"] = src.get("tmdb_title", "").strip()
        r["n_keywords"] = src.get("n_keywords", "").strip()
        r["keyword_names"] = src.get("keyword_names", "").strip()
        if r["tmdb_id"]:
            matched += 1
        if r["n_keywords"] and int(r["n_keywords"] or 0) > 0:
            withkw += 1
    else:
        r["tmdb_id"] = r["tmdb_title"] = r["n_keywords"] = r["keyword_names"] = ""
        nomatch.append((r["title"], r["year"]))

with OUT.open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=out_fields)
    w.writeheader()
    for r in ft:
        w.writerow({k: r.get(k, "") for k in out_fields})

print(f"feature_table: {len(ft)} фильмов")
print(f"joined (по tconst или title+year): {matched}")
print(f"с тропами (n_keywords>0): {withkw}")
print(f"без совпадения: {len(nomatch)}")
for t, y in nomatch:
    print(f"   NOMATCH: {t} ({y})")
print(f"saved: {OUT}")
