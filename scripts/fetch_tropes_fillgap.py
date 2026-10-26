#!/usr/bin/env python3
"""
fetch_tropes_fillgap.py — Enrich the 319 feature-table films that LACK an imdb_tconst.

These can't join to TMDB by tconst, so we match by title (+year) only and record
title+year as the join key. Search is flexible: try the table's year, then drop the
year filter, then accept the release year closest to the table year (±3). Every pick
records year_delta so the human can eyeball each match (Maxim's request, 25.10.2026).

Output: data/processed/tropes_fillgap.csv
    title,year,tmdb_id,tmdb_title,match_year,year_delta,n_keywords,keyword_names,keyword_ids,tmdb_url
Join key back to feature_table: (title, year).

Reuses the working v3 key from ~/.openclaw/credentials/tmdb-api-key (v4 JWT is not
activated on the account -> 404). Proxied egress via TMDB_PROXY (default local Xray).
"""
import argparse, csv, json, re, sys, time, urllib.parse, urllib.request, urllib.error
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAP = ROOT / "data" / "processed" / "gap_films.json"
FEAT = ROOT / "data" / "processed" / "feature_table_1982_2020.csv"
OUT = ROOT / "data" / "processed" / "tropes_fillgap.csv"
import os
PROXY = os.environ.get("TMDB_PROXY", "http://127.0.0.1:7890")
CRED = Path.home() / ".openclaw" / "credentials"
V3_KEY = (CRED / "tmdb-api-key").read_text().strip() if (CRED / "tmdb-api-key").exists() else None

def _http(url, timeout=30):
    """GET via proxy; honor 200/429/5xx retry; returns (status, body). v3 api_key in URL."""
    h = {"User-Agent": "media-market-abm research/1.0 (academic; contact: maxlyara1)"}
    req = urllib.request.Request(url, headers=h)
    prox = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}) if PROXY else urllib.request.ProxyHandler({})
    op = urllib.request.build_opener(prox)
    for attempt in range(4):
        try:
            with op.open(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace") if e.fp else ""
            if e.code in (429, 500, 502, 503) and attempt < 3:
                ra = int(e.headers.get("Retry-After", "0") or "0"); time.sleep(max(ra, 3) * (attempt + 1)); continue
            return e.code, body
        except Exception as e:
            if attempt < 3: time.sleep(2 * (attempt + 1)); continue
            return 0, str(e)
    return 0, "giveup"

def _year(body):
    try:
        d = json.loads(body)
        res = d.get("results", [])
        return res
    except Exception:
        return []

def search_candidates(title, year):
    """Return list of (id, tmdb_title, release_year) candidates. Tries with+without year."""
    t = re.sub(r"\s*\(\d{4}\)\s*$", "", title.strip()).strip()
    cands = []
    seen = set()
    # with table year
    q = urllib.parse.urlencode({"api_key": V3_KEY, "query": t, "year": str(year), "include_adult": False})
    st, body = _http(f"https://api.themoviedb.org/3/search/movie?{q}")
    for m in _year(body):
        ry = str(m.get("release_date", "") or "")[:4]
        ry = ry or None
        k = (m.get("id"), m.get("title"))
        if k in seen: continue
        seen.add(k); cands.append((m.get("id"), m.get("title"), ry))
    if not cands:
        # fallback: drop year
        q = urllib.parse.urlencode({"api_key": V3_KEY, "query": t, "include_adult": False})
        st, body = _http(f"https://api.themoviedb.org/3/search/movie?{q}")
        for m in _year(body):
            ry = str(m.get("release_date", "") or "")[:4] or None
            k = (m.get("id"), m.get("title"))
            if k in seen: continue
            seen.add(k); cands.append((m.get("id"), m.get("title"), ry))
    return cands

def _norm(t):
    return re.sub(r"[^a-z0-9 ]", " ", (t or "").lower()).replace("’", " ").replace("'", " ").strip()

def _sim(a, b):
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()

def pick_best(title, cands, year, max_delta=3):
    """Pick by title similarity FIRST, then year proximity. Prevents a same-year but
    wrong-film match (e.g. Das Boot -> an Italian same-year comedy). Returns
    (id,title,match_year,delta,similarity,flag) or None.
    flag: 'ok' | 'year-off' (|delta|>1) | 'weak-title' (sim<0.55)."""
    scored = []
    for cid, ctitle, cry in cands:
        if not cry:
            continue
        try:
            d = abs(int(cry) - int(year))
        except Exception:
            continue
        scored.append((cid, ctitle, cry, d, _sim(title, ctitle)))
    if not scored:
        return None
    # strong title matches (sim>=0.6): prefer closest year among them
    strong = [s for s in scored if s[4] >= 0.6]
    pool = strong or scored
    pool.sort(key=lambda s: (s[4] < 0.6, abs(s[3]), -s[4]))  # weak-title last, then closest year, then best sim
    cid, ctitle, cry, d, sim = pool[0]
    flag = "weak-title" if sim < 0.55 else ("year-off" if d > 1 else "ok")
    return cid, ctitle, cry, d, sim, flag

def keywords(cid):
    q = urllib.parse.urlencode({"api_key": V3_KEY})
    st, body = _http(f"https://api.themoviedb.org/3/movie/{cid}/keywords?{q}")
    if st == 200:
        try:
            res = json.loads(body).get("keywords", [])
            return [(k.get("name"), k.get("id")) for k in res if k.get("id") and k.get("name")]
        except Exception:
            return []
    return []

def gen_gap_from_feat():
    """Если gap_films.json нет — построить из feature_table: фильмы с пустым imdb_tconst."""
    out = []
    with open(FEAT, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not (r.get("imdb_tconst") or "").strip():
                out.append({"title": r["title"], "year": str(r.get("year", ""))})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()

    if not V3_KEY:
        print("NO v3 KEY", file=sys.stderr); sys.exit(2)

    if not GAP.exists():
        gap = gen_gap_from_feat()
        GAP.parent.mkdir(parents=True, exist_ok=True)
        GAP.write_text(json.dumps(gap, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"gap_films.json missing -> generated {len(gap)} gap films from feature_table", file=sys.stderr)
    else:
        gap = json.load(open(GAP, encoding="utf-8"))
    if args.limit: gap = gap[:args.limit]
    print(f"gap films: {len(gap)}  (proxy={PROXY})", file=sys.stderr)

    # resume: existing (title,year)
    done = {}
    if Path(args.out).exists() and Path(args.out).stat().st_size > 0:
        for r in csv.DictReader(open(args.out, newline="", encoding="utf-8")):
            done[(r["title"], r["year"])] = r
        print(f"resume; already done: {len(done)}", file=sys.stderr)

    fields = ["title","year","tmdb_id","tmdb_title","match_year","year_delta",
              "similarity","flag","n_keywords","keyword_names","keyword_ids","tmdb_url"]
    fout = open(args.out, "a", newline="", encoding="utf-8")
    w = csv.DictWriter(fout, fieldnames=fields)
    if fout.tell() == 0:
        w.writeheader()

    written = matched = nomatch = 0; weak = 0
    for i, g in enumerate(gap):
        key = (g["title"], g["year"])
        if key in done: continue
        cands = search_candidates(g["title"], g["year"])
        pick = pick_best(g["title"], cands, g["year"])
        if not pick:
            nomatch += 1
            row = {**{k: "" for k in fields}, "title": g["title"], "year": g["year"]}
            w.writerow(row); fout.flush()
            print(f"[{i+1}/{len(gap)}] NO-MATCH {g['title']} ({g['year']}) cands={len(cands)}", file=sys.stderr)
            continue
        cid, ctitle, cry, delta, sim, flag = pick
        kws = keywords(cid) or []
        row = {"title": g["title"], "year": g["year"], "tmdb_id": cid, "tmdb_title": ctitle,
               "match_year": cry, "year_delta": delta, "similarity": f"{sim:.2f}", "flag": flag,
               "n_keywords": len(kws),
               "keyword_names": "; ".join(n for n, _ in kws),
               "keyword_ids": "; ".join(str(k) for _, k in kws if k),
               "tmdb_url": f"https://www.themoviedb.org/movie/{cid}"}
        w.writerow(row); fout.flush()
        written += 1; matched += 1 if kws else 0
        if flag != "ok": weak += 1
        print(f"[{i+1}/{len(gap)}] {g['title']} ({g['year']}) -> tmdb {cid} '{ctitle}' ({cry}, d{delta}, sim{sim:.2f}, {flag}) kws={len(kws)}", file=sys.stderr)
        done[key] = row
        time.sleep(0.8)  # defensive: avoid re-tripping TMDB rate limits

    fout.close()
    print(f"DONE. written {written} | with-kws {matched} | no-match {nomatch} | weak(non-ok flag) {weak} -> {args.out}", file=sys.stderr)

if __name__ == "__main__":
    main()
