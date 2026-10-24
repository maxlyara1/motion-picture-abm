#!/usr/bin/env python3
"""build_feature_table.py — сбор признаковой таблицы для «признакового деления фильмов».

Основа (по предложению Г. Шумуэя 24.10.2026: «признаковое деление фильмов» вместо тропов):
  - data/processed/the_numbers_profiles_1982_2020.csv — ядро: фильмы с данными о прокате (budget, gross, MPAA, runtime).
  - data/processed/imdb_movies_1982_2020.csv — джойн жанров/рейтинга/рантайма по (нормализованный title, year).

Набор признаков:
  - Год / десятидие (numeric + categorical)
  - Жанры IMDb (19 стандартных) → one-hot + n_genres + is_genre_multi
  - MPAA rating (categorical)
  - Runtime (numeric)
  - Production budget, opening weekend, worldwide gross, domestic share % (numeric)
Всё на чистом Python (pandas в .venv отсутствует).

Запуск:  .venv/bin/python scripts/build_feature_table.py
Вывод:   data/processed/feature_table_1982_2020.csv  +  print-отчёт о покрытии.
"""
import csv, re, collections, os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMDB = os.path.join(HERE, "data/processed/imdb_movies_1982_2020.csv")
TN   = os.path.join(HERE, "data/processed/the_numbers_profiles_1982_2020.csv")
OUT  = os.path.join(HERE, "data/processed/feature_table_1982_2020.csv")

ARTICLES = ("the ", "a ", "an ", "el ", "la ", "les ", "der ", "die ", "das ")
GENRES = ["Action","Adventure","Animation","Biography","Comedy","Crime","Documentary",
          "Drama","Family","Fantasy","History","Horror","Music","Mystery","Romance",
          "Sci-Fi","Sport","Thriller","War"]

def norm(t):
    t = (t or "").strip().lower()
    t = re.sub(r"\s*\(\d{3,4}\)\s*", " ", t)        # убрать год в скобках
    t = t.replace(".", "").replace("'", "").replace("’", " ")
    t = re.sub(r"[^a-z0-9\s-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for a in ARTICLES:
        if t.startswith(a): t = t[len(a):]
    return t

def load_imdb():
    by_key = collections.defaultdict(list)   # (norm, year) -> list of rows (take first w/ genres)
    by_title = collections.defaultdict(list)  # norm -> [(year, genres)]
    with open(IMDB, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            y = row.get("year", "").strip()
            if not y.isdigit():
                continue
            g = row.get("genres", "").strip()
            genres = [x.strip() for x in g.split(",") if x.strip()]
            key = (norm(row.get("original_title") or row.get("primary_title")), y)
            if key not in by_key and genres:
                by_key[key] = row
            by_title[key[0]].append((y, genres, row))
    return by_key, by_title

def match(tn_row, by_key, by_title):
    y = str(tn_row.get("year", "")).strip()
    nt = norm(tn_row.get("title", ""))
    if not nt:
        return None
    hit = by_key.get((nt, y))
    if hit:
        return hit
    # fallback: тот же нормализованный заголовок, любой год
    cands = by_title.get(nt, [])
    if len(cands) == 1:
        return cands[0][2]
    # если несколько — берём тот же год, иначе None (чтобы не гадать)
    same = [c for c in cands if str(c[0]) == y]
    if same:
        return same[0][2]
    return None

def num(x):
    try:
        return float(str(x).replace(",", "").replace("$", "").strip())
    except:
        return ""

def main():
    by_key, by_title = load_imdb()
    rows_out = []
    stats = {"tn": 0, "matched": 0, "matched_no_genre": 0, "unmatched": 0}
    genre_cov = collections.Counter()
    mpaa_cov = collections.Counter()
    with open(TN, encoding="utf-8") as f:
        for tn in csv.DictReader(f):
            stats["tn"] += 1
            y = str(tn.get("year", "")).strip()
            decade = (int(y) // 10 * 10) if y.isdigit() else ""
            imdb = match(tn, by_key, by_title)
            genres = []
            tconst = ""
            imdb_runtime = ""
            imdb_rating = ""
            if imdb:
                stats["matched"] += 1
                g = imdb.get("genres", "").strip()
                genres = [x.strip() for x in g.split(",") if x.strip()]
                tconst = imdb.get("tconst", "")
                imdb_runtime = imdb.get("runtime_minutes", "").strip()
                imdb_rating = imdb.get("average_rating", "").strip()
                for gg in genres:
                    genre_cov[gg] += 1
            else:
                stats["unmatched"] += 1
            mpaa = (tn.get("mpaa_rating", "") or "").strip()
            if mpaa:
                stats["matched_no_genre"] += 0
                mpaa_cov[mpaa] += 1
            runtime = imdb_runtime or (tn.get("runtime_minutes", "") or "").strip()
            row = {
                "year": y,
                "decade": decade,
                "title": tn.get("title", ""),
                "imdb_tconst": tconst,
                "n_genres": len(genres),
                "is_genre_multi": 1 if len(genres) > 1 else 0,
                "genres": ";".join(genres),
                "mpaa_rating": mpaa,
                "runtime_minutes": runtime,
                "production_budget_usd": num(tn.get("production_budget_usd_usd")),
                "opening_weekend_usd": num(tn.get("opening_weekend_usd")),
                "worldwide_gross_usd": num(tn.get("worldwide_gross_usd")),
                "domestic_share_pct": num(tn.get("domestic_share_pct")),
                "imdb_rating": imdb_rating,
            }
            for gr in GENRES:
                row["g_" + gr.replace("-", "")] = 1 if gr in genres else 0
            rows_out.append(row)

    fields = ["year","decade","title","imdb_tconst","n_genres","is_genre_multi","genres",
              "mpaa_rating","runtime_minutes","production_budget_usd","opening_weekend_usd",
              "worldwide_gross_usd","domestic_share_pct","imdb_rating"] + ["g_"+gr.replace("-","") for gr in GENRES]
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows_out)

    print("=== media-market-abm: признаковая таблица ===")
    print("исходное ядро (The Numbers):", stats["tn"])
    print("matched с IMDb:", stats["matched"], f"({stats['matched']/max(stats['tn'],1)*100:.1f}%)")
    print("unmatched (нет IMDb-жанров):", stats["unmatched"])
    print("написано строк:", len(rows_out), "->", os.path.relpath(OUT, HERE))
    print("покрытие жанров (top):", genre_cov.most_common(12))
    print("MPAA distribution:", mpaa_cov.most_common())
    multi = sum(1 for r in rows_out if r["is_genre_multi"])
    print("мноожанрных:", multi, f"({multi/max(len(rows_out),1)*100:.1f}%)")

if __name__ == "__main__":
    main()
