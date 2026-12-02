"""Выбор недели релиза по правилу Bertolotti и Roman (2022) с измеренной сезонностью.

Индекс конкуренции недели w в окне выбора:

    ci(w) = (N(w) + 1) / S(w),  нормированный на среднее по окну,

где N(w) - число уже назначенных релизов, которые в неделю w находятся в первых
``run_length.wide_weeks_to_90pct_gross`` неделях проката (за них собирается 90% сборов широкого
релиза), S(w) - индекс емкости рынка недели года (``run_dynamics.seasonality``).
Желаемый индекс студии (Bertolotti и Roman 2022): ci_des = 1 + rs * (q * B / B_mean - 1),
где q - ожидаемое качество проекта относительно среднего по проектам студии, B / B_mean - бюджет
относительно среднего бюджета студии, rs - чувствительность студии к риску. Студия выбирает
неделю с минимальным |ci(w) - ci_des|, при равенстве - самую раннюю.

Конкурентное размывание сборов (``sensitivity.competition_dilution``) по умолчанию выключено:
по агрегатам оно не идентифицируется. При включении итоговые сборы
делятся на ненормированный по окну индекс конкуренции недели старта относительно среднего по году.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from ..params import SeasonParams


def desired_ci(rs: float, quality_rel: float, budget_rel: float) -> float:
    return 1.0 + rs * (quality_rel * budget_rel - 1.0)


class ReleaseCalendar:
    def __init__(self, season: SeasonParams, playing_weeks: int, week_to_woy):
        self.season = season
        self.playing_weeks = playing_weeks
        self.week_to_woy = week_to_woy
        self.starts: dict[int, int] = defaultdict(int)

    def playing(self, week: int) -> int:
        return sum(self.starts.get(week - j, 0) for j in range(self.playing_weeks))

    def raw_ci(self, week: int) -> float:
        return (self.playing(week) + 1) / self.season.index[self.week_to_woy(week) - 1]

    def ci_window(self, weeks: np.ndarray) -> np.ndarray:
        raw = np.asarray([self.raw_ci(int(w)) for w in weeks])
        return raw / raw.mean()

    def choose_week(self, first: int, last: int, ci_des: float) -> int:
        weeks = np.arange(first, last + 1)
        ci = self.ci_window(weeks)
        return int(weeks[int(np.argmin(np.abs(ci - ci_des)))])

    def register(self, week: int) -> None:
        self.starts[week] += 1

    def dilution_factor(self, week: int) -> float:
        """Индекс конкуренции недели старта относительно среднего по 52 неделям вокруг нее (для флага размывания)."""
        w = self.season.weeks_per_year
        weeks = np.arange(week - w // 2, week - w // 2 + w)
        raw = np.asarray([self.raw_ci(int(x)) for x in weeks])
        return float(self.raw_ci(week) / raw.mean())
