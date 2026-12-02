"""Подсистема агента-производителя: студия, пул талантов и календарь релизов."""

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
from .talent_pool import ROLE_ORDER, PoolTemplate, TalentPool, build_template, pool_coverage

__all__ = [
    "PoolTemplate",
    "ROLE_ORDER",
    "ReleaseCalendar",
    "ScriptSampler",
    "Studio",
    "TalentPool",
    "build_template",
    "desired_ci",
    "hire_team",
    "initial_capital",
    "majors_profile_mean_budget",
    "pool_coverage",
    "profile_mean_budget",
    "rating_regime",
    "release_window_offsets",
    "stage_durations",
]
