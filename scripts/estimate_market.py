#!/usr/bin/env python3
"""Оценка параметров кинорынка США для калибровки агентной модели производства.

Скрипт воспроизводимо считает из витрин `data/processed/` все эмпирические
параметры, на которых строится имитационная модель киностудии:

1. прокатная динамика (форма недельной кривой, удержание, длительность, legs, сезонность);
2. связь сборов с бюджетом, остаточный разброс и тяжелый хвост с учетом усечения выборки;
3. влияние истории команды (режиссер, сценаристы, актеры) и жанровая специализация талантов;
4. изменения структуры рынка вокруг введения рейтинга PG-13 (1984);
5. структура рынка дистрибьюторов (концентрация, число релизов, профили портфелей);
6. сводный список целевых моментов калибровки (stylized facts) с допусками.

Литературные параметры (длительности стадий производства, доля проката студии и тд)
не оцениваются по данным: они читаются из `data/reference/literature_params.json`
вместе со ссылками на источники и переносятся в итоговый JSON без изменений.

Запуск из любой директории:

    python scripts/estimate_market.py [--n-boot 1000] [--no-figures]

Выход: `data/processed/market_estimates.json` и графики `docs/figures/*.png`.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import warnings
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import optimize, stats
from statsmodels.base.model import GenericLikelihoodModel

warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from media_abm.stats import gini, top_share, powerlaw_alpha, ols_fit, truncated_normal_mle

DATA = ROOT / "data" / "processed"
DATA_SOURCES = ROOT / "data" / "sources"
OUT_JSON = DATA / "market_estimates.json"
FIG_DIR = ROOT / "docs" / "figures"

F_BOM = DATA_SOURCES / "bom_weekly_1981_2020.csv"
F_MOVIES = DATA / "movies_1982_2020.csv"
F_THE_NUMBERS = DATA_SOURCES / "the_numbers_1982_2020.csv"
F_IMDB = DATA_SOURCES / "imdb_movies_1982_2020.csv.gz"
F_PRE1982 = DATA_SOURCES / "imdb_talent_credits_pre1982.csv.gz"

GENRES = [
    "Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary",
    "Drama", "Family", "Fantasy", "History", "Horror", "Music", "Mystery", "Romance",
    "SciFi", "Sport", "Thriller", "War",
]
RATINGS = ["G", "PG", "PG-13", "R"]


@dataclass(frozen=True)
class Config:
    """Методологические настройки оценки (определения, а не калибруемые числа)."""

    seed: int = 20261111
    n_boot: int = 1000
    # Определение широкого релиза Box Office Mojo: 600+ кинотеатров на старте.
    wide_threshold: int = 600
    # С 2002 г. недельный чарт BOM включает практически все релизы (130-160 позиций в неделю);
    # до 1999 г. чарт обрезан до ~15-25 позиций, 1999-2001 - до ~60.
    full_coverage_start: int = 2002
    first_year: int = 1982
    last_year: int = 2019  # 2020 исключен из-за закрытия кинотеатров
    focus_start: int = 1982
    focus_end: int = 2005
    min_weeks_fit: int = 5
    fit_max_week: int = 16
    pg13_intro_year: int = 1984
    pg13_intro_week: int = 27  # 1 июля 1984 г.
    pg13_window_years: int = 3
    history_start_year: int = 1992  # не менее 10 лет истории IMDb (с 1982) до года выхода
    imdb_min_votes: int = 1000
    min_films_specialization: int = 5
    n_permutations: int = 20
    # Состав команды в признаках истории: первые N сценаристов и актеров в титрах IMDb.
    team_top_n: int = 3
    # Минимальное число наблюдений в хвосте при выборе xmin (Clauset, Shalizi, Newman 2009).
    tail_min_n: int = 50
    # Предельное число кандидатов xmin (равномерная сетка квантилей), чтобы перебор оставался быстрым.
    tail_xmin_grid: int = 400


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


# gini and top_share imported from media_abm.stats


def wilson(k: int, n: int, z: float = 1.959964) -> list[float]:
    """Интервал Уилсона для доли."""
    if n == 0:
        return [float("nan"), float("nan")]
    p = k / n
    den = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / den
    return [c - h, c + h]


def hill_alpha(x, k: int) -> float:
    """Оценка Хилла индекса хвоста Парето по k верхним порядковым статистикам."""
    s = np.sort(np.asarray(x, dtype=float))[::-1]
    s = s[s > 0]
    if k >= len(s):
        return float("nan")
    return float(k / np.sum(np.log(s[:k] / s[k])))


def powerlaw_fit(x, min_tail: int | None = None):
    """Непрерывный Парето-хвост по Clauset, Shalizi, Newman (2009): xmin по минимуму KS."""
    min_tail = CFG.tail_min_n if min_tail is None else min_tail
    s = np.sort(np.asarray(x, dtype=float))
    s = s[s > 0]
    cands = np.unique(s[: len(s) - min_tail])
    if len(cands) > CFG.tail_xmin_grid:
        cands = np.quantile(cands, np.linspace(0, 1, CFG.tail_xmin_grid))
    best = (np.inf, None, None, None)
    for xm in cands:
        t = s[s >= xm]
        n = len(t)
        if n < min_tail:
            continue
        a = 1 + n / np.sum(np.log(t / xm))
        emp = np.arange(n) / n
        theo = 1 - (t / xm) ** (1 - a)
        ks = np.max(np.abs(emp - theo))
        if ks < best[0]:
            best = (ks, xm, a, n)
    ks, xm, a, n = best
    # индекс alpha в нотации CCDF P(X > x) ~ x^{-(a-1)}
    return {"alpha_ccdf": float(a - 1), "xmin": float(xm), "n_tail": int(n), "ks": float(ks)}


def powerlaw_bootstrap(x, tag: str, n_boot: int | None = None):
    """Бутстрап-интервал индекса хвоста с переоценкой xmin на каждой реплике."""
    rng = rng_for(tag)
    x = np.asarray(x, dtype=float)
    nb = min(n_boot or CFG.n_boot, 300)
    reps = []
    for _ in range(nb):
        xb = x[rng.integers(0, len(x), len(x))]
        reps.append(powerlaw_fit(xb)["alpha_ccdf"])
    return [float(np.quantile(reps, 0.025)), float(np.quantile(reps, 0.975))]


class TruncatedRegression:
    """Усеченная нормальная регрессия снизу (интерфейс к truncated_normal_mle)."""

    def __init__(self, endog, exog, trunc, **kwds):
        self.endog = np.asarray(endog, dtype=float)
        self.exog = np.asarray(exog, dtype=float)
        self.trunc = np.asarray(trunc, dtype=float)

    def fit(self, **kwds):
        return truncated_normal_mle(self.endog, self.exog, self.trunc, compute_se=True)


def coef_entry(res, name: str, names: list[str], scale_sigma: bool = False) -> dict:
    """Извлекает коэффициент с 95% интервалом из результата statsmodels."""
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
    d["ln_open"] = np.log(d["opening_weekend_usd"].where(d["opening_weekend_usd"] > 0))
    d["ln_open_th"] = np.log(d["opening_theaters"].where(d["opening_theaters"] > 0))
    d["rating4"] = d["mpaa_rating"].where(d["mpaa_rating"].isin(RATINGS), "Other")
    for g in GENRES:
        tgt = "Sci-Fi" if g == "SciFi" else g
        d[f"genre_{g}"] = d["genres"].fillna("").map(lambda s, t=tgt, g=g: float(t in str(s).split("|") or g in str(s).split("|")))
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
        "max_th": g["theaters_count"].max(),
        "tot": g["total_gross_usd"].max(),
        "sum_g": g["weekly_gross_usd"].sum(),
        "n_weeks": g["week_in_release"].max(),
        "n_obs": g["week_in_release"].size(),
        "distributor": first["distributor"],
    })
    peak_idx = g["weekly_gross_usd"].idxmax()
    s["peak_wk"] = f.loc[peak_idx.values, "week_in_release"].values
    s["wide"] = s["open_th"] >= CFG.wide_threshold
    s["platform"] = (~s["wide"]) & (s["max_th"] >= CFG.wide_threshold)
    s = s[(s["open_year"] >= CFG.first_year) & (s["open_year"] <= CFG.last_year)]
    f = f[f["release_id"].isin(s.index)]
    s["full_cov"] = s["open_year"] >= CFG.full_coverage_start
    return f, s


def chart_depth(b: pd.DataFrame) -> dict:
    per = b.groupby(["year", "week_id"]).size().groupby("year").mean()
    return {int(k): float(v) for k, v in per.items()}


# ---------------------------------------------------------------------------
# 1. Прокатная динамика
# ---------------------------------------------------------------------------


def period_label(y: int) -> str:
    if y <= 1989:
        return "1982-1989"
    if y <= 1998:
        return "1990-1998"
    if y <= 2005:
        return "1999-2005"
    return "2006-2019"


PERIODS = ["1982-1989", "1990-1998", "1999-2005", "2006-2019"]


def run_shape(f: pd.DataFrame, s: pd.DataFrame, top_ids: set) -> dict:
    out = {}
    full = s[s["full_cov"] & (s["open_year"] <= CFG.last_year)]
    n = len(full)
    k_wide = int(full["wide"].sum())
    k_plat = int(full["platform"].sum())
    out["share_wide_releases_2002_2019"] = param(k_wide / n, wilson(k_wide, n), n,
        "доля релизов со стартом в 600+ кинотеатрах, полный чарт BOM 2002-2019")
    out["share_platform_releases_2002_2019"] = param(k_plat / n, wilson(k_plat, n), n,
        "доля релизов со стартом <600 и расширением до 600+ (платформенный релиз)")
    out["gross_share_wide_openers_2002_2019"] = param(float(full.loc[full["wide"], "tot"].sum() / full["tot"].sum()), None, n,
        "доля совокупных сборов, приходящаяся на широкие релизы")
    for lab, mask in [("wide", full["wide"]), ("platform", full["platform"]),
                      ("limited", (~full["wide"]) & (~full["platform"]))]:
        x = full.loc[mask]
        k = int((x["peak_wk"] == 1).sum())
        out[f"share_peak_week1_{lab}_2002_2019"] = param(k / len(x), wilson(k, len(x)), len(x),
            f"доля релизов ({lab}) с максимумом недельных сборов на 1-й неделе")
        if lab == "platform":
            out["platform_peak_week_median"] = param(float(x["peak_wk"].median()),
                bootstrap_ci(x["peak_wk"], tag="platpeak"), len(x), "медианная неделя пика платформенных релизов")
    # Для топ-100 фильмов по периодам (неделя 1 видна во всех эпохах).
    t = s[s.index.isin(top_ids)].copy()
    t["period"] = t["open_year"].map(period_label)
    by = {}
    for p in PERIODS:
        x = t[t["period"] == p]
        k = int((x["peak_wk"] == 1).sum())
        by[p] = {"share_peak_week1": r(k / len(x)), "ci95": r(wilson(k, len(x))), "n": int(len(x)),
                 "share_wide_open": r(float(x["wide"].mean()))}
    out["top100_peak_week1_by_period"] = by
    return out


def retention_tables(f: pd.DataFrame, s: pd.DataFrame, top_ids: set):
    """Недельное удержание r_t = G_{t+1} / G_t."""
    f = f.copy()
    f["g_next"] = f.groupby("release_id")["weekly_gross_usd"].shift(-1)
    f["wir_next"] = f.groupby("release_id")["week_in_release"].shift(-1)
    f["woy_next"] = f.groupby("release_id")["woy"].shift(-1)
    c = f[(f["wir_next"] == f["week_in_release"] + 1) & (f["weekly_gross_usd"] > 0) & (f["g_next"] > 0)].copy()
    c["ret"] = c["g_next"] / c["weekly_gross_usd"]
    c = c.join(s[["open_year", "wide", "full_cov", "open_th"]], on="release_id")
    c["top100"] = c["release_id"].isin(top_ids)
    c["period"] = c["open_year"].map(period_label)
    tables = {}
    for p in PERIODS:
        x = c[(c["period"] == p) & c["top100"] & (c["week_in_release"] <= 12)]
        rows = {}
        for t, grp in x.groupby("week_in_release"):
            rows[int(t)] = {"median": r(float(grp["ret"].median())), "q25": r(float(grp["ret"].quantile(0.25))),
                            "q75": r(float(grp["ret"].quantile(0.75))), "n": int(len(grp))}
        tables[p] = rows
    wide_full = c[c["full_cov"] & c["wide"] & (c["week_in_release"] <= 20)]
    rows = {}
    for t, grp in wide_full.groupby("week_in_release"):
        rows[int(t)] = {"median": r(float(grp["ret"].median())),
                        "ci95": r(bootstrap_ci(grp["ret"], tag=f"ret{t}", n_boot=300)),
                        "q25": r(float(grp["ret"].quantile(0.25))), "q75": r(float(grp["ret"].quantile(0.75))),
                        "n": int(len(grp))}
    return c, {"top100_by_period_weeks1_12": tables, "wide_2002_2019_weeks1_20": rows}


def fit_decay_models(f: pd.DataFrame, s: pd.DataFrame, ids, label: str) -> dict:
    """Пофильмовая подгонка ln G_t: экспонента (a - lam (t-1)) и гамма-форма (a + b ln t - lam t)."""
    recs = []
    sub = f[f["release_id"].isin(ids) & (f["week_in_release"] <= CFG.fit_max_week) & (f["weekly_gross_usd"] > 0)]
    for rid, g in sub.groupby("release_id"):
        t = g["week_in_release"].to_numpy(dtype=float)
        # только непрерывный отрезок с 1-й недели
        contiguous = np.cumprod(np.r_[1, np.diff(t) == 1]).astype(bool)
        t = t[contiguous]
        y = np.log(g["weekly_gross_usd"].to_numpy(dtype=float)[contiguous])
        n = len(t)
        if n < CFG.min_weeks_fit:
            continue
        X1 = np.c_[np.ones(n), t - 1]
        b1, rss1 = np.linalg.lstsq(X1, y, rcond=None)[:2]
        rss1 = float(rss1[0]) if len(rss1) else float(np.sum((y - X1 @ b1) ** 2))
        X2 = np.c_[np.ones(n), np.log(t), t]
        b2, rss2 = np.linalg.lstsq(X2, y, rcond=None)[:2]
        rss2 = float(rss2[0]) if len(rss2) else float(np.sum((y - X2 @ b2) ** 2))
        recs.append({"release_id": rid, "n": n, "lam_exp": -b1[1], "rss1": max(rss1, 1e-12),
                     "beta_gamma": b2[1], "lam_gamma": -b2[2], "rss2": max(rss2, 1e-12)})
    df = pd.DataFrame(recs)
    if df.empty:
        return {"n_films": 0}
    aic1 = float(np.sum(df["n"] * np.log(df["rss1"] / df["n"]) + 2 * 3))
    aic2 = float(np.sum(df["n"] * np.log(df["rss2"] / df["n"]) + 2 * 4))
    bic1 = float(np.sum(df["n"] * np.log(df["rss1"] / df["n"]) + 3 * np.log(df["n"])))
    bic2 = float(np.sum(df["n"] * np.log(df["rss2"] / df["n"]) + 4 * np.log(df["n"])))
    better2 = float(np.mean(df["n"] * np.log(df["rss2"] / df["rss1"]) + np.log(df["n"]) < 0))
    ret_exp = np.exp(-df["lam_exp"])
    out = {
        "n_films": int(len(df)),
        "exponential_weekly_retention_median": param(r(float(ret_exp.median())),
            r(bootstrap_ci(ret_exp, tag=f"rexp{label}")), int(len(df)), "exp(-lam), МНК по ln G_t, недели 1-16"),
        "exponential_weekly_retention_iqr": r([float(ret_exp.quantile(0.25)), float(ret_exp.quantile(0.75))]),
        "exponential_lambda_mean": r(float(df["lam_exp"].mean())),
        "exponential_lambda_sd": r(float(df["lam_exp"].std())),
        "gamma_beta_median": param(r(float(df["beta_gamma"].median())),
            r(bootstrap_ci(df["beta_gamma"], tag=f"bg{label}")), int(len(df)),
            "b в ln G_t = a + b ln t - lam t; b < 0 - затухание быстрее экспоненты в первые недели"),
        "gamma_beta_iqr": r([float(df["beta_gamma"].quantile(0.25)), float(df["beta_gamma"].quantile(0.75))]),
        "gamma_lambda_median": param(r(float(df["lam_gamma"].median())),
            r(bootstrap_ci(df["lam_gamma"], tag=f"lg{label}")), int(len(df)), "lam в гамма-форме"),
        "gamma_lambda_iqr": r([float(df["lam_gamma"].quantile(0.25)), float(df["lam_gamma"].quantile(0.75))]),
        "corr_beta_lambda_gamma": r(float(np.corrcoef(df["beta_gamma"], df["lam_gamma"])[0, 1])),
        "aic_exponential": r(aic1, 1), "aic_gamma": r(aic2, 1),
        "bic_exponential": r(bic1, 1), "bic_gamma": r(bic2, 1),
        "share_films_bic_prefers_gamma": r(better2),
        "median_rmse_exponential": r(float(np.median(np.sqrt(df["rss1"] / df["n"])))),
        "median_rmse_gamma": r(float(np.median(np.sqrt(df["rss2"] / df["n"])))),
    }
    return out, df


def implied_decay_from_legs(d: pd.DataFrame, f: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Удержание из legs: total / G_week1 = 1 / (1 - r) при экспоненциальном затухании.

    Legs по данным The Numbers считаются по полному прокату и не зависят от обрезки чарта BOM,
    поэтому дают сопоставимую по эпохам оценку скорости затухания для топ-100 фильмов.
    """
    w1 = f[f["week_in_release"] == 1].groupby("release_id")["weekly_gross_usd"].first()
    x = d.copy()
    x["w1"] = x["release_id"].map(w1)
    x["legs_week"] = x["domestic_gross_usd"] / x["w1"]
    x["ow_share"] = x["opening_weekend_usd"] / x["w1"]
    x = x[(x["legs_week"] >= 1) & (x["legs_week"] < 50)]
    x["r_implied"] = 1 - 1 / x["legs_week"]
    x["period"] = x["year"].map(period_label)
    out = {}
    for p in PERIODS:
        g = x[x["period"] == p]
        out[p] = {
            "r_implied_median": r(float(g["r_implied"].median())),
            "ci95": r(bootstrap_ci(g["r_implied"], tag=f"ri{p}")),
            "r_implied_iqr": r([float(g["r_implied"].quantile(0.25)), float(g["r_implied"].quantile(0.75))]),
            "legs_week_median": r(float(g["legs_week"].median())),
            "opening_weekend_share_of_week1_median": r(float(g["ow_share"][(g["ow_share"] > 0.2) & (g["ow_share"] <= 1.0)].median())),
            "n": int(len(g)),
        }
    return out, x


def decay_determinants(x: pd.DataFrame) -> dict:
    """ln(legs) топ-100 фильмов от бюджета, ширины старта, жанра, рейтинга, оценок, сезона и года."""
    d = x.dropna(subset=["legs", "ln_open_th", "imdb_rating"]).copy()
    d = d[d["legs"] >= 1]
    d["ln_legs"] = np.log(d["legs"])
    d["imdb_c"] = d["imdb_rating"] - d["imdb_rating"].mean()
    w1map = d["release_id"]
    out = {}
    # (a) без бюджета, вся выборка
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in d.columns]
    for label, sample, cont in [
        ("all_no_budget", d, ["ln_open_th", "imdb_c"] + genres),
        ("budget_subsample", d.dropna(subset=["ln_bud"]), ["ln_bud", "ln_open_th", "imdb_c"] + genres),
    ]:
        X = design(sample, cont, {"rating4": "PG-13", "year": None})
        res = sm.OLS(sample["ln_legs"], X).fit(cov_type="HC1")
        names = list(X.columns)
        e = {"n": int(res.nobs), "r2": r(float(res.rsquared)), "resid_sd": r(float(np.sqrt(res.scale)))}
        for nm in ["ln_bud", "ln_open_th", "imdb_c", "genre_Horror", "genre_Family", "genre_Animation",
                   "genre_Drama", "genre_Comedy", "genre_Action", "rating4_G", "rating4_PG", "rating4_R"]:
            if nm in names:
                e[nm] = r(coef_entry(res, nm, names))
        out[label] = e
    out["note"] = ("Зависимая переменная ln(legs) = ln(внутренние сборы / сборы стартового уикенда); "
                   "выборка - топ-100 года (отбор по сборам), коэффициенты описательные, не причинные. "
                   "Контроли: дамми года, рейтинга (база PG-13), 19 жанровых индикаторов.")
    return out


def retention_panel_regression(c: pd.DataFrame, season_index: pd.Series) -> dict:
    """Панель ln r_t широких релизов 2002-2019: зависимость от недели и сезонного перепада рынка."""
    x = c[c["full_cov"] & c["wide"] & (c["week_in_release"] <= 20)].copy()
    x["ln_ret"] = np.log(x["ret"])
    x["ln_t"] = np.log(x["week_in_release"])
    x["season_ratio"] = np.log(x["woy_next"].map(season_index) / x["woy"].map(season_index))
    x = x.dropna(subset=["ln_ret", "season_ratio"])
    X = sm.add_constant(x[["ln_t", "season_ratio"]])
    res = sm.OLS(x["ln_ret"], X).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(x["release_id"])[0]})
    names = list(X.columns)
    return {
        "n_obs": int(res.nobs), "n_films": int(x["release_id"].nunique()),
        "const": r(coef_entry(res, "const", names)),
        "ln_week": r(coef_entry(res, "ln_t", names)),
        "season_ratio_elasticity": r(coef_entry(res, "season_ratio", names)),
        "resid_sd": r(float(np.sqrt(res.scale))),
        "note": "ln r_t = c + a ln t + s ln(S_{t+1}/S_t) + e; S - сезонный индекс недели года; кластеризация по фильмам",
    }


def run_length(f: pd.DataFrame, s: pd.DataFrame) -> dict:
    """Длительность проката и правило выхода (2002-2018: полное покрытие, без цензуры 2020 г.)."""
    x = s[s["full_cov"] & (s["open_year"] <= CFG.last_year - 1)].copy()
    last = f.sort_values("week_in_release").groupby("release_id").last()
    x["g_last"] = last["weekly_gross_usd"].reindex(x.index)
    x["th_last"] = last["theaters_count"].reindex(x.index)
    x["exit_ratio"] = x["g_last"] / x["open_g"]
    out = {}
    for lab, m in [("wide", x["wide"]), ("limited_or_platform", ~x["wide"])]:
        g = x[m]
        q = g["n_weeks"].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).to_dict()
        out[f"weeks_in_release_{lab}"] = param(float(g["n_weeks"].median()), bootstrap_ci(g["n_weeks"], tag=f"rl{lab}"),
            int(len(g)), "медиана числа недель в прокате (BOM week_in_release на последней неделе)",
            quantiles={str(k): float(v) for k, v in q.items()}, mean=float(g["n_weeks"].mean()))
    w = x[x["wide"] & (x["exit_ratio"] > 0)]
    le = np.log(w["exit_ratio"])
    out["wide_exit_ratio_last_to_opening_week"] = param(float(np.exp(le.median())),
        [float(np.exp(v)) for v in bootstrap_ci(le, tag="exitr")], int(len(w)),
        "отношение сборов последней недели к сборам 1-й недели (широкие релизы)",
        log_mean=float(le.mean()), log_sd=float(le.std()),
        quantiles={str(k): float(v) for k, v in w["exit_ratio"].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).items()})
    out["wide_exit_theaters_last_week_median"] = param(float(w["th_last"].median()), bootstrap_ci(w["th_last"], tag="exitth"),
        int(len(w)), "число кинотеатров на последней неделе проката (широкие релизы)")
    # Доля сборов, собранная к неделе k (широкие релизы)
    ff = f[f["release_id"].isin(w.index)].copy()
    ff["cum"] = ff.groupby("release_id")["weekly_gross_usd"].cumsum()
    ff["frac"] = ff["cum"] / ff["release_id"].map(ff.groupby("release_id")["weekly_gross_usd"].sum())
    for q in (0.9, 0.95):
        wq = ff[ff["frac"] >= q].groupby("release_id")["week_in_release"].min()
        out[f"wide_weeks_to_{int(q * 100)}pct_gross"] = param(float(wq.median()), bootstrap_ci(wq, tag=f"wq{q}"), int(len(wq)),
            f"неделя, к которой собрано {int(q * 100)}% итоговых сборов (широкие релизы, медиана)",
            quantiles={str(k): float(v) for k, v in wq.quantile([0.1, 0.25, 0.5, 0.75, 0.9]).items()})
    out["wide_cum_gross_share_by_week"] = {int(k): r(float(v)) for k, v in
                                           ff[ff["week_in_release"] <= 12].groupby("week_in_release")["frac"].median().items()}
    return out


def legs_distribution(d: pd.DataFrame) -> dict:
    x = d.dropna(subset=["legs"])
    x = x[x["legs"] >= 1].copy()
    x["period"] = x["year"].map(period_label)
    out = {}
    for p in PERIODS + ["all"]:
        g = x if p == "all" else x[x["period"] == p]
        ll = np.log(g["legs"])
        out[p] = {"median": r(float(g["legs"].median())), "ci95": r(bootstrap_ci(g["legs"], tag=f"legs{p}")),
                  "q25": r(float(g["legs"].quantile(0.25))), "q75": r(float(g["legs"].quantile(0.75))),
                  "q90": r(float(g["legs"].quantile(0.90))),
                  "ln_mean": r(float(ll.mean())), "ln_sd": r(float(ll.std())), "n": int(len(g))}
    return out


def seasonality(b: pd.DataFrame, s: pd.DataFrame, top_ids: set) -> tuple[dict, pd.Series]:
    """Индекс емкости рынка по неделям года и распределение стартов широких релизов."""
    wk = b.groupby(["year", "wk"])["weekly_gross_usd"].sum().reset_index()
    wk["woy"] = wk["wk"].clip(upper=52)
    wk = wk.groupby(["year", "woy"])["weekly_gross_usd"].mean().reset_index()
    wk = wk[(wk["year"] >= CFG.first_year) & (wk["year"] <= CFG.last_year)]
    wk["idx"] = wk["weekly_gross_usd"] / wk.groupby("year")["weekly_gross_usd"].transform("mean")
    def agg(sub):
        g = sub.groupby("woy")["idx"]
        m, sd, n = g.mean(), g.std(), g.size()
        return m, sd / np.sqrt(n)
    m_all, se_all = agg(wk)
    m_early, _ = agg(wk[wk["year"] <= 1998])
    m_late, _ = agg(wk[wk["year"] >= CFG.full_coverage_start])
    # Покрытие чарта: доля недельных сборов, которую дает топ-15 (сопоставимо с обрезкой 1980-х)
    late = b[b["year"] >= CFG.full_coverage_start]
    top15 = late[late["rank"] <= 15].groupby("week_id")["weekly_gross_usd"].sum()
    tot = late.groupby("week_id")["weekly_gross_usd"].sum()
    cov15 = float((top15 / tot).median())
    # Старты широких релизов
    w = s[s["wide"]].copy()
    starts = w.groupby("open_woy").size()
    starts_share = starts / starts.sum()
    w["ln_open"] = np.log(w["open_g"])
    w["ln_open_rel"] = w["ln_open"] - w.groupby("open_year")["ln_open"].transform("mean")
    open_rel = w.groupby("open_woy")["ln_open_rel"].mean()
    out = {
        "market_size_index_by_week_of_year": {int(k): r(float(v)) for k, v in m_all.items()},
        "market_size_index_se": {int(k): r(float(v)) for k, v in se_all.items()},
        "index_corr_1982_1998_vs_2002_2019": r(float(np.corrcoef(m_early.reindex(range(1, 53)).fillna(1),
                                                                     m_late.reindex(range(1, 53)).fillna(1))[0, 1])),
        "market_size_index_1982_1998": {int(k): r(float(v)) for k, v in m_early.items()},
        "market_size_index_2002_2019": {int(k): r(float(v)) for k, v in m_late.items()},
        "peak_to_trough_ratio": r(float(m_all.max() / m_all.min())),
        "top15_share_of_weekly_gross_2002_2019_median": r(cov15),
        "wide_openings_share_by_week_of_year": {int(k): r(float(v)) for k, v in starts_share.items()},
        "wide_opening_log_gross_vs_year_mean_by_week": {int(k): r(float(v)) for k, v in open_rel.items()},
        "n_years": int(wk["year"].nunique()),
        "method": ("индекс = недельные сборы чарта / среднее недельное значение года, усреднение по годам; "
                   "неделя года по нумерации BOM (53-я неделя усредняется с 52-й)"),
    }
    return out, m_all


# ---------------------------------------------------------------------------
# 2. Сборы и бюджет, тяжелый хвост
# ---------------------------------------------------------------------------


def budget_gross(d: pd.DataFrame) -> tuple[dict, dict]:
    out = {}
    models = {}
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in d.columns]
    base = d.dropna(subset=["ln_bud", "ln_dom"]).copy()
    # Отбор по наличию бюджета: сравнение сборов фильмов с бюджетом и без
    sel = {}
    for p in PERIODS:
        g = d[d["year"].map(period_label) == p]
        has = g["production_budget_usd"].notna() & (g["production_budget_usd"] > 0)
        sel[p] = {"budget_coverage": r(float(has.mean())),
                  "median_gross_with_budget": r(float(g.loc[has, "domestic_gross_usd"].median()), 0),
                  "median_gross_without_budget": r(float(g.loc[~has, "domestic_gross_usd"].median()), 0)}
    out["budget_coverage_selection_check"] = sel
    specs = {
        "simple_year_fe": ([], {"year": None}),
        "with_genre_rating": (genres, {"year": None, "rating4": "PG-13"}),
    }
    samples = {
        "1982_2019": base,
        "1995_2019": base[base["year"] >= 1995],
        "1982_2005": base[base["year"] <= CFG.focus_end],
        "1982_1994": base[base["year"] <= 1994],
    }
    for sname, sample in samples.items():
        for mname, (extra, cats) in specs.items():
            X = design(sample, ["ln_bud"] + extra, cats)
            names = list(X.columns)
            ols = sm.OLS(sample["ln_dom"], X).fit(cov_type="HC1")
            tr = TruncatedRegression(sample["ln_dom"].to_numpy(), X.to_numpy(), sample["trunc_ln"].to_numpy()).fit()
            tnames = names + ["log_sigma"]
            key = f"{sname}_{mname}"
            out[key] = {
                "n": int(len(sample)),
                "ols_elasticity": r(coef_entry(ols, "ln_bud", names)),
                "ols_resid_sd": r(float(np.sqrt(ols.scale))),
                "truncated_elasticity": r(coef_entry(tr, "ln_bud", tnames)),
                "truncated_sigma": r(coef_entry(tr, "log_sigma", tnames, scale_sigma=True)),
            }
            models[key] = (tr, tnames, X, sample)
    # Стартовый уикенд и ширина старта от бюджета (описательно)
    b2 = base.dropna(subset=["ln_open", "ln_open_th"])
    X = design(b2, ["ln_bud"], {"year": None})
    res_o = sm.OLS(b2["ln_open"], X).fit(cov_type="HC1")
    res_t = sm.OLS(b2["ln_open_th"], X).fit(cov_type="HC1")
    out["opening_weekend_on_budget_ols"] = {"n": int(res_o.nobs), "elasticity": r(coef_entry(res_o, "ln_bud", list(X.columns))),
                                            "resid_sd": r(float(np.sqrt(res_o.scale)))}
    out["opening_theaters_on_budget_ols"] = {"n": int(res_t.nobs), "elasticity": r(coef_entry(res_t, "ln_bud", list(X.columns))),
                                             "resid_sd": r(float(np.sqrt(res_t.scale)))}
    # Распределение бюджетов (в ценах года выпуска) по периодам
    bd = {}
    for p in PERIODS:
        g = base[base["year"].map(period_label) == p]["production_budget_usd"]
        bd[p] = {"median": r(float(g.median()), 0), "q25": r(float(g.quantile(0.25)), 0),
                 "q75": r(float(g.quantile(0.75)), 0), "ln_sd": r(float(np.log(g).std())), "n": int(len(g))}
    out["budget_distribution_top100_nominal"] = bd
    # Отношение международных сборов к внутренним (The Numbers), по эпохам с покрытием
    intl = {}
    for p in PERIODS:
        g = d[d["year"].map(period_label) == p]
        ok = (g["international_gross_usd"] > 0) & (g["domestic_gross_usd"] > 0)
        ratio = g.loc[ok, "international_gross_usd"] / g.loc[ok, "domestic_gross_usd"]
        intl[p] = {"coverage": r(float(ok.mean())), "n": int(ok.sum()), "median": r(float(ratio.median())),
                   "q25": r(float(ratio.quantile(0.25))), "q75": r(float(ratio.quantile(0.75))),
                   "ln_sd": r(float(np.log(ratio).std()))}
    out["international_to_domestic_gross_ratio_top100"] = {
        "by_period": intl,
        "note": ("международные сборы The Numbers для 1980-х заполнены у четверти фильмов и часто отражают "
                 "только поздние перевыпуски (медиана отношения около 0), для эпохи 1982-1989 непригодны"),
    }
    # ROI топ-100 (сборы / бюджет): доля убыточных по прокату с учетом доли студии - в отчете
    base["ww_roi"] = base["worldwide_gross_usd"] / base["production_budget_usd"]
    base["dom_roi"] = base["domestic_gross_usd"] / base["production_budget_usd"]
    out["domestic_gross_to_budget_top100"] = {
        "median": r(float(base["dom_roi"].median())),
        "ci95": r(bootstrap_ci(base["dom_roi"], tag="roi")),
        "share_below_1": r(float((base["dom_roi"] < 1).mean())),
        "share_below_2": r(float((base["dom_roi"] < 2).mean())),
        "n": int(len(base)),
        "note": "только топ-100 года: доля провалов среди всех релизов выше",
    }
    return out, models


def tail_and_concentration(d: pd.DataFrame, s: pd.DataFrame, b: pd.DataFrame) -> dict:
    out = {}
    annual = b[(b["year"] >= CFG.first_year) & (b["year"] <= CFG.last_year)].groupby("year")["weekly_gross_usd"].sum()
    x = d.dropna(subset=["domestic_gross_usd"]).copy()
    x["share"] = x["domestic_gross_usd"] / x.groupby("year")["domestic_gross_usd"].transform("sum")
    # (a) Джини и доли верхушки внутри топ-100 каждого года
    gy = x.groupby("year")["domestic_gross_usd"].apply(gini)
    t10 = x.groupby("year")["domestic_gross_usd"].apply(lambda v: top_share(v, 0.10))
    t20 = x.groupby("year")["domestic_gross_usd"].apply(lambda v: top_share(v, 0.20))
    for lab, sel in [("1982_2019", gy.index), ("1982_2005", gy.index[gy.index <= CFG.focus_end]),
                     ("1982_1989", gy.index[gy.index <= 1989])]:
        out[f"gini_top100_per_year_{lab}"] = param(r(float(gy[sel].mean())), r(bootstrap_ci(gy[sel].values, np.mean, tag=f"gy{lab}")),
            int(len(sel)), "среднее по годам Джини внутренних сборов внутри топ-100 года (бутстрап по годам)",
            min=r(float(gy[sel].min())), max=r(float(gy[sel].max())))
        out[f"top10pct_share_top100_{lab}"] = param(r(float(t10[sel].mean())), r(bootstrap_ci(t10[sel].values, np.mean, tag=f"t10{lab}")),
            int(len(sel)), "доля сборов 10 крупнейших фильмов в сумме топ-100 года")
        out[f"top20pct_share_top100_{lab}"] = param(r(float(t20[sel].mean())), r(bootstrap_ci(t20[sel].values, np.mean, tag=f"t20{lab}")),
            int(len(sel)), "доля сборов 20 крупнейших фильмов в сумме топ-100 года")
    out["gini_top100_by_year"] = {int(k): r(float(v)) for k, v in gy.items()}
    # Уровень сборов топ-100 по годам 1982-1989 (наблюдаем у всех 100 фильмов, бюджет не нужен):
    # среднее по годам медианы ln сборов и среднее по годам ln суммы сборов топ-100; бутстрап по фильмам внутри года.
    x89 = x[x["year"] <= 1989]
    groups = [g["domestic_gross_usd"].to_numpy(dtype=float) for _, g in x89.groupby("year")]
    def level_stats(gs):
        return (float(np.mean([np.median(np.log(g)) for g in gs])), float(np.mean([np.log(g.sum()) for g in gs])))
    med_ln, ln_sum = level_stats(groups)
    rng = rng_for("level8289")
    reps = []
    for _ in range(CFG.n_boot):
        reps.append(level_stats([g[rng.integers(0, len(g), len(g))] for g in groups]))
    reps = np.asarray(reps)
    out["top100_median_ln_gross_1982_1989"] = param(
        r(med_ln), r([float(np.quantile(reps[:, 0], 0.025)), float(np.quantile(reps[:, 0], 0.975))]), int(len(groups)),
        "среднее по годам медианы ln внутренних сборов фильмов топ-100 года, 1982-1989 (бутстрап по фильмам внутри года)",
        by_year={int(y): r(float(np.median(np.log(g)))) for y, g in zip(sorted(x89["year"].unique()), groups)})
    out["top100_ln_sum_gross_1982_1989"] = param(
        r(ln_sum), r([float(np.quantile(reps[:, 1], 0.025)), float(np.quantile(reps[:, 1], 0.975))]), int(len(groups)),
        "среднее по годам ln суммы внутренних сборов топ-100 года, 1982-1989 (бутстрап по фильмам внутри года)",
        by_year={int(y): r(float(np.log(g.sum()))) for y, g in zip(sorted(x89["year"].unique()), groups)})
    # (b) Индекс хвоста по топ-100 (доли рынка года, пул 1982-2019). Усечение снизу не смещает
    # оценку хвоста, если xmin выше точки усечения - оценка использует только верхние порядковые статистики.
    x["mshare"] = x["domestic_gross_usd"] / x["year"].map(annual)
    v = x["mshare"].dropna().to_numpy()
    pl = powerlaw_fit(v)
    out["tail_alpha_top100_market_share"] = param(r(pl["alpha_ccdf"]), r(powerlaw_bootstrap(v, "pltop")), pl["n_tail"],
        "Clauset-Shalizi-Newman: P(X>x) ~ x^-alpha выше xmin (xmin по минимуму KS); X = сборы / сборы чарта года",
        xmin=r(pl["xmin"], 6), ks=r(pl["ks"]))
    # Тот же индекс хвоста только по 1982-1989 (цель калибровки эпохи базового прогона)
    v89 = x.loc[x["year"] <= 1989, "mshare"].dropna().to_numpy()
    pl89 = powerlaw_fit(v89)
    out["tail_alpha_top100_market_share_1982_1989"] = param(r(pl89["alpha_ccdf"]), r(powerlaw_bootstrap(v89, "pltop8289")),
        pl89["n_tail"], "Clauset-Shalizi-Newman по долям рынка года, топ-100 1982-1989",
        xmin=r(pl89["xmin"], 6), ks=r(pl89["ks"]))
    # Сопоставимо с De Vany и Walls (1999): номинальные сборы 1984-1996, фиксированный порог 40 млн долл.
    dw = x[(x["year"] >= 1984) & (x["year"] <= 1996)]["domestic_gross_usd"].to_numpy()
    xm = 40e6
    tail = dw[dw >= xm]
    a_dw = len(tail) / np.sum(np.log(tail / xm))
    a_rep = []
    rng = rng_for("dwtail")
    for _ in range(CFG.n_boot):
        tb = tail[rng.integers(0, len(tail), len(tail))]
        a_rep.append(len(tb) / np.sum(np.log(tb / xm)))
    out["tail_alpha_nominal_1984_1996_above_40m"] = param(r(float(a_dw)), r([float(np.quantile(a_rep, 0.025)), float(np.quantile(a_rep, 0.975))]),
        int(len(tail)), "МП-оценка Парето выше фиксированного порога 40 млн долл. (номинал, пул 1984-1996), как у De Vany и Walls (1999)")
    hill = {}
    for k in [50, 100, 200, 400]:
        hill[str(k)] = r(hill_alpha(v, k))
    out["hill_alpha_top100_by_k"] = hill
    # (c) Полное распределение релизов 2002-2018 (все релизы BOM, включая мелкие)
    full = s[s["full_cov"] & (s["open_year"] <= CFG.last_year - 1)].copy()
    full["mshare"] = full["tot"] / full["open_year"].map(annual)
    g_all = full.groupby("open_year")["tot"].apply(gini)
    out["gini_all_releases_per_year_2002_2018"] = param(r(float(g_all.mean())), r(bootstrap_ci(g_all.values, np.mean, tag="gall")),
        int(len(g_all)), "Джини итоговых сборов всех релизов года в чарте BOM (включая ограниченные)")
    gw = full[full["wide"]].groupby("open_year")["tot"].apply(gini)
    out["gini_wide_releases_per_year_2002_2018"] = param(r(float(gw.mean())), r(bootstrap_ci(gw.values, np.mean, tag="gw")),
        int(len(gw)), "Джини итоговых сборов широких релизов года")
    t10a = full.groupby("open_year")["tot"].apply(lambda v: top_share(v, 0.10))
    t20a = full.groupby("open_year")["tot"].apply(lambda v: top_share(v, 0.20))
    out["top10pct_share_all_releases_2002_2018"] = param(r(float(t10a.mean())), r(bootstrap_ci(t10a.values, np.mean, tag="t10a")), int(len(t10a)),
        "доля сборов верхних 10% релизов года")
    out["top20pct_share_all_releases_2002_2018"] = param(r(float(t20a.mean())), r(bootstrap_ci(t20a.values, np.mean, tag="t20a")), int(len(t20a)),
        "доля сборов верхних 20% релизов года")
    va = full["mshare"].dropna().to_numpy()
    pla = powerlaw_fit(va)
    out["tail_alpha_all_releases_2002_2018"] = param(r(pla["alpha_ccdf"]), r(powerlaw_bootstrap(va, "plall")), pla["n_tail"],
        "Clauset-Shalizi-Newman по всем релизам BOM 2002-2018 (доли рынка года)", xmin=r(pla["xmin"], 6), ks=r(pla["ks"]))
    # Связь топ-100 с полным распределением: какая доля сборов года у топ-100
    top100_cov = x.groupby("year")["domestic_gross_usd"].sum() / annual
    out["top100_share_of_chart_gross"] = param(r(float(top100_cov[top100_cov.index >= CFG.full_coverage_start].mean())),
        None, int((top100_cov.index >= CFG.full_coverage_start).sum()),
        "доля сборов топ-100 в сумме сборов всех релизов чарта (2002-2019)")
    # Лог-нормальное тело распределения: параметры по всем широким релизам 2002-2018
    lw = np.log(full.loc[full["wide"], "tot"])
    lw = lw - full.loc[full["wide"], "open_year"].map(np.log(annual))
    out["lognormal_wide_releases_ln_market_share"] = {"mean": r(float(lw.mean())), "sd": r(float(lw.std())), "n": int(len(lw))}
    # Число релизов в чарте по годам (ориентир масштаба рынка)
    out["releases_in_chart_per_year_2002_2018_median"] = param(float(full.groupby("open_year").size().median()), None,
        int(full["open_year"].nunique()), "медианное число релизов года, начавших прокат и попавших в недельный чарт BOM")
    out["wide_releases_per_year_2002_2018_median"] = param(float(full[full["wide"]].groupby("open_year").size().median()), None,
        int(full["open_year"].nunique()), "медианное число широких релизов года")
    early = s[(s["open_year"] <= 1998)]
    out["wide_releases_per_year_1982_1998_median"] = param(float(early[early["wide"]].groupby("open_year").size().median()), None,
        int(early["open_year"].nunique()), "медианное число широких релизов года в чарте BOM 1982-1998 (широкие релизы почти всегда попадают в обрезанный чарт на 1-й неделе)")
    return out


# ---------------------------------------------------------------------------
# 3. Команда: история талантов и жанровая специализация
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
    """Линейный индекс X*beta без константы и эффектов года для строк df.

    Непрерывные признаки и жанровые индикаторы берутся по имени колонки, дамми рейтинга
    rating4_<R> восстанавливаются из колонки rating4 (рейтинги вне вектора идут как база PG-13).
    """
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
    """Уровни ln сборов по годам при всех прочих коэффициентах и sigma, зафиксированных на оценке gross_with_budget.

    Для каждого года a(year) оценивается усеченным МП (точка усечения - ln сборов 100-го фильма года):
    ln G = a(year) + offset + e, e ~ N(0, sigma^2), наблюдается только ln G >= c_year.
    Фильмы без рейтинга MPAA (rating4 = Other) исключаются: в ранние годы это пропуск рейтинга в профиле,
    а не категория Not Rated/NC-17, по которой оценен коэффициент rating4_Other в 1992-2019.
    """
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
            return -float(np.sum(stats.norm.logpdf((yy - a) / sigma) - np.log(sigma) - stats.norm.logsf((cc - a) / sigma)))

        a0 = float(np.mean(yy))
        res = optimize.minimize_scalar(nll, bracket=(a0 - 3 * sigma, a0), method="brent")
        h = 1e-3
        hess = (nll(res.x + h) - 2 * nll(res.x) + nll(res.x - h)) / h**2
        se = float(1 / np.sqrt(hess)) if hess > 0 else None
        out[str(int(yr))] = {"value": r(float(res.x), 6), "se": r(se, 6), "n": int(m.sum())}
    return {"levels": out, "sigma_fixed": r(sigma, 6),
            "method": "усеченное МП по году при фиксированных остальных коэффициентах и sigma gross_with_budget; "
                      "признаки истории и центрирование - как в основной оценке; фильмы без рейтинга MPAA исключены"}


def _offset_year_levels_ols(df: pd.DataFrame, coefs: dict) -> dict:
    """Уровни оценки IMDb по годам при фиксированных остальных коэффициентах imdb_rating_ols (среднее остатка).

    Фильмы без рейтинга MPAA исключаются по той же причине, что и в _offset_year_levels_truncated.
    """
    df = df[df["rating4"].astype(str) != "Other"]
    off = _offset_from_vector(df, coefs)
    y = df["imdb_rating"].to_numpy() - off
    years = df["year"].to_numpy()
    out = {}
    for yr in sorted(set(years.tolist())):
        m = years == yr
        out[str(int(yr))] = {"value": r(float(np.mean(y[m])), 6), "se": r(float(np.std(y[m], ddof=1) / np.sqrt(m.sum())), 6),
                             "n": int(m.sum())}
    return {"levels": out, "method": "МНК с offset: среднее по году остатка при фиксированных остальных коэффициентах imdb_rating_ols; фильмы без рейтинга MPAA исключены"}


def _fit_talent_regressions(
    d: pd.DataFrame,
    m: pd.DataFrame,
    d_col: str,
    c_col: str,
    w_col: str | None = None,
    pre: pd.DataFrame | None = None,
) -> dict:
    """Вспомогательный расчет регрессий истории команды для заданных колонок ID/имен."""
    recs = []
    for row in m.itertuples(index=False):
        for nm in split_names(getattr(row, d_col)):
            recs.append((nm, "director", row.tconst, row.year, row.average_rating))
        if w_col:
            for nm in split_names(getattr(row, w_col)):
                recs.append((nm, "writer", row.tconst, row.year, row.average_rating))
        for nm in split_names(getattr(row, c_col))[: CFG.team_top_n]:
            recs.append((nm, "actor", row.tconst, row.year, row.average_rating))
    if pre is not None:
        pre_sub = pre if w_col else pre[pre["role"] != "writer"]
        for row in pre_sub.itertuples(index=False):
            recs.append((row.nconst, row.role, row.tconst, row.year, row.average_rating))
    pf = pd.DataFrame(recs, columns=["pid", "role", "tconst", "year", "rating"]).drop_duplicates(
        subset=["pid", "role", "tconst"]
    )

    x = d.copy()
    x["ln_share"] = np.log(x["domestic_gross_usd"] / x.groupby("year")["domestic_gross_usd"].transform("sum"))
    top_hist = []
    for row in x.itertuples(index=False):
        for nm in split_names(getattr(row, d_col)):
            top_hist.append((nm, "director", row.year, row.ln_share, row.imdb_tconst))
        if w_col:
            for nm in split_names(getattr(row, w_col)):
                top_hist.append((nm, "writer", row.year, row.ln_share, row.imdb_tconst))
        for nm in split_names(getattr(row, c_col))[: CFG.team_top_n]:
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
        dirs = split_names(getattr(row, d_col))[:1]
        cast = split_names(getattr(row, c_col))[: CFG.team_top_n]
        dn, dr, dt, dc = prior_stats(dirs[0], "director", row.year) if dirs else (0, np.nan, 0, np.nan)
        c_n, c_rating, c_top, c_cash = agg_group(cast, "actor", row.year)
        if w_col:
            wris = split_names(getattr(row, w_col))[: CFG.team_top_n]
            w_n, w_rating, w_top, w_cash = agg_group(wris, "writer", row.year)
            rows.append((dn, dr, dt, dc, c_n, c_rating, c_top, c_cash, w_n, w_rating, w_top, w_cash))
        else:
            rows.append((dn, dr, dt, dc, c_n, c_rating, c_top, c_cash))

    cols = [
        "dir_n_prior", "dir_rating_prior", "dir_n_top_prior", "dir_cash_prior",
        "cast_n_prior_max", "cast_rating_prior_mean", "cast_n_top_prior_max", "cast_cash_prior_max",
    ]
    center_cols = ["dir_rating_prior", "dir_cash_prior", "cast_rating_prior_mean", "cast_cash_prior_max"]
    count_cols = ["dir_n_prior", "cast_n_prior_max", "dir_n_top_prior", "cast_n_top_prior_max"]
    hist_vars = [
        "ln1p_dir_n_prior", "dir_cash_prior_has", "dir_cash_prior_c", "dir_rating_prior_has", "dir_rating_prior_c",
        "ln1p_cast_n_prior_max", "cast_cash_prior_max_has", "cast_cash_prior_max_c",
        "cast_rating_prior_mean_has", "cast_rating_prior_mean_c",
    ]
    if w_col:
        cols += ["wri_n_prior_max", "wri_rating_prior_mean", "wri_n_top_prior_max", "wri_cash_prior_max"]
        center_cols += ["wri_rating_prior_mean", "wri_cash_prior_max"]
        count_cols += ["wri_n_prior_max", "wri_n_top_prior_max"]
        hist_vars += [
            "ln1p_wri_n_prior_max", "wri_cash_prior_max_has", "wri_cash_prior_max_c",
            "wri_rating_prior_mean_has", "wri_rating_prior_mean_c",
        ]

    h = pd.DataFrame(rows, index=x.index, columns=cols)
    z = x.join(h)
    z = z[z["year"] >= CFG.history_start_year].copy()
    zall = x.join(h)
    centering = {}
    for col in center_cols:
        z[f"{col}_has"] = z[col].notna().astype(float)
        mu = z[col].mean()
        centering[col] = float(mu)
        z[f"{col}_c"] = (z[col] - mu).fillna(0.0)
    for col in count_cols:
        z[f"ln1p_{col}"] = np.log1p(z[col])
    # Ранние годы (до history_start_year) с тем же построением признаков и тем же центрированием:
    # нужны для уровней годов при фиксированных остальных коэффициентах (offset-регрессия ниже).
    ze = zall[zall["year"] < CFG.history_start_year].copy()
    for col in center_cols:
        ze[f"{col}_has"] = ze[col].notna().astype(float)
        ze[f"{col}_c"] = (ze[col] - centering[col]).fillna(0.0)
    for col in count_cols:
        ze[f"ln1p_{col}"] = np.log1p(ze[col])

    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in z.columns]
    out = {}
    zb = z.dropna(subset=["ln_bud", "ln_dom"])
    for label, sample, cont in [
        ("gross_with_budget", zb, ["ln_bud"] + hist_vars + genres),
        ("gross_no_budget", z.dropna(subset=["ln_dom"]), hist_vars + genres),
    ]:
        X = design(sample, cont, {"year": None, "rating4": "PG-13"})
        names = list(X.columns) + ["log_sigma"]
        tr = TruncatedRegression(sample["ln_dom"].to_numpy(), X.to_numpy(), sample["trunc_ln"].to_numpy()).fit()
        e = {"n": int(len(sample)), "sigma": r(coef_entry(tr, "log_sigma", names, scale_sigma=True))}
        for v in (["ln_bud"] if "ln_bud" in cont else []) + hist_vars:
            if v in names:
                e[v] = r(coef_entry(tr, v, names))
        X0 = design(sample, [c for c in cont if c not in hist_vars], {"year": None, "rating4": "PG-13"})
        n0 = list(X0.columns) + ["log_sigma"]
        tr0 = TruncatedRegression(sample["ln_dom"].to_numpy(), X0.to_numpy(), sample["trunc_ln"].to_numpy()).fit()
        if w_col and label == "gross_with_budget":
            e["full_coefficients"] = _full_vector(tr, names[:-1])
            e["centering_means"] = r(centering)
            e["year_levels_offset_early"] = _offset_year_levels_truncated(
                ze.dropna(subset=["ln_bud", "ln_dom"]), e["full_coefficients"], float(np.exp(np.asarray(tr.params)[-1])))
        e["sigma_without_history"] = r(coef_entry(tr0, "log_sigma", n0, scale_sigma=True))
        e["lr_test_history"] = {
            "chi2": r(float(2 * (tr.llf - tr0.llf)), 2),
            "df": len(hist_vars),
            "p_value": float(stats.chi2.sf(2 * (tr.llf - tr0.llf), len(hist_vars))),
        }
        out[label] = e

    zr = z.dropna(subset=["imdb_rating"])
    X = design(zr, hist_vars + genres, {"year": None, "rating4": "PG-13"})
    res = sm.OLS(zr["imdb_rating"], X).fit(cov_type="HC1")
    e = {"n": int(res.nobs), "r2": r(float(res.rsquared)), "resid_sd": r(float(np.sqrt(res.scale)))}
    for v in hist_vars:
        if v in X.columns:
            e[v] = r(coef_entry(res, v, list(X.columns)))
    if w_col:
        e["full_coefficients"] = _full_vector(res, list(X.columns))
        e["centering_means"] = r(centering)
        e["year_levels_offset_early"] = _offset_year_levels_ols(ze.dropna(subset=["imdb_rating"]), e["full_coefficients"])
    out["imdb_rating_ols"] = e

    if w_col and "ln_season_cap" in z.columns:
        # Та же спецификация gross_with_budget + сезонная емкость рынка за прокат (неделя старта по чарту BOM).
        zs = z.dropna(subset=["ln_bud", "ln_dom", "ln_season_cap"]).copy()
        mu_s = float(zs["ln_season_cap"].mean())
        zs["ln_season_cap_c"] = zs["ln_season_cap"] - mu_s
        cont = ["ln_bud", "ln_season_cap_c"] + hist_vars + genres
        X = design(zs, cont, {"year": None, "rating4": "PG-13"})
        names = list(X.columns) + ["log_sigma"]
        tr = TruncatedRegression(zs["ln_dom"].to_numpy(), X.to_numpy(), zs["trunc_ln"].to_numpy()).fit()
        sigma = float(np.exp(np.asarray(tr.params)[-1]))
        e = {"n": int(len(zs)), "sigma": r(coef_entry(tr, "log_sigma", names, scale_sigma=True)),
             "ln_bud": r(coef_entry(tr, "ln_bud", names)), "ln_season_cap_c": r(coef_entry(tr, "ln_season_cap_c", names))}
        e["full_coefficients"] = _full_vector(tr, names[:-1])
        e["centering_means"] = r({**centering, "ln_season_cap": mu_s})
        zes = ze.dropna(subset=["ln_bud", "ln_dom", "ln_season_cap"]).copy()
        zes["ln_season_cap_c"] = zes["ln_season_cap"] - mu_s
        e["year_levels_offset_early"] = _offset_year_levels_truncated(zes, e["full_coefficients"], sigma)
        e["season_capacity_definition"] = (
            "ln_season_cap = ln(sum_k w_k * S(неделя года старта + k - 1)), k = 1..12; w_k - доли итоговых сборов "
            "широкого релиза по неделям проката (run_dynamics.run_length.wide_cum_gross_share_by_week), "
            "S - run_dynamics.seasonality.market_size_index_by_week_of_year; признак центрирован по выборке оценки")
        e["note"] = "фильмы без недели старта в чарте BOM исключены; остальные признаки и усечение - как в gross_with_budget"
        out["gross_with_budget_season"] = e
    return out


def pre1982_coverage_1982_1989(d: pd.DataFrame, pre_all: pd.DataFrame) -> dict:
    """Доля фильмов и упоминаний талантов 1982-1989 гг., имеющих фильмы до 1982 г. в IMDb."""
    d80 = d[(d["year"] >= 1982) & (d["year"] <= 1989)].copy()
    pre_1k = pre_all[pre_all["num_votes"].fillna(0) >= CFG.imdb_min_votes]
    any_all = set(pre_all["nconst"])
    any_1k = set(pre_1k["nconst"])
    specs = [
        ("director_primary", "director_nconsts", "director", 1),
        ("director_all", "director_nconsts", "director", 99),
        ("writer_top3", "writer_nconsts", "writer", 3),
        ("writer_all", "writer_nconsts", "writer", 99),
        ("actor_top3", "cast_nconsts", "actor", 3),
        ("actor_top5", "cast_nconsts", "actor", 5),
    ]
    out = {"n_films_1982_1989": int(len(d80)), "min_votes_filter": CFG.imdb_min_votes, "roles": {}}
    for label, col, role_key, top in specs:
        same_all = set(pre_all.loc[pre_all["role"] == role_key, "nconst"])
        same_1k = set(pre_1k.loc[pre_1k["role"] == role_key, "nconst"])
        n_films_with_role = 0
        f_same_all = f_same_1k = f_any_all = f_any_1k = 0
        n_credits = c_same_all = c_same_1k = c_any_all = c_any_1k = 0
        for v in d80[col]:
            ids = split_names(v)[:top]
            if not ids:
                continue
            n_films_with_role += 1
            f_same_all += any(i in same_all for i in ids)
            f_same_1k += any(i in same_1k for i in ids)
            f_any_all += any(i in any_all for i in ids)
            f_any_1k += any(i in any_1k for i in ids)
            for i in ids:
                n_credits += 1
                c_same_all += i in same_all
                c_same_1k += i in same_1k
                c_any_all += i in any_all
                c_any_1k += i in any_1k
        out["roles"][label] = {
            "n_films_with_role": int(n_films_with_role),
            "film_share_same_role_all": r(f_same_all / max(n_films_with_role, 1)),
            "film_share_same_role_1k_votes": r(f_same_1k / max(n_films_with_role, 1)),
            "film_share_any_role_all": r(f_any_all / max(n_films_with_role, 1)),
            "film_share_any_role_1k_votes": r(f_any_1k / max(n_films_with_role, 1)),
            "n_credits": int(n_credits),
            "credit_share_same_role_all": r(c_same_all / max(n_credits, 1)),
            "credit_share_same_role_1k_votes": r(c_same_1k / max(n_credits, 1)),
            "credit_share_any_role_all": r(c_any_all / max(n_credits, 1)),
            "credit_share_any_role_1k_votes": r(c_any_1k / max(n_credits, 1)),
        }
    return out


def season_capacity_weights(cum_share_by_week: dict) -> np.ndarray:
    """Доли итоговых сборов по неделям проката 1..K (разности накопленной доли широких релизов)."""
    cum = np.array([cum_share_by_week[k] for k in sorted(cum_share_by_week, key=int)], dtype=float)
    w = np.diff(np.concatenate([[0.0], cum]))
    return w / w.sum()


def ln_season_capacity(open_woy: pd.Series, season_index: pd.Series, weights: np.ndarray) -> pd.Series:
    """ln средней сезонной емкости рынка за прокат фильма, взвешенной по типичному профилю недельных сборов.

    open_woy - неделя года старта (1..52); неделя k проката приходится на неделю года
    ((open_woy - 1 + k - 1) mod 52) + 1. Пропуск недели старта дает пропуск признака.
    """
    idx = season_index.reindex(range(1, 53)).to_numpy(dtype=float)
    out = np.full(len(open_woy), np.nan)
    ow = open_woy.to_numpy(dtype=float)
    ok = np.isfinite(ow)
    for k, wk in enumerate(weights):
        pos = ((ow[ok].astype(int) - 1 + k) % 52)
        out_k = wk * idx[pos]
        out[ok] = np.where(np.isnan(out[ok]), 0.0, out[ok]) + out_k
    return pd.Series(np.log(out), index=open_woy.index)


def talent_history(d: pd.DataFrame, models: dict, s: pd.DataFrame | None = None, season_index: pd.Series | None = None,
                   cum_share_by_week: dict | None = None) -> dict:
    """Прошлая история режиссера, сценаристов и актеров до года выхода (по nconst ID)."""
    m = pd.read_csv(
        F_IMDB,
        usecols=[
            "tconst", "year", "genres", "imdb_rating", "num_votes",
            "director_nconsts", "writer_nconsts", "cast_nconsts",
        ],
    ).rename(columns={"imdb_rating": "average_rating"})
    m = m[(m["num_votes"] >= CFG.imdb_min_votes)].copy()
    pre_all = pd.read_csv(F_PRE1982).rename(columns={"imdb_rating": "average_rating"}) if F_PRE1982.exists() else None
    pre_1k = pre_all[pre_all["num_votes"].fillna(0) >= CFG.imdb_min_votes].copy() if pre_all is not None else None

    out = {
        "id_type": "imdb_nconst",
        "sample": (
            f"топ-100 {CFG.history_start_year}-{CFG.last_year}; сборы с 1982 г., "
            f"репутация IMDb с учетом до-1982 фильмографии (фильмы с {CFG.imdb_min_votes}+ голосов)"
            if pre_1k is not None
            else f"топ-100 {CFG.history_start_year}-{CFG.last_year}; история IMDb с 1982 г. (фильмы с {CFG.imdb_min_votes}+ голосов)"
        ),
    }
    d_main = d.copy()
    if s is not None and season_index is not None and cum_share_by_week is not None:
        weights = season_capacity_weights(cum_share_by_week)
        open_woy = d_main["release_id"].map(s["open_wk"]).clip(upper=52)
        d_main["ln_season_cap"] = ln_season_capacity(open_woy, season_index, weights)
    main_res = _fit_talent_regressions(d_main, m, "director_nconsts", "cast_nconsts", w_col="writer_nconsts", pre=pre_1k)
    out.update(main_res)



    if pre_all is not None:
        out["pre1982_coverage_1982_1989"] = pre1982_coverage_1982_1989(d, pre_all)

    # Устойчивость остатков сборов внутри режиссера, первого сценариста и ведущего актера (ICC по nconst)
    tr, tnames, Xm, sample = models["1982_2019_with_genre_rating"]
    beta = np.asarray(tr.params)[:-1]
    resid = sample["ln_dom"].to_numpy() - Xm.to_numpy() @ beta
    sr = sample.assign(resid=resid)
    sr["dir1"] = sr["director_nconsts"].map(lambda v: (split_names(v) or [None])[0])
    sr["wri1"] = sr["writer_nconsts"].map(lambda v: (split_names(v) or [None])[0])
    sr["lead"] = sr["cast_nconsts"].map(lambda v: (split_names(v) or [None])[0])
    for col in ["dir1", "wri1", "lead"]:
        g = sr.dropna(subset=[col]).groupby(col)["resid"]
        k = g.size()
        keep = k[k >= 2].index
        sub = sr[sr[col].isin(keep)]
        icc, n_groups = icc_oneway(sub, col)
        out[f"icc_residual_ln_gross_{col}"] = param(
            r(icc),
            r(icc_bootstrap(sub, col)),
            int(len(sub)),
            "внутриклассовая корреляция остатков ln сборов (после бюджета, года, жанра, рейтинга) по ANOVA-оценке (nconst ID)",
            n_groups=int(n_groups),
        )
    return out


def icc_oneway(df: pd.DataFrame, col: str):
    g = df.groupby(col)["resid"]
    k = g.size()
    n_groups = len(k)
    N = k.sum()
    grand = df["resid"].mean()
    msb = (k * (g.mean() - grand) ** 2).sum() / (n_groups - 1)
    msw = ((df["resid"] - df[col].map(g.mean())) ** 2).sum() / (N - n_groups)
    k0 = (N - (k**2).sum() / N) / (n_groups - 1)
    icc = (msb - msw) / (msb + (k0 - 1) * msw)
    return float(icc), n_groups


def icc_bootstrap(df: pd.DataFrame, col: str, n_boot: int = 300):
    rng = rng_for(f"icc{col}")
    groups = df[col].unique()
    by = {k: v for k, v in df.groupby(col)}
    reps = []
    for _ in range(n_boot):
        pick = rng.choice(groups, size=len(groups), replace=True)
        parts = []
        for i, gname in enumerate(pick):
            p = by[gname].copy()
            p[col] = f"{gname}#{i}"
            parts.append(p)
        reps.append(icc_oneway(pd.concat(parts), col)[0])
    return [float(np.quantile(reps, 0.025)), float(np.quantile(reps, 0.975))]


def _compute_specialization_block(
    m: pd.DataFrame,
    pre: pd.DataFrame | None,
    roles: list[tuple[str, str, int]],
    use_ids: bool,
) -> dict:
    """Расчет жанровой специализации и персистентности для заданных ролей."""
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
    genre_freq = (V > 0).mean(axis=0)
    rng = rng_for("genre_perm")

    out = {"n_genres_imdb": K, "min_films": CFG.min_films_specialization, "min_votes": CFG.imdb_min_votes}
    for role, col, top in roles:
        person_films = defaultdict(list)
        for row in m.itertuples(index=False):
            for nm in split_names(getattr(row, col))[:top]:
                person_films[nm].append(pos[row.tconst])
        if pre is not None and use_ids:
            for row in pre[pre["role"] == role].itertuples(index=False):
                if row.tconst in pos:
                    person_films[row.nconst].append(pos[row.tconst])
        persons = {k: list(dict.fromkeys(v)) for k, v in person_films.items()}
        persons = {k: v for k, v in persons.items() if len(v) >= CFG.min_films_specialization}

        def metrics(Vmat):
            ms, ent = [], []
            for films in persons.values():
                p = Vmat[films].sum(axis=0)
                p = p / p.sum()
                ms.append(p.max())
                nz = p[p > 0]
                ent.append(float(-(nz * np.log(nz)).sum() / np.log(K)))
            return np.array(ms), np.array(ent)

        ms, ent = metrics(V)
        null_ms, null_ent = [], []
        for _ in range(CFG.n_permutations):
            Vp = V[rng.permutation(len(V))]
            a, b_ = metrics(Vp)
            null_ms.append(a.mean())
            null_ent.append(b_.mean())
        hits, base_rate, n_tr = 0, 0.0, 0
        for films in persons.values():
            fs = sorted(films, key=lambda i: years[i])
            for j in range(3, len(fs)):
                prev = V[fs[:j]].sum(axis=0)
                modal = int(np.argmax(prev))
                hits += V[fs[j], modal] > 0
                base_rate += genre_freq[modal]
                n_tr += 1
        out[role] = {
            "n_persons": len(persons),
            "main_genre_share_mean": param(
                r(float(ms.mean())),
                r(bootstrap_ci(ms, np.mean, tag=f"ms{role}")),
                len(persons),
                "средняя доля главного жанра в фильмографии (жанры фильма с весом 1/число жанров)",
            ),
            "main_genre_share_quantiles": r({str(q): float(np.quantile(ms, q)) for q in [0.1, 0.25, 0.5, 0.75, 0.9]}),
            "main_genre_share_null_mean": r(float(np.mean(null_ms))),
            "normalized_entropy_mean": param(
                r(float(ent.mean())),
                r(bootstrap_ci(ent, np.mean, tag=f"en{role}")),
                len(persons),
                "средняя нормированная энтропия Шеннона жанрового профиля (1 - равномерно по всем жанрам)",
            ),
            "normalized_entropy_null_mean": r(float(np.mean(null_ent))),
            "p_next_film_in_modal_genre": param(
                r(hits / n_tr),
                r(wilson(int(hits), n_tr)),
                n_tr,
                "доля фильмов (начиная с 4-го), содержащих модальный жанр человека по предыдущим фильмам",
            ),
            "p_next_film_in_modal_genre_baseline": r(base_rate / n_tr),
        }
    return out


def genre_specialization() -> dict:
    """Жанровая концентрация режиссеров, сценаристов и актеров (по nconst ID с учетом до-1982 истории)."""
    m = pd.read_csv(
        F_IMDB,
        usecols=[
            "tconst", "year", "genres", "num_votes",
            "director_nconsts", "writer_nconsts", "cast_nconsts",
        ],
    )
    m = m[(m["num_votes"] >= CFG.imdb_min_votes) & m["genres"].notna()].copy()
    pre = None
    if F_PRE1982.exists():
        pre = pd.read_csv(F_PRE1982)
        pre = pre[(pre["num_votes"].fillna(0) >= CFG.imdb_min_votes) & pre["genres"].notna()].copy()

    out = _compute_specialization_block(
        m,
        pre,
        [("director", "director_nconsts", 99), ("writer", "writer_nconsts", 99), ("actor", "cast_nconsts", 3)],
        use_ids=True,
    )
    out["id_type"] = "imdb_nconst"
    out["includes_pre1982"] = pre is not None
    return out


# ---------------------------------------------------------------------------
# 4. PG-13
# ---------------------------------------------------------------------------


def pg13_analysis(d: pd.DataFrame, s: pd.DataFrame) -> dict:
    x = d.copy()
    ow = s["open_wk"]
    x["open_wk"] = x["release_id"].map(ow)
    # Дата старта по чарту BOM (если фильм в чарте), иначе год
    y0, w0 = CFG.pg13_intro_year, CFG.pg13_intro_week
    t = x["year"] + (x["open_wk"].fillna(26) - 1) / 52.0
    cut = y0 + (w0 - 1) / 52.0
    win = CFG.pg13_window_years
    x["regime"] = np.where(t < cut, "pre", np.where(t < cut + win, "post_3y", "later"))
    out = {"cutoff": f"{y0}W{w0:02d} (1 июля {y0})", "pre_window": f"{CFG.first_year}-{y0}W{w0 - 1}",
           "post_window": f"{y0}W{w0} + {win} года", "post_window_years": win}
    shares = {}
    for reg in ["pre", "post_3y"]:
        g = x[(x["regime"] == reg) & x["rating4"].isin(RATINGS)]
        n = len(g)
        tot = g["domestic_gross_usd"].sum()
        shares[reg] = {"n": int(n)}
        for rt in RATINGS:
            k = int((g["rating4"] == rt).sum())
            shares[reg][rt] = {"film_share": r(k / n), "ci95": r(wilson(k, n)),
                               "gross_share": r(float(g.loc[g["rating4"] == rt, "domestic_gross_usd"].sum() / tot))}
    out["rating_shares_top100"] = shares
    diffs = {}
    for rt in ["G", "PG", "R"]:
        p1, n1 = shares["pre"][rt]["film_share"], shares["pre"]["n"]
        p2, n2 = shares["post_3y"][rt]["film_share"], shares["post_3y"]["n"]
        se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        diffs[rt] = {"diff_post_minus_pre": r(p2 - p1), "ci95": r([p2 - p1 - 1.96 * se, p2 - p1 + 1.96 * se])}
    out["rating_share_change_pre_to_post3y"] = diffs
    pre_pg13 = x[(x["regime"] == "pre") & (x["rating4"] == "PG-13")]
    out["pg13_labelled_before_cutoff"] = {"n": int(len(pre_pg13)), "titles": pre_pg13["title"].tolist(),
                                          "note": "рейтинг из профиля The Numbers - текущий; единичные случаи - перерейтинг при перевыпуске"}
    # Доли рейтингов по годам
    by_year = {}
    for yv, g in x[x["rating4"].isin(RATINGS)].groupby("year"):
        by_year[int(yv)] = {rt: r(float((g["rating4"] == rt).mean())) for rt in RATINGS}
        by_year[int(yv)]["n"] = int(len(g))
    out["rating_shares_by_year_top100"] = by_year
    # Жанровое происхождение PG-13: доли рейтингов внутри жанров до и после
    gen = {}
    for gname in ["Action", "Adventure", "Comedy", "Drama", "Family", "Horror", "SciFi", "Thriller", "Romance", "Fantasy"]:
        col = f"genre_{gname}"
        row = {}
        for reg in ["pre", "post_3y"]:
            g = x[(x["regime"] == reg) & (x[col] == 1) & x["rating4"].isin(RATINGS)]
            row[reg] = {rt: r(float((g["rating4"] == rt).mean())) for rt in RATINGS}
            row[reg]["n"] = int(len(g))
        gen[gname] = row
    out["rating_mix_within_genre_pre_vs_post3y"] = gen
    # Условная премия по сборам и ширине старта после введения (1985-2005 и 1985-2019)
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in x.columns]
    post = x[(x["year"] > y0) & x["rating4"].isin(RATINGS)].dropna(subset=["ln_dom"])
    prem = {}
    for label, sample in [("1985_2005", post[post["year"] <= CFG.focus_end]), ("1985_2019", post)]:
        for bl, smp, cont in [("no_budget", sample, genres), ("with_budget", sample.dropna(subset=["ln_bud"]), ["ln_bud"] + genres)]:
            X = design(smp, cont, {"rating4": "PG-13", "year": None})
            names = list(X.columns) + ["log_sigma"]
            tr = TruncatedRegression(smp["ln_dom"].to_numpy(), X.to_numpy(), smp["trunc_ln"].to_numpy()).fit()
            e = {"n": int(len(smp))}
            for rt in ["G", "PG", "R"]:
                nm = f"rating4_{rt}"
                if nm in names:
                    e[f"{rt}_vs_PG13_ln_gross"] = r(coef_entry(tr, nm, names))
            sm_ = smp.dropna(subset=["ln_open_th"])
            Xo = design(sm_, cont, {"rating4": "PG-13", "year": None})
            ro = sm.OLS(sm_["ln_open_th"], Xo).fit(cov_type="HC1")
            for rt in ["G", "PG", "R"]:
                nm = f"rating4_{rt}"
                if nm in Xo.columns:
                    e[f"{rt}_vs_PG13_ln_opening_theaters"] = r(coef_entry(ro, nm, list(Xo.columns)))
            prem[f"{label}_{bl}"] = e
    out["conditional_rating_premia_post1984"] = prem
    # До введения: премия PG против R (для сравнения структуры спроса)
    pre = x[(x["regime"] == "pre") & x["rating4"].isin(["G", "PG", "R"])].dropna(subset=["ln_dom"])
    X = design(pre, genres, {"rating4": "PG", "year": None})
    names = list(X.columns) + ["log_sigma"]
    tr = TruncatedRegression(pre["ln_dom"].to_numpy(), X.to_numpy(), pre["trunc_ln"].to_numpy()).fit()
    out["pre1984_R_vs_PG_ln_gross"] = {"n": int(len(pre)), **r(coef_entry(tr, "rating4_R", names))}
    out["identification"] = (
        "Идентифицируется: сдвиг структуры рейтингов среди кассовых фильмов (топ-100) до и после 1 июля 1984 и "
        "условные различия сборов и ширины старта между рейтингами после введения (корреляционно, рейтинг выбирается студией "
        "вместе с содержанием и бюджетом). Описательная статистика структуры релизов до и после введения категории PG-13; "
        "выборка 1982-1984 мала (около 250 фильмов), бюджеты в ней есть лишь у четверти фильмов."
    )
    return out


# ---------------------------------------------------------------------------
# 5. Структура рынка дистрибьюторов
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
    out = {"majors_definition": {k: v for k, v in MAJOR_PATTERNS.items()},
           "note": ("Названия дистрибьюторов BOM приведены к материнским группам по шаблонам; специализированные "
                    "подразделения (New Line, Miramax, Fox Searchlight, Focus, Screen Gems и др.) учитываются отдельно, "
                    "кроме прямых ярлыков мейджора.")}
    bb = b[(b["year"] >= CFG.first_year) & (b["year"] <= CFG.last_year)].copy()
    bb["grp"] = bb["distributor"].map(distributor_group)
    shares = bb.groupby(["year", "grp"])["weekly_gross_usd"].sum()
    shares = shares / shares.groupby("year").transform("sum")
    hhi = (shares**2).groupby("year").sum() * 10000
    cr4 = shares.groupby("year").apply(lambda v: v.sort_values(ascending=False).head(4).sum())
    cr6 = shares.groupby("year").apply(lambda v: v.sort_values(ascending=False).head(6).sum())
    maj = shares[shares.index.get_level_values("grp").isin(MAJOR_PATTERNS.keys())].groupby("year").sum()
    for lab, lo, hi in [("1982_1989", 1982, 1989), ("1990_1998", 1990, 1998), ("1999_2005", 1999, 2005), ("2006_2019", 2006, 2019)]:
        sel = (hhi.index >= lo) & (hhi.index <= hi)
        out[f"hhi_{lab}"] = param(r(float(hhi[sel].mean()), 0), r(bootstrap_ci(hhi[sel].values, np.mean, tag=f"hhi{lab}"), 0),
                                  int(sel.sum()), "индекс Херфиндаля по долям сборов групп дистрибьюторов, среднее по годам")
        out[f"cr4_{lab}"] = param(r(float(cr4[sel].mean())), r(bootstrap_ci(cr4[sel].values, np.mean, tag=f"cr4{lab}")), int(sel.sum()),
                                  "доля 4 крупнейших групп")
        out[f"majors_gross_share_{lab}"] = param(r(float(maj[sel].mean())), r(bootstrap_ci(maj[sel].values, np.mean, tag=f"maj{lab}")),
                                                 int(sel.sum()), "доля сборов 7 групп мейджоров (включая MGM/UA)")
    out["hhi_by_year"] = {int(k): r(float(v), 0) for k, v in hhi.items()}
    # Релизы в год на мейджора: широкие релизы (почти полностью видны во всех эпохах) и все релизы 2002+
    ss = s.copy()
    ss["grp"] = ss["distributor"].map(distributor_group)
    ss["is_major"] = ss["grp"].isin(MAJOR_PATTERNS.keys())
    wide = ss[ss["wide"]]
    per = wide.groupby(["open_year", "grp"]).size().rename("n").reset_index()
    for lab, lo, hi in [("1982_1989", 1982, 1989), ("1990_1998", 1990, 1998), ("1999_2005", 1999, 2005), ("2006_2019", 2006, 2019)]:
        pm = per[(per["open_year"] >= lo) & (per["open_year"] <= hi) & per["grp"].isin(MAJOR_PATTERNS.keys())]
        out[f"wide_releases_per_major_per_year_{lab}"] = param(float(pm["n"].median()), r(bootstrap_ci(pm["n"], tag=f"wpm{lab}")),
            int(len(pm)), "медиана числа широких релизов мейджора в год",
            q25=float(pm["n"].quantile(0.25)), q75=float(pm["n"].quantile(0.75)))
        nonmaj = wide[(wide["open_year"] >= lo) & (wide["open_year"] <= hi) & (~wide["is_major"])]
        out[f"wide_release_share_non_majors_{lab}"] = param(r(float(len(nonmaj) / len(wide[(wide["open_year"] >= lo) & (wide["open_year"] <= hi)]))),
            None, int(len(nonmaj)), "доля широких релизов не мейджоров")
        nm_year = nonmaj.groupby("open_year").size().reindex(range(lo, hi + 1), fill_value=0)
        out[f"wide_releases_non_majors_per_year_{lab}"] = param(float(nm_year.median()), r(bootstrap_ci(nm_year.values, tag=f"wnm{lab}")),
            int(len(nm_year)), "медиана числа широких релизов не мейджоров в год", by_year={int(k): int(v) for k, v in nm_year.items()})
        d_nm = d[~d["distributor"].map(distributor_group).isin(MAJOR_PATTERNS.keys())]
        tn_nm_year = d_nm.groupby("year").size().reindex(range(lo, hi + 1), fill_value=0)
        out[f"non_major_releases_by_year_{lab}"] = {
            int(y): max(int(nm_year.get(y, 0)), int(tn_nm_year.get(y, 0))) for y in range(lo, hi + 1)
        }
    allrel = ss[ss["full_cov"] & (ss["open_year"] <= CFG.last_year - 1)]
    pa = allrel.groupby(["open_year", "grp"]).size().rename("n").reset_index()
    pa_m = pa[pa["grp"].isin(MAJOR_PATTERNS.keys())]
    out["all_releases_per_major_per_year_2002_2018"] = param(float(pa_m["n"].median()), r(bootstrap_ci(pa_m["n"], tag="apm")), int(len(pa_m)),
        "медиана числа всех релизов мейджора в год (полный чарт)")
    out["distributors_active_per_year_2002_2018_median"] = param(float(pa.groupby("open_year")["grp"].nunique().median()), None,
        int(pa["open_year"].nunique()), "число групп дистрибьюторов с хотя бы одним релизом в году")
    # Профили портфелей групп в топ-100 (ориентир стратегий): медианный бюджет и доля главного жанра
    dd = d.copy()
    dd["grp"] = dd["distributor"].map(distributor_group)
    genres = [f"genre_{g}" for g in GENRES if f"genre_{g}" in dd.columns]
    prof = {}
    for grp_name, g in dd.groupby("grp"):
        if len(g) < 30:
            continue
        gs = g[genres].sum()
        gs = gs / gs.sum()
        prof[grp_name] = {
            "n_top100": int(len(g)),
            "median_budget_usd": r(float(g["production_budget_usd"].median()), 0),
            "budget_coverage": r(float(g["production_budget_usd"].notna().mean())),
            "top_genre": gs.idxmax().replace("genre_", ""),
            "top_genre_share": r(float(gs.max())),
            "genre_hhi": r(float((gs**2).sum())),
            "share_R": r(float((g["rating4"] == "R").mean())),
            "share_PG13": r(float((g["rating4"] == "PG-13").mean())),
            "share_G_PG": r(float(g["rating4"].isin(["G", "PG"]).mean())),
            "median_legs": r(float(g["legs"].median())),
        }
    out["portfolio_profiles_top100"] = prof
    out["portfolio_profiles_top100_by_period"] = portfolio_profiles_by_period(dd, s, genres)
    return out


def portfolio_profiles_by_period(dd: pd.DataFrame, s: pd.DataFrame, genres: list[str]) -> dict:
    """Профили портфелей 7 мейджоров и агрегата не мейджоров в топ-100 по эпохам.

    Для каждой группы и эпохи: распределение бюджетов (лог-нормальные моменты по фильмам с известным
    бюджетом), доли жанров, доли рейтингов, медиана legs и эмпирические частоты сочетаний
    "набор жанров || рейтинг" отдельно до и после введения PG-13 (дата старта по чарту BOM, как в pg13_analysis).
    Частоты сочетаний - эмпирическое распределение атрибутов проекта для имитационной модели.
    """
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
    for lab, lo, hi in [("1982-1989", 1982, 1989), ("1990-1998", 1990, 1998), ("1999-2005", 1999, 2005), ("2006-2019", 2006, 2019)]:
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
                "n_top100_by_year": {int(k): int(v) for k, v in g.groupby("year").size().reindex(range(lo, hi + 1), fill_value=0).items()},
                "budget_usd": {"n": int(len(bud)), "median": r(float(bud.median()), 0) if len(bud) else None,
                               "q25": r(float(bud.quantile(0.25)), 0) if len(bud) else None,
                               "q75": r(float(bud.quantile(0.75)), 0) if len(bud) else None,
                               "ln_mean": r(float(lb.mean())) if len(bud) else None,
                               "ln_sd": r(float(lb.std())) if len(bud) > 1 else None},
                "genre_shares": {k.replace("genre_", ""): r(float(v)) for k, v in gs.items()},
                "top_genre": gs.idxmax().replace("genre_", ""),
                "top_genre_share": r(float(gs.max())),
                "genre_hhi": r(float((gs**2).sum())),
                "rating_shares": {rt: r(float((g["rating4"] == rt).mean())) for rt in RATINGS + ["Other"]},
                "median_legs": r(float(g["legs"].median())),
                "film_attribute_counts": counts,
            }
        out[lab] = po
    out["note"] = ("Бюджеты известны не у всех фильмов (в 1980-х примерно у четверти, чаще у кассовых), поэтому "
                   "моменты бюджета относятся к верхней части рынка. Ключ film_attribute_counts: "
                   "'жанры через |' + '||' + рейтинг MPAA (Other - без рейтинга или прочие).")
    return out


# ---------------------------------------------------------------------------
# 7. Цели калибровки
# ---------------------------------------------------------------------------


def tolerance(entry_value, ci, rel_floor=0.10):
    """Допуск = max(полуширина 95% интервала, rel_floor * |значение|)."""
    if entry_value is None:
        return None
    half = 0.0
    if ci and all(v is not None for v in ci):
        half = (ci[1] - ci[0]) / 2
    return float(max(half, rel_floor * abs(entry_value)))


def build_targets(res: dict) -> list[dict]:
    T = []

    def add(name, val, ci, src, sample, rel_floor=0.10, how="", **extra):
        item = {"target": name, "value": r(val), "ci95": r(ci), "tolerance": r(tolerance(val, ci, rel_floor)),
                "source_key": src, "compare_on": sample, "how_to_compute_in_model": how}
        item.update(extra)
        T.append(item)

    dyn = res["run_dynamics"]
    for p in ["1982-1989", "1990-1998", "1999-2005"]:
        e = dyn["implied_retention_from_legs"][p]
        add(f"implied_weekly_retention_{p}", e["r_implied_median"], e["ci95"], f"run_dynamics.implied_retention_from_legs.{p}",
            "топ-100 года по сборам", 0.03, "1 - G_week1 / total по фильмам, медиана")
    lg = dyn["legs_distribution"]
    for p in ["1982-1989", "1990-1998", "1999-2005"]:
        add(f"median_legs_{p}", lg[p]["median"], lg[p]["ci95"], f"run_dynamics.legs_distribution.{p}", "топ-100 года", 0.05,
            "total / opening_weekend; уикенд = доля первой недели (см. opening_weekend_share_of_week1)")
        add(f"ln_legs_sd_{p}", lg[p]["ln_sd"], None, f"run_dynamics.legs_distribution.{p}", "топ-100 года", 0.15, "sd ln(legs)")
    sh = dyn["shape"]
    add("share_peak_week1_wide", sh["share_peak_week1_wide_2002_2019"]["value"], sh["share_peak_week1_wide_2002_2019"]["ci95"],
        "run_dynamics.shape", "широкие релизы", 0.03, "доля фильмов с максимумом сборов на 1-й неделе")
    pk = dyn["shape"]["top100_peak_week1_by_period"]["1982-1989"]
    add("share_peak_week1_top100_1982_1989", pk["share_peak_week1"], pk["ci95"], "run_dynamics.shape.top100_peak_week1_by_period",
        "топ-100", 0.05, "доля фильмов топ-100 с пиком на 1-й неделе")
    rl = dyn["run_length"]["weeks_in_release_wide"]
    add("median_weeks_in_release_wide_2002_2018", rl["value"], rl["ci95"], "run_dynamics.run_length", "широкие релизы", 0.10,
        "медиана длительности проката (поздняя эпоха, ориентир сверху для правила выхода)")
    bg = res["budget_gross"]["1982_1994_with_genre_rating"]
    add("budget_elasticity_truncated", bg["truncated_elasticity"]["value"], bg["truncated_elasticity"]["ci95"],
        "budget_gross.1982_1994_with_genre_rating", "латентная модель (доцифровое подокно 1982-1994)", 0.05,
        "усеченный ММП (truncated MLE) ln(сборы) на ln(бюджет) по годовому топ-100 с контролем года, жанров и рейтинга MPAA",
        source_window="1982_1994")
    add("residual_sd_ln_gross_truncated", bg["truncated_sigma"]["value"], bg["truncated_sigma"]["ci95"],
        "budget_gross.1982_1994_with_genre_rating", "латентная модель (доцифровое подокно 1982-1994)", 0.05,
        "sd остатков той же усеченной регрессии",
        source_window="1982_1994")
    tc = res["tail_concentration"]
    for k in ["gini_top100_per_year_1982_2005", "top10pct_share_top100_1982_2005", "top20pct_share_top100_1982_2005"]:
        add(k, tc[k]["value"], tc[k]["ci95"], f"tail_concentration.{k}", "топ-100 симулированного года", 0.05,
            "та же статистика по 100 крупнейшим релизам каждого симулированного года")
    for k in ["gini_top100_per_year_1982_1989", "top10pct_share_top100_1982_1989", "top20pct_share_top100_1982_1989"]:
        add(k, tc[k]["value"], tc[k]["ci95"], f"tail_concentration.{k}", "топ-100 симулированного года (1982-1989)", 0.05,
            "та же статистика по 100 крупнейшим релизам каждого симулированного года 1982-1989")
    for k in ["top100_median_ln_gross_1982_1989", "top100_ln_sum_gross_1982_1989"]:
        add(k, tc[k]["value"], tc[k]["ci95"], f"tail_concentration.{k}", "топ-100 симулированного года (1982-1989)", 0.0,
            "та же статистика по 100 крупнейшим релизам каждого симулированного года 1982-1989 (номинальные доллары)")
    add("tail_alpha_top100_1982_1989", tc["tail_alpha_top100_market_share_1982_1989"]["value"],
        tc["tail_alpha_top100_market_share_1982_1989"]["ci95"], "tail_concentration.tail_alpha_top100_market_share_1982_1989",
        "доли рынка, верхний хвост, 1982-1989", 0.10, "Clauset-Shalizi-Newman по долям рынка симулированных лет 1982-1989")
    add("gini_wide_releases_2002_2018", tc["gini_wide_releases_per_year_2002_2018"]["value"],
        tc["gini_wide_releases_per_year_2002_2018"]["ci95"], "tail_concentration", "все широкие релизы года", 0.05, "Джини по широким релизам")
    add("tail_alpha_top100", tc["tail_alpha_top100_market_share"]["value"], tc["tail_alpha_top100_market_share"]["ci95"],
        "tail_concentration.tail_alpha_top100_market_share", "доли рынка, верхний хвост", 0.10, "Clauset-Shalizi-Newman")
    pg = res["pg13"]["rating_shares_top100"]
    for rt in ["G", "PG", "R"]:
        add(f"pre1984_share_{rt}_top100", pg["pre"][rt]["film_share"], pg["pre"][rt]["ci95"], "pg13.rating_shares_top100.pre",
            "топ-100 до 07.1984", 0.0, "доля фильмов рейтинга в топ-100 при трехступенчатой шкале")
    for rt in RATINGS:
        add(f"post1984_3y_share_{rt}_top100", pg["post_3y"][rt]["film_share"], pg["post_3y"][rt]["ci95"], "pg13.rating_shares_top100.post_3y",
            "топ-100 07.1984-06.1987", 0.0, "доля фильмов рейтинга в топ-100 после введения PG-13")
    se = res["run_dynamics"]["seasonality"]
    add("season_peak_to_trough", se["peak_to_trough_ratio"], None, "run_dynamics.seasonality", "недельные сборы рынка", 0.10,
        "max/min индекса емкости по неделям года")
    ms = res["market_structure"]
    add("cr4_1982_1989", ms["cr4_1982_1989"]["value"], ms["cr4_1982_1989"]["ci95"], "market_structure", "доли сборов дистрибьюторов", 0.05,
        "только при N >= 5 студий")
    add("wide_releases_per_major_per_year_1982_1989", ms["wide_releases_per_major_per_year_1982_1989"]["value"],
        ms["wide_releases_per_major_per_year_1982_1989"]["ci95"], "market_structure", "широкие релизы мейджора", 0.10,
        "число релизов студии-мейджора в год")
    sp = res["talent"]["genre_specialization"]
    for role in ["director", "writer", "actor"]:
        e = sp[role]["main_genre_share_mean"]
        add(f"{role}_main_genre_share", e["value"], e["ci95"], f"talent.genre_specialization.{role}", f"{role}, 5+ фильмов", 0.05,
            "средняя доля главного жанра в фильмографии талантов с 5+ фильмами")
    return T


# ---------------------------------------------------------------------------
# Графики
# ---------------------------------------------------------------------------


def make_figures(res: dict, f: pd.DataFrame, s: pd.DataFrame, d: pd.DataFrame, legs_x: pd.DataFrame, decay_df: pd.DataFrame) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    made = []
    # 1. Удержание по неделям: топ-100 по периодам
    tab = res["run_dynamics"]["retention"]["top100_by_period_weeks1_12"]
    fig, ax = plt.subplots(figsize=(7, 4))
    for p in PERIODS:
        rows = tab[p]
        ks = sorted(int(k) for k in rows)
        ax.plot(ks, [rows[k]["median"] for k in ks], marker="o", label=p)
    ax.set_xlabel("неделя проката t")
    ax.set_ylabel("медиана G(t+1)/G(t)")
    ax.set_title("Недельное удержание сборов, фильмы топ-100")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "retention_by_week.png", dpi=130)
    plt.close(fig)
    made.append("retention_by_week.png")
    # 2. Средняя нормированная кривая сборов широких релизов 2002-2019 и подгонки
    wide_ids = s.index[s["wide"] & s["full_cov"]]
    ff = f[f["release_id"].isin(wide_ids) & (f["week_in_release"] <= 16)].copy()
    ff["norm"] = ff["weekly_gross_usd"] / ff["release_id"].map(s["open_g"])
    med = ff.groupby("week_in_release")["norm"].median()
    t = med.index.to_numpy(dtype=float)
    dec = res["run_dynamics"]["decay_fit_wide_2002_2019"]
    r_exp = dec["exponential_weekly_retention_median"]["value"]
    bg, lg = dec["gamma_beta_median"]["value"], dec["gamma_lambda_median"]["value"]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.semilogy(t, med.values, "o", label="медиана данных")
    ax.semilogy(t, r_exp ** (t - 1), "-", label=f"экспонента, r={r_exp:.2f}")
    ax.semilogy(t, t**bg * np.exp(-lg * (t - 1)), "--", label=f"гамма-форма, b={bg:.2f}, lam={lg:.2f}")
    ax.set_xlabel("неделя проката")
    ax.set_ylabel("G(t) / G(1)")
    ax.set_title("Форма недельной кривой, широкие релизы 2002-2019")
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "decay_curve_fit.png", dpi=130)
    plt.close(fig)
    made.append("decay_curve_fit.png")
    # 3. Сезонность
    se = res["run_dynamics"]["seasonality"]
    w = sorted(int(k) for k in se["market_size_index_by_week_of_year"])
    fig, ax1 = plt.subplots(figsize=(8, 4))
    ax1.plot(w, [se["market_size_index_by_week_of_year"][k] for k in w], label="индекс емкости 1982-2019")
    ax1.plot(w, [se["market_size_index_1982_1998"].get(k, np.nan) for k in w], alpha=0.6, label="1982-1998")
    ax1.plot(w, [se["market_size_index_2002_2019"].get(k, np.nan) for k in w], alpha=0.6, label="2002-2019")
    ax2 = ax1.twinx()
    ws = sorted(int(k) for k in se["wide_openings_share_by_week_of_year"])
    ax2.bar(ws, [se["wide_openings_share_by_week_of_year"][k] for k in ws], alpha=0.2, color="gray", label="доля стартов широких релизов")
    ax1.set_xlabel("неделя года")
    ax1.set_ylabel("индекс (среднее года = 1)")
    ax2.set_ylabel("доля стартов")
    ax1.legend(loc="upper left", fontsize=8)
    ax1.set_title("Сезонность емкости рынка и стартов")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "seasonality.png", dpi=130)
    plt.close(fig)
    made.append("seasonality.png")
    # 4. Хвост: CCDF долей рынка
    annual = None
    x = d.dropna(subset=["domestic_gross_usd"]).copy()
    x["sh"] = x["domestic_gross_usd"] / x.groupby("year")["domestic_gross_usd"].transform("sum")
    v = np.sort(x["sh"].to_numpy())[::-1]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.loglog(v, np.arange(1, len(v) + 1) / len(v), ".", ms=2, label="топ-100, доля в сумме топ-100 года")
    full = s[s["full_cov"] & (s["open_year"] <= CFG.last_year - 1)].copy()
    full["sh"] = full["tot"] / full.groupby("open_year")["tot"].transform("sum")
    v2 = np.sort(full["sh"].to_numpy())[::-1]
    ax.loglog(v2, np.arange(1, len(v2) + 1) / len(v2), ".", ms=2, label="все релизы BOM 2002-2018")
    ax.set_xlabel("доля сборов года")
    ax.set_ylabel("P(X > x)")
    ax.legend(fontsize=8)
    ax.set_title("Хвост распределения сборов")
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "gross_tail_ccdf.png", dpi=130)
    plt.close(fig)
    made.append("gross_tail_ccdf.png")
    # 5. Доли рейтингов по годам
    by = res["pg13"]["rating_shares_by_year_top100"]
    yrs = sorted(int(k) for k in by)
    fig, ax = plt.subplots(figsize=(8, 4))
    bottom = np.zeros(len(yrs))
    for rt in RATINGS:
        vals = np.array([by[y][rt] for y in yrs])
        ax.bar(yrs, vals, bottom=bottom, label=rt)
        bottom += vals
    ax.axvline(CFG.pg13_intro_year + 0.5, color="k", ls="--", lw=1)
    ax.set_ylabel("доля фильмов топ-100")
    ax.set_title("Структура рейтингов MPAA в топ-100 года")
    ax.legend(ncol=4, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "mpaa_shares_by_year.png", dpi=130)
    plt.close(fig)
    made.append("mpaa_shares_by_year.png")
    # 6. Сборы и бюджет
    bdf = d.dropna(subset=["ln_bud", "ln_dom"])
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.scatter(bdf["ln_bud"], bdf["ln_dom"], s=3, alpha=0.3)
    ax.set_xlabel("ln бюджета")
    ax.set_ylabel("ln внутренних сборов")
    ax.set_title("Сборы и бюджет, топ-100 года (усечение снизу)")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "budget_vs_gross.png", dpi=130)
    plt.close(fig)
    made.append("budget_vs_gross.png")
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
    top_ids = set(d["release_id"].dropna())
    print(f"[data] BOM строк {len(b):,}, релизов в панели {len(s):,}; топ-100 фильмов {len(d):,}")

    res: dict = {
        "meta": {
            "generated_by": "scripts/estimate_market.py",
            "config": CFG.__dict__,
            "inputs": [str(p.relative_to(ROOT)) for p in (F_BOM, F_MOVIES, F_IMDB, F_PRE1982) if p.exists()],
            "chart_depth_mean_entries_per_week": {k: r(v, 1) for k, v in chart_depth(b).items()},
            "sample_notes": [
                "The Numbers: только топ-100 фильмов года по внутренним сборам (усечение снизу по зависимой переменной).",
                "BOM weekly: до 1999 г. недельный чарт содержит ~15-25 позиций, 1999-2001 ~60, с 2002 г. практически все релизы.",
                "Бюджеты: покрытие 22-35% до 1993 г., с 1998 г. выше 85%; до 1995 г. бюджет известен чаще у крупных фильмов.",
                "Суммы номинальные; межгодовые различия поглощаются дамми года или нормировкой на сборы года.",
            ],
        }
    }

    print("[1] прокатная динамика")
    dyn = {}
    dyn["shape"] = r(run_shape(f, s, top_ids))
    c, ret_tab = retention_tables(f, s, top_ids)
    dyn["retention"] = ret_tab
    wide_full_ids = s.index[s["wide"] & s["full_cov"]]
    fit_w, decay_df = fit_decay_models(f, s, wide_full_ids, "wide0219")
    dyn["decay_fit_wide_2002_2019"] = fit_w
    early_top = s.index[(s["open_year"] <= 1998) & s.index.isin(top_ids)]
    fit_e, _ = fit_decay_models(f, s, early_top, "top8298")
    fit_e["note"] = "только недели присутствия в обрезанном чарте: оценка условна на выживание в топ-15..25, удержание завышено"
    dyn["decay_fit_top100_1982_1998_chart_conditional"] = fit_e
    legs_tab, legs_x = implied_decay_from_legs(d, f)
    dyn["implied_retention_from_legs"] = legs_tab
    # Проверка отображения legs -> r на полном покрытии: сравнение с пофильмовой экспонентой
    chk = legs_x.set_index("release_id")[["r_implied"]].join(decay_df.set_index("release_id")[["lam_exp"]], how="inner")
    dyn["implied_vs_fitted_retention_check_2002_2019"] = {
        "n": int(len(chk)), "median_r_implied": r(float(chk["r_implied"].median())),
        "median_r_fitted_exp": r(float(np.exp(-chk["lam_exp"]).median())),
        "corr": r(float(np.corrcoef(chk["r_implied"], np.exp(-chk["lam_exp"]))[0, 1])),
    }
    seas, season_index = seasonality(b, s, top_ids)
    dyn["seasonality"] = seas
    dyn["retention_panel_wide_2002_2019"] = retention_panel_regression(c, season_index)
    dyn["run_length"] = r(run_length(f, s))
    dyn["legs_distribution"] = legs_distribution(d)
    dyn["legs_determinants"] = decay_determinants(d)
    res["run_dynamics"] = dyn

    print("[2] сборы, бюджет, хвост")
    bg, models = budget_gross(d)
    res["budget_gross"] = bg
    res["tail_concentration"] = tail_and_concentration(d, s, b)

    print("[3] команда и специализация")
    res["talent"] = {"history_effects": talent_history(d, models, s, season_index, dyn["run_length"]["wide_cum_gross_share_by_week"]),
                     "genre_specialization": genre_specialization()}

    print("[4] PG-13")
    res["pg13"] = pg13_analysis(d, s)

    print("[5] структура рынка")
    res["market_structure"] = market_structure(b, s, d)

    targets = build_targets(res)
    res["calibration_targets"] = targets
    res["validation_targets"] = {"1982_1989": targets}

    if not args.no_figures:
        res["meta"]["figures"] = [f"docs/figures/{x}" for x in make_figures(res, f, s, d, legs_x, decay_df)]

    OUT_JSON.write_text(json.dumps(r(res), ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[ok] {OUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
