"""Агент "Киностудия": поток сценариев, портфельный профиль, решение о запуске, капитал и банкротство.

- Поток сценариев - пуассоновский с интенсивностью ``calibrated.script_rate_per_week * studio.scale``
  в неделю, где ``studio.scale = n_top100 / median(majors.n_top100)`` отражает масштаб слейта студии
  в эпохе (Bertolotti и Roman 2022 задают поток проектов пуассоновским; базовая интенсивность калибруется).
- Атрибуты сценария берутся из эмпирического профиля портфеля своей группы дистрибьюторов в эпохе
  (``market_structure.portfolio_profiles_top100_by_period.<эпоха>.<группа>``): бюджет -
  лог-нормальный с ``budget_usd.ln_mean`` и ``budget_usd.ln_sd`` профиля, общий уровень года
  привязан к средней negative cost члена MPAA (Vogel 2020, табл. 4.2, ``mpaa_average_cost_musd``);
  сочетание "жанры || рейтинг" - из ``film_attribute_counts`` режима до или после введения PG-13
  (по ожидаемой дате релиза). Отдельного выбора рейтинга нет: рейтинг - атрибут проекта.
- Характеристики портфеля группы задаются численными показателями профиля:
  медианным бюджетом ``budget_median`` и жанровой концентрацией ``genre_hhi``.
- Команда: 1 режиссер, число сценаристов и актеров - из эмпирического распределения команд
  фильмов топ-100 эпохи (первые ``team_top_n``), найм - ``TalentPool.select``.
- Решение о запуске: отношение ожидаемой выручки студии к ожидаемым затратам на опорном
  отраслевом бюджете ``b_ref(year)`` не ниже порога ``calibrated.launch_threshold`` и капитал
  покрывает фактические затраты проекта (бюджет + P&A). Бюджет списывается при запуске,
  P&A - на неделе релиза.
- Стартовый капитал - ``sensitivity.initial_capital_years`` лет затрат типичной широкой линейки студии
  (``economics.wide_releases_per_major * studio.scale * (E[B_i] / budget_ref) * total_cost_musd`` в год старта эпохи по Vogel 2020, табл. 4.2).
- Банкротство: капитал < 0. Незавершенные проекты отменяются, таланты возвращаются в общий пул
  (``structural.talent_returns_to_pool_on_bankruptcy``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .entities import Project, Role, Stage, Team
from .params import RATING_BASE, GroupProfile, ModelParams, canonical_genre

IPF_STEPS = 10


@dataclass
class ScriptSampler:
    """Сэмплер атрибутов сценария из профиля группы."""

    profile: GroupProfile
    params: ModelParams
    profile_mean_ref: float
    _reweight_cache: dict[tuple[str, str], tuple[list[tuple[tuple[str, ...], str]], np.ndarray]] = field(
        default_factory=dict, init=False, repr=False
    )

    def budget(self, year: int, rng: np.random.Generator) -> float:
        """Бюджет: форма и различия студий - из профиля, общий уровень года - якорь Vogel (2020, табл. 4.2).

        Множитель года подобран так, чтобы ожидаемый бюджет среднего мейджора (среднее по мейджорам
        exp(ln_mean + ln_sd^2 / 2)) равнялся средней negative cost члена MPAA этого года.
        Бюджеты профилей известны в основном у кассовых фильмов и сами по себе завышены.
        """
        p = self.profile
        e = self.params.economics
        y = max(float(e.negative_cost_musd.years[0]), min(float(e.negative_cost_musd.years[-1]), float(year)))
        scale = e.ref_budget_usd(y) / self.profile_mean_ref
        return float(np.exp(p.budget_ln_mean + p.budget_ln_sd * rng.standard_normal()) * scale)

    def _reweighted_bundle_probs(
        self, regime: str, period: str
    ) -> tuple[list[tuple[tuple[str, ...], str]], np.ndarray]:
        cached = self._reweight_cache.get((regime, period))
        if cached is not None:
            return cached
        counts = self.profile.attribute_counts[regime]
        keys = list(counts.keys())
        raw_w = np.asarray([float(counts[k]) for k in keys], dtype=float)
        pop_raw = self.params.population_genre_weights[period]
        present = {g for gs, _ in keys for g in gs}
        pop_sub = {g: float(pop_raw.get(canonical_genre(g), 0.0)) for g in present}
        pop_sum = float(sum(pop_sub.values()))
        if pop_sum <= 0.0:
            probs = raw_w / raw_w.sum()
            self._reweight_cache[(regime, period)] = (keys, probs)
            return keys, probs

        pop_sub = {g: v / pop_sum for g, v in pop_sub.items()}
        w = raw_w.copy()
        for _ in range(IPF_STEPS):
            tot = float(w.sum())
            if tot <= 0.0:
                break
            cur: dict[str, float] = {}
            for (gs, _), wi in zip(keys, w):
                share = (wi / tot) / len(gs)
                for g in gs:
                    cur[g] = cur.get(g, 0.0) + share
            new_w = np.empty_like(w)
            for i, ((gs, _), wi) in enumerate(zip(keys, w)):
                factor = 1.0
                for g in gs:
                    cg = cur.get(g, 0.0)
                    ratio = (pop_sub[g] / cg) if cg > 0.0 else 0.0
                    factor *= ratio ** (1.0 / len(gs))
                new_w[i] = wi * factor
            w = new_w

        w_sum = float(w.sum())
        probs = (w / w_sum) if w_sum > 0.0 else (raw_w / raw_w.sum())
        self._reweight_cache[(regime, period)] = (keys, probs)
        return keys, probs

    def attributes(
        self,
        regime: str,
        rng: np.random.Generator,
        year: int | None = None,
    ) -> tuple[tuple[str, ...], str]:
        if self.params.structural.genre_weight_source == "imdb_population":
            y = self.params.epoch.start_year if year is None else int(year)
            period = self.params.period_for_year(y)
            keys, probs = self._reweighted_bundle_probs(regime, period)
            return keys[int(rng.choice(len(keys), p=probs))]
        counts = self.profile.attribute_counts[regime]
        keys = list(counts.keys())
        w = np.asarray([counts[k] for k in keys], dtype=float)
        k = keys[int(rng.choice(len(keys), p=w / w.sum()))]
        return k


def profile_mean_budget(profile: GroupProfile) -> float:
    """Ожидаемый бюджет профиля группы exp(ln_mean + ln_sd^2 / 2)."""
    return float(np.exp(profile.budget_ln_mean + profile.budget_ln_sd ** 2 / 2))


def majors_profile_mean_budget(params: ModelParams) -> float:
    """Среднее по мейджорам ожидаемого бюджета профиля exp(ln_mean + ln_sd^2 / 2) (база якоря Vogel)."""
    return float(np.mean([profile_mean_budget(params.profiles[m]) for m in params.majors]))


def initial_capital(params: ModelParams, year: int, scale: float = 1.0, budget_ratio: float = 1.0) -> float:
    e = params.economics
    return params.sensitivity.initial_capital_years * e.wide_releases_per_major * scale * budget_ratio * e.total_cost_musd.at(year) * e.usd_per_musd


@dataclass
class Studio:
    name: str
    profile: GroupProfile
    rs: float
    capital: float
    sampler: ScriptSampler
    scale: float = 1.0
    is_independent: bool = False
    alive: bool = True
    bankrupt_week: int | None = None
    projects: list[Project] = field(default_factory=list)
    budget_sum: float = 0.0
    quality_sum: float = 0.0
    n_greenlit: int = 0
    scripts_seen: int = 0
    revenue_total: float = 0.0
    cost_total: float = 0.0

    @property
    def bankrupt(self) -> bool:
        return not self.alive

    def budget_mean(self) -> float:
        return self.budget_sum / self.n_greenlit if self.n_greenlit > 0 else 0.0

    def quality_mean(self) -> float:
        return self.quality_sum / self.n_greenlit if self.n_greenlit > 0 else 0.0

    def register_greenlight(self, project: Project) -> None:
        self.n_greenlit += 1
        self.budget_sum += project.budget
        self.quality_sum += project.expected_quality
        self.projects.append(project)

    def pay(self, amount: float) -> None:
        self.cost_total += amount
        if not self.is_independent:
            self.capital -= amount

    def receive(self, amount: float) -> None:
        self.revenue_total += amount
        if not self.is_independent:
            self.capital += amount


def team_sizes(writers_p: np.ndarray, cast_p: np.ndarray, rng: np.random.Generator) -> tuple[int, int]:
    return int(rng.choice(len(writers_p), p=writers_p)), int(rng.choice(len(cast_p), p=cast_p))


def hire_team(
    pool,
    genres: tuple[str, ...],
    week: int,
    rng: np.random.Generator,
    include_writers: bool = True,
) -> Team | None:
    """Найм команды под жанры проекта; без свободного режиссера проект не собирается."""
    if include_writers:
        n_w, n_c = team_sizes(pool.t.writers_count_p, pool.t.cast_count_p, rng)
    else:
        n_w = 0
        n_c = int(rng.choice(len(pool.t.cast_count_p), p=pool.t.cast_count_p))
    director = pool.select(Role.DIRECTOR, 1, week, genres, rng)
    if not director:
        return None
    used = {int(pool.person[e]) for e in director}
    writers = pool.select(Role.WRITER, n_w, week, genres, rng, used) if include_writers else []
    used |= {int(pool.person[e]) for e in writers}
    cast = pool.select(Role.ACTOR, n_c, week, genres, rng, used)
    return Team(director=director, writers=writers, cast=cast)


def stage_durations(
    params: ModelParams,
    budget: float,
    rng: np.random.Generator,
    year: float | None = None,
) -> dict[Stage, int]:
    """Длительности стадий в неделях по Vogel (2020, pp. 102, 179, 235) и Bertolotti & Roman (2022)."""
    pr = params.production
    e = params.economics
    scale = params.sensitivity.stage_duration_scale
    y_raw = float(params.epoch.start_year) if year is None else float(year)
    y = max(float(e.negative_cost_musd.years[0]), min(float(e.negative_cost_musd.years[-1]), y_raw))
    b_ref = e.ref_budget_usd(y)
    lo, hi = pr.shoot_multiplier_range
    shoot = (pr.shoot_intercept_weeks + pr.shoot_slope_per_ref_budget * (budget / b_ref)) * rng.uniform(lo, hi)
    return {
        Stage.PRE_PRODUCTION: int(np.ceil(pr.pre_production_weeks * scale)),
        Stage.PRODUCTION: int(np.ceil(shoot * scale)),
        Stage.POST_PRODUCTION: int(np.ceil(pr.post_production_weeks * scale)),
    }


def release_window_offsets(params: ModelParams) -> tuple[int, int]:
    """Окно выбора даты премьеры от готовой мастер-копии (answer print): [window_min, window_max] недель
    в пределах годового сезонного цикла (Einav 2007; Bertolotti & Roman 2022)."""
    pr = params.production
    first = max(0, int(np.ceil(pr.window_min_weeks)))
    last = max(first, int(np.floor(pr.window_max_weeks)))
    return first, last


def rating_regime(params: ModelParams, year: int, woy: int) -> str:
    y0, w0 = params.pg13_intro
    return "post_pg13" if (year, woy) >= (y0, w0) else "pre_pg13"


__all__ = [
    "RATING_BASE",
    "ScriptSampler",
    "Studio",
    "profile_mean_budget",
    "majors_profile_mean_budget",
    "hire_team",
    "initial_capital",
    "rating_regime",
    "release_window_offsets",
    "stage_durations",
]
