#!/usr/bin/env python3
"""Запуск рабочего прототипа подсистемы агентной модели производителя медиапродукта v1 (MVP и рынок 7 мейджоров)."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from media_abm.entities import Stage
from media_abm.params import (
    ModelParams,
    Sources,
    build_model_params,
    cached_sources,
)
from media_abm.schema import (
    DEFAULT_THEME,
    THEMES,
    render_methodology_schemes,
    render_producer_schema,
)
from media_abm.simulation import Simulation, SimulationConfig
from media_abm.producer.talent_pool import ROLE_ORDER, PoolTemplate, build_template, pool_coverage


def run_mvp(
    params: ModelParams,
    template: PoolTemplate,
    studio: str,
    base_seed: int,
) -> dict[str, Any]:
    cfg = SimulationConfig(
        epoch=params.epoch.label,
        studios=[studio],
        include_independents=False,
        seed=base_seed,
    )
    sim = Simulation(cfg, params, template)
    capital_start = float(sim.studios[0].capital)
    res = sim.run()
    st_row = res.studios.iloc[0]
    studio_obj = sim.studios[0]

    films = res.films
    if len(films):
        films_ep = films[films["release_year"].between(params.epoch.start_year, params.epoch.end_year)]
    else:
        films_ep = films

    talents_used = {
        r.value: int(((res.pool.role == ROLE_ORDER.index(r)) & (res.pool.films_made > 0)).sum())
        for r in ROLE_ORDER
    }
    talents_used["unique_persons"] = int(len(np.unique(res.pool.person[res.pool.films_made > 0])))

    greenlit_projects = studio_obj.projects
    n_greenlit = int(st_row["n_greenlit"])
    scripts_seen = int(st_row["scripts_seen"])

    stage_counts_greenlit = {
        st.value: sum(1 for p in greenlit_projects if p.stage == st)
        for st in Stage
    }

    released_in_epoch = len(films_ep)
    total_gross = float(films_ep["total_gross"].sum()) if len(films_ep) else 0.0
    median_legs = float(films_ep["legs"].median()) if len(films_ep) else float("nan")
    median_roi = float((films_ep["total_gross"] / films_ep["budget"]).median()) if len(films_ep) else float("nan")

    pool_cov_raw = pool_coverage(params)
    pool_cov = {
        k: (int(v) if isinstance(v, (int, np.integer)) else float(v))
        for k, v in pool_cov_raw.items()
    }

    out: dict[str, Any] = {
        "studio": studio,
        "seed": base_seed,
        "capital_start": capital_start,
        "capital_end": float(st_row["capital_end"]),
        "alive": bool(st_row["alive"]),
        "bankrupt_week": None if pd.isna(st_row["bankrupt_week"]) else int(st_row["bankrupt_week"]),
        "scripts_seen": scripts_seen,
        "n_greenlit": n_greenlit,
        "greenlight_rate": (n_greenlit / scripts_seen) if scripts_seen > 0 else 0.0,
        "stage_distribution_greenlit": stage_counts_greenlit,
        "released_in_epoch": released_in_epoch,
        "total_gross_epoch": total_gross,
        "median_legs_epoch": median_legs,
        "median_gross_to_budget_epoch": median_roi,
        "revenue_total": float(st_row["revenue_total"]),
        "cost_total": float(st_row["cost_total"]),
        "talents_used_in_releases": talents_used,
        "pool_coverage": pool_cov,
    }

    print(f"\n=== Итоги MVP ({studio}, seed={base_seed}, {params.epoch.label}) ===")
    print(f"Капитал: {capital_start:,.0f} -> {out['capital_end']:,.0f} (жив: {out['alive']})")
    print(f"Сценариев рассмотрено: {scripts_seen}, запущено: {n_greenlit} ({out['greenlight_rate']:.2%})")
    print(f"Стадии запущенных: {stage_counts_greenlit}")
    print(f"Релизов в эпохе: {released_in_epoch}, сборы суммарно: ${total_gross:,.0f}")
    print(f"Медиана legs: {median_legs:.2f}, медиана gross/budget: {median_roi:.2f}")
    print(f"Выручка / затраты: ${out['revenue_total']:,.0f} / ${out['cost_total']:,.0f}")
    print(f"Использовано талантов: {talents_used}")
    return out


def run_market(
    params: ModelParams,
    template: PoolTemplate,
    seed: int,
) -> dict[str, Any]:
    cfg = SimulationConfig(
        epoch=params.epoch.label,
        studios=None,
        include_independents=True,
        seed=seed,
    )
    sim = Simulation(cfg, params, template)
    res = sim.run()

    films_ep = res.films[res.films["release_year"].between(params.epoch.start_year, params.epoch.end_year)]
    total_releases = len(films_ep)
    total_gross = float(films_ep["total_gross"].sum()) if len(films_ep) else 0.0

    st = res.studios.copy()
    rel_counts = res.films.groupby("studio").size().to_dict() if len(res.films) else {}
    st["n_releases"] = st["studio"].map(lambda x: int(rel_counts.get(x, 0)))
    st["roi"] = np.where(st["cost_total"] > 0, st["revenue_total"] / st["cost_total"], float("nan"))

    studios_summary = []
    for name in params.majors:
        sub = st[st["studio"] == name]
        if len(sub) == 0:
            continue
        row = sub.iloc[0]
        studios_summary.append(
            {
                "studio": name,
                "budget_median_musd": float(row["budget_median_musd"]),
                "genre_hhi": float(row["genre_hhi"]),
                "scale": float(row["scale"]),
                "alive": bool(row["alive"]),
                "n_greenlit": int(row["n_greenlit"]),
                "n_releases": int(row["n_releases"]),
                "capital_end": float(row["capital_end"]),
                "roi": float(row["roi"]),
            }
        )

    coverage_raw = pool_coverage(params)
    coverage = {
        k: (int(v) if isinstance(v, (int, np.integer)) else float(v))
        for k, v in coverage_raw.items()
    }

    used_persons = int(len(np.unique(res.pool.person[res.pool.films_made > 0])))
    print(f"\n=== Итоги симуляции рынка 7 мейджоров (seed={seed}, {params.epoch.label}) ===")
    print(f"Всего релизов в эпохе: {total_releases}, общие сборы: ${total_gross:,.0f}")
    print(f"Специалистов задействовано / всего в пуле: {used_persons} / {template.n_persons}")
    print("\nСводка по студиям-мейджорам:")
    print(f"{'studio':<12} | {'bud_med':>7} | {'hhi':>6} | {'scale':>5} | {'alive':>5} | {'rel':>5} | {'green':>5} | {'cap_end':>14} | {'roi':>6}")
    print("-" * 84)
    for s in studios_summary:
        print(
            f"{s['studio']:<12} | {s['budget_median_musd']:7.2f} | {s['genre_hhi']:6.4f} | "
            f"{s['scale']:5.2f} | {str(s['alive']):>5} | {s['n_releases']:5d} | "
            f"{s['n_greenlit']:5d} | {s['capital_end']:14,.0f} | {s['roi']:6.3f}"
        )

    return {
        "seed": seed,
        "total_releases": total_releases,
        "total_gross": total_gross,
        "studios_summary": studios_summary,
        "pool_coverage": coverage,
    }


def main() -> None:
    src = cached_sources()
    default_base_seed = int(src.assume.value("run", "base_seed"))

    parser = argparse.ArgumentParser(description="Запуск прототипа подсистемы агентной модели производителя медиапродукта v1")
    parser.add_argument("--mode", choices=["all", "mvp", "market"], default=None, help="Режим запуска")
    parser.add_argument("--epoch", default="1982-1989", help="Целевая эпоха моделирования")
    parser.add_argument("--studio", default="Warner", help="Студия-мейджор для режима MVP")
    parser.add_argument("--seed", type=int, default=default_base_seed, help="Базовый seed симуляции")
    parser.add_argument(
        "--render-schema",
        action="store_true",
        help="Сгенерировать схему агента и схемы методологии V.1-V.3",
    )
    parser.add_argument(
        "--theme",
        choices=sorted(THEMES),
        default=DEFAULT_THEME,
        help="Цветовая тема диаграмм: light (по умолчанию) или dark",
    )
    args = parser.parse_args()

    if args.render_schema:
        out_path = render_producer_schema(theme=args.theme)
        print(f"Схема агента сохранена: {out_path}")
        for scheme_path in render_methodology_schemes(theme=args.theme):
            print(f"Схема методологии сохранена: {scheme_path}")
        if args.mode is None:
            return

    mode = args.mode or "market"

    params = build_model_params(args.epoch, src)
    if args.studio not in params.majors:
        raise ValueError(f"Студия {args.studio!r} не найдена среди мейджоров: {params.majors}")

    template = build_template(params)
    seed = int(args.seed)

    if mode in ("all", "mvp"):
        run_mvp(params, template, args.studio, seed)

    if mode in ("all", "market"):
        run_market(params, template, seed)


if __name__ == "__main__":
    main()
