"""Стохастическая заглушка проката: итоговые сборы, качество, недельный профиль и поступления по окнам.

Итоговые сборы - одна согласованная спецификация ``talent.history_effects.gross_with_budget_season``
из market_estimates.json (оценка на топ-100 1992-2019 в scripts/estimate_market.py):

    ln G = a(год) + b ln B + e_s (ln S_прокат - mu_s) + сумма коэффициентов истории команды
           + жанры + рейтинг + e,   e ~ N(0, sigma^2)

- a(год): ``year_levels_offset_early.levels`` для 1982-1991 (offset-регрессия той же спецификации)
  плюс поправка ``calibrated.delta_level`` на отбор по наличию бюджета (уровни этих лет оценены на
  фильмах с известным бюджетом, а в 1980-х бюджет известен в основном у кассовых фильмов),
  иначе ``full_coefficients.const`` + ``full_coefficients.year_<год>``;
- b, e_s, коэффициенты истории (``dir_* / cast_* / wri_*``), жанров (``genre_*``) и рейтинга
  (``rating4_*``, база PG-13) - ``full_coefficients``; центрирование - ``centering_means``;
- sigma - ``gross_with_budget_season.sigma``;
- ln S_прокат - логарифм сезонной емкости рынка за прокат: индекс емкости недели года
  (``run_dynamics.seasonality.market_size_index_by_week_of_year``), взвешенный по долям сборов
  недель проката (``run_dynamics.run_length.wide_cum_gross_share_by_week``).

Ожидаемое качество (оценка IMDb) - ``talent.history_effects.imdb_rating_ols`` той же структуры
(репутация команды переносится с коэффициентами ``*_rating_prior_*_c``), разброс - ``resid_sd``.

Недельный профиль: ln G(t) = a + b ln t - lam (t - 1). Для эпох до начала окна полного покрытия чарта
(``epoch.end_year < structural.decay_gamma_min_year``) используется чистое экспоненциальное затухание
b = 0, согласованное с ``implied_retention_from_legs``; длительность проката ограничена снизу
``literature.exhibition_terms.min_run_weeks`` (De Vany & Walls 1996) и сверху одним календарным годом
(``season.weeks_per_year``).

Выручка студии по Vogel (2020, табл. 3.3 и 3.6) разделяется на кинотеатральную долю ``rental_share(y)``
(поступает еженедельно в ходе проката) и отложенные транши вторичных окон: домашнее видео через
``video_lag_weeks`` (Waterman & Weiss 2010) и подписочное ТВ через ``pay_tv_lag_weeks`` (Vogel 2020).
При ``include_ancillary_channels=False`` учитывается только кинотеатральная доля.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import optimize

from ..params import RATING_BASE, ModelParams, RegressionSpec, canonical_genre

UNESTIMATED_GENRES = frozenset({"Musical", "Western", "Film-Noir"})


def linear_index(spec: RegressionSpec, features: dict[str, float], genres: tuple[str, ...], rating: str) -> float:
    """Сумма коэффициентов спецификации по признакам, жанровым индикаторам и дамми рейтинга (без уровня года)."""
    total = 0.0
    for name, value in features.items():
        total += spec.coefs[name] * value
    for g in genres:
        cg = canonical_genre(g)
        if cg in UNESTIMATED_GENRES:
            continue
        total += spec.coefs[f"genre_{cg}"]
    if rating != RATING_BASE:
        total += spec.coefs[f"rating4_{rating}"]
    return total


@dataclass
class ReleaseOutcome:
    total_gross: float
    quality: float
    weekly_gross: np.ndarray
    opening_weekend: float


class BoxOffice:
    def __init__(self, params: ModelParams):
        self.p = params
        self.gross = params.gross
        self.quality_spec = params.quality
        self.season = params.season
        self.decay = params.decay

    # --- сборы ------------------------------------------------------------------------
    def expected_ln_gross(self, budget: float, team_features: dict[str, float], genres: tuple[str, ...], rating: str,
                          year: int, open_woy: int | None = None) -> float:
        feats = dict(team_features)
        feats["ln_bud"] = float(np.log(budget))
        # До выбора недели релиза сезонный член берется в среднем (признак центрирован по выборке оценки).
        feats["ln_season_cap_c"] = 0.0 if open_woy is None else self.season.ln_capacity(open_woy) - self.season.center
        return self.year_level(year) + linear_index(self.gross, feats, genres, rating)

    def year_level(self, year: int) -> float:
        """Уровень ln сборов года; для лет с offset-уровнями добавляется поправка на отбор по наличию бюджета
        (``calibrated.delta_level``)."""
        shift = self.p.calibrated.delta_level if year in self.gross.early_levels else 0.0
        return self.gross.year_level(year) + shift

    def expected_gross(self, ln_mu: float) -> float:
        return float(np.exp(ln_mu + self.gross.sigma ** 2 / 2))

    def draw_total_gross(self, ln_mu: float, rng: np.random.Generator) -> float:
        return float(np.exp(ln_mu + self.gross.sigma * rng.standard_normal()))

    # --- качество ------------------------------------------------------------------------
    def expected_quality(self, team_features: dict[str, float], genres: tuple[str, ...], rating: str, year: int) -> float:
        return self.quality_spec.year_level(year) + linear_index(self.quality_spec, team_features, genres, rating)

    def draw_quality(self, q_mu: float, rng: np.random.Generator) -> float:
        return float(q_mu + self.quality_spec.sigma * rng.standard_normal())

    # --- недельный профиль ------------------------------------------------------------------
    def _relative_curve(self, lam: float) -> np.ndarray:
        """G(t)/G(1) для t = 1..T при заданном lam в границах [min_run_weeks, max_run_weeks]."""
        b = self.decay.gamma_b
        exit_ratio = self.decay.exit_ratio
        max_w = self.decay.max_run_weeks
        t = np.arange(1, max_w + 1, dtype=float)
        curve = t ** b * np.exp(-lam * (t - 1.0))
        above = np.flatnonzero(curve >= exit_ratio)
        keep = max(self.decay.min_run_weeks, int(above[-1]) + 1 if len(above) else self.decay.min_run_weeks)
        return curve[: min(keep, max_w)]

    def weekly_profile(self, ratio_total_to_week1: float) -> np.ndarray:
        """Доли итоговых сборов по неделям проката при заданном отношении итоговых сборов к 1-й неделе."""
        target = max(ratio_total_to_week1, 1.0)

        def f(lam: float) -> float:
            return float(self._relative_curve(lam).sum() - target)

        lo = 0.0
        if f(lo) <= 0.0:
            lam = lo
        else:
            hi = 1.0
            while f(hi) > 0.0:
                hi *= 2.0
            lam = optimize.brentq(f, lo, hi)
        curve = self._relative_curve(lam)
        return curve / curve.sum()

    def legs_ratio(self, quality: float, q_ref: float, rng: np.random.Generator) -> tuple[float, float]:
        """Множители отношения итоговых сборов к 1-й неделе и к стартовому уикенду с общим шоком."""
        d = self.decay
        shift = d.legs_quality_coef * (quality - q_ref) + d.legs_resid_sd * rng.standard_normal()
        mult = float(np.exp(shift))
        return d.legs_week_median * mult, d.legs_ow_median * mult

    def realize(self, ln_mu: float, q_mu: float, q_ref: float | None, rng: np.random.Generator,
                dilution: float = 1.0) -> ReleaseOutcome:
        """Итог проката в момент релиза: сборы, качество, недельные сборы, стартовый уикенд."""
        total = self.draw_total_gross(ln_mu, rng) / dilution
        quality = self.draw_quality(q_mu, rng)
        ref = quality if q_ref is None else q_ref
        ratio_week1, legs_ow = self.legs_ratio(quality, ref, rng)
        weekly = total * self.weekly_profile(ratio_week1)
        opening_weekend = min(float(weekly[0]), total / legs_ow)
        return ReleaseOutcome(total, quality, weekly, opening_weekend)

    # --- экономика -----------------------------------------------------------------------
    def theatrical_share(self, year: float) -> float:
        return self.p.economics.theatrical_share(year)

    def ancillary_shares(self, year: float) -> tuple[float, float]:
        return self.p.economics.video_share(year), self.p.economics.tv_share(year)

    def revenue_share(self, year: float, include_ancillary: bool = True) -> float:
        return self.p.economics.revenue_share(year, include_ancillary=include_ancillary)

    def pa_cost(self, budget: float, year: float) -> float:
        """Реклама и копии: budget * (ads + prints) / negative (Vogel 2020, табл. 4.2)."""
        return budget * self.p.economics.pa_ratio.at(year)
