#!/usr/bin/env python3
"""Оценка эмпирических параметров кинорынка США для агентной модели производства.

Скрипт воспроизводимо считает из витрин `data/processed/` и `data/sources/` параметры,
на которых работает имитационная модель агента "Производитель медиапродукта", и строит 3 обзорных графика:

1. прокатная динамика (сезонность, длительность, legs, затухание);
2. влияние истории команды (режиссер, сценаристы, актеры) и жанровая специализация;
3. сдвиг возрастных рейтингов MPAA вокруг введения PG-13 (1984);
4. структура рынка дистрибьюторов (число релизов, профили портфелей, жанровая сегментация).

Запуск из любой директории:

    python scripts/estimate_market.py [--n-boot 1000] [--no-figures]

Выход: `data/processed/market_estimates.json` и графики `docs/figures/*.png`.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import warnings
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import optimize, stats

warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from media_abm.stats import truncated_normal_mle

DATA = ROOT / "data" / "processed"
DATA_SOURCES = ROOT / "data" / "sources"
OUT_JSON = DATA / "market_estimates.json"
FIG_DIR = ROOT / "docs" / "figures"

F_BOM = DATA_SOURCES / "bom_weekly_1981_2020.csv"
F_MOVIES = DATA / "movies_1982_2020.csv"
F_IMDB = DATA_SOURCES / "imdb_movies_1982_2020.csv.gz"
F_PRE1982 = DATA_SOURCES / "imdb_talent_credits_pre1982.csv.gz"

GENRES = [
    "Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary",
    "Drama", "Family", "Fantasy", "History", "Horror", "Music", "Mystery", "Romance",
    "SciFi", "Sport", "Thriller", "War",
]
RATINGS = ["G", "PG", "PG-13", "R"]
PERIODS = ["1982-1989", "1990-1998", "1999-2005", "2006-2019"]
MIN_FILMS_SPECIALIZATION = 5


@dataclass(frozen=True)
class Config:
    """Методологические настройки оценки по данным."""

    seed: int = 20261111
    n_boot: int = 1000
    wide_threshold: int = 600
    full_coverage_start: int = 2002
    first_year: int = 1982
    last_year: int = 2019
    min_weeks_fit: int = 5
    fit_max_week: int = 16
    pg13_intro_year: int = 1984
    pg13_intro_week: int = 27
    pg13_window_years: int = 3
    history_start_year: int = 1992
    imdb_min_votes: int = 1000
    team_top_n: int = 3


CFG = Config()


# ---------------------------------------------------------------------------
# Общие статистические утилиты
# ---------------------------------------------------------------------------


def rng_for(tag: str) -> np.random.Generator:
    """Детерминированный генератор для отдельного блока расчетов."""
    h = sum((i + 1) * ord(c) for i, c in enumerate(tag))
    return np.random.default_rng(CFG.seed + h)


def bootstrap_ci(values, stat=np.median, n_boot: int | None = None, tag: str = "boot", alpha=0.05):
    """Перцентильный бутстрап-интервал статистики по наблюдениям."""
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return [float("nan"), float("nan")]
    rng = rng_for(tag)
    nb = n_boot or CFG.n_boot
    idx = rng.integers(0, len(x), size=(nb, len(x)))
    reps = np.array([stat(x[i]) for i in idx])
    return [float(np.quantile(reps, alpha / 2)), float(np.quantile(reps, 1 - alpha / 2))]


def wilson(k: int, n: int, z: float = 1.959964) -> list[float]:
    """Интервал Уилсона для доли."""
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    den = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / den
    return [c - h, c + h]


def coef_entry(res, name: str, names: list[str], scale_sigma: bool = False) -> dict:
    """Извлекает коэффициент с 95% интервалом из результата регрессии."""
    i = names.index(name)
    est = float(np.asarray(res.params)[i])
    se = float(np.asarray(res.bse)[i])
    if scale_sigma:
        return {"value": float(np.exp(est)), "ci95": [float(np.exp(est - 1.96 * se)), float(np.exp(est + 1.96 * se))]}
    return {"value": est, "ci95": [est - 1.96 * se, est + 1.96 * se], "se": se}


def design(df: pd.DataFrame, cont: list[str], cat: dict[str, str | None], const: bool = True):
    """Матрица регрессоров: непрерывные + дамми категорий (с базовым уровнем)."""
    parts = [df[cont].astype(float)] if cont else []
    for col, base in cat.items():
        dm = pd.get_dummies(df[col].astype(str), prefix=col, dtype=float)
        drop = f"{col}_{base}" if base is not None and f"{col}_{base}" in dm.columns else dm.columns[0]
        parts.append(dm.drop(columns=[drop]))
    X = pd.concat(parts, axis=1) if parts else pd.DataFrame(index=df.index)
    if const:
        X.insert(0, "const", 1.0)
    X = X.loc[:, X.std(ddof=0).gt(0) | (X.columns == "const")]
    return X


def r(x, nd=4):
    """Округление для JSON."""
    if isinstance(x, (list, tuple)):
        return [r(v, nd) for v in x]
    if isinstance(x, dict):
        return {k: r(v, nd) for k, v in x.items()}
    if isinstance(x, (float, np.floating)):
        if not np.isfinite(x):
            return None
        return float(round(float(x), nd))
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def param(value, ci=None, n=None, method="", source="data", note=None, **extra) -> dict:
    """Стандартная запись параметра для market_estimates.json."""
    out = {"value": value, "ci95": ci, "n": n, "method": method, "source": source}
    if note:
        out["note"] = note
    out.update(extra)
    return out


# ---------------------------------------------------------------------------
# Загрузка данных
# ---------------------------------------------------------------------------


def load_bom() -> pd.DataFrame:
    b = pd.read_csv(F_BOM)
    b["year"] = b["week_id"].str[:4].astype(int)
    b["wk"] = b["week_id"].str[5:].astype(int)
    b["woy"] = b["wk"].clip(upper=52)
    return b


def load_full() -> pd.DataFrame:
    d = pd.read_csv(F_MOVIES)
    d = d[(d["year"] >= CFG.first_year) & (d["year"] <= CFG.last_year)].copy()
    d["ln_dom"] = np.log(d["domestic_gross_usd"].where(d["domestic_gross_usd"] > 0))
    d["ln_bud"] = np.log(d["production_budget_usd"].where(d["production_budget_usd"] > 0))
    d["ln_open_th"] = np.log(d["opening_theaters"].where(d["opening_theaters"] > 0))
    d["rating4"] = d["mpaa_rating"].where(d["mpaa_rating"].isin(RATINGS), "Other")
    for g in GENRES:
        tgt = "Sci-Fi" if g == "SciFi" else g
        d[f"genre_{g}"] = d["genres"].fillna("").map(
            lambda s, t=tgt, g=g: float(t in str(s).split("|") or g in str(s).split("|"))
        )
    trunc = d.groupby("year")["domestic_gross_usd"].transform("min")
    d["trunc_ln"] = np.log(trunc)
    return d


def release_panel(b: pd.DataFrame):
    """Панель релизов BOM: только релизы, наблюдаемые с 1-й недели, без дублей недель."""
    f = b.sort_values(["release_id", "year", "wk"]).copy()
    dup = f.groupby("release_id")["week_in_release"].apply(lambda s: s.duplicated().any())
    first = f.groupby("release_id").first()
    ok = first.index[(first["week_in_release"] == 1) & (~dup.reindex(first.index).fillna(True))]
    f = f[f["release_id"].isin(ok)].copy()
    f = f.sort_values(["release_id", "week_in_release"])
    first = f.groupby("release_id").first()
    g = f.groupby("release_id")
    s = pd.DataFrame({
        "open_year": first["year"],
        "open_wk": first["wk"],
        "open_woy": first["woy"],
        "open_th": first["theaters_count"],
        "open_g": first["weekly_gross_usd"],
        "n_weeks": g["week_in_release"].max(),
        "distributor": first["distributor"],
    })
    s["wide"] = s["open_th"] >= CFG.wide_threshold
    s = s[(s["open_year"] >= CFG.first_year) & (s["open_year"] <= CFG.last_year)]
    f = f[f["release_id"].isin(s.index)]
    s["full_cov"] = s["open_year"] >= CFG.full_coverage_start
    return f, s


def period_label(y: int) -> str:
    if y <= 1989:
        return "1982-1989"
    if y <= 1998:
        return "1990-1998"
    if y <= 2005:
        return "1999-2005"
    return "2006-2019"


# ---------------------------------------------------------------------------
# 1. Прокатная динамика
# ---------------------------------------------------------------------------


def fit_decay_gamma_wide(f: pd.DataFrame, ids, label: str) -> dict:
    """Пофильмовая оценка параметра формы b в ln G_t = a + b ln t - lam t (широкие релизы)."""
    betas = []
    sub = f[f["release_id"].isin(ids) & (f["week_in_release"] <= CFG.fit_max_week) & (f["weekly_gross_usd"] > 0)]
    for _, g in sub.groupby("release_id"):
        t = g["week_in_release"].to_numpy(dtype=float)
        contiguous = np.cumprod(np.r_[1, np.diff(t) == 1]).astype(bool)
        t = t[contiguous]
        y = np.log(g["weekly_gross_usd"].to_numpy(dtype=float)[contiguous])
        n = len(t)
        if n < CFG.min_weeks_fit:
            continue
        X2 = np.c_[np.ones(n), np.log(t), t]
        b2 = np.linalg.lstsq(X2, y, rcond=None)[0]
        betas.append(float(b2[1]))
    arr = np.asarray(betas, dtype=float)
    if len(arr) == 0:
        return {"n_films": 0}
    return {
        "n_films": int(len(arr)),
        "gamma_beta_median": param(
            r(float(np.median(arr))),
            r(bootstrap_ci(arr, tag=f"bg{label}")),
            int(len(arr)),
            "b в ln G_t = a + b ln t - lam t (МНК по неделям 1-16, широкие релизы 2002-2019)",
        ),
    }


def implied_decay_from_legs(d: pd.DataFrame, f: pd.DataFrame) -> dict:
    """Медианное отношение total / G_week1 и удержание 1 - G_week1 / total по эпохам."""
    w1 = f[f["week_in_release"] == 1].groupby("release_id")["weekly_gross_usd"].first()
    x = d.copy()
    x["w1"] = x["release_id"].map(w1)
    x["legs_week"] = x["domestic_gross_usd"] / x["w1"]
    x = x[(x["legs_week"] >= 1) & (x["legs_week"] < 50)]
    x["r_implied"] = 1 - 1 / x["legs_week"]
    x["period"] = x["year"].map(period_label)
    out = {}
    for p in PERIODS:
        g = x[x["period"] == p]
        out[p] = {
            "r_implied_median": r(float(g["r_implied"].median())),
            "legs_week_median": r(float(g["legs_week"].median())),
            "n": int(len(g)),
        }
    return out


def decay_determinants(x: pd.DataFrame) -> dict:
    """Связь ln(legs) топ-100 фильмов с оценкой IMDb при контроле ширины старта, жанров, рейтинга и года."""
    d = x.dropna(subset=["legs", "ln_open_th", "imdb_rating"]).copy()
    d = d[d["legs"] >= 1]
    d["ln_legs"] = np.log(d["legs"])
    d["imdb_c"] = d["imdb_rating"] - d["imdb_rating"].mean()
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in d.columns]
    X = design(d, ["ln_open_th", "imdb_c"] + genres, {"rating4": "PG-13", "year": None})
    res = sm.OLS(d["ln_legs"], X).fit(cov_type="HC1")
    names = list(X.columns)
    return {
        "all_no_budget": {
            "n": int(res.nobs),
            "r2": r(float(res.rsquared)),
            "resid_sd": r(float(np.sqrt(res.scale))),
            "imdb_c": r(coef_entry(res, "imdb_c", names)),
        }
    }


def run_length(f: pd.DataFrame, s: pd.DataFrame) -> dict:
    """Параметры профиля и завершения проката (широкие релизы 2002-2018)."""
    x = s[s["full_cov"] & (s["open_year"] <= CFG.last_year - 1)].copy()
    last = f.sort_values("week_in_release").groupby("release_id").last()
    x["g_last"] = last["weekly_gross_usd"].reindex(x.index)
    x["exit_ratio"] = x["g_last"] / x["open_g"]
    w = x[x["wide"] & (x["exit_ratio"] > 0)]
    le = np.log(w["exit_ratio"])

    ff = f[f["release_id"].isin(w.index)].copy()
    ff["cum"] = ff.groupby("release_id")["weekly_gross_usd"].cumsum()
    ff["frac"] = ff["cum"] / ff["release_id"].map(ff.groupby("release_id")["weekly_gross_usd"].sum())
    wq90 = ff[ff["frac"] >= 0.9].groupby("release_id")["week_in_release"].min()

    return {
        "wide_exit_ratio_last_to_opening_week": param(
            float(np.exp(le.median())),
            [float(np.exp(v)) for v in bootstrap_ci(le, tag="exitr")],
            int(len(w)),
            "отношение сборов последней недели к сборам 1-й недели (широкие релизы)",
        ),
        "wide_weeks_to_90pct_gross": param(
            float(wq90.median()),
            bootstrap_ci(wq90, tag="wq0.9"),
            int(len(wq90)),
            "неделя, к которой собрано 90% итоговых сборов (широкие релизы, медиана)",
        ),
        "wide_cum_gross_share_by_week": {
            int(k): r(float(v))
            for k, v in ff[ff["week_in_release"] <= 12].groupby("week_in_release")["frac"].median().items()
        },
    }


def legs_distribution(d: pd.DataFrame) -> dict:
    """Медиана и разброс ln(legs) топ-100 фильмов по эпохам."""
    x = d.dropna(subset=["legs"])
    x = x[x["legs"] >= 1].copy()
    x["period"] = x["year"].map(period_label)
    out = {}
    for p in PERIODS:
        g = x[x["period"] == p]
        ll = np.log(g["legs"])
        out[p] = {
            "median": r(float(g["legs"].median())),
            "ln_sd": r(float(ll.std())),
            "n": int(len(g)),
        }
    return out


def seasonality(b: pd.DataFrame, s: pd.DataFrame) -> tuple[dict, pd.Series]:
    """Индекс емкости рынка по неделям года и распределение стартов широких релизов."""
    wk = b.groupby(["year", "wk"])["weekly_gross_usd"].sum().reset_index()
    wk["woy"] = wk["wk"].clip(upper=52)
    wk = wk.groupby(["year", "woy"])["weekly_gross_usd"].mean().reset_index()
    wk = wk[(wk["year"] >= CFG.first_year) & (wk["year"] <= CFG.last_year)]
    wk["idx"] = wk["weekly_gross_usd"] / wk.groupby("year")["weekly_gross_usd"].transform("mean")

    m_all = wk.groupby("woy")["idx"].mean()
    m_early = wk[wk["year"] <= 1998].groupby("woy")["idx"].mean()
    m_late = wk[wk["year"] >= CFG.full_coverage_start].groupby("woy")["idx"].mean()

    w = s[s["wide"]]
    starts = w.groupby("open_woy").size()
    starts_share = starts / starts.sum()

    out = {
        "market_size_index_by_week_of_year": {int(k): r(float(v)) for k, v in m_all.items()},
        "market_size_index_1982_1998": {int(k): r(float(v)) for k, v in m_early.items()},
        "market_size_index_2002_2019": {int(k): r(float(v)) for k, v in m_late.items()},
        "wide_openings_share_by_week_of_year": {int(k): r(float(v)) for k, v in starts_share.items()},
        "index_corr_1982_1998_vs_2002_2019": r(
            float(
                np.corrcoef(
                    m_early.reindex(range(1, 53)).fillna(1),
                    m_late.reindex(range(1, 53)).fillna(1),
                )[0, 1]
            )
        ),
        "peak_to_trough_ratio": r(float(m_all.max() / m_all.min())),
        "n_years": int(wk["year"].nunique()),
    }
    return out, m_all


# ---------------------------------------------------------------------------
# 2. Команда: история талантов и жанровая специализация
# ---------------------------------------------------------------------------


def split_names(v) -> list[str]:
    if not isinstance(v, str) or not v.strip():
        return []
    seen, out = set(), []
    for p in v.replace(";", "|").split("|"):
        p = p.strip()
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _full_vector(res, names: list[str]) -> dict:
    """Полный вектор коэффициентов регрессии (значение и стандартная ошибка) по именам регрессоров."""
    params = np.asarray(res.params)
    bse = np.asarray(res.bse)
    return {nm: {"value": r(float(params[i]), 6), "se": r(float(bse[i]), 6)} for i, nm in enumerate(names)}


def _offset_from_vector(df: pd.DataFrame, coefs: dict) -> np.ndarray:
    """Линейный индекс X*beta без константы и эффектов года для строк df."""
    total = np.zeros(len(df))
    for nm, c in coefs.items():
        if nm == "const" or nm.startswith("year_"):
            continue
        if nm.startswith("rating4_"):
            col = (df["rating4"].astype(str) == nm[len("rating4_"):]).to_numpy(dtype=float)
        else:
            col = df[nm].astype(float).fillna(0.0).to_numpy()
        total += c["value"] * col
    return total


def _offset_year_levels_truncated(df: pd.DataFrame, coefs: dict, sigma: float) -> dict:
    """Уровни ln сборов по ранним годам при фиксированных остальных коэффициентах и sigma."""
    df = df[df["rating4"].astype(str) != "Other"]
    off = _offset_from_vector(df, coefs)
    y = df["ln_dom"].to_numpy() - off
    c = df["trunc_ln"].to_numpy() - off
    years = df["year"].to_numpy()
    out = {}
    for yr in sorted(set(years.tolist())):
        m = years == yr
        yy, cc = y[m], c[m]

        def nll(a):
            return -float(
                np.sum(stats.norm.logpdf((yy - a) / sigma) - np.log(sigma) - stats.norm.logsf((cc - a) / sigma))
            )

        a0 = float(np.mean(yy))
        res = optimize.minimize_scalar(nll, bracket=(a0 - 3 * sigma, a0), method="brent")
        h = 1e-3
        hess = (nll(res.x + h) - 2 * nll(res.x) + nll(res.x - h)) / h**2
        se = float(1 / np.sqrt(hess)) if hess > 0 else None
        out[str(int(yr))] = {"value": r(float(res.x), 6), "se": r(se, 6), "n": int(m.sum())}
    return {"levels": out, "sigma_fixed": r(sigma, 6)}


def _offset_year_levels_ols(df: pd.DataFrame, coefs: dict) -> dict:
    """Уровни оценки IMDb по ранним годам при фиксированных остальных коэффициентах imdb_rating_ols."""
    df = df[df["rating4"].astype(str) != "Other"]
    off = _offset_from_vector(df, coefs)
    y = df["imdb_rating"].to_numpy() - off
    years = df["year"].to_numpy()
    out = {}
    for yr in sorted(set(years.tolist())):
        m = years == yr
        out[str(int(yr))] = {
            "value": r(float(np.mean(y[m])), 6),
            "se": r(float(np.std(y[m], ddof=1) / np.sqrt(m.sum())), 6),
            "n": int(m.sum()),
        }
    return {"levels": out}


def season_capacity_weights(cum_share_by_week: dict) -> np.ndarray:
    """Доли итоговых сборов по неделям проката 1..K."""
    cum = np.array([cum_share_by_week[k] for k in sorted(cum_share_by_week, key=int)], dtype=float)
    w = np.diff(np.concatenate([[0.0], cum]))
    return w / w.sum()


def ln_season_capacity(open_woy: pd.Series, season_index: pd.Series, weights: np.ndarray) -> pd.Series:
    """ln средней сезонной емкости рынка за прокат фильма, взвешенной по профилю недельных сборов."""
    idx = season_index.reindex(range(1, 53)).to_numpy(dtype=float)
    out = np.full(len(open_woy), np.nan)
    ow = open_woy.to_numpy(dtype=float)
    ok = np.isfinite(ow)
    for k, wk in enumerate(weights):
        pos = (ow[ok].astype(int) - 1 + k) % 52
        out_k = wk * idx[pos]
        out[ok] = np.where(np.isnan(out[ok]), 0.0, out[ok]) + out_k
    return pd.Series(np.log(out), index=open_woy.index)


def talent_history(
    d: pd.DataFrame,
    s: pd.DataFrame,
    season_index: pd.Series,
    cum_share_by_week: dict,
) -> dict:
    """Регрессии сборов (с бюджетом и сезонностью) и рейтинга IMDb на историю команды (по nconst)."""
    m = pd.read_csv(
        F_IMDB,
        usecols=[
            "tconst", "year", "genres", "imdb_rating", "num_votes",
            "director_nconsts", "writer_nconsts", "cast_nconsts",
        ],
    ).rename(columns={"imdb_rating": "average_rating"})
    m = m[(m["num_votes"] >= CFG.imdb_min_votes) & (m["year"] >= 1982) & (m["year"] <= 2020)].copy()
    pre_all = pd.read_csv(F_PRE1982).rename(columns={"imdb_rating": "average_rating"}) if F_PRE1982.exists() else None
    pre_1k = pre_all[pre_all["num_votes"].fillna(0) >= CFG.imdb_min_votes].copy() if pre_all is not None else None

    d_main = d.copy()
    weights = season_capacity_weights(cum_share_by_week)
    open_woy = d_main["release_id"].map(s["open_wk"]).clip(upper=52)
    d_main["ln_season_cap"] = ln_season_capacity(open_woy, season_index, weights)

    recs = []
    for row in m.itertuples(index=False):
        for nm in split_names(row.director_nconsts):
            recs.append((nm, "director", row.tconst, row.year, row.average_rating))
        for nm in split_names(row.writer_nconsts):
            recs.append((nm, "writer", row.tconst, row.year, row.average_rating))
        for nm in split_names(row.cast_nconsts)[: CFG.team_top_n]:
            recs.append((nm, "actor", row.tconst, row.year, row.average_rating))
    if pre_1k is not None:
        for row in pre_1k.itertuples(index=False):
            recs.append((row.nconst, row.role, row.tconst, row.year, row.average_rating))
    pf = pd.DataFrame(recs, columns=["pid", "role", "tconst", "year", "rating"]).drop_duplicates(
        subset=["pid", "role", "tconst"]
    )

    x = d_main.copy()
    x["ln_share"] = np.log(x["domestic_gross_usd"] / x.groupby("year")["domestic_gross_usd"].transform("sum"))
    top_hist = []
    for row in x.itertuples(index=False):
        for nm in split_names(row.director_nconsts):
            top_hist.append((nm, "director", row.year, row.ln_share, row.imdb_tconst))
        for nm in split_names(row.writer_nconsts):
            top_hist.append((nm, "writer", row.year, row.ln_share, row.imdb_tconst))
        for nm in split_names(row.cast_nconsts)[: CFG.team_top_n]:
            top_hist.append((nm, "actor", row.year, row.ln_share, row.imdb_tconst))
    th = pd.DataFrame(top_hist, columns=["pid", "role", "year", "ln_share", "tconst"])

    pf_idx = {k: g for k, g in pf.groupby(["pid", "role"])}
    th_idx = {k: g for k, g in th.groupby(["pid", "role"])}

    def prior_stats(pid, role, year):
        p = pf_idx.get((pid, role))
        t = th_idx.get((pid, role))
        n_prior = 0
        rating_prior = np.nan
        if p is not None:
            prev = p[p["year"] < year]
            n_prior = len(prev)
            if n_prior:
                rating_prior = float(prev["rating"].mean())
        n_top = 0
        cash_prior = np.nan
        if t is not None:
            prev = t[t["year"] < year]
            n_top = len(prev)
            if n_top:
                cash_prior = float(prev["ln_share"].mean())
        return n_prior, rating_prior, n_top, cash_prior

    def agg_group(ids: list[str], role: str, year: int):
        stats_list = [prior_stats(pid, role, year) for pid in ids]
        n_max = max([c[0] for c in stats_list], default=0)
        r_vals = [c[1] for c in stats_list]
        r_mean = float(np.nanmean(r_vals)) if stats_list and np.isfinite(r_vals).any() else np.nan
        top_max = max([c[2] for c in stats_list], default=0)
        c_vals = [c[3] for c in stats_list]
        c_max = float(np.nanmax(c_vals)) if stats_list and np.isfinite(c_vals).any() else np.nan
        return n_max, r_mean, top_max, c_max

    rows = []
    for row in x.itertuples(index=False):
        dirs = split_names(row.director_nconsts)[:1]
        cast = split_names(row.cast_nconsts)[: CFG.team_top_n]
        wris = split_names(row.writer_nconsts)[: CFG.team_top_n]
        dn, dr, dt, dc = prior_stats(dirs[0], "director", row.year) if dirs else (0, np.nan, 0, np.nan)
        c_n, c_rating, c_top, c_cash = agg_group(cast, "actor", row.year)
        w_n, w_rating, w_top, w_cash = agg_group(wris, "writer", row.year)
        rows.append((dn, dr, dt, dc, c_n, c_rating, c_top, c_cash, w_n, w_rating, w_top, w_cash))

    cols = [
        "dir_n_prior", "dir_rating_prior", "dir_n_top_prior", "dir_cash_prior",
        "cast_n_prior_max", "cast_rating_prior_mean", "cast_n_top_prior_max", "cast_cash_prior_max",
        "wri_n_prior_max", "wri_rating_prior_mean", "wri_n_top_prior_max", "wri_cash_prior_max",
    ]
    center_cols = [
        "dir_rating_prior", "dir_cash_prior",
        "cast_rating_prior_mean", "cast_cash_prior_max",
        "wri_rating_prior_mean", "wri_cash_prior_max",
    ]
    count_cols = [
        "dir_n_prior", "cast_n_prior_max", "dir_n_top_prior", "cast_n_top_prior_max",
        "wri_n_prior_max", "wri_n_top_prior_max",
    ]
    hist_vars = [
        "ln1p_dir_n_prior", "dir_cash_prior_has", "dir_cash_prior_c", "dir_rating_prior_has", "dir_rating_prior_c",
        "ln1p_cast_n_prior_max", "cast_cash_prior_max_has", "cast_cash_prior_max_c",
        "cast_rating_prior_mean_has", "cast_rating_prior_mean_c",
        "ln1p_wri_n_prior_max", "wri_cash_prior_max_has", "wri_cash_prior_max_c",
        "wri_rating_prior_mean_has", "wri_rating_prior_mean_c",
    ]

    h = pd.DataFrame(rows, index=x.index, columns=cols)
    zall = x.join(h)
    z = zall[zall["year"] >= CFG.history_start_year].copy()
    centering = {}
    for col in center_cols:
        z[f"{col}_has"] = z[col].notna().astype(float)
        mu = z[col].mean()
        centering[col] = float(mu)
        z[f"{col}_c"] = (z[col] - mu).fillna(0.0)
    for col in count_cols:
        z[f"ln1p_{col}"] = np.log1p(z[col])

    ze = zall[zall["year"] < CFG.history_start_year].copy()
    for col in center_cols:
        ze[f"{col}_has"] = ze[col].notna().astype(float)
        ze[f"{col}_c"] = (ze[col] - centering[col]).fillna(0.0)
    for col in count_cols:
        ze[f"ln1p_{col}"] = np.log1p(ze[col])

    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in z.columns]
    out = {}

    zr = z.dropna(subset=["imdb_rating"])
    Xr = design(zr, hist_vars + genres, {"year": None, "rating4": "PG-13"})
    res_r = sm.OLS(zr["imdb_rating"], Xr).fit(cov_type="HC1")
    e_r = {
        "n": int(res_r.nobs),
        "r2": r(float(res_r.rsquared)),
        "resid_sd": r(float(np.sqrt(res_r.scale))),
        "full_coefficients": _full_vector(res_r, list(Xr.columns)),
        "centering_means": r(centering),
    }
    e_r["year_levels_offset_early"] = _offset_year_levels_ols(
        ze.dropna(subset=["imdb_rating"]), e_r["full_coefficients"]
    )
    out["imdb_rating_ols"] = e_r

    zs = z.dropna(subset=["ln_bud", "ln_dom", "ln_season_cap"]).copy()
    mu_s = float(zs["ln_season_cap"].mean())
    zs["ln_season_cap_c"] = zs["ln_season_cap"] - mu_s
    Xs = design(zs, ["ln_bud", "ln_season_cap_c"] + hist_vars + genres, {"year": None, "rating4": "PG-13"})
    names_s = list(Xs.columns) + ["log_sigma"]
    tr = truncated_normal_mle(
        zs["ln_dom"].to_numpy(), Xs.to_numpy(), zs["trunc_ln"].to_numpy(), compute_se=True
    )
    sigma = float(np.exp(np.asarray(tr.params)[-1]))
    e_s = {
        "n": int(len(zs)),
        "sigma": r(coef_entry(tr, "log_sigma", names_s, scale_sigma=True)),
        "ln_bud": r(coef_entry(tr, "ln_bud", names_s)),
        "ln_season_cap_c": r(coef_entry(tr, "ln_season_cap_c", names_s)),
        "full_coefficients": _full_vector(tr, names_s[:-1]),
        "centering_means": r({**centering, "ln_season_cap": mu_s}),
    }
    zes = ze.dropna(subset=["ln_bud", "ln_dom", "ln_season_cap"]).copy()
    zes["ln_season_cap_c"] = zes["ln_season_cap"] - mu_s
    e_s["year_levels_offset_early"] = _offset_year_levels_truncated(zes, e_s["full_coefficients"], sigma)
    out["gross_with_budget_season"] = e_s
    return out


def genre_specialization() -> dict:
    """Вероятность сохранения модального жанра по ролям (по nconst ID с учетом до-1982 истории)."""
    m = pd.read_csv(
        F_IMDB,
        usecols=[
            "tconst", "year", "genres", "num_votes",
            "director_nconsts", "writer_nconsts", "cast_nconsts",
        ],
    )
    m = m[
        (m["num_votes"] >= CFG.imdb_min_votes)
        & (m["year"] >= 1982)
        & (m["year"] <= 2020)
        & m["genres"].notna()
    ].copy()
    pre = None
    if F_PRE1982.exists():
        pre = pd.read_csv(F_PRE1982)
        pre = pre[(pre["num_votes"].fillna(0) >= CFG.imdb_min_votes) & pre["genres"].notna()].copy()

    frames = [m[["tconst", "year", "genres"]].drop_duplicates(subset=["tconst"])]
    if pre is not None:
        frames.append(pre[["tconst", "year", "genres"]].drop_duplicates(subset=["tconst"]))
    fm = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["tconst"])
    fm["glist"] = fm["genres"].str.split("|")
    all_genres = sorted({g for gl in fm["glist"] for g in gl})
    gidx = {g: i for i, g in enumerate(all_genres)}
    K = len(all_genres)

    film_vec = {}
    for row in fm.itertuples(index=False):
        v = np.zeros(K)
        for g in row.glist:
            v[gidx[g]] += 1.0 / len(row.glist)
        film_vec[row.tconst] = v
    tconsts = list(film_vec.keys())
    V = np.vstack([film_vec[t] for t in tconsts])
    pos = {t: i for i, t in enumerate(tconsts)}
    years = fm.set_index("tconst")["year"].reindex(tconsts).to_numpy()

    roles = [("director", "director_nconsts", 99), ("writer", "writer_nconsts", 99), ("actor", "cast_nconsts", 3)]
    out = {}
    for role, col, top in roles:
        person_films = defaultdict(list)
        for row in m.itertuples(index=False):
            for nm in split_names(getattr(row, col))[:top]:
                person_films[nm].append(pos[row.tconst])
        if pre is not None:
            for row in pre[pre["role"] == role].itertuples(index=False):
                if row.tconst in pos:
                    person_films[row.nconst].append(pos[row.tconst])
        persons = {k: list(dict.fromkeys(v)) for k, v in person_films.items()}
        persons = {k: v for k, v in persons.items() if len(v) >= MIN_FILMS_SPECIALIZATION}

        hits, n_tr = 0, 0
        for films in persons.values():
            fs = sorted(films, key=lambda i: years[i])
            for j in range(3, len(fs)):
                prev = V[fs[:j]].sum(axis=0)
                modal = int(np.argmax(prev))
                hits += int(V[fs[j], modal] > 0)
                n_tr += 1
        out[role] = {
            "n_persons": len(persons),
            "p_next_film_in_modal_genre": param(
                r(hits / n_tr),
                r(wilson(int(hits), n_tr)),
                n_tr,
                "доля фильмов (начиная с 4-го), содержащих главный жанр человека по предыдущим фильмам",
            ),
        }
    return out


# ---------------------------------------------------------------------------
# 3. PG-13 (описательная сводка для графика и docs/data_and_market.md)
# ---------------------------------------------------------------------------


def pg13_analysis(d: pd.DataFrame, s: pd.DataFrame) -> dict:
    x = d.copy()
    x["open_wk"] = x["release_id"].map(s["open_wk"])
    y0, w0 = CFG.pg13_intro_year, CFG.pg13_intro_week
    t = x["year"] + (x["open_wk"].fillna(26) - 1) / 52.0
    cut = y0 + (w0 - 1) / 52.0
    win = CFG.pg13_window_years
    x["regime"] = np.where(t < cut, "pre", np.where(t < cut + win, "post_3y", "later"))

    pre_pg13 = x[(x["regime"] == "pre") & (x["rating4"] == "PG-13")]
    x_clean = x[~((x["year"] < CFG.pg13_intro_year) & (x["rating4"] == "PG-13"))]

    shares = {}
    for reg in ["pre", "post_3y"]:
        g = x_clean[(x_clean["regime"] == reg) & x_clean["rating4"].isin(RATINGS)]
        n = len(g)
        shares[reg] = {"n": int(n)}
        for rt in RATINGS:
            k = int((g["rating4"] == rt).sum())
            shares[reg][rt] = {"film_share": r(k / n)}

    by_year = {}
    for yv, g in x_clean[x_clean["rating4"].isin(RATINGS)].groupby("year"):
        by_year[int(yv)] = {rt: r(float((g["rating4"] == rt).mean())) for rt in RATINGS}
        by_year[int(yv)]["n"] = int(len(g))

    return {
        "cutoff": f"{y0}W{w0:02d} (1 июля {y0})",
        "rating_shares_pre_vs_post3y": shares,
        "pg13_labelled_before_cutoff": {"n": int(len(pre_pg13)), "titles": pre_pg13["title"].tolist()},
        "rating_shares_by_year_top100": by_year,
    }


# ---------------------------------------------------------------------------
# 4. Структура рынка дистрибьюторов
# ---------------------------------------------------------------------------

MAJOR_PATTERNS = {
    "Disney": r"disney|buena vista|touchstone|hollywood pictures",
    "Warner": r"^warner bros",
    "Paramount": r"^paramount pictures$|^paramount$",
    "Universal": r"^universal",
    "Fox": r"20th century|twentieth century",
    "Sony": r"sony pictures releasing|^columbia|tristar|tri-star|^sony pictures$",
    "MGM/UA": r"metro-goldwyn|^mgm|^united artists|^ua$",
}


def distributor_group(name) -> str:
    if not isinstance(name, str):
        return "Unknown"
    low = name.lower()
    for grp, pat in MAJOR_PATTERNS.items():
        if re.search(pat, low):
            return grp
    return name


def market_structure(b: pd.DataFrame, s: pd.DataFrame, d: pd.DataFrame) -> dict:
    out: dict = {"majors_definition": {k: v for k, v in MAJOR_PATTERNS.items()}}

    bb = b[(b["year"] >= 1982) & (b["year"] <= 1989)].copy()
    bb["grp"] = bb["distributor"].map(distributor_group)
    shares = bb.groupby(["year", "grp"])["weekly_gross_usd"].sum()
    shares = shares / shares.groupby("year").transform("sum")
    maj = shares[shares.index.get_level_values("grp").isin(MAJOR_PATTERNS.keys())].groupby("year").sum()
    out["majors_gross_share_1982_1989"] = param(
        r(float(maj.mean())),
        r(bootstrap_ci(maj.values, np.mean, tag="maj1982_1989")),
        int(len(maj)),
        "доля сборов 7 групп мейджоров (1982-1989)",
    )

    ss = s.copy()
    ss["grp"] = ss["distributor"].map(distributor_group)
    ss["is_major"] = ss["grp"].isin(MAJOR_PATTERNS.keys())
    wide = ss[ss["wide"]]
    per = wide.groupby(["open_year", "grp"]).size().rename("n").reset_index()
    d_nm = d[~d["distributor"].map(distributor_group).isin(MAJOR_PATTERNS.keys())]
    for lab, lo, hi in [
        ("1982_1989", 1982, 1989),
        ("1990_1998", 1990, 1998),
        ("1999_2005", 1999, 2005),
        ("2006_2019", 2006, 2019),
    ]:
        pm = per[(per["open_year"] >= lo) & (per["open_year"] <= hi) & per["grp"].isin(MAJOR_PATTERNS.keys())]
        out[f"wide_releases_per_major_per_year_{lab}"] = param(
            float(pm["n"].median()),
            r(bootstrap_ci(pm["n"], tag=f"wpm{lab}")),
            int(len(pm)),
            "медиана числа широких релизов мейджора в год",
        )
        nonmaj = wide[(wide["open_year"] >= lo) & (wide["open_year"] <= hi) & (~wide["is_major"])]
        nm_year = nonmaj.groupby("open_year").size().reindex(range(lo, hi + 1), fill_value=0)
        tn_nm_year = d_nm.groupby("year").size().reindex(range(lo, hi + 1), fill_value=0)
        out[f"non_major_releases_by_year_{lab}"] = {
            int(y): max(int(nm_year.get(y, 0)), int(tn_nm_year.get(y, 0))) for y in range(lo, hi + 1)
        }

    dd = d.copy()
    dd["grp"] = dd["distributor"].map(distributor_group)
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in dd.columns]
    out["portfolio_profiles_top100_by_period"] = portfolio_profiles_by_period(dd, s, genres)
    out["genre_segmentation_5yr"] = genre_representativeness_5yr()
    return out


def portfolio_profiles_by_period(dd: pd.DataFrame, s: pd.DataFrame, genres: list[str]) -> dict:
    """Профили портфелей 7 мейджоров и агрегата не мейджоров в топ-100 по эпохам."""
    x = dd.copy()
    x["open_wk"] = x["release_id"].map(s["open_wk"])
    t = x["year"] + (x["open_wk"].fillna(26) - 1) / 52.0
    cut = CFG.pg13_intro_year + (CFG.pg13_intro_week - 1) / 52.0
    x["pg13_regime"] = np.where(t < cut, "pre_pg13", "post_pg13")
    x["group"] = np.where(x["grp"].isin(MAJOR_PATTERNS.keys()), x["grp"], "non_majors")
    gnames = [g.replace("genre_", "") for g in genres]
    gm = x[genres].fillna(0).astype(int).to_numpy()
    x["genre_set"] = ["|".join(n for n, f in zip(gnames, row) if f) for row in gm]
    out = {}
    for lab, lo, hi in [
        ("1982-1989", 1982, 1989),
        ("1990-1998", 1990, 1998),
        ("1999-2005", 1999, 2005),
        ("2006-2019", 2006, 2019),
    ]:
        per = x[(x["year"] >= lo) & (x["year"] <= hi)]
        po = {}
        for grp_name, g in per.groupby("group"):
            gs = g[genres].sum()
            gs = gs / gs.sum()
            bud = g["production_budget_usd"].where(g["production_budget_usd"] > 0).dropna()
            lb = np.log(bud)
            counts = {}
            for reg, gr in g.groupby("pg13_regime"):
                key = gr["genre_set"] + "||" + gr["rating4"].astype(str)
                counts[reg] = {k: int(v) for k, v in key.value_counts().sort_index().items()}
            po[grp_name] = {
                "n_top100": int(len(g)),
                "budget_usd": {
                    "n": int(len(bud)),
                    "median": r(float(bud.median()), 0) if len(bud) else None,
                    "ln_mean": r(float(lb.mean())) if len(bud) else None,
                    "ln_sd": r(float(lb.std())) if len(bud) > 1 else None,
                },
                "genre_hhi": r(float((gs**2).sum())),
                "film_attribute_counts": counts,
            }
        out[lab] = po
    return out


CANONICAL_IMDB_GENRES = [
    "Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary",
    "Drama", "Family", "Fantasy", "History", "Horror", "Music", "Musical", "Mystery",
    "Romance", "Sci-Fi", "Sport", "Thriller", "War", "Western",
]
FIVE_YEAR_BINS = [
    ("1982-1985", 1982, 1985),
    ("1986-1990", 1986, 1990),
    ("1991-1995", 1991, 1995),
    ("1996-2000", 1996, 2000),
    ("2001-2005", 2001, 2005),
    ("2006-2010", 2006, 2010),
    ("2011-2015", 2011, 2015),
    ("2016-2020", 2016, 2020),
]
DECADE_BINS = [
    ("1982-1989", 1982, 1989),
    ("1990-1999", 1990, 1999),
    ("2000-2009", 2000, 2009),
    ("2010-2020", 2010, 2020),
]


def _genre_shares_for_slice(df: pd.DataFrame, genre_cols: list[str], genres: list[str]) -> dict:
    n = int(len(df))
    if n == 0:
        zeros = {g: 0.0 for g in genres}
        return {"n_films": 0, "film_incidence": dict(zeros), "normalized_weights": dict(zeros)}
    counts = df[genre_cols].sum()
    total = float(counts.sum())
    incidence = {g: r(float(counts[col] / n)) for g, col in zip(genres, genre_cols)}
    weights = {
        g: r(float(counts[col] / total)) if total > 0 else 0.0
        for g, col in zip(genres, genre_cols)
    }
    return {
        "n_films": n,
        "film_incidence": incidence,
        "normalized_weights": weights,
    }


def _attach_canonical_genre_flags(df: pd.DataFrame, genres: list[str]) -> tuple[pd.DataFrame, list[str]]:
    x = df[["year", "genres"]].copy()
    split_sets = x["genres"].fillna("").map(lambda s: set(p for p in str(s).split("|") if p))
    cols = []
    for g in genres:
        col = f"_cg_{g}"
        cols.append(col)
        x[col] = split_sets.map(lambda s, target=g: 1.0 if target in s else 0.0)
    return x, cols


def genre_representativeness_5yr() -> dict:
    """Сравнение жанровой структуры выборки топ-100 (N=3 900) и всех фильмов IMDb (>= 1 000 голосов)."""
    top_df = pd.read_csv(F_MOVIES, usecols=["year", "genres"])
    top_df = top_df[(top_df["year"] >= 1982) & (top_df["year"] <= 2020)].copy()

    imdb_df = pd.read_csv(F_IMDB, usecols=["year", "genres", "num_votes"])
    imdb_1k_df = imdb_df[
        (imdb_df["year"] >= 1982)
        & (imdb_df["year"] <= 2020)
        & (imdb_df["num_votes"].fillna(0) >= CFG.imdb_min_votes)
    ].copy()

    top_flags, cols = _attach_canonical_genre_flags(top_df, CANONICAL_IMDB_GENRES)
    imdb_1k_flags, _ = _attach_canonical_genre_flags(imdb_1k_df, CANONICAL_IMDB_GENRES)

    def _summarize_bins(bins: list[tuple[str, int, int]]) -> dict:
        out_bins = {}
        for lab, lo, hi in bins:
            out_bins[lab] = {
                "years": [lo, hi],
                "top100_sample": _genre_shares_for_slice(
                    top_flags[(top_flags["year"] >= lo) & (top_flags["year"] <= hi)], cols, CANONICAL_IMDB_GENRES
                ),
                "imdb_theatrical_1000v": _genre_shares_for_slice(
                    imdb_1k_flags[(imdb_1k_flags["year"] >= lo) & (imdb_1k_flags["year"] <= hi)], cols, CANONICAL_IMDB_GENRES
                ),
            }
        return out_bins

    return {
        "genres": CANONICAL_IMDB_GENRES,
        "periods_5yr_order": [lab for lab, _, _ in FIVE_YEAR_BINS],
        "decades_order": [lab for lab, _, _ in DECADE_BINS],
        "five_year_periods": _summarize_bins(FIVE_YEAR_BINS),
        "decades": _summarize_bins(DECADE_BINS),
    }


# ---------------------------------------------------------------------------
# Графики
# ---------------------------------------------------------------------------


def make_figures(res: dict, d: pd.DataFrame) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.size": 9.5,
        "axes.titlesize": 10.5,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.5,
    })
    made = []

    # 1. Сезонность (1982-2019, без ковидного 2020 г.)
    se = res["run_dynamics"]["seasonality"]
    w = sorted(int(k) for k in se["market_size_index_by_week_of_year"])
    idx_all = {int(k): float(se["market_size_index_by_week_of_year"][k]) for k in w}
    fig, ax1 = plt.subplots(figsize=(9.2, 4.8))
    l1, = ax1.plot(w, [idx_all[k] for k in w], lw=2.2, color="#1f77b4", label="индекс емкости 1982-2019", zorder=4)
    l2, = ax1.plot(w, [se["market_size_index_1982_1998"].get(k, np.nan) for k in w], lw=1.2, alpha=0.72, color="#ff7f0e", label="1982-1998", zorder=3)
    l3, = ax1.plot(w, [se["market_size_index_2002_2019"].get(k, np.nan) for k in w], lw=1.2, alpha=0.72, color="#2ca02c", label="2002-2019", zorder=3)
    ax2 = ax1.twinx()
    ws = sorted(int(k) for k in se["wide_openings_share_by_week_of_year"])
    bars = ax2.bar(ws, [se["wide_openings_share_by_week_of_year"][k] for k in ws], alpha=0.22, color="#7f7f7f", label="доля стартов широких релизов", zorder=1)
    ax1.set_zorder(ax2.get_zorder() + 1)
    ax1.patch.set_visible(False)
    ax1.set_xlim(0.3, 52.7)
    ax1.set_ylim(0.42, 2.08)
    ax2.set_ylim(0.0, 0.036)
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y * 100:.1f}%"))
    ax1.set_xlabel("неделя года")
    ax1.set_ylabel("индекс емкости (среднее года = 1)")
    ax2.set_ylabel("доля стартов")
    ax1.grid(alpha=0.25)

    ann_bbox = {"boxstyle": "round,pad=0.22", "facecolor": "white", "edgecolor": "#cbd5e1", "alpha": 0.92}
    ann_arrow = {"arrowstyle": "->", "color": "#334155", "lw": 1.0}
    ax1.annotate(
        "Летний пик\n(нед. 26)",
        xy=(26, idx_all[26]),
        xytext=(32.5, 1.83),
        fontsize=8.2,
        fontweight="bold",
        color="#0f172a",
        ha="left",
        bbox=ann_bbox,
        arrowprops=ann_arrow,
        zorder=6,
    )
    ax1.annotate(
        "Спад сентября\n(нед. 37)",
        xy=(37, idx_all[37]),
        xytext=(30.5, 0.49),
        fontsize=8.2,
        fontweight="bold",
        color="#0f172a",
        ha="center",
        bbox=ann_bbox,
        arrowprops=ann_arrow,
        zorder=6,
    )
    ax1.annotate(
        "День благодарения\n(нед. 47)",
        xy=(47, idx_all[47]),
        xytext=(38.5, 1.46),
        fontsize=8.2,
        fontweight="bold",
        color="#0f172a",
        ha="center",
        bbox=ann_bbox,
        arrowprops=ann_arrow,
        zorder=6,
    )
    ax1.annotate(
        "Рождество\n(нед. 52)",
        xy=(52, idx_all[52]),
        xytext=(44.2, 1.88),
        fontsize=8.2,
        fontweight="bold",
        color="#0f172a",
        ha="center",
        bbox=ann_bbox,
        arrowprops=ann_arrow,
        zorder=6,
    )

    handles = [l1, l2, l3, bars]
    labels = [h.get_label() for h in handles]
    ax1.legend(handles, labels, loc="upper left", ncol=2, framealpha=0.95, fontsize=8.2)
    ax1.set_title("Сезонность емкости рынка и стартов широких релизов\n1982-2019 (без ковидного 2020 г.)", fontweight="bold", pad=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "seasonality.png", dpi=180)
    plt.close(fig)
    made.append("seasonality.png")

    # 2. Доли рейтингов MPAA по годам (1982-2019, без 2020 г.)
    mpaa_chart = d[["year", "rating4"]].copy()
    mpaa_chart["chart_rating"] = np.where(
        (mpaa_chart["year"] < CFG.pg13_intro_year) & (mpaa_chart["rating4"] == "PG-13"),
        "Другие / н/д",
        mpaa_chart["rating4"],
    )
    mpaa_rated = mpaa_chart[mpaa_chart["chart_rating"].isin(RATINGS)]
    yrs = sorted(int(y) for y in mpaa_rated["year"].unique())
    by_clean = {
        y: {rt: float((g["chart_rating"] == rt).mean()) for rt in RATINGS}
        for y, g in mpaa_rated.groupby("year")
    }
    fig, ax = plt.subplots(figsize=(9.0, 4.7))
    bottom = np.zeros(len(yrs))
    colors = {"G": "#4c72b0", "PG": "#dd8452", "PG-13": "#55a868", "R": "#c44e52"}
    for rt in RATINGS:
        vals = np.array([by_clean[y][rt] for y in yrs])
        ax.bar(yrs, vals, bottom=bottom, label=rt, color=colors.get(rt), width=0.82)
        bottom += vals
    ax.axvline(CFG.pg13_intro_year, color="#111111", ls="--", lw=1.4, label="введение PG-13 (июль 1984)")
    ax.set_xlim(min(yrs) - 0.8, max(yrs) + 0.8)
    ax.set_ylim(0.0, 1.15)
    ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{int(round(y * 100))}%"))
    ax.set_xlabel("год")
    ax.set_ylabel("доля фильмов топ-100 с рейтингом MPAA")
    ax.set_title("Структура рейтингов MPAA в топ-100 проката США\n1982-2019 (без 2020 г.)", fontweight="bold", pad=8)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(ncol=5, loc="upper center", framealpha=0.95, fontsize=8.2)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "mpaa_shares_by_year.png", dpi=180)
    plt.close(fig)
    made.append("mpaa_shares_by_year.png")

    # 3. Пятилетние доли топ-8 жанров: выборка топ-100 vs все фильмы IMDb (>= 1 000 голосов)
    seg = res["market_structure"]["genre_segmentation_5yr"]
    top_genres = ["Comedy", "Drama", "Action", "Adventure", "Thriller", "Horror", "Sci-Fi", "Animation"]
    genre_titles_ru = {
        "Comedy": "Комедия",
        "Drama": "Драма",
        "Action": "Боевик",
        "Adventure": "Приключения",
        "Thriller": "Триллер",
        "Horror": "Ужасы",
        "Sci-Fi": "Фантастика",
        "Animation": "Анимация",
    }
    bins = seg["periods_5yr_order"]
    five_yr = seg["five_year_periods"]
    x_pos = np.arange(len(bins))
    n_top_total = sum(int(five_yr[b]["top100_sample"]["n_films"]) for b in bins)
    n_imdb_total = sum(int(five_yr[b]["imdb_theatrical_1000v"]["n_films"]) for b in bins)

    y_ceil = max(
        max(
            five_yr[b][grp]["film_incidence"][g] * 100.0
            for b in bins
            for g in top_genres
            for grp in ("top100_sample", "imdb_theatrical_1000v")
        ) + 4.0,
        58.0,
    )

    fig, axes = plt.subplots(2, 4, figsize=(14.5, 7.6), sharex=True, sharey=True)
    axes_flat = axes.ravel()
    n_top_str = f"{n_top_total:,}".replace(",", " ")
    n_imdb_str = f"{n_imdb_total:,}".replace(",", " ")
    lbl_top = f"Топ-100 проката США (N={n_top_str})"
    lbl_imdb = f"Все фильмы IMDb (>= 1 000 голосов, N={n_imdb_str})"
    for idx, genre in enumerate(top_genres):
        ax = axes_flat[idx]
        y_top = [five_yr[b]["top100_sample"]["film_incidence"][genre] * 100.0 for b in bins]
        y_imdb = [five_yr[b]["imdb_theatrical_1000v"]["film_incidence"][genre] * 100.0 for b in bins]
        ax.plot(x_pos, y_top, marker="o", ms=4.5, lw=2.0, color="#1f77b4", label=lbl_top)
        ax.plot(x_pos, y_imdb, marker="s", ms=4.2, lw=1.8, ls="--", color="#d62728", label=lbl_imdb)
        ax.set_title(genre_titles_ru[genre], fontweight="bold", pad=6)
        ax.grid(alpha=0.28)
        ax.set_ylim(0.0, y_ceil)
        ax.set_xticks(x_pos)
        ax.set_xticklabels(bins, rotation=42, ha="right", fontsize=8)
        if idx % 4 == 0:
            ax.set_ylabel("% фильмов")

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.946), ncol=2, frameon=True, framealpha=0.95, fontsize=9.5)
    fig.suptitle("Жанровая структура по пятилеткам (1982-2020): топ-100 проката США против всех фильмов IMDb", fontsize=12, fontweight="bold", y=0.986)
    fig.tight_layout(rect=[0.01, 0.01, 0.99, 0.905])
    fig.savefig(FIG_DIR / "genre_shares_5yr.png", dpi=180)
    plt.close(fig)
    made.append("genre_shares_5yr.png")

    return made


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> None:
    global CFG
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n-boot", type=int, default=CFG.n_boot)
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args()
    CFG = Config(n_boot=args.n_boot)

    b = load_bom()
    d = load_full()
    f, s = release_panel(b)
    print(f"[data] BOM строк {len(b):,}, релизов в панели {len(s):,}; топ-100 фильмов {len(d):,}")

    res: dict = {
        "meta": {
            "generated_by": "scripts/estimate_market.py",
            "config": CFG.__dict__,
            "inputs": [str(p.relative_to(ROOT)) for p in (F_BOM, F_MOVIES, F_IMDB, F_PRE1982) if p.exists()],
        }
    }

    print("[1] прокатная динамика")
    wide_full_ids = s.index[s["wide"] & s["full_cov"]]
    seas, season_index = seasonality(b, s)
    dyn = {
        "decay_fit_wide_2002_2019": fit_decay_gamma_wide(f, wide_full_ids, "wide0219"),
        "implied_retention_from_legs": implied_decay_from_legs(d, f),
        "seasonality": seas,
        "run_length": r(run_length(f, s)),
        "legs_distribution": legs_distribution(d),
        "legs_determinants": decay_determinants(d),
    }
    res["run_dynamics"] = dyn

    print("[2] команда и специализация")
    res["talent"] = {
        "history_effects": talent_history(d, s, season_index, dyn["run_length"]["wide_cum_gross_share_by_week"]),
        "genre_specialization": genre_specialization(),
    }

    print("[3] PG-13")
    res["pg13"] = pg13_analysis(d, s)

    print("[4] структура рынка")
    res["market_structure"] = market_structure(b, s, d)

    if not args.no_figures:
        res["meta"]["figures"] = [f"docs/figures/{x}" for x in make_figures(res, d)]

    OUT_JSON.write_text(json.dumps(r(res), ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[ok] {OUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
