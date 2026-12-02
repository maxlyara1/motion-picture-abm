"""Интерпретируемая подсистема агентной модели производителя медиапродукта (ABM).

Параметры модели загружаются из ``data/processed/market_estimates.json``,
``data/reference/literature_params.json`` и ``data/reference/model_assumptions.json``.
"""

from .entities import Project, Role, Stage, Talent, Team
from .params import MissingParameterError, ModelParams, build_model_params, load_sources
from .simulation import Simulation, SimulationConfig, SimulationResult, run_simulation

__all__ = [
    "MissingParameterError",
    "ModelParams",
    "Project",
    "Role",
    "Simulation",
    "SimulationConfig",
    "SimulationResult",
    "Stage",
    "Talent",
    "Team",
    "build_model_params",
    "load_sources",
    "run_simulation",
]
