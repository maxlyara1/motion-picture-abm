"""Тесты ключевых механизмов агентной модели киностудий."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from media_abm.entities import PIPELINE, Role, Stage, next_stage
from media_abm.params import (
    MissingParameterError,
    Source,
    Sources,
    YearSeries,
    build_model_params,
    cached_sources,
)
from media_abm.simulation import Simulation, SimulationConfig, run_simulation
from media_abm.studio import hire_team, stage_durations
from media_abm.talent_pool import ROLE_ORDER, TalentPool, build_template


@pytest.fixture(scope="module")
def sources() -> Sources:
    return cached_sources()


@pytest.fixture(scope="module")
def calibrated(sources: Sources) -> dict[str, float]:
    cal_raw = sources.assume.get("calibrated")
    return {name: float(cfg["value"]) for name, cfg in cal_raw.items()}


@pytest.fixture(scope="module")
def base_params(sources: Sources, calibrated: dict[str, float]):
    return build_model_params("1982-1989", sources, calibrated_override=calibrated)


@pytest.fixture(scope="module")
def template(base_params):
    return build_template(base_params)


def _clone_sources_without(sources: Sources, target: str, path: tuple[str, ...]) -> Sources:
    calib_data = copy.deepcopy(sources.calib.data)
    lit_data = copy.deepcopy(sources.lit.data)
    assume_data = copy.deepcopy(sources.assume.data)
    mapping = {"calib": calib_data, "lit": lit_data, "assume": assume_data}
    node = mapping[target]
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return Sources(
        Source(calib_data, sources.calib.name),
        Source(lit_data, sources.lit.name),
        Source(assume_data, sources.assume.name),
    )


# --- a) MissingParameterError и YearSeries -----------------------------------------


@pytest.mark.parametrize(
    ("target", "key_path"),
    [
        ("calib", ("run_dynamics", "seasonality", "market_size_index_by_week_of_year")),
        ("calib", ("market_structure", "majors_definition")),
        ("lit", ("exhibition_terms", "min_run_weeks")),
        ("lit", ("rental_share_us_mpaa_pct", "values")),
        ("lit", ("production_timeline", "shoot_weeks_rule")),
        ("lit", ("ancillary_windows", "video_lag_weeks")),
        ("lit", ("ancillary_windows", "pay_tv_lag_weeks")),
        ("assume", ("structural", "talent_returns_to_pool_on_bankruptcy")),
        ("assume", ("structural", "decay_gamma_min_year")),
        ("assume", ("structural",)),
    ],
)
def test_missing_parameter_error_on_json_key_deletion(
    sources: Sources,
    target: str,
    key_path: tuple[str, ...],
) -> None:
    broken = _clone_sources_without(sources, target, key_path)
    with pytest.raises(MissingParameterError):
        build_model_params("1982-1989", sources=broken)


def test_source_direct_missing_keys_raise() -> None:
    src = Source({"nested": {"leaf": 42}}, "test.json")
    assert src.get("nested", "leaf") == 42
    with pytest.raises(MissingParameterError):
        src.get("nested", "missing")
    with pytest.raises(MissingParameterError):
        src.get("nested", "leaf", "deeper")
    with pytest.raises(MissingParameterError):
        src.value("nested")


def test_year_series_interpolation_and_no_extrapolation(base_params) -> None:
    series = YearSeries("synthetic", np.array([1980, 1990]), np.array([10.0, 20.0]))
    assert series.at(1980) == pytest.approx(10.0)
    assert series.at(1985) == pytest.approx(15.0)
    assert series.at(1990) == pytest.approx(20.0)
    with pytest.raises(MissingParameterError):
        series.at(1979)
    with pytest.raises(MissingParameterError):
        series.at(1991)

    econ = base_params.economics
    for attr in ("pa_ratio", "negative_cost_musd", "total_cost_musd", "member_releases"):
        ys = getattr(econ, attr)
        assert math.isfinite(ys.at(1980))
        assert math.isfinite(ys.at(2005))
        with pytest.raises(MissingParameterError):
            ys.at(1979)
        with pytest.raises(MissingParameterError):
            ys.at(2006)

    assert math.isfinite(econ.rental_share.at(1980))
    assert math.isfinite(econ.rental_share.at(2008))
    with pytest.raises(MissingParameterError):
        econ.rental_share.at(1979)
    with pytest.raises(MissingParameterError):
        econ.rental_share.at(2009)

    assert math.isfinite(econ.window_multiplier.at(1948))
    assert math.isfinite(econ.window_multiplier.at(2007))
    with pytest.raises(MissingParameterError):
        econ.window_multiplier.at(1947)
    with pytest.raises(MissingParameterError):
        econ.window_multiplier.at(2008)


# --- b) Жизненный цикл Project, PIPELINE, window_multiplier и stage_duration_scale ---


def test_pipeline_and_next_stage_sequence() -> None:
    expected = [
        Stage.SCRIPT,
        Stage.PRE_PRODUCTION,
        Stage.PRODUCTION,
        Stage.POST_PRODUCTION,
        Stage.READY,
        Stage.IN_RELEASE,
        Stage.DONE,
    ]
    assert PIPELINE == expected

    visited = [Stage.SCRIPT]
    cur = Stage.SCRIPT
    while cur != Stage.DONE:
        cur = next_stage(cur)
        visited.append(cur)
    assert visited == expected

    with pytest.raises(ValueError):
        next_stage(Stage.DONE)
    with pytest.raises(ValueError):
        next_stage(Stage.CANCELLED)


def test_completed_releases_and_vogel_window_multiplier(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    econ = base_params.economics
    for year in range(base_params.epoch.start_year, base_params.epoch.end_year + 1):
        mult = econ.window_multiplier.at(year)
        rental = econ.rental_share.at(year)
        share = econ.revenue_share(year)
        assert mult > 1.0
        assert share == pytest.approx(rental * mult)
        assert share > rental

    cfg = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        seed=42,
        calibrated=calibrated,
    )
    sim = Simulation(cfg, params=base_params, template=template)
    res = sim.run()

    done_projects = [pr for pr in sim.released if pr.stage == Stage.DONE]
    assert len(done_projects) > 0

    for pr in done_projects:
        assert pr.total_gross > 0.0
        assert pr.opening_weekend > 0.0
        assert pr.weekly_gross is not None and len(pr.weekly_gross) >= base_params.decay.min_run_weeks
        assert pr.opening_weekend <= float(pr.weekly_gross[0]) + 1e-9
        assert pr.legs > 0.0
        assert pr.release_year is not None
        expected_share = econ.revenue_share(pr.release_year)
        assert pr.revenue_share == pytest.approx(expected_share)
        assert pr.revenue_share > econ.rental_share.at(pr.release_year)

    assert (res.films["total_gross"] > 0.0).all()
    assert (res.films["opening_weekend"] > 0.0).all()


def test_stage_duration_scale_increases_stage_lengths(
    sources: Sources,
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    doubled_params = build_model_params(
        "1982-1989",
        sources,
        calibrated_override=calibrated,
        sensitivity_override={"stage_duration_scale": 2.0},
    )

    budget = 15_000_000.0
    d1 = stage_durations(base_params, budget, np.random.default_rng(123))
    d2 = stage_durations(doubled_params, budget, np.random.default_rng(123))
    for stage in (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION):
        assert d2[stage] > d1[stage], f"Длительность стадии {stage} не выросла при scale=2.0"
        assert d2[stage] >= d1[stage] * 2 - 1

    # Для 1982-1989 проверяем рост длительностей в полной симуляции по сетке sensitivity (1.25 > 1.0).
    scaled_sim_params = build_model_params(
        "1982-1989",
        sources,
        calibrated_override=calibrated,
        sensitivity_override={"stage_duration_scale": 1.25},
    )
    cfg1 = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        seed=42,
        calibrated=calibrated,
    )
    cfg2 = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        seed=42,
        calibrated=calibrated,
        sensitivity={"stage_duration_scale": 1.25},
    )
    sim1 = Simulation(cfg1, params=base_params, template=template)
    sim2 = Simulation(cfg2, params=scaled_sim_params, template=template)
    sim1.run()
    sim2.run()

    mean_dur1 = float(np.mean([sum(pr.stage_weeks.values()) for pr in sim1.studios[0].projects]))
    mean_dur2 = float(np.mean([sum(pr.stage_weeks.values()) for pr in sim2.studios[0].projects]))
    assert mean_dur2 > mean_dur1
    for stage in (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION):
        stage_mean1 = float(np.mean([pr.stage_weeks[stage] for pr in sim1.studios[0].projects]))
        stage_mean2 = float(np.mean([pr.stage_weeks[stage] for pr in sim2.studios[0].projects]))
        assert stage_mean2 > stage_mean1


# --- c) Неделимая занятость таланта по nconst ---------------------------------------


def test_talent_pool_indivisible_occupancy_by_nconst(base_params, template) -> None:
    entries_by_person: dict[int, dict[Role, int]] = {}
    for entry_idx, person_idx in enumerate(template.person):
        role = ROLE_ORDER[int(template.role[entry_idx])]
        entries_by_person.setdefault(int(person_idx), {})[role] = entry_idx

    multi = [(p, roles) for p, roles in entries_by_person.items() if Role.DIRECTOR in roles and Role.WRITER in roles]
    assert len(multi) > 0, "В пуле не найдено ни одного человека одновременно с ролями режиссера и сценариста"
    person_idx, role_map = multi[0]
    e_dir = role_map[Role.DIRECTOR]
    e_wri = role_map[Role.WRITER]
    assert template.nconst[e_dir] == template.nconst[e_wri]

    pool = TalentPool(template, base_params, start_week=0)

    # Блокируем всех остальных режиссеров и сценаристов до недели 20, чтобы выбор проверялся строго на целевом nconst.
    other_entries = [
        idx
        for idx, role_i in enumerate(pool.role)
        if int(pool.person[idx]) != person_idx and ROLE_ORDER[int(role_i)] in (Role.DIRECTOR, Role.WRITER)
    ]
    pool.occupy(other_entries, until_week=20)

    pool.occupy([e_dir], until_week=10)
    assert pool.busy_until[person_idx] == 10
    assert not pool.is_available(e_dir, 10)
    assert not pool.is_available(e_wri, 10)

    rng = np.random.default_rng(7)
    assert pool.select(Role.DIRECTOR, 1, 10, ("Drama",), rng) == []
    assert pool.select(Role.WRITER, 1, 10, ("Drama",), rng) == []
    assert hire_team(pool, ("Drama",), 10, rng) is None

    # На неделе 11 (> until_week=10) человек снова доступен во всех своих ролях.
    assert pool.is_available(e_dir, 11)
    assert pool.is_available(e_wri, 11)
    assert pool.select(Role.WRITER, 1, 11, ("Drama",), rng) == [e_wri]

    # Повторное занятие и досрочное освобождение через free().
    pool.occupy([e_dir], until_week=15)
    assert not pool.is_available(e_wri, 12)
    pool.free([e_dir], week=12)
    assert pool.is_available(e_dir, 12)
    assert pool.is_available(e_wri, 12)
    assert pool.select(Role.WRITER, 1, 12, ("Drama",), rng) == [e_wri]


def test_simulation_prevents_overlapping_nconst_schedules(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    cfg = SimulationConfig(epoch="1982-1989", seed=42, calibrated=calibrated)
    sim = Simulation(cfg, params=base_params, template=template)
    sim.run()

    all_projects = [pr for st in sim.studios for pr in st.projects]
    if sim.indep is not None:
        all_projects.extend(sim.indep.projects)

    busy_cfg = base_params.structural.busy_through_stage
    intervals_by_nconst: dict[str, list[tuple[int, int, int, str]]] = {}

    for pr in all_projects:
        if pr.stage == Stage.CANCELLED:
            continue
        assert pr.greenlight_week is not None and pr.team is not None
        g = pr.greenlight_week
        pre_end = g + pr.stage_weeks[Stage.PRE_PRODUCTION]
        prod_end = pre_end + pr.stage_weeks[Stage.PRODUCTION]
        post_end = prod_end + pr.stage_weeks[Stage.POST_PRODUCTION]
        ends = {
            Stage.PRE_PRODUCTION.value: pre_end,
            Stage.PRODUCTION.value: prod_end,
            Stage.POST_PRODUCTION.value: post_end,
        }
        seen_in_project: set[str] = set()
        for role, entries in pr.team.by_role().items():
            until_week = ends[busy_cfg[role.value]]
            for entry_idx in entries:
                nc = template.nconst[entry_idx]
                assert nc not in seen_in_project, f"Человек {nc} назначен в два слота одного проекта {pr.project_id}"
                seen_in_project.add(nc)
                intervals_by_nconst.setdefault(nc, []).append((g, until_week, pr.project_id, role.value))

    for nc, intervals in intervals_by_nconst.items():
        intervals.sort()
        for (g1, u1, p1, r1), (g2, u2, p2, r2) in zip(intervals, intervals[1:]):
            assert g2 > u1, (
                f"Пересечение занятости {nc}: проект {p1} ({r1}, {g1}..{u1}) и проект {p2} ({r2}, {g2}..{u2})"
            )


# --- d) Механика банкротства -------------------------------------------------------


def test_bankruptcy_cancels_active_projects_frees_talents_and_keeps_metrics_finite(
    sources: Sources,
    template,
    calibrated: dict[str, float],
) -> None:
    low_cap_params = build_model_params(
        "1982-1989",
        sources,
        calibrated_override=calibrated,
        sensitivity_override={"initial_capital_years": 0.15},
    )
    cfg = SimulationConfig(
        epoch="1982-1989",
        seed=6,
        calibrated=calibrated,
        sensitivity={"initial_capital_years": 0.15},
    )
    sim = Simulation(cfg, params=low_cap_params, template=template)

    cancellable = (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION, Stage.READY)
    bankrupt_events: list[dict[str, object]] = []
    orig_bankrupt = sim._bankrupt

    def spy_bankrupt(studio, week: int) -> None:
        to_cancel = [pr for pr in studio.projects if pr.stage in cancellable]
        team_entries = [e for pr in to_cancel for e in pr.team.all_entries()]
        busy_before = {e: int(sim.pool.busy_until[sim.pool.person[e]]) for e in team_entries}

        orig_bankrupt(studio, week)

        assert studio.alive is False
        assert studio.bankrupt_week == week
        assert all(pr.stage == Stage.CANCELLED for pr in to_cancel)
        assert all(sim.pool.is_available(e, week + 1) for e in team_entries)
        bankrupt_events.append(
            {
                "studio": studio.name,
                "week": week,
                "cancelled": len(to_cancel),
                "had_future_occupancy": sum(1 for v in busy_before.values() if v > week),
            }
        )

    sim._bankrupt = spy_bankrupt  # type: ignore[method-assign]
    res = sim.run()

    assert len(bankrupt_events) >= 1
    assert any(ev["cancelled"] > 0 and ev["had_future_occupancy"] > 0 for ev in bankrupt_events)

    dead_rows = res.studios[~res.studios["alive"]]
    assert len(dead_rows) >= 1
    assert dead_rows["bankrupt_week"].notna().all()

    for studio in sim.studios:
        if not studio.alive:
            assert studio.bankrupt_week is not None
            assert any(pr.stage == Stage.CANCELLED for pr in studio.projects)
            assert not any(pr.stage in cancellable for pr in studio.projects)

    assert len(dead_rows) >= 1
    assert (res.studios["alive"] == False).sum() >= 1
    assert math.isfinite(float(res.studios["capital_end"].iloc[0]))


def test_bankruptcy_without_talent_return_keeps_talents_occupied(
    sources: Sources,
    template,
    calibrated: dict[str, float],
) -> None:
    assume_data = copy.deepcopy(sources.assume.data)
    assume_data["structural"]["talent_returns_to_pool_on_bankruptcy"]["value"] = False
    mod_sources = Sources(sources.calib, sources.lit, Source(assume_data, sources.assume.name))
    cal_low = dict(calibrated, launch_threshold=0.50)
    params = build_model_params("1982-1989", mod_sources, calibrated_override=cal_low)

    cfg = SimulationConfig(epoch="1982-1989", studios=["Warner"], include_independents=False, seed=42, calibrated=cal_low)
    sim = Simulation(cfg, params=params, template=template)
    studio = sim.studios[0]
    week = 10
    budget = 12_000_000.0
    durations = stage_durations(params, budget, sim.rng)
    proj = sim._new_project(studio, budget, week, week + sum(durations.values()))
    ok, _ = sim._evaluate(studio, proj, durations, week)
    assert ok
    sim._greenlight(studio, proj, durations, week, studio.rs)

    entries = proj.team.all_entries()
    assert not any(sim.pool.is_available(e, week + 1) for e in entries)

    sim._bankrupt(studio, week)
    assert studio.alive is False
    assert proj.stage == Stage.CANCELLED
    assert not any(sim.pool.is_available(e, week + 1) for e in entries)


# --- e) Детерминизм seed -------------------------------------------------------------


def test_seed_determinism_bitwise_identical(template) -> None:
    cfg = SimulationConfig(epoch="1982-1989", seed=42)
    res1 = run_simulation(cfg, template=template)
    res2 = run_simulation(cfg, template=template)

    assert not res1.films.empty
    pd.testing.assert_frame_equal(res1.films, res2.films, check_exact=True)
    pd.testing.assert_frame_equal(res1.weekly_market, res2.weekly_market, check_exact=True)
    pd.testing.assert_frame_equal(res1.studios, res2.studios, check_exact=True)
    pd.testing.assert_frame_equal(res1.scripts, res2.scripts, check_exact=True)


# --- f) Режимы MVP (1 студия) и полный рынок (7 мейджоров + non_majors) ---------------


def test_mvp_single_studio_mode_calibrated(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    cfg = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        seed=20261201,
        calibrated=calibrated,
    )
    sim = Simulation(cfg, params=base_params, template=template)
    res = sim.run()

    assert list(res.studios["studio"]) == ["Warner"]
    assert "strategy" not in res.studios.columns
    assert "budget_median_musd" in res.studios.columns
    assert "genre_hhi" in res.studios.columns
    assert not res.films.empty
    assert (res.films["studio"] == "Warner").all()
    assert (~res.films["is_independent"]).all()

    assert 0.0 < sim.active_market_share < 1.0
    assert int(sim.pool.active_entry.sum()) < len(sim.pool.t.nconst)

    st_row = res.studios.iloc[0]
    greenlight_rate = float(st_row["n_greenlit"] / st_row["scripts_seen"])
    assert 0.70 <= greenlight_rate <= 0.88, f"Селективность MVP вне коридора 70%..88%: {greenlight_rate:.4f}"
    assert float(st_row["rs"]) >= 0.0

    assert (res.studios["alive"] == True).all()
    assert (res.studios["capital_end"] > 0).all()
    assert (res.films["total_gross"] > 0).all()


def test_market_seven_majors_and_independents_calibrated(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    cfg = SimulationConfig(
        epoch="1982-1989",
        studios=None,
        include_independents=True,
        seed=42,
        calibrated=calibrated,
    )
    sim = Simulation(cfg, params=base_params, template=template)
    res = sim.run()

    assert sim.active_market_share == pytest.approx(1.0)
    assert int(sim.pool.active_entry.sum()) == len(sim.pool.t.nconst)
    assert len(res.studios) == 7
    assert list(res.studios["studio"]) == base_params.majors
    assert "strategy" not in res.studios.columns
    assert (res.studios["budget_median_musd"] > 0.0).all()
    assert (res.studios["genre_hhi"] > 0.0).all()
    assert res.films["is_independent"].any()
    assert (~res.films["is_independent"]).any()
    assert (res.films.loc[res.films["is_independent"], "studio"] == "non_majors").all()

    assert (res.studios["alive"] == True).all()
    assert (res.studios["capital_end"] > 0).all()
    assert (res.films["total_gross"] > 0).all()


# --- g) Усечение rs >= 0, предел run_weeks <= 52, вторичные окна (+26/+52) и симплекс ---


def test_rs_nonnegative_across_majors_and_independents(
    sources: Sources,
    template,
    calibrated: dict[str, float],
) -> None:
    high_disp = dict(calibrated, rs_mean=0.02, rs_sd=0.35)
    params = build_model_params("1982-1989", sources, calibrated_override=high_disp)
    sim = Simulation(SimulationConfig(epoch="1982-1989", seed=7, calibrated=high_disp), params=params, template=template)
    res = sim.run()

    assert all(st.rs >= 0.0 for st in sim.studios)
    assert (res.studios["rs"] >= 0.0).all()
    assert len(sim.released) > 100
    assert all(pr.rs >= 0.0 for pr in sim.active + sim.released)


def test_run_weeks_capped_at_52_and_exponential_pre2002(
    sources: Sources,
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    assert base_params.decay.gamma_b == 0.0
    assert base_params.decay.max_run_weeks == 52

    late_params = build_model_params("2006-2019", sources, calibrated_override=calibrated)
    assert late_params.decay.gamma_b != 0.0
    assert late_params.decay.max_run_weeks == 52

    res = run_simulation(SimulationConfig(epoch="1982-1989", seed=20261201, calibrated=calibrated), params=base_params, template=template)
    films_ep = res.films[res.films["release_year"].between(1982, 1989)]
    assert (films_ep["run_weeks"] >= base_params.decay.min_run_weeks).all()
    assert (films_ep["run_weeks"] <= 52).all()
    assert 15.0 <= float(films_ep["run_weeks"].mean()) <= 25.0


def test_ancillary_windows_delayed_payouts_and_theatrical_only_flag(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    econ = base_params.economics
    assert econ.video_lag_weeks == 26
    assert econ.pay_tv_lag_weeks == 52
    for year in range(base_params.epoch.start_year, base_params.epoch.end_year + 1):
        th = econ.theatrical_share(year)
        vid = econ.video_share(year)
        tv = econ.tv_share(year)
        tot = econ.revenue_share(year, include_ancillary=True)
        assert th == pytest.approx(econ.rental_share.at(year))
        assert vid > 0.0 and tv > 0.0
        assert th + vid + tv == pytest.approx(tot)
        assert econ.revenue_share(year, include_ancillary=False) == pytest.approx(th)

    # Проверяем точный тайминг +26 и +52 недели на одиночном контролируемом релизе.
    cfg_anc = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        include_ancillary_channels=True,
        seed=11,
        calibrated=calibrated,
    )
    sim_anc = Simulation(cfg_anc, params=base_params, template=template)
    studio = sim_anc.studios[0]
    studio.revenue_total = 0.0
    studio.cost_total = 0.0

    rel_week = 10
    durations = stage_durations(base_params, 15_000_000.0, sim_anc.rng, year=1982)
    proj = sim_anc._new_project(studio, 15_000_000.0, 0, rel_week)
    ok_anc, info_anc = sim_anc._evaluate(studio, proj, durations, 0)
    assert proj.team is not None
    proj.stage_weeks = dict(durations)
    proj.rs = studio.rs
    studio.register_greenlight(proj)
    sim_anc._release(proj, rel_week)

    # В момент премьеры вторичные окна НЕ зачислены в revenue_total, а стоят в расписании +26 и +52 недели.
    assert studio.revenue_total == 0.0
    y_rel = sim_anc.year(rel_week)
    vid_expected = proj.total_gross * econ.video_share(y_rel)
    tv_expected = proj.total_gross * econ.tv_share(y_rel)
    assert sim_anc.pending_payouts[rel_week + 26] == [(studio, pytest.approx(vid_expected))]
    assert sim_anc.pending_payouts[rel_week + 52] == [(studio, pytest.approx(tv_expected))]

    # Суммарно прокатные поступления + два транша дают в точности total_gross * revenue_share(y_rel).
    theatrical_sum = float(np.sum(proj.weekly_gross)) * econ.theatrical_share(y_rel)
    for w in range(rel_week, rel_week + 60):
        for owner, amount in sim_anc.pending_payouts.pop(w, ()):
            if not owner.bankrupt:
                owner.receive(amount)
    assert studio.revenue_total == pytest.approx(vid_expected + tv_expected)
    assert theatrical_sum + studio.revenue_total == pytest.approx(proj.total_gross * econ.revenue_share(y_rel, include_ancillary=True))

    # Если студия обанкротилась до прихода транша, транш не начисляется ни на неделе выплаты, ни при финализации.
    sim_anc.pending_payouts[200].append((studio, 1_000_000.0))
    studio.alive = False
    rev_before = studio.revenue_total
    sim_anc._finalize_pending_payouts()
    assert studio.revenue_total == rev_before

    # Режим include_ancillary_channels=False (стыковка с внешним модулем VHS/DVD): только кинотеатральная доля.
    cfg_no_anc = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        include_ancillary_channels=False,
        seed=11,
        calibrated=calibrated,
    )
    sim_no_anc = Simulation(cfg_no_anc, params=base_params, template=template)
    studio_no_anc = sim_no_anc.studios[0]
    durations_no = stage_durations(base_params, 15_000_000.0, sim_no_anc.rng, year=1982)
    proj_no = sim_no_anc._new_project(studio_no_anc, 15_000_000.0, 0, rel_week)
    _, info_no_anc = sim_no_anc._evaluate(studio_no_anc, proj_no, durations_no, 0)
    assert info_no_anc["expected_revenue"] < info_anc["expected_revenue"]
    assert info_no_anc["ratio"] < info_anc["ratio"]

    cfg_no_anc_run = SimulationConfig(
        epoch="1982-1989",
        studios=["Warner"],
        include_independents=False,
        include_ancillary_channels=False,
        seed=11,
        calibrated=dict(calibrated, launch_threshold=0.50),
    )
    params_no_anc_run = build_model_params(
        "1982-1989",
        cached_sources(),
        calibrated_override=dict(calibrated, launch_threshold=0.50),
    )
    sim_full_no_anc = Simulation(cfg_no_anc_run, params=params_no_anc_run, template=template)
    res_no_anc = sim_full_no_anc.run()
    assert len(sim_full_no_anc.released) > 0
    assert len(sim_full_no_anc.pending_payouts) == 0
    for pr in sim_full_no_anc.released:
        assert pr.revenue_share == pytest.approx(econ.theatrical_share(pr.release_year))
    assert (res_no_anc.films["revenue"] > 0.0).all()





# --- h) Статистические примитивы и границы окна PG-13 -------------------------------


def test_stats_primitives() -> None:
    from media_abm.stats import gini, ols_fit, powerlaw_alpha, top_share, truncated_normal_mle

    # gini: одинаковые значения -> 0
    assert gini([10.0, 10.0, 10.0, 10.0]) == pytest.approx(0.0)
    # gini: положительный
    assert 0.0 < gini([1.0, 2.0, 5.0, 20.0]) < 1.0

    # top_share
    vals = [10.0] * 10
    assert top_share(vals, 0.1) == pytest.approx(0.1)
    assert top_share(vals, 0.2) == pytest.approx(0.2)

    # ols_fit
    rng = np.random.default_rng(42)
    x = np.column_stack([np.ones(100), rng.standard_normal(100)])
    beta_true = np.array([2.0, 0.5])
    y = x @ beta_true + rng.standard_normal(100) * 0.1
    ols = ols_fit(y, x, compute_se=True)
    assert ols.beta == pytest.approx(beta_true, abs=0.05)
    assert ols.sigma == pytest.approx(0.1, abs=0.05)

    # truncated_normal_mle
    trunc = np.full(100, 1.5)
    mask = y >= trunc
    res = truncated_normal_mle(y[mask], x[mask], trunc[mask])
    assert res.beta[1] == pytest.approx(0.5, abs=0.15)


def test_pg13_regime_switch_around_cutoff(base_params, template, calibrated: dict[str, float]) -> None:
    """Проверка переключения режима рейтинга PG-13 на дате введения (июль 1984)."""
    cfg = SimulationConfig(epoch="1982-1989", seed=42, calibrated=calibrated)
    sim = Simulation(cfg, params=base_params, template=template)
    res = sim.run()

    y0, w0 = base_params.pg13_intro
    cut = y0 + (w0 - 1) / base_params.season.weeks_per_year
    top = res.films[res.films["release_year"].between(1982, 1989)]
    t = top["release_year"] + (top["release_woy"] - 1) / base_params.season.weeks_per_year

    pre = top[t < cut]
    post = top[t >= cut]
    assert len(pre) > 0 and len(post) > 0
    assert (pre["mpaa_rating"] != "PG-13").all()
    pg13_share = float((post["mpaa_rating"] == "PG-13").mean())
    assert 0.0 < pg13_share < 1.0


def test_project_tropes_and_crew_scale_coupled_without_rng_drift(
    base_params,
    template,
    calibrated: dict[str, float],
) -> None:
    cfg = SimulationConfig(epoch="1982-1989", studios=["Warner"], include_independents=False, seed=42, calibrated=calibrated)
    sim = Simulation(cfg, params=base_params, template=template)
    res = sim.run()
    films = res.films
    assert not films.empty
    assert "tropes" in films.columns
    assert "crew_scale" in films.columns

    # Все фильмы имеют непустой список тропов из словаря шаблона и положительный индекс масштаба съемочной группы
    known_tropes = set(template.global_trope_weights.keys())
    assert known_tropes
    non_empty = films["tropes"].astype(str).str.len() > 0
    assert bool(non_empty.all())
    for raw_tropes in films["tropes"].head(20):
        tokens = str(raw_tropes).split("|")
        assert len(tokens) >= 1
        assert all(tok in known_tropes for tok in tokens)
    assert bool((films["crew_scale"] > 0).all())

    # Прямая проверка формулы crew_scale = budget / b_ref(y_rel) в _evaluate
    studio = sim.studios[0]
    test_budget = 15_000_000.0
    durations = stage_durations(base_params, test_budget, sim.rng)
    proj = sim._new_project(studio, test_budget, 20, 20 + sum(durations.values()))
    ok, _ = sim._evaluate(studio, proj, durations, 20)
    assert ok
    from media_abm.studio import release_window_offsets
    first, _ = release_window_offsets(base_params)
    y_rel = sim.year(min(max(sim.first_week, 20 + sum(durations.values()) + first), sim.last_week))
    expected_b_ref = sim._ref_budget_for_year(y_rel)
    assert math.isclose(proj.crew_scale, test_budget / expected_b_ref, rel_tol=1e-9)

    # Прямая проверка: жанр проекта и специализация команды меняют условное распределение тропов
    pool = TalentPool(template, base_params, start_week=0)
    sampled_action: list[str] = []
    sampled_comedy: list[str] = []
    for idx in range(60):
        rng_a = np.random.default_rng(1000 + idx)
        rng_c = np.random.default_rng(1000 + idx)
        sampled_action.extend(pool.sample_tropes(("Action",), None, rng_a))
        sampled_comedy.extend(pool.sample_tropes(("Comedy",), None, rng_c))
    assert set(sampled_action) != set(sampled_comedy)

    # Влияние модального жанра команды при фиксированном жанре проекта
    from media_abm.entities import Team
    action_idx = template.genre_index["action"]
    comedy_idx = template.genre_index["comedy"]
    dir_mask = (template.role == ROLE_ORDER.index(Role.DIRECTOR)) & (template.genre_films > 0)
    modal_idx = np.argmax(template.genre_w, axis=1)
    act_dirs = np.flatnonzero(dir_mask & (modal_idx == action_idx))
    com_dirs = np.flatnonzero(dir_mask & (modal_idx == comedy_idx))
    assert len(act_dirs) > 0 and len(com_dirs) > 0
    team_act = Team(director=[int(act_dirs[0])], writers=[], cast=[])
    team_com = Team(director=[int(com_dirs[0])], writers=[], cast=[])
    t_act, t_com = [], []
    for idx in range(60):
        t_act.extend(pool.sample_tropes(("Drama",), team_act, np.random.default_rng(2000 + idx)))
        t_com.extend(pool.sample_tropes(("Drama",), team_com, np.random.default_rng(2000 + idx)))
    assert set(t_act) != set(t_com)


def test_include_writers_false_skips_writer_pool(
    sources: Sources,
    template,
    calibrated: dict[str, float],
) -> None:
    assume_data = copy.deepcopy(sources.assume.data)
    assume_data["structural"]["include_writers"]["value"] = False
    mod_sources = Sources(sources.calib, sources.lit, Source(assume_data, sources.assume.name))
    params = build_model_params("1982-1989", mod_sources, calibrated_override=calibrated)
    assert params.structural.include_writers is False

    cfg = SimulationConfig(epoch="1982-1989", studios=["Warner"], include_independents=False, seed=42, calibrated=calibrated)
    sim = Simulation(cfg, params=params, template=template)
    writer_persons = np.unique(template.person[template.role == ROLE_ORDER.index(Role.WRITER)])
    other_persons = np.unique(template.person[template.role != ROLE_ORDER.index(Role.WRITER)])
    writer_only_persons = np.setdiff1d(writer_persons, other_persons)
    assert len(writer_only_persons) > 0

    res = sim.run()
    assert not res.films.empty
    for studio in sim.studios:
        for proj in studio.projects:
            assert proj.team is None or proj.team.writers == []
    # Ни один чистый сценарист из пула (не участвующий как актер/режиссер) ни разу не был занят
    assert bool((sim.pool.busy_until[writer_only_persons] == sim.start_week - 1).all())


def test_genre_weight_source_imdb_population_shifts_genre_mix(
    sources: Sources,
    calibrated: dict[str, float],
) -> None:
    assume_pop = copy.deepcopy(sources.assume.data)
    assume_pop["structural"]["genre_weight_source"]["value"] = "imdb_population"
    mod_sources = Sources(sources.calib, sources.lit, Source(assume_pop, sources.assume.name))

    params_studio = build_model_params("1999-2005", sources, calibrated_override=calibrated)
    params_pop = build_model_params("1999-2005", mod_sources, calibrated_override=calibrated)
    assert params_pop.structural.genre_weight_source == "imdb_population"
    assert "2001-2005" in params_pop.population_genre_weights
    # Ключ Sci-Fi из маркет-оценок должен быть нормализован в SciFi
    assert "SciFi" in params_pop.population_genre_weights["2001-2005"]

    tmpl_99 = build_template(params_studio)
    cfg_studio = SimulationConfig(epoch="1999-2005", seed=17, calibrated=calibrated)
    cfg_pop = SimulationConfig(epoch="1999-2005", seed=17, calibrated=calibrated)
    res_studio = run_simulation(cfg_studio, params=params_studio, template=tmpl_99)
    res_pop = run_simulation(cfg_pop, params=params_pop, template=tmpl_99)

    assert not res_pop.films.empty
    drama_studio = float(res_studio.films["genres"].str.contains("Drama").mean())
    drama_pop = float(res_pop.films["genres"].str.contains("Drama").mean())
    assert drama_pop > drama_studio


def test_schema_themes_default_light_and_render_cleanly(tmp_path: Path) -> None:
    from media_abm.schema import (
        DEFAULT_THEME,
        THEMES,
        render_methodology_schemes,
        render_producer_schema,
    )

    assert DEFAULT_THEME == "light"
    assert {"light", "dark"} <= set(THEMES)

    for theme in ("light", "dark"):
        theme_dir = tmp_path / theme
        schema_path = render_producer_schema(out_path=theme_dir / "producer_agent_schema.png", theme=theme)
        assert schema_path.is_file() and schema_path.stat().st_size > 0

        scheme_paths = render_methodology_schemes(out_dir=theme_dir / "schemes", theme=theme)
        assert len(scheme_paths) == 3
        for sp in scheme_paths:
            assert sp.is_file() and sp.stat().st_size > 0
