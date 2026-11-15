"""Сущности модели киностудии: роли таланта, стадии конвейера, таланты и проекты."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import numpy as np


class Role(str, Enum):
    WRITER = "writer"
    DIRECTOR = "director"
    ACTOR = "actor"


class Stage(str, Enum):
    """Стадии конвейера проекта в порядке прохождения."""

    SCRIPT = "SCRIPT"
    PRE_PRODUCTION = "PRE_PRODUCTION"
    PRODUCTION = "PRODUCTION"
    POST_PRODUCTION = "POST_PRODUCTION"
    READY = "READY"
    IN_RELEASE = "IN_RELEASE"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


PIPELINE = [Stage.SCRIPT, Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION, Stage.READY, Stage.IN_RELEASE, Stage.DONE]


def next_stage(stage: Stage) -> Stage:
    i = PIPELINE.index(stage)
    if i + 1 >= len(PIPELINE):
        raise ValueError(f"после {stage} стадий нет")
    return PIPELINE[i + 1]


@dataclass
class Talent:
    """Снимок состояния таланта (одна роль одного человека по nconst)."""

    nconst: str
    role: Role
    busy_until: int
    n_prior: int
    reputation_index: float | None
    cash_index: float | None
    genre_affinity: dict[str, float]

    @property
    def modal_genre(self) -> str | None:
        if not self.genre_affinity:
            return None
        return max(self.genre_affinity, key=self.genre_affinity.get)


@dataclass
class Team:
    """Индексы записей пула (роль-человек) в команде проекта."""

    director: list[int]
    writers: list[int]
    cast: list[int]

    def all_entries(self) -> list[int]:
        return list(self.director) + list(self.writers) + list(self.cast)

    def by_role(self) -> dict[Role, list[int]]:
        return {Role.DIRECTOR: list(self.director), Role.WRITER: list(self.writers), Role.ACTOR: list(self.cast)}


@dataclass
class Project:
    """Проект фильма от сценария до завершения проката."""

    project_id: int
    studio: str
    genres: tuple[str, ...]
    mpaa_rating: str
    budget: float
    arrival_week: int
    stage: Stage = Stage.SCRIPT
    stage_end_week: int = 0
    team: Team | None = None
    stage_weeks: dict[Stage, int] = field(default_factory=dict)
    expected_ln_gross: float = float("nan")
    expected_quality: float = float("nan")
    greenlight_week: int | None = None
    ready_week: int | None = None
    release_week: int | None = None
    release_year: int | None = None
    total_gross: float = float("nan")
    quality: float = float("nan")
    opening_weekend: float = float("nan")
    weekly_gross: np.ndarray | None = None
    pa_cost: float = 0.0
    revenue_share: float = float("nan")
    is_independent: bool = False
    rs: float = 0.0
    distributor: str = ""
    owner: str = ""
    tropes: tuple[str, ...] = ()
    crew_scale: float = 1.0

    @property
    def legs(self) -> float:
        return self.total_gross / self.opening_weekend
