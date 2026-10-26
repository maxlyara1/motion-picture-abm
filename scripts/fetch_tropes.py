#!/usr/bin/env python3
"""
fetch_tropes.py — Enrich the media-market-abm feature table with TMDB keywords (= tropes/themes).

Plan (ТРОПЫ-ИСТОЧНИКИ.md): primary source = TMDB API v4. Join films by title+year ->
search/movie -> tmdb_id -> movie/{id}/keywords. Keywords are the tropes (coming-of-age,
revenge, dystopia, high-school, ...).

Auth: TMDB v3 API key (simplest, single-key) OR v4 JWT read token. Both are stored in
~/.openclaw/credentials/. The script auto-detects which works and uses it.

Usage:
    python3 scripts/fetch_tropes.py [--limit N] [--offset M] [--out data/processed/tropes.csv]

Output: data/processed/tropes.csv
    imdb_tconst,title,year,tmdb_id,tmdb_title,match_year,n_keywords,keyword_names,keyword_ids
Join key back to feature_table_1982_2020.csv: imdb_tconst (and title+year).

Robustness: resume on existing output, per-film try/except, rate-limit aware (200 Retry-After),
proxied egress (the gateway host needs the local Xray proxy to reach api.themoviedb.org; the
DoH SSRF hook covers Node, curl/python need --proxy).
"""
import argparse, csv, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEAT = ROOT / "data" / "processed" / "feature_table_1982_2020.csv"
OUT = ROOT / "data" / "processed" / "tropes.csv"
PROXY = os.environ.get("TMDB_PROXY", "http://127.0.0.1:7890")  # local Xray egress
CRED = Path.home() / ".openclaw" / "credentials"

def _cred(name):
    p = CRED / name
    return p.read_text().strip() if p.exists() else None

def _http(url, headers=None, data=None, timeout=30):
    """GET/POST via proxy; honors 200 Retry-After; returns (status, body_text)."""
    h = {"User-Agent": "media-market-abm research/1.0 (academic; contact: maxlyara1)"}
    if headers: h.update(headers)
    req = urllib.request.Request(url, headers=h, data=data)
    prox = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}) if PROXY else urllib.request.ProxyHandler({})
    op = urllib.request.build_opener(prox)
    for attempt in range(4):
        try:
            with op.open(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace") if e.fp else ""
            if e.code == 200:  # odd but honor
                return 200, body
            if e.code in (429, 500, 502, 503) and attempt < 3:
                ra = int(e.headers.get("Retry-After", "0") or "0")
                time.sleep(max(ra, 3) * (attempt + 1))
                continue
            return e.code, body
        except Exception as e:
            if attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            return 0, str(e)
    return 0, "giveup"

def load_creds():
    v3 = _cred("tmdb-api-key")
    jwt = _cred("tmdb-read-token")
    return v3 or None, jwt or None

def tmdb_search(v3, jwt, title, year):
    """Return (tmdb_id, tmdb_title, match_year) or None. Tries v4 then v3.
    Strips a trailing (YYYY) from the title: TMDB search returns ZERO results when the
    query still carries the year paren AND a separate year param is sent."""
    t = re.sub(r"\s*\(\d{4}\)\s*$", "", title.strip()).strip()
    ty = str(year)
    if not t:
        return None
    # v4 search/movie
    if jwt:
        q = urllib.parse.urlencode({"query": t, "year": ty})
        st, body = _http(f"https://api.themoviedb.org/4/search/movie?{q}",
                         headers={"Authorization": "Bearer " + jwt})
        if st == 200:
            try:
                res = json.loads(body).get("results", [])
                if res:
                    m = res[0]
                    return m.get("id"), m.get("title"), str(m.get("release_date", "")[:4])
            except Exception:
                pass
    # v3 search/movie
    if v3:
        q = urllib.parse.urlencode({"api_key": v3, "query": t, "year": ty})
        st, body = _http(f"https://api.themoviedb.org/3/search/movie?{q}")
        if st == 200:
            try:
                res = json.loads(body).get("results", [])
                if res:
                    m = res[0]
                    return m.get("id"), m.get("title"), str(m.get("release_date", "")[:4])
            except Exception:
                pass
    return None

def tmdb_keywords(v3, jwt, tmdb_id):
    """Return list of (name, id) keyword dicts."""
    if jwt:
        st, body = _http(f"https://api.themoviedb.org/4/movie/{tmdb_id}/keywords",
                         headers={"Authorization": "Bearer " + jwt})
        if st == 200:
            try:
                d = json.loads(body)
                res = d.get("results") or d.get("keywords") or []
                return [(k.get("name"), k.get("id")) for k in res]
            except Exception:
                pass
    if v3:
        q = urllib.parse.urlencode({"api_key": v3})
        st, body = _http(f"https://api.themoviedb.org/3/movie/{tmdb_id}/keywords?{q}")
        if st == 200:
            try:
                res = json.loads(body).get("keywords") or []
                return [(k.get("name"), k.get("id")) for k in res]
            except Exception:
                pass
    return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="max films (0 = all)")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--test", action="store_true", help="just verify auth with one call")
    args = ap.parse_args()

    v3, jwt = load_creds()
    if not (v3 or jwt):
        print("NO CREDENTIALS: put tmdb-api-key (v3) and/or tmdb-read-token (v4 JWT) in ~/.openclaw/credentials/", file=sys.stderr); sys.exit(2)

    # auth test
    if args.test:
        if jwt:
            st, body = _http("https://api.themoviedb.org/4/account", headers={"Authorization": "Bearer " + jwt})
            print(f"v4 JWT:  HTTP {st} {body[:160]}")
        if v3:
            q = urllib.parse.urlencode({"api_key": v3})
            st, body = _http(f"https://api.themoviedb.org/3/account?{q}")
            print(f"v3 key:  HTTP {st} {body[:160]}")
        return

    # Probe v4 once: if /4/account is not 200 (e.g. 404 resource-not-found when the read-token
    # is not activated on the account), disable v4 so we don't waste one dead call per film.
    if jwt:
        st, _ = _http("https://api.themoviedb.org/4/account", headers={"Authorization": "Bearer " + jwt})
        if st != 200:
            print(f"[auth] v4 JWT not usable (HTTP {st}) -> v3 only", file=sys.stderr)
            jwt = None
    active = "v4" if jwt else ("v3" if v3 else None)
    print(f"[auth] using {active}", file=sys.stderr)

    # read films
    with open(FEAT, newline="", encoding="utf-8") as f:
        films = list(csv.DictReader(f))
    print(f"films in feature table: {len(films)}  (proxy={PROXY})", file=sys.stderr)

    # existing output for resume
    done = {}
    if OUT.exists():
        with open(OUT, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done[r["imdb_tconst"]] = r
        print(f"resuming; already done: {len(done)}", file=sys.stderr)

    fields = ["imdb_tconst", "title", "year", "tmdb_id", "tmdb_title", "match_year",
              "n_keywords", "keyword_names", "keyword_ids"]
    start = args.offset
    end = len(films) if args.limit == 0 else min(len(films), args.offset + args.limit)

    # Incremental append: open once, write header if new, flush each row so a crash/sleep
    # never loses completed films. NO-MATCH rows are NOT persisted (transient empty search
    # would otherwise freeze a film forever); they are reported at the end and retried next run.
    exists = OUT.exists() and OUT.stat().st_size > 0
    fout = open(OUT, "w" if not exists else "a", newline="", encoding="utf-8")
    w = csv.DictWriter(fout, fieldnames=fields)
    if not exists:
        w.writeheader()
    fout.flush()

    written = 0
    nomatch = []
    for i in range(start, end):
        fl = films[i]
        tconst = fl.get("imdb_tconst", "").strip()
        if not tconst or tconst in done:
            continue
        res = tmdb_search(v3, jwt, fl.get("title", ""), fl.get("year", ""))
        if not res:
            nomatch.append((tconst, fl.get("title", ""), fl.get("year", "")))
            print(f"[{i+1}/{end}] NO-MATCH {tconst} {fl.get('title','')[:50]}", file=sys.stderr)
            continue
        tmdb_id, tmdb_title, match_year = res
        kws = tmdb_keywords(v3, jwt, tmdb_id) or []
        row = {"imdb_tconst": tconst, "title": fl.get("title", ""), "year": fl.get("year", ""),
               "tmdb_id": tmdb_id, "tmdb_title": tmdb_title, "match_year": match_year,
               "n_keywords": len(kws),
               "keyword_names": "; ".join(n for n, _ in kws),
               "keyword_ids": "; ".join(str(k) for _, k in kws if k)}
        w.writerow(row); fout.flush()
        written += 1
        print(f"[{i+1}/{end}] {tconst} -> tmdb {tmdb_id} '{tmdb_title}' kws={len(kws)} "
              f"(total written {written}, nomatch {len(nomatch)})", file=sys.stderr)
        time.sleep(0.35)  # be polite

    fout.close()
    print(f"DONE. +{written} rows written -> {OUT}  | no-match {len(nomatch)} (not persisted, retry next run)", file=sys.stderr)
    if nomatch:
        print("no-match sample: " + "; ".join(f"{t} ({y})" for t, _, y in nomatch[:12]), file=sys.stderr)

if __name__ == "__main__":
    main()
