"""Загрузка параметров модели киностудии.

Все параметры модели читаются из трех файлов JSON:
- ``data/processed/market_estimates.json`` - оценки по данным (``scripts/estimate_market.py``);
- ``data/reference/literature_params.json`` - литературные параметры со ссылками на источники;
- ``data/reference/model_assumptions.json`` - ненаблюдаемые параметры и допущения с обоснованием.

Загрузчик падает с ``MissingParameterError`` при отсутствии любого ключа: значений по умолчанию
в коде нет. Литературные ряды Vogel (2020) заданы по опорным годам; для промежуточных лет
используется линейная интерполяция между соседними опорными годами.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MARKET_ESTIMATES = ROOT / "data" / "processed" / "market_estimates.json"
LITERATURE_PARAMS = ROOT / "data" / "reference" / "literature_params.json"
MODEL_ASSUMPTIONS = ROOT / "data" / "reference" / "model_assumptions.json"

MOVIES_FILE = ROOT / "data" / "processed" / "movies_1982_2020.csv"
IMDB_MOVIES = ROOT / "data" / "sources" / "imdb_movies_1982_2020.csv.gz"
IMDB_PRE = ROOT / "data" / "sources" / "imdb_talent_credits_pre1982.csv.gz"

TOP_N_ANNUAL = 100
PERCENT_SCALE = 100
USD_PER_MUSD = 1_000_000
RATING_BASE = "PG-13"
VALID_GENRE_WEIGHT_SOURCES = frozenset({"studio_profile", "imdb_population"})


def canonical_genre(name: str) -> str:
    """Нормализует имя жанра к ключу регрессий и профилей (Sci-Fi -> SciFi)."""
    cleaned = name.strip()
    if re.sub(r"[^a-z]", "", cleaned.lower()) == "scifi":
        return "SciFi"
    return cleaned


class MissingParameterError(KeyError):
    """В файле параметров нет требуемого ключа."""


class Source:
    """Обертка над JSON-деревом с доступом по цепочке ключей и падением при отсутствии ключа."""

    def __init__(self, data: dict, name: str):
        self.data = data
        self.name = name

    def get(self, *keys: str) -> Any:
        node: Any = self.data
        for i, k in enumerate(keys):
            if not isinstance(node, dict) or k not in node:
                raise MissingParameterError(f"{self.name}: нет ключа {' -> '.join(keys[: i + 1])}")
            node = node[k]
        return node

    def value(self, *keys: str) -> Any:
        """Значение записи вида {"value": ...}."""
        return self.get(*keys, "value")


def _read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Sources:
    calib: Source
    lit: Source
    assume: Source


def load_sources(
    calib_path: Path | None = None, lit_path: Path | None = None, assume_path: Path | None = None
) -> Sources:
    return Sources(
        Source(_read_json(calib_path or MARKET_ESTIMATES), "market_estimates.json"),
        Source(_read_json(lit_path or LITERATURE_PARAMS), "literature_params.json"),
        Source(_read_json(assume_path or MODEL_ASSUMPTIONS), "model_assumptions.json"),
    )


def _year_series(values: dict, field_name: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Опорные годы и значения литературного ряда (только ключи-годы)."""
    years, vals = [], []
    for k, v in values.items():
        if not str(k).isdigit():
            continue
        years.append(int(k))
        vals.append(float(v[field_name]) if field_name else float(v))
    order = np.argsort(years)
    return np.asarray(years)[order], np.asarray(vals)[order]


@dataclass(frozen=True)
class YearSeries:
    """Литературный ряд по опорным годам с линейной интерполяцией внутри диапазона."""

    name: str
    years: np.ndarray
    values: np.ndarray

    def at(self, year: float) -> float:
        if year < self.years[0] or year > self.years[-1]:
            raise MissingParameterError(f"{self.name}: год {year} вне опорных лет {self.years[0]}-{self.years[-1]}")
        return float(np.interp(year, self.years, self.values))


@dataclass(frozen=True)
class RegressionSpec:
    """Линейная спецификация с уровнями годов (константа + дамми года или offset-уровни ранних лет)."""

    name: str
    coefs: dict[str, float]
    const: float
    year_effects: dict[int, float]
    early_levels: dict[int, float]
    centering: dict[str, float]
    sigma: float

    def year_level(self, year: int) -> float:
        if year in self.early_levels:
            return self.early_levels[year]
        if year in self.year_effects:
            return self.const + self.year_effects[year]
        raise MissingParameterError(f"{self.name}: нет уровня для {year} г.")


def _regression(src: Source, keys: tuple[str, ...], sigma: float, name: str) -> RegressionSpec:
    full = src.get(*keys, "full_coefficients")
    coefs = {k: float(v["value"]) for k, v in full.items() if k != "const" and not k.startswith("year_")}
    const = float(src.get(*keys, "full_coefficients", "const", "value"))
    year_fe = {int(k[len("year_"):]): float(v["value"]) for k, v in full.items() if k.startswith("year_")}
    base_year = min(year_fe) - 1
    year_fe[base_year] = 0.0
    early = {int(k): float(v["value"]) for k, v in src.get(*keys, "year_levels_offset_early", "levels").items()}
    centering = {k: float(v) for k, v in src.get(*keys, "centering_means").items()}
    return RegressionSpec(name, coefs, const, year_fe, early, centering, sigma)


@dataclass(frozen=True)
class Epoch:
    label: str
    start_year: int
    end_year: int
    key: str

    @staticmethod
    def parse(label: str) -> "Epoch":
        a, b = label.split("-")
        return Epoch(label, int(a), int(b), f"{a}_{b}")


@dataclass(frozen=True)
class DecayParams:
    gamma_b: float
    legs_week_median: float
    legs_ow_median: float
    legs_quality_coef: float
    legs_resid_sd: float
    exit_ratio: float
    min_run_weeks: int
    max_run_weeks: int
    playing_weeks: int


@dataclass(frozen=True)
class SeasonParams:
    index: np.ndarray
    weights: np.ndarray
    elasticity: float
    center: float

    @property
    def weeks_per_year(self) -> int:
        return len(self.index)

    def ln_capacity(self, open_woy: int) -> float:
        w = self.weeks_per_year
        pos = (open_woy - 1 + np.arange(len(self.weights))) % w
        return float(np.log(np.sum(self.weights * self.index[pos])))

    def gross_shift(self, open_woy: int) -> float:
        return self.elasticity * (self.ln_capacity(open_woy) - self.center)


@dataclass(frozen=True)
class EconomicsParams:
    rental_share: YearSeries
    window_multiplier: YearSeries
    video_multiplier: YearSeries
    tv_multiplier: YearSeries
    video_lag_weeks: int
    pay_tv_lag_weeks: int
    pa_ratio: YearSeries
    negative_cost_musd: YearSeries
    total_cost_musd: YearSeries
    member_releases: YearSeries
    wide_releases_per_major: float
    usd_per_musd: float

    def ref_budget_usd(self, year: float) -> float:
        return self.negative_cost_musd.at(year) * self.usd_per_musd

    def theatrical_share(self, year: float) -> float:
        return self.rental_share.at(year)

    def video_share(self, year: float) -> float:
        return self.rental_share.at(year) * self.video_multiplier.at(year)

    def tv_share(self, year: float) -> float:
        return self.rental_share.at(year) * self.tv_multiplier.at(year)

    def revenue_share(self, year: float, include_ancillary: bool = True) -> float:
        if not include_ancillary:
            return self.rental_share.at(year)
        return self.rental_share.at(year) * self.window_multiplier.at(year)


@dataclass(frozen=True)
class ProductionParams:
    pre_production_weeks: float
    post_production_weeks: float
    shoot_intercept_weeks: float
    shoot_slope_per_ref_budget: float
    shoot_multiplier_range: tuple[float, float]
    window_min_weeks: float
    window_max_weeks: float


@dataclass(frozen=True)
class GroupProfile:
    """Профиль портфеля группы дистрибьюторов в топ-100 эпохи."""

    name: str
    n_top100: int
    budget_ln_mean: float
    budget_ln_sd: float
    budget_median: float
    genre_hhi: float
    attribute_counts: dict[str, dict[tuple[tuple[str, ...], str], int]]


@dataclass(frozen=True)
class CalibratedParams:
    launch_threshold: float
    script_rate_per_week: float
    rs_mean: float
    rs_sd: float
    delta_level: float

    @staticmethod
    def names() -> list[str]:
        return ["launch_threshold", "script_rate_per_week", "rs_mean", "rs_sd", "delta_level"]

    def as_dict(self) -> dict[str, float]:
        return {k: getattr(self, k) for k in self.names()}


@dataclass(frozen=True)
class SensitivityParams:
    initial_capital_years: float
    stage_duration_scale: float
    modal_genre_persistence_scale: float
    competition_dilution: bool


@dataclass(frozen=True)
class StructuralParams:
    talent_returns_to_pool_on_bankruptcy: bool
    decay_gamma_min_year: int
    busy_through_stage: dict[str, str]
    include_writers: bool
    genre_weight_source: str


@dataclass(frozen=True)
class ModelParams:
    epoch: Epoch
    gross: RegressionSpec
    quality: RegressionSpec
    season: SeasonParams
    decay: DecayParams
    economics: EconomicsParams
    production: ProductionParams
    majors: list[str]
    profiles: dict[str, GroupProfile]
    non_major_releases_by_year: dict[int, int]
    pg13_intro: tuple[int, int]
    imdb_min_votes: int
    team_top_n: int
    top_n_per_year: int
    calibrated: CalibratedParams
    sensitivity: SensitivityParams
    structural: StructuralParams
    modal_genre_persistence: dict[str, float]
    population_genre_weights: dict[str, dict[str, float]] = field(default_factory=dict)

    def period_for_year(self, year: int) -> str:
        """Возвращает 5-летний период из population_genre_weights для заданного года (с ограничением по краям)."""
        if not self.population_genre_weights:
            raise MissingParameterError("market_estimates.json: отсутствует population_genre_weights")
        spans: list[tuple[int, int, str]] = []
        for label in self.population_genre_weights:
            a, b = label.split("-")
            spans.append((int(a), int(b), label))
        spans.sort()
        for lo, hi, label in spans:
            if lo <= year <= hi:
                return label
        return spans[0][2] if year < spans[0][0] else spans[-1][2]


def _parse_attribute_counts(raw: dict, ratings: list[str]) -> dict[str, dict[tuple[tuple[str, ...], str], int]]:
    """Частоты сочетаний "жанры || рейтинг" по режимам до и после PG-13."""
    out: dict[str, dict[tuple[tuple[str, ...], str], int]] = {}
    for regime, counts in raw.items():
        parsed = {}
        for key, n in counts.items():
            genres_part, rating = key.split("||")
            if rating not in ratings:
                continue
            if regime == "pre_pg13" and rating == RATING_BASE:
                continue
            genres = tuple(canonical_genre(g) for g in genres_part.split("|") if g)
            if not genres:
                continue
            parsed[(genres, rating)] = parsed.get((genres, rating), 0) + int(n)
        out[regime] = parsed
    return out


def build_model_params(
    epoch_label: str,
    sources: Sources | None = None,
    calibrated_override: dict[str, float] | None = None,
    sensitivity_override: dict[str, Any] | None = None,
) -> ModelParams:
    """Собирает типизированные параметры эпохи; каждое число берется по ключу JSON."""
    s = sources or load_sources()
    c, lit, a = s.calib, s.lit, s.assume
    epoch = Epoch.parse(epoch_label)
    decay_gamma_min_year = int(a.value("structural", "decay_gamma_min_year"))

    he = ("talent", "history_effects")
    gross = _regression(c, he + ("gross_with_budget_season",), float(c.value(*he, "gross_with_budget_season", "sigma")), "gross")
    quality = _regression(c, he + ("imdb_rating_ols",), float(c.get(*he, "imdb_rating_ols", "resid_sd")), "imdb_rating")

    dyn = ("run_dynamics",)
    season_idx_raw = c.get(*dyn, "seasonality", "market_size_index_by_week_of_year")
    weeks = sorted(int(k) for k in season_idx_raw)
    season_index = np.asarray([float(season_idx_raw[str(w)]) for w in weeks])
    cum = c.get(*dyn, "run_length", "wide_cum_gross_share_by_week")
    cum_arr = np.asarray([float(cum[k]) for k in sorted(cum, key=int)])
    weights = np.diff(np.concatenate([[0.0], cum_arr]))
    weights = weights / weights.sum()
    season = SeasonParams(
        index=season_index,
        weights=weights,
        elasticity=float(c.value(*he, "gross_with_budget_season", "ln_season_cap_c")),
        center=float(c.get(*he, "gross_with_budget_season", "centering_means", "ln_season_cap")),
    )

    legs_epoch = c.get(*dyn, "implied_retention_from_legs", epoch.label)
    legs_ln_sd = float(c.get(*dyn, "legs_distribution", epoch.label, "ln_sd"))
    legs_q_coef = float(c.value(*dyn, "legs_determinants", "all_no_budget", "imdb_c"))
    legs_resid_sd = math.sqrt(max(0.0, legs_ln_sd ** 2 - (legs_q_coef * quality.sigma) ** 2))
    gamma_b_raw = float(c.value(*dyn, "decay_fit_wide_2002_2019", "gamma_beta_median"))
    gamma_b = 0.0 if epoch.end_year < decay_gamma_min_year else gamma_b_raw
    decay = DecayParams(
        gamma_b=gamma_b,
        legs_week_median=float(legs_epoch["legs_week_median"]),
        legs_ow_median=float(c.get(*dyn, "legs_distribution", epoch.label, "median")),
        legs_quality_coef=legs_q_coef,
        legs_resid_sd=legs_resid_sd,
        exit_ratio=float(c.value(*dyn, "run_length", "wide_exit_ratio_last_to_opening_week")),
        min_run_weeks=int(lit.get("exhibition_terms", "min_run_weeks")),
        max_run_weeks=season.weeks_per_year,
        playing_weeks=int(c.value(*dyn, "run_length", "wide_weeks_to_90pct_gross")),
    )

    ry, rv = _year_series(lit.get("rental_share_us_mpaa_pct", "values"))
    receipts_raw = lit.get("studio_receipts_by_window_worldwide", "values")
    wy_t, wv_t = _year_series(receipts_raw, "theater")
    _, wv_v = _year_series(receipts_raw, "video")
    _, wv_tv = _year_series(receipts_raw, "tv")
    wy_a, wv_a = _year_series(receipts_raw, "total")
    anc_mult_total = np.maximum(0.0, (wv_a - wv_t) / wv_t)
    anc_sum = wv_v + wv_tv
    vid_mult = np.where(anc_sum > 0.0, anc_mult_total * (wv_v / np.where(anc_sum > 0.0, anc_sum, 1.0)), 0.0)
    tv_mult = np.where(anc_sum > 0.0, anc_mult_total - vid_mult, 0.0)

    py, pv = _year_series(lit.get("marketing", "pa_to_negative_ratio_derived"))
    costs = lit.get("mpaa_average_cost_musd", "values")
    ny, nv = _year_series(costs, "negative")
    ay, av = _year_series(costs, "ads")
    pry, prv = _year_series(costs, "prints")
    my, mv = _year_series(costs, "releases")
    ms = ("market_structure",)
    aw = ("ancillary_windows",)
    economics = EconomicsParams(
        rental_share=YearSeries("rental_share", ry, rv / PERCENT_SCALE),
        window_multiplier=YearSeries("window_multiplier", wy_a, wv_a / wv_t),
        video_multiplier=YearSeries("video_multiplier", wy_t, vid_mult),
        tv_multiplier=YearSeries("tv_multiplier", wy_t, tv_mult),
        video_lag_weeks=int(lit.value(*aw, "video_lag_weeks")),
        pay_tv_lag_weeks=int(lit.value(*aw, "pay_tv_lag_weeks")),
        pa_ratio=YearSeries("pa_ratio", py, pv),
        negative_cost_musd=YearSeries("negative_cost", ny, nv),
        total_cost_musd=YearSeries("total_cost", ny, nv + av + prv),
        member_releases=YearSeries("member_releases", my, mv),
        wide_releases_per_major=float(c.value(*ms, f"wide_releases_per_major_per_year_{epoch.key}")),
        usd_per_musd=USD_PER_MUSD,
    )

    pt = ("production_timeline",)
    lit.get(*pt, "shoot_weeks_rule")
    window = lit.value(*pt, "completion_to_release_window_weeks")
    mult_range = lit.get(*pt, "shoot_weeks_rule", "uniform_multiplier")
    production = ProductionParams(
        pre_production_weeks=float(lit.value(*pt, "pre_production_weeks")),
        post_production_weeks=float(lit.value(*pt, "post_production_weeks")),
        shoot_intercept_weeks=float(lit.get(*pt, "shoot_weeks_rule", "shoot_intercept_weeks")),
        shoot_slope_per_ref_budget=float(lit.get(*pt, "shoot_weeks_rule", "shoot_slope_per_ref_budget")),
        shoot_multiplier_range=(float(mult_range[0]), float(mult_range[-1])),
        window_min_weeks=float(window[0]),
        window_max_weeks=float(window[-1]),
    )

    majors = list(c.get(*ms, "majors_definition").keys())
    prof_raw = c.get(*ms, "portfolio_profiles_top100_by_period", epoch.label)
    ratings = [r for r in ("G", "PG", RATING_BASE, "R")]
    profiles = {}
    for name, p in prof_raw.items():
        b = p["budget_usd"]
        profiles[name] = GroupProfile(
            name=name,
            n_top100=int(p["n_top100"]),
            budget_ln_mean=float(b["ln_mean"]),
            budget_ln_sd=float(b["ln_sd"]),
            budget_median=float(b["median"]),
            genre_hhi=float(p["genre_hhi"]),
            attribute_counts=_parse_attribute_counts(p["film_attribute_counts"], ratings),
        )
    non_major = {
        int(k): int(v)
        for k, v in c.get(*ms, f"non_major_releases_by_year_{epoch.key}").items()
    }

    cfg = ("meta", "config")
    cal_raw = a.get("calibrated")
    cal_values = {k: float(cal_raw[k]["value"]) for k in CalibratedParams.names()}
    if calibrated_override:
        cal_values.update({k: float(v) for k, v in calibrated_override.items()})
    sens_raw = a.get("sensitivity")
    sens_keys = ("initial_capital_years", "stage_duration_scale", "modal_genre_persistence_scale", "competition_dilution")
    sens_values = {k: sens_raw[k]["value"] for k in sens_keys}
    if sensitivity_override:
        sens_values.update(sensitivity_override)

    include_writers = bool(a.value("structural", "include_writers"))
    genre_weight_source = str(a.value("structural", "genre_weight_source"))
    if genre_weight_source not in VALID_GENRE_WEIGHT_SOURCES:
        raise ValueError(
            f"Некорректный structural.genre_weight_source={genre_weight_source!r}; "
            f"допустимы {sorted(VALID_GENRE_WEIGHT_SOURCES)}"
        )

    five_year_periods = c.get(*ms, "genre_segmentation_5yr", "five_year_periods")
    population_genre_weights: dict[str, dict[str, float]] = {}
    for period_label in five_year_periods:
        raw_weights = c.get(
            *ms,
            "genre_segmentation_5yr",
            "five_year_periods",
            period_label,
            "imdb_theatrical_1000v",
            "normalized_weights",
        )
        norm_weights: dict[str, float] = {}
        for g_name, w_val in raw_weights.items():
            cg = canonical_genre(g_name)
            norm_weights[cg] = norm_weights.get(cg, 0.0) + float(w_val)
        population_genre_weights[period_label] = norm_weights

    return ModelParams(
        epoch=epoch,
        gross=gross,
        quality=quality,
        season=season,
        decay=decay,
        economics=economics,
        production=production,
        majors=majors,
        profiles=profiles,
        non_major_releases_by_year=non_major,
        pg13_intro=(int(c.get(*cfg, "pg13_intro_year")), int(c.get(*cfg, "pg13_intro_week"))),
        imdb_min_votes=int(c.get(*cfg, "imdb_min_votes")),
        team_top_n=int(c.get(*cfg, "team_top_n")),
        top_n_per_year=TOP_N_ANNUAL,
        calibrated=CalibratedParams(**cal_values),
        sensitivity=SensitivityParams(
            initial_capital_years=float(sens_values["initial_capital_years"]),
            stage_duration_scale=float(sens_values["stage_duration_scale"]),
            modal_genre_persistence_scale=float(sens_values["modal_genre_persistence_scale"]),
            competition_dilution=bool(sens_values["competition_dilution"]),
        ),
        structural=StructuralParams(
            talent_returns_to_pool_on_bankruptcy=bool(a.value("structural", "talent_returns_to_pool_on_bankruptcy")),
            decay_gamma_min_year=decay_gamma_min_year,
            busy_through_stage=dict(a.value("structural", "busy_through_stage")),
            include_writers=include_writers,
            genre_weight_source=genre_weight_source,
        ),
        modal_genre_persistence={
            role_name: float(c.value("talent", "genre_specialization", role_name, "p_next_film_in_modal_genre"))
            for role_name in ("director", "writer", "actor")
        },
        population_genre_weights=population_genre_weights,
    )


@lru_cache(maxsize=None)
def cached_sources() -> Sources:
    return load_sources()


def is_finite(x: float) -> bool:
    return x is not None and math.isfinite(x)
