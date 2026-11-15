"""Недельный цикл модели: 1..N студий-мейджоров и экзогенный поток независимых релизов.

Шаг - неделя. Порядок внутри недели:
1. при смене года - фиксация топ-100 релизов прошлого года (кассовая история талантов)
   и перенос истории фильмов прошлого года в признаки талантов;
2. запуск независимых проектов, назначенных на эту неделю;
3. студии в случайном порядке рассматривают пришедшие сценарии и решают о запуске;
4. переходы стадий конвейера, выбор недели релиза при готовности, выход в прокат;
5. недельные кинотеатральные сборы, поступление отложенных траншей вторичных окон (+26/+52 недели),
   проверка банкротства.

Прогон начинается раньше эпохи на типичную длительность производства (разогрев, без релизов до
начала эпохи), чтобы в первый год эпохи рынок уже имел готовые фильмы. Метрики считаются по
релизам эпохи.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .box_office import BoxOffice
from .entities import Project, Stage, next_stage
from .params import ModelParams, build_model_params, cached_sources
from .release import ReleaseCalendar, desired_ci
from .studio import (
    ScriptSampler,
    Studio,
    hire_team,
    initial_capital,
    majors_profile_mean_budget,
    profile_mean_budget,
    rating_regime,
    release_window_offsets,
    stage_durations,
)
from .talent_pool import PoolTemplate, TalentPool, build_template

INDEPENDENT_GROUP = "non_majors"


@dataclass
class SimulationConfig:
    epoch: str = "1982-1989"
    studios: list[str] | None = None  # группы-мейджоры; None - все мейджоры эпохи
    include_independents: bool = True
    include_ancillary_channels: bool = True
    seed: int = 0
    calibrated: dict[str, float] | None = None
    sensitivity: dict | None = None


@dataclass
class SimulationResult:
    params: ModelParams
    config: SimulationConfig
    films: pd.DataFrame
    weekly_market: pd.DataFrame  # week, year, woy, distributor, gross
    studios: pd.DataFrame
    pool: TalentPool
    scripts: pd.DataFrame = field(default_factory=pd.DataFrame)


class Simulation:
    def __init__(self, config: SimulationConfig, params: ModelParams | None = None, template: PoolTemplate | None = None):
        self.config = config
        self.p = params or build_model_params(config.epoch, cached_sources(), config.calibrated, config.sensitivity)
        p = self.p
        self.rng = np.random.default_rng(config.seed)
        self.W = p.season.weeks_per_year
        self.base_year = p.epoch.start_year
        self.first_week = 0
        self.last_week = (p.epoch.end_year - self.base_year + 1) * self.W - 1
        self.box = BoxOffice(p)
        self.calendar = ReleaseCalendar(p.season, p.decay.playing_weeks, self.woy)
        self.budget_ref = majors_profile_mean_budget(p)

        names = config.studios if config.studios is not None else list(p.majors)
        peers = [p.profiles[m] for m in p.majors]
        active_profiles = [p.profiles[n] for n in names] + ([p.profiles[INDEPENDENT_GROUP]] if config.include_independents else [])
        self.burn_in = self._burn_in_weeks(active_profiles)
        self.start_week = self.first_week - self.burn_in

        self.active: list[Project] = []
        self.released: list[Project] = []
        self.showing: list[Project] = []
        self.pending_payouts: dict[int, list[tuple[Studio, float]]] = defaultdict(list)
        self.next_id = 0
        self.recent_quality: deque[tuple[int, float]] = deque()
        self.weekly_rows: list[tuple[int, str, float]] = []
        self.script_rows: list[dict] = []

        cal = p.calibrated
        med_n = float(np.median([prof_.n_top100 for prof_ in peers])) if peers else 1.0
        cap_year = max(self.year(self.start_week), p.epoch.start_year)
        self.studios: list[Studio] = []
        for n in names:
            prof = p.profiles[n]
            studio_scale = prof.n_top100 / med_n if med_n > 0.0 else 1.0
            budget_ratio = profile_mean_budget(prof) / self.budget_ref if self.budget_ref > 0.0 else 1.0
            rs = max(0.0, float(cal.rs_mean + cal.rs_sd * self.rng.standard_normal()))
            self.studios.append(Studio(
                name=n,
                profile=prof,
                rs=rs,
                capital=initial_capital(p, cap_year, studio_scale, budget_ratio),
                sampler=ScriptSampler(prof, p, self.budget_ref),
                scale=studio_scale,
            ))
        self.indep = None
        self.indep_queue: list[tuple[int, Project, dict]] = []
        if config.include_independents:
            prof = p.profiles[INDEPENDENT_GROUP]
            self.indep = Studio(
                name=INDEPENDENT_GROUP,
                profile=prof,
                rs=max(0.0, float(cal.rs_mean)),
                capital=float("inf"),
                sampler=ScriptSampler(prof, p, self.budget_ref),
                is_independent=True,
            )
        self.studios_by_name: dict[str, Studio] = {s.name: s for s in self.studios}
        if self.indep is not None:
            self.studios_by_name[self.indep.name] = self.indep

        total_top100 = sum(pr.n_top100 for pr in p.profiles.values())
        active_studios_n = sum(s.profile.n_top100 for s in self.studios) + (self.indep.profile.n_top100 if self.indep is not None else 0)
        self.active_market_share = active_studios_n / total_top100 if total_top100 > 0 else 1.0
        self.pool = TalentPool(
            template or build_template(p),
            p,
            self.start_week,
            pool_fraction=self.active_market_share,
            rng=self.rng,
        )
        if config.include_independents:
            self._schedule_independents()

    # --- календарь ---------------------------------------------------------------------
    def year(self, week: int) -> int:
        return self.base_year + week // self.W

    def woy(self, week: int) -> int:
        return week % self.W + 1

    def year_frac(self, week: int) -> float:
        return self.year(week) + (self.woy(week) - 1) / self.W

    def _burn_in_weeks(self, profiles) -> int:
        pr = self.p.production
        scale = self.p.sensitivity.stage_duration_scale
        lo, hi = pr.shoot_multiplier_range
        e = self.p.economics
        b_ref = e.ref_budget_usd(self.base_year)
        budget_scale = b_ref / self.budget_ref
        budget = float(np.median([np.exp(pr_.budget_ln_mean) for pr_ in profiles])) * budget_scale
        shoot = (pr.shoot_intercept_weeks + pr.shoot_slope_per_ref_budget * (budget / b_ref)) * (lo + hi) / 2.0
        post = pr.post_production_weeks * scale
        first, _ = release_window_offsets(self.p)
        return int(np.ceil(pr.pre_production_weeks * scale + shoot * scale + post + first))

    # --- независимые релизы -----------------------------------------------------------------
    def _schedule_independents(self) -> None:
        """Экзогенный поток: число широких релизов не мейджоров по годам эпохи (market_structure), неделя-цель
        равномерна по году, запуск - за типичную длительность производства до цели."""
        p = self.p
        for y in range(p.epoch.start_year, p.epoch.end_year + 1):
            n = p.non_major_releases_by_year[y]
            for _ in range(n):
                target = (y - self.base_year) * self.W + int(self.rng.integers(self.W))
                start_y = self.year(max(target - self.burn_in, self.start_week))
                budget = self.indep.sampler.budget(start_y, self.rng)
                durations = stage_durations(p, budget, self.rng, year=start_y)
                first, _ = release_window_offsets(p)
                lead = sum(durations.values()) + first
                arrival = max(self.start_week, target - lead)
                proj = self._new_project(self.indep, budget, arrival, target)
                self.indep_queue.append((arrival, proj, durations))
        self.indep_queue.sort(key=lambda x: x[0])

    def _ref_budget_for_year(self, year: int) -> float:
        e = self.p.economics
        y_clamped = max(float(e.negative_cost_musd.years[0]), min(float(e.negative_cost_musd.years[-1]), float(year)))
        return e.ref_budget_usd(y_clamped)

    def _new_project(self, owner: Studio, budget: float, week: int, expected_release_week: int) -> Project:
        rel_year = self.year(expected_release_week)
        regime = rating_regime(self.p, rel_year, self.woy(expected_release_week))
        genres, rating = owner.sampler.attributes(regime, self.rng, year=rel_year)
        pid = self.next_id
        self.next_id += 1
        dist = f"{owner.name}_{pid}" if owner.is_independent else owner.name
        crew_scale = budget / self._ref_budget_for_year(rel_year)
        return Project(
            project_id=pid,
            studio=owner.name,
            genres=genres,
            mpaa_rating=rating,
            budget=budget,
            arrival_week=week,
            is_independent=owner.is_independent,
            distributor=dist,
            owner=owner.name,
            crew_scale=crew_scale,
        )

    # --- запуск проекта -----------------------------------------------------------------------
    def _evaluate(self, owner: Studio, proj: Project, durations: dict, week: int) -> tuple[bool, dict]:
        team = hire_team(
            self.pool,
            proj.genres,
            week,
            self.rng,
            include_writers=self.p.structural.include_writers,
        )
        info = {"studio": owner.name, "week": week, "budget": proj.budget, "team": team is not None}
        if team is None:
            return False, info
        proj.team = team
        first, _ = release_window_offsets(self.p)
        exp_release = max(self.first_week, week + sum(durations.values()) + first)
        y_rel = self.year(min(exp_release, self.last_week))
        b_ref = self._ref_budget_for_year(y_rel)
        proj.crew_scale = proj.budget / b_ref
        trope_rng = np.random.default_rng(
            np.random.SeedSequence([abs(int(self.config.seed)), int(proj.project_id)])
        )
        proj.tropes = self.pool.sample_tropes(proj.genres, team, trope_rng)
        feats = self.pool.team_features(team)
        mu = self.box.expected_ln_gross(proj.budget, feats, proj.genres, proj.mpaa_rating, y_rel)
        proj.expected_quality = self.box.expected_quality(feats, proj.genres, proj.mpaa_rating, y_rel)
        proj.expected_ln_gross = mu
        inc_anc = self.config.include_ancillary_channels
        rev_share = self.box.revenue_share(y_rel, include_ancillary=inc_anc)
        revenue = self.box.expected_gross(mu) * rev_share
        cost = proj.budget + self.box.pa_cost(proj.budget, y_rel)
        mu_ref = self.box.expected_ln_gross(b_ref, feats, proj.genres, proj.mpaa_rating, y_rel)
        rev_ref = self.box.expected_gross(mu_ref) * rev_share
        cost_ref = b_ref + self.box.pa_cost(b_ref, y_rel)
        ratio = rev_ref / cost_ref
        info.update({"expected_revenue": revenue, "expected_cost": cost, "ratio": ratio})
        if owner.is_independent:
            return True, info
        ok = ratio >= self.p.calibrated.launch_threshold and owner.capital >= cost
        return ok, info

    def _greenlight(self, owner: Studio, proj: Project, durations: dict, week: int, rs: float) -> None:
        proj.greenlight_week = week
        proj.stage_weeks = dict(durations)
        proj.stage = Stage.PRE_PRODUCTION
        proj.stage_end_week = week + durations[Stage.PRE_PRODUCTION]
        pre_end = proj.stage_end_week
        prod_end = pre_end + durations[Stage.PRODUCTION]
        post_end = prod_end + durations[Stage.POST_PRODUCTION]
        ends = {Stage.PRE_PRODUCTION.value: pre_end, Stage.PRODUCTION.value: prod_end, Stage.POST_PRODUCTION.value: post_end}
        busy = self.p.structural.busy_through_stage
        for role, entries in proj.team.by_role().items():
            self.pool.occupy(entries, ends[busy[role.value]])
        owner.pay(proj.budget)
        owner.register_greenlight(proj)
        proj.rs = rs
        self.active.append(proj)

    def _consider_scripts(self, studio: Studio, week: int) -> None:
        n = int(self.rng.poisson(self.p.calibrated.script_rate_per_week * studio.scale))
        y_now = self.year(week)
        for _ in range(n):
            studio.scripts_seen += 1
            budget = studio.sampler.budget(y_now, self.rng)
            durations = stage_durations(self.p, budget, self.rng, year=y_now)
            first, _ = release_window_offsets(self.p)
            proj = self._new_project(studio, budget, week, week + sum(durations.values()) + first)
            ok, info = self._evaluate(studio, proj, durations, week)
            info["greenlit"] = ok
            self.script_rows.append(info)
            if ok:
                self._greenlight(studio, proj, durations, week, studio.rs)

    # --- конвейер ---------------------------------------------------------------------------------
    def _q_ref(self, week: int) -> float | None:
        while self.recent_quality and self.recent_quality[0][0] <= week - self.W:
            self.recent_quality.popleft()
        if not self.recent_quality:
            return None
        return float(np.mean([q for _, q in self.recent_quality]))

    def _to_ready(self, proj: Project, week: int) -> None:
        owner = self.studios_by_name[proj.owner or proj.studio]
        first, last = release_window_offsets(self.p)
        lo = max(self.first_week, week + first)
        hi = week + last
        proj.ready_week = week
        if lo > self.last_week:
            proj.stage = Stage.READY
            proj.stage_end_week = self.last_week + 1  # выходит за горизонт прогона
            return
        q_rel = proj.expected_quality / owner.quality_mean()
        b_rel = proj.budget / owner.budget_mean()
        target = desired_ci(proj.rs, q_rel, b_rel)
        rw = self.calendar.choose_week(lo, hi, target)
        self.calendar.register(rw)
        proj.release_week = rw
        proj.stage = Stage.READY
        proj.stage_end_week = self.last_week + 1 if rw > self.last_week else rw

    def _release(self, proj: Project, week: int) -> None:
        owner = self.studios_by_name[proj.owner or proj.studio]
        y = self.year(week)
        feats = self.pool.team_features(proj.team)
        mu = self.box.expected_ln_gross(proj.budget, feats, proj.genres, proj.mpaa_rating, y, self.woy(week))
        q_mu = self.box.expected_quality(feats, proj.genres, proj.mpaa_rating, y)
        dilution = self.calendar.dilution_factor(week) if self.p.sensitivity.competition_dilution else 1.0
        out = self.box.realize(mu, q_mu, self._q_ref(week), self.rng, dilution)
        inc_anc = self.config.include_ancillary_channels
        proj.expected_ln_gross = mu
        proj.total_gross = out.total_gross
        proj.quality = out.quality
        proj.weekly_gross = out.weekly_gross
        proj.opening_weekend = out.opening_weekend
        proj.release_year = y
        proj.revenue_share = self.box.revenue_share(y, include_ancillary=inc_anc)
        proj.pa_cost = self.box.pa_cost(proj.budget, y)
        owner.pay(proj.pa_cost)
        if inc_anc:
            vid_sh, tv_sh = self.box.ancillary_shares(y)
            self.pending_payouts[week + self.p.economics.video_lag_weeks].append((owner, out.total_gross * vid_sh))
            self.pending_payouts[week + self.p.economics.pay_tv_lag_weeks].append((owner, out.total_gross * tv_sh))
        proj.stage = Stage.IN_RELEASE
        proj.stage_end_week = week + len(out.weekly_gross)
        self.recent_quality.append((week, out.quality))
        self.pool.record_release(proj.team, y, out.quality, proj.genres)
        self.released.append(proj)
        self.showing.append(proj)

    def _advance(self, proj: Project, week: int) -> None:
        while proj.stage_end_week <= week and proj.stage not in (Stage.DONE, Stage.CANCELLED):
            if proj.stage == Stage.PRE_PRODUCTION:
                proj.stage = next_stage(proj.stage)
                proj.stage_end_week += proj.stage_weeks[Stage.PRODUCTION]
            elif proj.stage == Stage.PRODUCTION:
                proj.stage = next_stage(proj.stage)
                proj.stage_end_week += proj.stage_weeks[Stage.POST_PRODUCTION]
            elif proj.stage == Stage.POST_PRODUCTION:
                self._to_ready(proj, proj.stage_end_week)
            elif proj.stage == Stage.READY:
                if proj.release_week is None:
                    return
                self._release(proj, proj.release_week)
            elif proj.stage == Stage.IN_RELEASE:
                proj.stage = next_stage(proj.stage)

    def _bankrupt(self, studio: Studio, week: int) -> None:
        studio.alive = False
        studio.bankrupt_week = week
        for proj in studio.projects:
            if proj.stage in (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION, Stage.READY):
                proj.stage = Stage.CANCELLED
                if proj.release_week is not None:
                    self.calendar.starts[proj.release_week] -= 1
                if self.p.structural.talent_returns_to_pool_on_bankruptcy:
                    self.pool.free(proj.team.all_entries(), week + 1)

    def _finalize_pending_payouts(self) -> None:
        """Зачисляет контрактную дебиторскую задолженность вторичных окон от вышедших фильмов
        действующим на конец горизонта студиям (FASB Statement No. 53)."""
        for payout_week in sorted(self.pending_payouts):
            for owner, amount in self.pending_payouts[payout_week]:
                if not owner.bankrupt:
                    owner.receive(amount)
        self.pending_payouts.clear()

    def _close_year(self, year: int) -> None:
        """Топ-100 релизов года: ln доли в сумме сборов топ-100 пополняет кассовую историю команды."""
        films = [f for f in self.released if f.release_year == year]
        if films:
            films.sort(key=lambda f: f.total_gross, reverse=True)
            k_top = max(1, int(round(self._top_n() * self.active_market_share)))
            top = films[:k_top]
            industry_total = sum(f.total_gross for f in top) / self.active_market_share
            for f in top:
                self.pool.record_top100(f.team.all_entries(), year, float(np.log(f.total_gross / industry_total)))
        self.pool.advance_to_year(year + 1)

    def _top_n(self) -> int:
        """Размер совокупности сравнения: число фильмов года в витрине The Numbers (топ-100)."""
        return self.p.top_n_per_year

    # --- основной цикл ------------------------------------------------------------------------------
    def run(self) -> SimulationResult:
        q_i = 0
        for week in range(self.start_week, self.last_week + 1):
            if self.woy(week) == 1 and week > self.start_week:
                self._close_year(self.year(week) - 1)
            while q_i < len(self.indep_queue) and self.indep_queue[q_i][0] <= week:
                arrival, proj, durations = self.indep_queue[q_i]
                ok, info = self._evaluate(self.indep, proj, durations, week)
                if ok:
                    rs_ind = max(0.0, float(self.p.calibrated.rs_mean + self.p.calibrated.rs_sd * self.rng.standard_normal()))
                    self._greenlight(self.indep, proj, durations, week, rs_ind)
                    q_i += 1
                else:
                    # нет свободного режиссера: независимый проект ждет следующей недели
                    self.indep_queue[q_i] = (week + 1, proj, durations)
                    break
            order = self.rng.permutation(len(self.studios))
            for i in order:
                s = self.studios[i]
                if s.alive:
                    self._consider_scripts(s, week)
            for proj in self.active:
                self._advance(proj, week)
            self.active = [pr for pr in self.active if pr.stage not in (Stage.DONE, Stage.CANCELLED)]
            still = []
            for proj in self.showing:
                k = week - proj.release_week
                if k >= len(proj.weekly_gross) or proj.stage == Stage.CANCELLED:
                    continue
                still.append(proj)
                if k < 0:
                    continue
                g = float(proj.weekly_gross[k])
                self.weekly_rows.append((week, proj.distributor, g))
                owner = self.studios_by_name[proj.owner or proj.studio]
                if owner.alive:
                    owner.receive(g * self.box.theatrical_share(proj.release_year))
            self.showing = still
            for owner, amount in self.pending_payouts.pop(week, ()):
                if not owner.bankrupt:
                    owner.receive(amount)
            for s in self.studios:
                if s.alive and s.capital < 0.0:
                    self._bankrupt(s, week)
        self._finalize_pending_payouts()
        self.pool.flush_all()
        return self._result()

    def _result(self) -> SimulationResult:
        rows = []
        for f in self.released:
            rows.append({
                "project_id": f.project_id, "studio": f.studio, "distributor": f.distributor,
                "is_independent": f.is_independent, "genres": "|".join(f.genres), "tropes": "|".join(f.tropes),
                "mpaa_rating": f.mpaa_rating, "budget": f.budget, "crew_scale": f.crew_scale,
                "greenlight_week": f.greenlight_week, "release_week": f.release_week,
                "release_year": f.release_year, "release_woy": self.woy(f.release_week), "total_gross": f.total_gross,
                "week1_gross": float(f.weekly_gross[0]), "opening_weekend": f.opening_weekend, "legs": f.legs,
                "run_weeks": len(f.weekly_gross), "peak_week": int(np.argmax(f.weekly_gross)) + 1, "quality": f.quality, "expected_ln_gross": f.expected_ln_gross,
                "pa_cost": f.pa_cost, "revenue": f.total_gross * f.revenue_share,
                "n_writers": len(f.team.writers), "n_cast": len(f.team.cast),
            })
        films = pd.DataFrame(rows)
        wk = pd.DataFrame(self.weekly_rows, columns=["week", "distributor", "gross"])
        if len(wk):
            wk["year"] = self.base_year + wk["week"] // self.W
            wk["woy"] = wk["week"] % self.W + 1
        usd_per_musd = self.p.economics.usd_per_musd
        st = pd.DataFrame([{
            "studio": s.name,
            "is_independent": s.is_independent,
            "budget_median_musd": s.profile.budget_median / usd_per_musd,
            "genre_hhi": s.profile.genre_hhi,
            "scale": s.scale,
            "rs": s.rs,
            "alive": s.alive,
            "bankrupt_week": s.bankrupt_week,
            "capital_end": s.capital,
            "n_greenlit": s.n_greenlit,
            "scripts_seen": s.scripts_seen,
            "revenue_total": s.revenue_total,
            "cost_total": s.cost_total,
        } for s in self.studios])
        return SimulationResult(self.p, self.config, films, wk, st, self.pool, pd.DataFrame(self.script_rows))


def run_simulation(config: SimulationConfig, params: ModelParams | None = None, template: PoolTemplate | None = None) -> SimulationResult:
    return Simulation(config, params, template).run()
