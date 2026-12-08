"""Компилятор SSOT-данных для интерактивного прототипа: 100% парсинг из docs/*.md, data/reference/*.json, data/processed/* и прогонов ABM."""

from __future__ import annotations

import copy
import csv
import gzip
import hashlib
from html.parser import HTMLParser
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "site"
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from media_abm.entities import Stage
from media_abm.params import (
    LITERATURE_PARAMS,
    MARKET_ESTIMATES,
    MODEL_ASSUMPTIONS,
    MOVIES_FILE,
    Source,
    Sources,
    build_model_params,
    load_sources,
)
from media_abm.producer.studio import Studio
from media_abm.producer.talent_pool import PoolTemplate, build_template
from media_abm.simulation import Simulation, SimulationConfig, SimulationResult, run_simulation

EPOCH = "1982-1989"
TOP_GENRES = ["Comedy", "Drama", "Action", "Adventure", "Thriller", "Horror", "Sci-Fi", "Animation"]

STUDIO_COLORS = {
    "Disney": "#2563EB",
    "Warner": "#DC2626",
    "Paramount": "#059669",
    "Universal": "#D97706",
    "Fox": "#7C3AED",
    "Sony": "#0284C7",
    "MGM/UA": "#475569",
}

CANONICAL_STATUSES = {
    "Реализовано · v1.1",
    "В v1.1 заглушка проката",
    "Этап v1.2 · планируется",
    "Задел после v1.1",
    "Внешний контур",
}

PROVENANCE_BADGE_MAP = {
    "page": ["Литература"],
    "derived": ["Литература"],
    "code": ["Код"],
    "calibrated": ["Подбор по данным"],
    "stylized": ["Допущение"],
    "page+code": ["Литература", "Код"],
    "code+stylized": ["Код", "Допущение"],
    "page+stylized": ["Литература", "Допущение"],
}

# Структурные карты идентификаторов (без дублирования прозы)
MACRO_NODE_KEY_BY_NAME = {
    "Производитель медиапродукта": "producer",
    "Пакет фильмов": "set_films",
    "Дистрибьютор": "distributor",
    "Кинотеатр": "theater",
    "Независимый кинотеатр": "indep_theater",
    "Зрители": "audience",
    "Отраслевой регулятор": "regulator",
    "Госрегулирование": "gov_regulation",
    "СМИ и критики": "media",
    "График релизов": "release_schedule",
    "Общая сетка релизов": "global_schedule",
}

PRODUCER_BLOCK_ID_BY_TITLE = {
    "Капитал и бюджет": "capital",
    "Пул талантов": "talent",
    "Ресурс съемочной группы": "crew",
    "Отбор проекта и сборка команды": "greenlight",
    "Вектор медиапродукта": "vector",
    "Стадии производства": "stages",
    "Сетка релиза (52 недели)": "calendar",
    "Выход продукта и касса": "release",
    "Обновление капитала и банкротство": "capital_update",
    "1. Оценка медиапродукта": "fb_eval",
    "2. Сдвиг отношения аудитории": "fb_shift",
    "3. Возврат на вход цикла": "fb_return",
    "Кинопроизводство (прототип v1.1)": "fmt_cinema",
    "Телесериалы": "fmt_tv",
    "Стриминги и видеохостинги": "fmt_streaming",
}

ALL_15_BLOCK_IDS = list(PRODUCER_BLOCK_ID_BY_TITLE.values())
CORE_12_BLOCK_IDS = [bid for bid in ALL_15_BLOCK_IDS if not bid.startswith("fmt_")]
CORE_12_TITLE_TO_ID = {
    title: bid for title, bid in PRODUCER_BLOCK_ID_BY_TITLE.items() if bid in CORE_12_BLOCK_IDS
}

STAGE_RU = {
    "PRE_PRODUCTION": "подготовка",
    "PRODUCTION": "съемки",
    "POST_PRODUCTION": "постпродакшн",
}

FORBIDDEN_TYPO_RE = re.compile(r"[—–«»“”→…ёЁ]")
DATA_FILE_RE = re.compile(r"\.(?:json|csv|csv\.gz)$", re.IGNORECASE)


def _strip_md(text: str) -> str:
    """Снимает inline-разметку Markdown (ссылки, жирный, курсив, бэктики) в чистый текст."""
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"\*([^*]+)\*", r"\1", out)
    out = re.sub(r"`([^`]+)`", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _cap_first(text: str) -> str:
    s = text.strip()
    if not s:
        return ""
    for i, ch in enumerate(s):
        if ch.isalpha():
            return s[:i] + ch.upper() + s[i + 1 :]
        if ch.isdigit():
            return s
    return s


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _fmt_int_ru(val: int) -> str:
    return f"{int(round(val)):,}".replace(",", "\u00A0")


def _ru_plural(n: int, one: str, few: str, many: str) -> str:
    a = abs(int(round(n))) % 100
    m10 = a % 10
    if 10 < a < 20:
        return many
    if m10 == 1:
        return one
    if 2 <= m10 <= 4:
        return few
    return many


def _upper_keep_versions(text: str) -> str:
    return re.sub(r"\bV(\d+(?:\.\d+)*)\b", r"v\1", text.upper())


def _badges_from_flag(flag: str, valid_legend: dict[str, str]) -> list[str]:
    if flag not in PROVENANCE_BADGE_MAP:
        raise ValueError(f"Неизвестный флаг происхождения параметра: {flag!r}")
    badges = list(PROVENANCE_BADGE_MAP[flag])
    for b in badges:
        assert b in valid_legend, f"Бейдж {b!r} отсутствует в model_assumptions.json['verification_legend']"
    return badges


def _parse_md_table(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    """Парсит первую Markdown-таблицу из списка строк."""
    table_lines: list[str] = []
    started = False
    for raw in lines:
        s = raw.strip()
        if s.startswith("|") and s.endswith("|"):
            table_lines.append(s)
            started = True
        elif started:
            break
    assert len(table_lines) >= 3, f"Не найдена Markdown-таблица в фрагменте: {lines[:5]!r}"

    def _split_row(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip("|").split("|")]

    headers = _split_row(table_lines[0])
    rows = [_split_row(ln) for ln in table_lines[2:]]
    for r in rows:
        assert len(r) == len(headers), f"Несовпадение числа колонок в таблице: {r!r} vs {headers!r}"
    return headers, rows


def _extract_section(md_text: str, heading_prefix: str, level: int = 2) -> list[str]:
    """Возвращает строки секции Markdown от заголовка до следующего заголовка того же или более высокого уровня."""
    lines = md_text.splitlines()
    marker = "#" * level + " "
    stop_re = re.compile(rf"^#{{1,{level}}}\s+")
    start_idx = None
    for i, ln in enumerate(lines):
        if ln.startswith(marker) and heading_prefix in ln:
            start_idx = i + 1
            break
    assert start_idx is not None, f"Не найден заголовок {marker}{heading_prefix!r}"
    out: list[str] = []
    for ln in lines[start_idx:]:
        if stop_re.match(ln):
            break
        out.append(ln)
    return out


class RecordingSimulation(Simulation):
    """Неинвазивный подкласс Simulation, фиксирующий недельные срезы 1982-1989."""

    def __init__(self, config: SimulationConfig, params=None, template: PoolTemplate | None = None):
        super().__init__(config, params=params, template=template)
        self.initial_capitals: dict[str, float] = {s.name: float(s.capital) for s in self.studios}
        self.bankruptcy_events: dict[str, dict] = {}
        self.weekly_snapshots: list[dict] = []
        self._cumulative_talents_returned = 0

    def _bankrupt(self, studio: Studio, week: int) -> None:
        cancelled = 0
        returned_persons: set[int] = set()
        for proj in studio.projects:
            if proj.stage in (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION, Stage.READY):
                cancelled += 1
                if self.p.structural.talent_returns_to_pool_on_bankruptcy and proj.team is not None:
                    for entry_idx in proj.team.all_entries():
                        returned_persons.add(int(self.pool.person[entry_idx]))
        self._cumulative_talents_returned += len(returned_persons)
        self.bankruptcy_events[studio.name] = {
            "week_idx": int(week),
            "week": int(week + 1),
            "year": int(self.year(week)),
            "woy": int(self.woy(week)),
            "cancelled_projects": int(cancelled),
            "talents_returned": int(len(returned_persons)),
        }
        super()._bankrupt(studio, week)

    def _record_week(self, week: int) -> None:
        if week < self.first_week or week > self.last_week:
            return
        usd_per_musd = self.p.economics.usd_per_musd
        pipeline_stages = (Stage.PRE_PRODUCTION, Stage.PRODUCTION, Stage.POST_PRODUCTION, Stage.READY)
        active_pipeline = sum(
            1 for pr in self.active if (not pr.is_independent) and pr.stage in pipeline_stages
        )
        cum_major = sum(1 for f in self.released if not f.is_independent)
        cum_gross = sum(float(f.total_gross) for f in self.released) / usd_per_musd
        self.weekly_snapshots.append(
            {
                "week": int(week + 1),
                "year": int(self.year(week)),
                "woy": int(self.woy(week)),
                "capital_musd": {s.name: round(float(s.capital) / usd_per_musd, 2) for s in self.studios},
                "active_pipeline": int(active_pipeline),
                "cumulative_films": int(len(self.released)),
                "cumulative_major_films": int(cum_major),
                "alive_majors": int(sum(1 for s in self.studios if s.alive)),
                "cumulative_bankruptcies": int(sum(1 for s in self.studios if not s.alive)),
                "cumulative_talents_returned": int(self._cumulative_talents_returned),
                "cumulative_gross_musd": round(cum_gross, 1),
            }
        )

    def run(self) -> SimulationResult:
        q_i = 0
        for week in range(self.start_week, self.last_week + 1):
            if self.woy(week) == 1 and week > self.start_week:
                self._close_year(self.year(week) - 1)
            while q_i < len(self.indep_queue) and self.indep_queue[q_i][0] <= week:
                arrival, proj, durations = self.indep_queue[q_i]
                ok, info = self._evaluate(self.indep, proj, durations, week)
                if ok:
                    rs_ind = max(
                        0.0,
                        float(self.p.calibrated.rs_mean + self.p.calibrated.rs_sd * self.rng.standard_normal()),
                    )
                    self._greenlight(self.indep, proj, durations, week, rs_ind)
                    q_i += 1
                else:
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
            self._record_week(week)
        self._finalize_pending_payouts()
        self.pool.flush_all()
        return self._result()


def _display_genre(token: str) -> str:
    return "Sci-Fi" if token == "SciFi" else token


def _compute_genre_incidence(films_df: pd.DataFrame) -> dict[str, float]:
    n = len(films_df)
    if n == 0:
        return {g: 0.0 for g in TOP_GENRES}
    counts = {g: 0 for g in TOP_GENRES}
    for raw in films_df["genres"].fillna(""):
        seen = {_display_genre(part.strip()) for part in str(raw).split("|") if part.strip()}
        for g in TOP_GENRES:
            if g in seen:
                counts[g] += 1
    return {g: round(100.0 * counts[g] / n, 1) for g in TOP_GENRES}


def _compute_sim_seasonality(weekly_df: pd.DataFrame, films_df: pd.DataFrame) -> tuple[list[float], list[float]]:
    woy_gross = np.zeros(52, dtype=float)
    if len(weekly_df):
        grouped = weekly_df.groupby("woy")["gross"].sum()
        for woy_val, total in grouped.items():
            idx = int(woy_val) - 1
            if 0 <= idx < 52:
                woy_gross[idx] = float(total)
    mean_gross = float(woy_gross.mean()) if woy_gross.sum() > 0 else 1.0
    season_idx = [round(float(v / mean_gross), 3) for v in woy_gross]

    openings = np.zeros(52, dtype=float)
    if len(films_df):
        counts = films_df["release_woy"].value_counts()
        for woy_val, cnt in counts.items():
            idx = int(woy_val) - 1
            if 0 <= idx < 52:
                openings[idx] = float(cnt)
    tot_open = float(openings.sum()) if openings.sum() > 0 else 1.0
    openings_share = [round(float(v / tot_open), 4) for v in openings]
    return season_idx, openings_share


def _run_scenario(
    scenario_id: str,
    title: str,
    description: str,
    seed: int,
    sources: Sources,
    template: PoolTemplate,
    empirical_season: list[float],
    sensitivity_override: dict | None = None,
    genre_weight_source: str = "studio_profile",
) -> dict:
    src = sources
    if genre_weight_source != "studio_profile":
        assume_copy = copy.deepcopy(sources.assume.data)
        assume_copy["structural"]["genre_weight_source"]["value"] = genre_weight_source
        src = Sources(sources.calib, sources.lit, Source(assume_copy, "model_assumptions.json"))

    params = build_model_params(EPOCH, src, sensitivity_override=sensitivity_override)
    cfg = SimulationConfig(epoch=EPOCH, seed=seed, sensitivity=sensitivity_override)

    rec_sim = RecordingSimulation(cfg, params=params, template=template)
    res = rec_sim.run()

    # Верификация побитового совпадения с эталонной Simulation
    ref_res = run_simulation(cfg, params=params, template=template)
    assert len(res.films) == len(ref_res.films), f"{scenario_id}: mismatch in films count"
    assert np.allclose(res.studios["capital_end"].values, ref_res.studios["capital_end"].values, atol=1e-6), (
        f"{scenario_id}: mismatch in capital_end"
    )
    assert list(res.studios["alive"]) == list(ref_res.studios["alive"]), f"{scenario_id}: mismatch in alive"
    assert list(res.studios["n_greenlit"]) == list(ref_res.studios["n_greenlit"]), (
        f"{scenario_id}: mismatch in n_greenlit"
    )
    assert np.isclose(
        float(res.films["total_gross"].sum()),
        float(ref_res.films["total_gross"].sum()),
        rtol=1e-9,
    ), f"{scenario_id}: mismatch in total_gross"

    usd_per_musd = params.economics.usd_per_musd
    major_films_df = res.films[~res.films["is_independent"]]
    indep_films_df = res.films[res.films["is_independent"]]

    season_sim, openings_sim = _compute_sim_seasonality(res.weekly_market, res.films)
    corr_season = float(np.corrcoef(empirical_season, season_sim)[0, 1])

    studio_names = [s.name for s in rec_sim.studios]
    snaps = rec_sim.weekly_snapshots
    assert len(snaps) == 416, f"Expected 416 weeks, got {len(snaps)}"

    studios_out = []
    for row in res.studios.itertuples(index=False):
        name = row.studio
        ev = rec_sim.bankruptcy_events.get(name)
        n_rel = int((major_films_df["studio"] == name).sum())
        studios_out.append(
            {
                "name": name,
                "color": STUDIO_COLORS.get(name, "#2563EB"),
                "alive": bool(row.alive),
                "bankrupt_week": ev["week"] if ev else None,
                "bankrupt_year": ev["year"] if ev else None,
                "bankrupt_woy": ev["woy"] if ev else None,
                "capital_start_musd": round(rec_sim.initial_capitals[name] / usd_per_musd, 1),
                "capital_end_musd": round(float(row.capital_end) / usd_per_musd, 1),
                "n_greenlit": int(row.n_greenlit),
                "films_released": n_rel,
                "revenue_musd": round(float(row.revenue_total) / usd_per_musd, 1),
                "cost_musd": round(float(row.cost_total) / usd_per_musd, 1),
                "cancelled_projects": ev["cancelled_projects"] if ev else 0,
                "talents_returned": ev["talents_returned"] if ev else 0,
            }
        )

    weekly_col = {
        "week": [s["week"] for s in snaps],
        "year": [s["year"] for s in snaps],
        "woy": [s["woy"] for s in snaps],
        "capital_musd": {name: [s["capital_musd"][name] for s in snaps] for name in studio_names},
        "active_pipeline": [s["active_pipeline"] for s in snaps],
        "cumulative_films": [s["cumulative_films"] for s in snaps],
        "cumulative_major_films": [s["cumulative_major_films"] for s in snaps],
        "alive_majors": [s["alive_majors"] for s in snaps],
        "cumulative_bankruptcies": [s["cumulative_bankruptcies"] for s in snaps],
        "cumulative_talents_returned": [s["cumulative_talents_returned"] for s in snaps],
        "cumulative_gross_musd": [s["cumulative_gross_musd"] for s in snaps],
    }

    total_cancelled = sum(s["cancelled_projects"] for s in studios_out)
    total_returned = sum(s["talents_returned"] for s in studios_out)

    return {
        "id": scenario_id,
        "title": title,
        "description": description,
        "params_summary": {
            "initial_capital_years": float(params.sensitivity.initial_capital_years),
            "genre_weight_source": str(params.structural.genre_weight_source),
            "talent_returns_on_bankruptcy": bool(params.structural.talent_returns_to_pool_on_bankruptcy),
        },
        "summary": {
            "total_films": int(len(res.films)),
            "major_films": int(len(major_films_df)),
            "indep_films": int(len(indep_films_df)),
            "alive_count": int(sum(1 for s in studios_out if s["alive"])),
            "bankrupt_count": int(sum(1 for s in studios_out if not s["alive"])),
            "total_studios": len(studios_out),
            "total_revenue_musd": round(sum(s["revenue_musd"] for s in studios_out), 1),
            "total_cost_musd": round(sum(s["cost_musd"] for s in studios_out), 1),
            "total_gross_musd": round(float(res.films["total_gross"].sum()) / usd_per_musd, 1),
            "cancelled_projects_on_bankruptcy": int(total_cancelled),
            "talents_returned_on_bankruptcy": int(total_returned),
            "seasonality_corr": round(corr_season, 2),
        },
        "studios": studios_out,
        "weekly": weekly_col,
        "seasonality_sim": season_sim,
        "openings_sim": openings_sim,
        "genre_shares_major": _compute_genre_incidence(major_films_df),
        "genre_shares_all": _compute_genre_incidence(res.films),
    }


def _collect_json_paths(obj: object, prefix: str = "") -> set[str]:
    paths: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            paths.add(str(k))
            paths.add(full)
            if k == "values" and isinstance(v, dict):
                for sub_v in v.values():
                    if isinstance(sub_v, dict):
                        paths.update(_collect_json_paths(sub_v, prefix))
            paths.update(_collect_json_paths(v, full))
    return paths


def _load_data_catalog() -> tuple[dict[str, set[str]], set[str], dict[str, set[str]]]:
    """Собирает реальные заголовки CSV и ключи справочных JSON из data/."""
    csv_headers: dict[str, set[str]] = {}
    for folder in (REPO_ROOT / "data" / "processed", REPO_ROOT / "data" / "sources"):
        for path in sorted(folder.iterdir()):
            if path.name.endswith(".csv.gz"):
                with gzip.open(path, "rt", encoding="utf-8") as f:
                    csv_headers[path.name] = set(next(csv.reader(f)))
            elif path.name.endswith(".csv"):
                with open(path, "rt", encoding="utf-8") as f:
                    csv_headers[path.name] = set(next(csv.reader(f)))

    json_files = {
        p.name
        for folder in (REPO_ROOT / "data" / "reference", REPO_ROOT / "data" / "processed")
        for p in folder.glob("*.json")
    }
    lit_data = json.loads(LITERATURE_PARAMS.read_text(encoding="utf-8"))
    ass_data = json.loads(MODEL_ASSUMPTIONS.read_text(encoding="utf-8"))
    me_data = json.loads(MARKET_ESTIMATES.read_text(encoding="utf-8"))
    json_keys_by_file = {
        "literature_params.json": _collect_json_paths(lit_data),
        "model_assumptions.json": _collect_json_paths(ass_data),
        "market_estimates.json": _collect_json_paths(me_data),
    }
    return csv_headers, json_files, json_keys_by_file


def _file_has_field(
    fname: str,
    field_str: str,
    csv_headers: dict[str, set[str]],
    json_keys_by_file: dict[str, set[str]],
) -> bool:
    ident = field_str.strip()
    if fname in csv_headers:
        return ident in csv_headers[fname]
    if fname in json_keys_by_file:
        return ident in json_keys_by_file[fname]
    return False


# --- Парсеры канонических .md документов ---

def _parse_readme() -> dict:
    md_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    lines = md_text.splitlines()
    h1 = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "")
    assert h1, "Не найден заголовок H1 в README.md"

    lead_lines: list[str] = []
    started = False
    for ln in lines:
        if ln.startswith("# "):
            started = True
            continue
        if started:
            if ln.startswith("## "):
                break
            if ln.strip():
                lead_lines.append(ln.strip())
    lead = _strip_md(" ".join(lead_lines))
    assert lead, "Не найден вводный абзац в README.md"

    bound_lines = _extract_section(md_text, "Границы подсистемы и интерфейс интеграции", level=2)
    boundaries: list[dict[str, str]] = []
    for ln in bound_lines:
        m = re.match(r"^-\s+\*\*(.+?)\*\*:\s*(.+)$", ln.strip())
        if m:
            boundaries.append({"label": _strip_md(m.group(1)), "text": _cap_first(_strip_md(m.group(2)))})
    assert len(boundaries) >= 3, f"Ожидалось >= 3 пункта границ в README.md, получено {len(boundaries)}"

    settings_lines = _extract_section(md_text, "Гибкие настройки модели", level=2)
    settings_paras = [_strip_md(ln) for ln in settings_lines if ln.strip()]
    assert len(settings_paras) >= 2, "Ожидалось >= 2 абзаца в разделе 'Гибкие настройки модели' README.md"

    # Короткий подзаголовок шапки из фактов README (V.1-V.3 + окно 1982-2020)
    m_win = re.search(r"1982-2020", lead)
    window_str = m_win.group(0) if m_win else "1982-2020"
    subtitle = f"ИТМО · ФТИИ · НИР · Карта V.1-V.3 и кинорынок США {window_str}"

    return {
        "title": h1,
        "subtitle": subtitle,
        "lead": lead,
        "boundaries": boundaries,
        "settings_overview": settings_paras[0],
        "stub_caveat": settings_paras[1],
    }


def _parse_methodology() -> dict:
    md_path = REPO_ROOT / "docs" / "schemes" / "cinema_methodology_v1_v3.md"
    md_text = md_path.read_text(encoding="utf-8")
    lines = md_text.splitlines()

    h1 = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "")
    assert h1, "Не найден H1 в cinema_methodology_v1_v3.md"

    intro_lines: list[str] = []
    after_h1 = False
    for ln in lines:
        if ln.startswith("# "):
            after_h1 = True
            continue
        if after_h1:
            if ln.startswith("## "):
                break
            if ln.strip():
                intro_lines.append(ln.strip())
    intro = _strip_md(" ".join(intro_lines))

    versions: dict[str, dict] = {}
    for idx, vkey in ((1, "v1"), (2, "v2"), (3, "v3")):
        code = f"V.{idx}"
        sec_heading = None
        for ln in lines:
            if ln.startswith(f"## {idx}. "):
                sec_heading = _strip_md(ln[len(f"## {idx}. ") :])
                break
        assert sec_heading, f"Не найден заголовок ## {idx}. для {code}"
        sec_lines = _extract_section(md_text, f"{idx}. Схема {code}", level=2)

        subtitle = ""
        notes_title = ""
        notes: list[str] = []
        in_notes = False
        for raw in sec_lines:
            s = raw.strip()
            if not s or s.startswith("!["):
                continue
            if not subtitle and not s.startswith(("Заметки", "-")):
                subtitle = _strip_md(s)
                continue
            if s.startswith("Заметки к доработке"):
                notes_title = _strip_md(s.rstrip(":"))
                in_notes = True
                continue
            if in_notes and s.startswith("- "):
                notes.append(_strip_md(s[2:]))

        assert subtitle, f"Пустой подзаголовок для {code} в cinema_methodology_v1_v3.md"
        assert notes_title and len(notes) >= 4, f"Неполные заметки к доработке {code}: {notes!r}"
        versions[vkey] = {
            "code": code,
            "title": sec_heading,
            "subtitle": subtitle,
            "notes_title": notes_title,
            "notes": notes,
        }

    assert len(versions) == 3, "Ожидалось ровно 3 макроверсии V.1-V.3"

    nodes_sec = _extract_section(md_text, "4. Узлы макросхем и границы v1.1", level=2)
    headers, rows = _parse_md_table(nodes_sec)
    expected_h = ["Узел", "Статус", "Роль в экосистеме", "Стыковка с v1.1", "Граница реализации"]
    assert headers == expected_h, f"Неожиданные заголовки таблицы узлов: {headers!r}"
    assert len(rows) == 11, f"Ожидалось ровно 11 узлов макросхем, получено {len(rows)}"

    nodes: dict[str, dict] = {}
    for row in rows:
        name, status, role, iface, scope = [_strip_md(c) for c in row]
        assert name in MACRO_NODE_KEY_BY_NAME, f"Неизвестный узел макросхемы: {name!r}"
        assert status in CANONICAL_STATUSES, f"Неканонический статус узла {name!r}: {status!r}"
        key = MACRO_NODE_KEY_BY_NAME[name]
        nodes[key] = {
            "title": name,
            "status": status,
            "role": role,
            "iface": iface,
            "scope": scope,
            "implemented": status == "Реализовано · v1.1",
            "v12": status == "Этап v1.2 · планируется",
        }
    assert len(nodes) == 11, f"Должны быть распарсены все 11 узлов, получено {len(nodes)}"

    return {
        "title": h1,
        "intro": intro,
        "versions": versions,
        "nodes": nodes,
    }


class _RuntimeTableParser(HTMLParser):
    """Парсер 4-колоночной HTML-таблицы 'Файлы и поля данных в рантайме' из docs/producer_model.md."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_table = False
        self.table_done = False
        self.in_thead = False
        self.in_tbody = False
        self.in_tr = False
        self.in_cell = False
        self.in_code = False
        self.headers: list[str] = []
        self.raw_rows: list[list[dict]] = []
        self._cur_row: list[dict] = []
        self._cur_codes: list[str] = []
        self._cur_text: list[str] = []
        self._code_buf: list[str] = []
        self._cur_rowspan = 1
        self._cur_colspan = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.table_done:
            return
        t = tag.lower()
        if t == "table" and not self.in_table:
            self.in_table = True
        elif self.in_table:
            if t == "thead":
                self.in_thead = True
            elif t == "tbody":
                self.in_tbody = True
            elif t == "tr":
                self.in_tr = True
                self._cur_row = []
            elif t in ("th", "td") and self.in_tr:
                attr_map = dict(attrs)
                self.in_cell = True
                self._cur_codes = []
                self._cur_text = []
                self._cur_rowspan = int(attr_map.get("rowspan") or 1)
                self._cur_colspan = int(attr_map.get("colspan") or 1)
            elif t == "code" and self.in_cell:
                self.in_code = True
                self._code_buf = []

    def handle_endtag(self, tag: str) -> None:
        if self.table_done or not self.in_table:
            return
        t = tag.lower()
        if t == "code" and self.in_code:
            self.in_code = False
            tok = re.sub(r"\s+", " ", "".join(self._code_buf)).strip()
            if tok:
                self._cur_codes.append(tok)
            self._code_buf = []
        elif t in ("th", "td") and self.in_cell:
            self.in_cell = False
            txt = re.sub(r"\s+", " ", "".join(self._cur_text)).strip()
            self._cur_row.append(
                {
                    "text": txt,
                    "code_tokens": list(self._cur_codes),
                    "rowspan": self._cur_rowspan,
                    "colspan": self._cur_colspan,
                }
            )
        elif t == "tr" and self.in_tr:
            self.in_tr = False
            if self.in_thead:
                self.headers = [c["text"] for c in self._cur_row]
            elif self.in_tbody and self._cur_row:
                self.raw_rows.append(self._cur_row)
        elif t == "thead":
            self.in_thead = False
        elif t == "tbody":
            self.in_tbody = False
        elif t == "table":
            self.in_table = False
            self.table_done = True

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self._cur_text.append(data)
            if self.in_code:
                self._code_buf.append(data)


def _resolve_rowspans(raw_rows: list[list[dict]], n_cols: int = 4) -> list[list[dict]]:
    resolved: list[list[dict]] = []
    pending: dict[int, tuple[int, dict]] = {}
    for raw_cells in raw_rows:
        row: list[dict | None] = [None] * n_cols
        for col_idx, (rem, cell_obj) in list(pending.items()):
            row[col_idx] = cell_obj
            if rem <= 1:
                del pending[col_idx]
            else:
                pending[col_idx] = (rem - 1, cell_obj)

        cell_iter = iter(raw_cells)
        col_idx = 0
        while col_idx < n_cols:
            if row[col_idx] is not None:
                col_idx += 1
                continue
            cell = next(cell_iter, None)
            assert cell is not None, f"Недостаточно ячеек в строке таблицы: {raw_cells!r}"
            span_c = max(1, int(cell.get("colspan", 1)))
            span_r = max(1, int(cell.get("rowspan", 1)))
            clean_cell = {"text": cell["text"], "code_tokens": list(cell["code_tokens"])}
            for offset in range(span_c):
                target = col_idx + offset
                assert target < n_cols, f"colspan выходит за {n_cols} колонки"
                row[target] = clean_cell
                if span_r > 1:
                    pending[target] = (span_r - 1, clean_cell)
            col_idx += span_c
        assert list(cell_iter) == [], "Лишние ячейки в строке таблицы"
        assert all(c is not None for c in row), "Незаполненная ячейка в строке таблицы"
        resolved.append(row)  # type: ignore[arg-type]
    assert not pending, f"Незакрытый rowspan в конце таблицы: {pending!r}"
    return resolved


def _parse_producer_model(
    csv_headers: dict[str, set[str]],
    json_files: set[str],
    json_keys_by_file: dict[str, set[str]],
    lit_sources: dict[str, str],
) -> tuple[dict, dict[str, list[dict]], dict[str, dict], dict]:
    md_path = REPO_ROOT / "docs" / "producer_model.md"
    md_text = md_path.read_text(encoding="utf-8")
    lines = md_text.splitlines()

    h1 = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "")
    assert h1, "Не найден H1 в docs/producer_model.md"

    intro_lines: list[str] = []
    after_h1 = False
    for ln in lines:
        if ln.startswith("# "):
            after_h1 = True
            continue
        if after_h1:
            if ln.startswith(("---", "## ")):
                break
            s = ln.strip()
            if s and not s.startswith("!["):
                intro_lines.append(s)
    intro = _strip_md(" ".join(intro_lines))

    # 1. Раздел "1. Устройство агента по блокам схемы": 5 контейнеров + 15 блоков
    sec1_lines = _extract_section(md_text, "1. Устройство агента по блокам схемы", level=2)
    containers: list[dict[str, str]] = []
    blocks: dict[str, dict] = {}
    cur_section = ""
    in_aux_sub = False

    for raw in sec1_lines:
        s = raw.strip()
        if s.startswith("### "):
            heading = _strip_md(s[4:])
            if heading.startswith(("Связи между блоками схемы", "Файлы и поля данных в рантайме")):
                in_aux_sub = True
                continue
            in_aux_sub = False
            cur_section = heading
            containers.append({"title": heading, "svg_title": _upper_keep_versions(heading)})
            continue
        if in_aux_sub:
            continue
        m = re.match(r"^-\s+\*\*(.+?)\*\*:\s*(.+)$", s)
        if m:
            b_title = _strip_md(m.group(1))
            b_mech = _strip_md(m.group(2))
            assert b_title in PRODUCER_BLOCK_ID_BY_TITLE, f"Неизвестный блок в docs/producer_model.md: {b_title!r}"
            bid = PRODUCER_BLOCK_ID_BY_TITLE[b_title]
            if bid == "release":
                status = "В v1.1 заглушка проката"
            elif bid.startswith("fb_"):
                status = "Этап v1.2 · планируется"
            elif bid in ("fmt_tv", "fmt_streaming"):
                status = "Задел после v1.1"
            else:
                status = "Реализовано · v1.1"
            assert status in CANONICAL_STATUSES
            blocks[bid] = {
                "id": bid,
                "section": cur_section,
                "status": status,
                "title": b_title,
                "mechanics": (b_mech[0].upper() + b_mech[1:]) if b_mech and b_mech[0].isalpha() else b_mech,
            }

    assert len(containers) == 5, f"Ожидалось ровно 5 контейнеров ### в Section 1, получено {len(containers)}"
    assert len(blocks) == 15, f"Ожидалось ровно 15 блоков в Section 1, получено {len(blocks)}"
    for bid in ALL_15_BLOCK_IDS:
        assert bid in blocks, f"Блок {bid!r} не распарсен из Section 1 docs/producer_model.md"

    # 1.5. Подраздел "Связи между блоками схемы": канонический граф связей 12 основных блоков
    conn_lines = _extract_section(md_text, "Связи между блоками схемы", level=3)
    conn_headers, conn_rows = _parse_md_table(conn_lines)
    assert conn_headers == ["Откуда", "Куда", "Что передается и зачем"], (
        f"Неожиданные заголовки таблицы связей: {conn_headers!r}"
    )
    assert len(conn_rows) >= 12, f"Ожидалось >= 12 связей между блоками схемы, получено {len(conn_rows)}"

    conn_edges: list[dict] = []
    conn_by_block: dict[str, dict[str, list[dict]]] = {
        bid: {"incoming": [], "outgoing": []} for bid in CORE_12_BLOCK_IDS
    }
    seen_edge_keys: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()

    for from_cell, to_cell, why_cell in conn_rows:
        from_titles = [_strip_md(part) for part in from_cell.split(";") if part.strip()]
        to_titles = [_strip_md(part) for part in to_cell.split(";") if part.strip()]
        why_txt = _strip_md(why_cell)
        assert from_titles, f"Пустое поле 'Откуда' в таблице связей: {from_cell!r}"
        assert to_titles, f"Пустое поле 'Куда' в таблице связей: {to_cell!r}"
        assert why_txt, f"Пустое описание связи {from_cell!r} -> {to_cell!r}"

        from_ids: list[str] = []
        for title in from_titles:
            assert title in CORE_12_TITLE_TO_ID, (
                f"Неизвестный блок в колонке 'Откуда' таблицы связей: {title!r}"
            )
            from_ids.append(CORE_12_TITLE_TO_ID[title])

        to_ids: list[str] = []
        for title in to_titles:
            assert title in CORE_12_TITLE_TO_ID, (
                f"Неизвестный блок в колонке 'Куда' таблицы связей: {title!r}"
            )
            to_ids.append(CORE_12_TITLE_TO_ID[title])

        edge_key = (tuple(from_ids), tuple(to_ids))
        assert edge_key not in seen_edge_keys, f"Дублирующаяся связь в таблице: {from_titles!r} -> {to_titles!r}"
        seen_edge_keys.add(edge_key)

        conn_edges.append(
            {
                "from": from_ids,
                "to": to_ids,
                "from_label": "; ".join(from_titles),
                "to_label": "; ".join(to_titles),
                "why": why_txt,
            }
        )
        for src_id, src_title in zip(from_ids, from_titles):
            for dst_id, dst_title in zip(to_ids, to_titles):
                conn_by_block[src_id]["outgoing"].append(
                    {"peer_id": dst_id, "peer_title": dst_title, "why": why_txt}
                )
                conn_by_block[dst_id]["incoming"].append(
                    {"peer_id": src_id, "peer_title": src_title, "why": why_txt}
                )

    for bid in CORE_12_BLOCK_IDS:
        assert conn_by_block[bid]["incoming"], f"У блока {bid!r} нет входящих связей в таблице docs/producer_model.md"
        assert conn_by_block[bid]["outgoing"], f"У блока {bid!r} нет исходящих связей в таблице docs/producer_model.md"

    producer_connections = {
        "edges": conn_edges,
        "by_block": conn_by_block,
    }

    # 2. Подраздел "Файлы и поля данных в рантайме": 7-строчная таблица ролей + 4-колоночная HTML-таблица
    runtime_lines = _extract_section(md_text, "Файлы и поля данных в рантайме", level=3)
    role_headers, role_rows = _parse_md_table(runtime_lines)
    assert role_headers == ["Файл", "Роль в симуляции"], f"Неожиданные заголовки таблицы ролей: {role_headers!r}"
    assert len(role_rows) == 7, f"Ожидалось 7 файлов в таблице ролей, получено {len(role_rows)}"

    file_roles: dict[str, str] = {}
    for f_cell, r_cell in role_rows:
        fname = _strip_md(f_cell)
        role_txt = _strip_md(r_cell)
        assert (fname in csv_headers) or (fname in json_files), f"Файл {fname!r} из таблицы ролей не найден в data/"
        file_roles[fname] = role_txt

    parser = _RuntimeTableParser()
    parser.feed("\n".join(runtime_lines))
    parser.close()
    expected_html_headers = ["Блок схемы", "Файл в рантайме", "Назначение в блоке", "Колонки / ключи"]
    assert parser.headers == expected_html_headers, f"Неожиданные заголовки HTML-таблицы: {parser.headers!r}"
    resolved = _resolve_rowspans(parser.raw_rows, n_cols=4)

    data_sources_by_block: dict[str, list[dict]] = {bid: [] for bid in ALL_15_BLOCK_IDS}
    total_verified_fields = 0

    for row in resolved:
        block_title = row[0]["text"].strip()
        assert block_title in PRODUCER_BLOCK_ID_BY_TITLE, f"Неизвестный блок в HTML-таблице: {block_title!r}"
        bid = PRODUCER_BLOCK_ID_BY_TITLE[block_title]

        assert len(row[1]["code_tokens"]) == 1, f"Ожидался ровно 1 файл в ячейке {row[1]!r}"
        fname = row[1]["code_tokens"][0].strip()
        assert fname in file_roles, f"Файл {fname!r} не описан в 7-строчной таблице ролей"
        purpose = row[2]["text"].strip()
        assert purpose, f"Пустое назначение файла {fname!r} для блока {bid!r}"
        fields = [tok.strip() for tok in row[3]["code_tokens"] if tok.strip()]
        assert fields, f"Нет колонок/ключей для {bid!r} / {fname!r}"

        for fld in fields:
            assert not DATA_FILE_RE.search(fld), f"Имя файла попало в поля {bid}/{fname}: {fld!r}"
            assert not re.fullmatch(r"[0-9+\-*/.<>=%\s]+", fld), f"Голое число попало в поля {bid}/{fname}: {fld!r}"
            assert _file_has_field(fname, fld, csv_headers, json_keys_by_file), (
                f"Поле {fld!r} из docs/producer_model.md не найдено в реальном файле {fname!r} (блок {bid!r})"
            )
            total_verified_fields += 1

        data_sources_by_block[bid].append(
            {
                "file": fname,
                "role": file_roles[fname],
                "purpose": purpose,
                "fields": fields,
            }
        )

    for bid in ALL_15_BLOCK_IDS:
        assert data_sources_by_block[bid], f"Для блока {bid!r} нет файлов в таблице docs/producer_model.md"
    assert total_verified_fields >= 103, f"Ожидалось >= 103 проверенных полей, получено {total_verified_fields}"

    # 3. Раздел "2. Границы и допущения прототипа v1.1": заметки о границах + таблица 3 сценариев
    sec2_lines = _extract_section(md_text, "2. Границы и допущения прототипа v1.1", level=2)
    scope_notes: dict[str, str] = {}
    for raw in sec2_lines:
        m = re.match(r"^\d+\.\s+\*\*(.+?)\*\*:\s*(.+)$", raw.strip())
        if m:
            scope_notes[_strip_md(m.group(1))] = _strip_md(m.group(2))
    assert len(scope_notes) >= 4, f"Ожидалось >= 4 пунктов границ в Section 2, получено {len(scope_notes)}"

    scen_lines = _extract_section(md_text, "Сценарии прогона v1.1", level=3)
    sc_headers, sc_rows = _parse_md_table(scen_lines)
    assert sc_headers == ["Сценарий", "Название", "Что проверяет"], f"Неожиданные заголовки сценариев: {sc_headers!r}"
    scenario_meta: dict[str, dict[str, str]] = {}
    for sid_cell, title_cell, desc_cell in sc_rows:
        sid = _strip_md(sid_cell)
        scenario_meta[sid] = {"title": _strip_md(title_cell), "description": _strip_md(desc_cell)}
    for req_sid in ("base", "stress_1y", "imdb_weights"):
        assert req_sid in scenario_meta, f"Сценарий {req_sid!r} отсутствует в таблице docs/producer_model.md"

    # 4. Раздел "3. Опорные научные источники": перекрестная проверка DOI с literature_params.json
    sec3_lines = _extract_section(md_text, "3. Опорные научные источники", level=2)
    src_headers, src_rows = _parse_md_table(sec3_lines)
    assert len(src_rows) >= 5, f"Ожидалось >= 5 научных источников, получено {len(src_rows)}"
    lit_sources_blob = "\n".join(lit_sources.values())
    doc_dois: list[str] = []
    for row in src_rows:
        doi = _strip_md(row[2])
        assert doi.startswith("https://doi.org/"), f"Некорректный DOI в docs/producer_model.md: {doi!r}"
        assert doi in lit_sources_blob, f"DOI {doi!r} из docs/producer_model.md отсутствует в literature_params.json"
        doc_dois.append(doi)
    for sk, sv in lit_sources.items():
        m_doi = re.search(r"https://doi\.org/\S+", sv)
        assert m_doi, f"Нет DOI в literature_params.json['sources'][{sk!r}]"
        primary_doi = m_doi.group(0).rstrip(";,.")
        assert primary_doi in doc_dois, f"DOI {primary_doi!r} ({sk}) отсутствует в docs/producer_model.md"

    # Спокойные подписи для 0-параметровых блоков (на базе границ из Section 2 docs/producer_model.md)
    empty_params_notes = {
        "crew": (
            f"{_cap_first(scope_notes['Ресурс съемочной группы'])} "
            "Формула длительности съемок и общий множитель стадий показаны в блоке \"Стадии производства\", "
            "а файлы и поля - во вкладке \"Данные\"."
        ),
        "v12": (
            "Отдельные числовые параметры контура зрителей будут добавлены на этапе v1.2, "
            "подготовленные опорные поля витрины показаны во вкладке \"Данные\"."
        ),
        "fmt_cinema": (
            "Кинопроизводство опирается на рабочие параметры блоков ядра v1.1, "
            "сводный список файлов и полей в рантайме - во вкладке \"Данные\"."
        ),
        "formats_future": (
            f"{_cap_first(scope_notes['ТВ и стриминги'])} "
            "Опорные настройки и файлы для будущего расширения показаны во вкладке \"Данные\"."
        ),
    }

    producer_doc = {
        "title": h1,
        "intro": intro,
        "containers": containers,
        "blocks": blocks,
        "file_roles": file_roles,
        "scope_notes": scope_notes,
        "empty_params_notes": empty_params_notes,
        "verified_fields_count": total_verified_fields,
    }
    return producer_doc, data_sources_by_block, scenario_meta, producer_connections


def _parse_data_and_market() -> dict:
    md_text = (REPO_ROOT / "docs" / "data_and_market.md").read_text(encoding="utf-8")
    lines = md_text.splitlines()
    h1 = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "")
    assert h1, "Не найден H1 в docs/data_and_market.md"

    sec1 = _extract_section(md_text, "1. Обоснование окна 1982-2020", level=2)
    window_summary_raw = _strip_md(next((ln for ln in reversed(sec1) if ln.strip() and not ln.strip().startswith("---")), ""))
    window_summary = _cap_first(re.sub(r"^Поэтому\s+сама\s+", "", window_summary_raw))
    assert window_summary

    sec3_heading = next((_strip_md(ln[6:]) for ln in lines if ln.startswith("## 3. ")), "")
    sec3_sub = next((_strip_md(ln[4:]) for ln in lines if ln.startswith("### Сравнение по пятилеткам")), "")
    seas_heading = next((_strip_md(ln[4:]) for ln in lines if ln.startswith("### Сезонность спроса")), "")
    seas_lines = _extract_section(md_text, "Сезонность спроса", level=3)
    seas_narrative = _strip_md(" ".join(ln.strip() for ln in seas_lines if ln.strip() and not ln.strip().startswith("![")))

    mpaa_heading = next((_strip_md(ln[4:]) for ln in lines if ln.startswith("### Трансформация возрастных рейтингов")), "")
    mpaa_lines = _extract_section(md_text, "Трансформация возрастных рейтингов", level=3)
    mpaa_narrative = _strip_md(" ".join(ln.strip() for ln in mpaa_lines if ln.strip() and not ln.strip().startswith("![")))

    # Короткая 1-строчная фраза для подзаголовка графика MPAA (первое предложение из docs/data_and_market.md)
    mpaa_short = mpaa_narrative.split(":")[0].strip() if ":" in mpaa_narrative else mpaa_narrative.split(".")[0].strip()

    return {
        "title": h1,
        "window_summary": window_summary,
        "genre_heading": sec3_heading,
        "genre_sub": sec3_sub,
        "seasonality_heading": seas_heading,
        "seasonality_narrative": seas_narrative,
        "mpaa_heading": mpaa_heading,
        "mpaa_short": mpaa_short,
        "mpaa_narrative": mpaa_narrative,
    }


# --- Сборка параметров строго из literature_params.json и model_assumptions.json ---

def _short_author_year(source_key: str, sources_map: dict[str, str]) -> str:
    raw = sources_map[source_key]
    m_yr = re.search(r"\((\d{4})\)", raw)
    year = m_yr.group(1) if m_yr else ""
    before_yr = raw.split("(")[0].strip().rstrip(",.")
    surnames = [part.strip().split(",")[0].strip() for part in re.split(r",\s*&\s*|;\s*", before_yr) if part.strip()]
    if len(surnames) == 1:
        authors = surnames[0]
    elif len(surnames) == 2:
        authors = f"{surnames[0]} & {surnames[1]}"
    else:
        authors = f"{surnames[0]} et al."
    return f"{authors} ({year})" if year else authors


def _format_source_ref(entry: dict, sources_map: dict[str, str]) -> str:
    ref = _short_author_year(entry["source"], sources_map)
    parts = [ref]
    if "table" in entry:
        parts.append(f"табл. {entry['table']}")
    if "pages" in entry:
        parts.append(f"с. {entry['pages']}")
    elif "page" in entry:
        parts.append(f"с. {entry['page']}")
    return ", ".join(parts)


def _format_assumption_value(key: str, val: object) -> str:
    if isinstance(val, bool):
        return "вкл." if val else "выкл."
    if isinstance(val, dict) and key == "busy_through_stage":
        return (
            f"сценарист -> {STAGE_RU[val['writer']]}, "
            f"актеры -> {STAGE_RU[val['actor']]}, "
            f"режиссер -> {STAGE_RU[val['director']]}"
        )
    if key == "genre_weight_source":
        cur = "портфель студий" if val == "studio_profile" else "весь IMDb"
        return f"{cur} / весь IMDb" if val == "studio_profile" else f"{cur} / портфель студий"
    if isinstance(val, (int, float)):
        fval = float(val)
        if key == "initial_capital_years":
            n_int = int(round(fval))
            return f"{_fmt_num(fval)} {_ru_plural(n_int, 'прокатный год', 'прокатных года', 'прокатных лет')}"
        if key.endswith("_years"):
            n_int = int(round(fval))
            return f"{_fmt_num(fval)} {_ru_plural(n_int, 'год', 'года', 'лет')}"
        if key.endswith("_per_week"):
            return f"{fval:.2f} / нед."
        if key == "launch_threshold":
            return f">= {fval:.2f}"
        if key.endswith("_year"):
            return f"{int(round(fval))} г."
        if key.endswith("_scale"):
            return f"{fval:.1f}x"
        return f"{fval:.2f}"
    return str(val)


def _parse_source_bib_and_url(source_key: str, sources_map: dict[str, str]) -> tuple[str, str]:
    raw = sources_map[source_key].strip()
    m_doi = re.search(r"https://doi\.org/\S+", raw)
    assert m_doi, f"Нет DOI в literature_params.json['sources'][{source_key!r}]"
    url = m_doi.group(0).rstrip(";,.")
    bib = raw[: m_doi.start()].strip()
    if not bib.endswith("."):
        bib = bib.rstrip(";,") + "."
    assert bib, f"Пустая библиография для источника {source_key!r}"
    return bib, url


def _build_pdf_citations(lit: dict, sources_map: dict[str, str]) -> dict[str, dict]:
    raw_citations = lit.get("pdf_citations")
    assert isinstance(raw_citations, dict) and raw_citations, (
        "Отсутствует непустой словарь pdf_citations в literature_params.json"
    )
    scholar_urls = lit.get("source_scholar_urls")
    assert isinstance(scholar_urls, dict) and scholar_urls, (
        "Отсутствует непустой словарь source_scholar_urls в literature_params.json"
    )
    compiled: dict[str, dict] = {}
    for cid, cdata in raw_citations.items():
        assert isinstance(cdata, dict), f"Некорректная запись цитаты {cid!r}"
        src_key = cdata.get("source")
        assert src_key in sources_map, f"Неизвестный источник {src_key!r} в pdf_citations[{cid!r}]"
        bib, url = _parse_source_bib_and_url(src_key, sources_map)
        scholar_url = str(scholar_urls.get(src_key) or "").strip()
        assert scholar_url.startswith("https://scholar.google.com/scholar?q="), (
            f"Некорректный scholar_url={scholar_url!r} для источника {src_key!r}"
        )
        location = str(cdata.get("location") or "").strip()
        assert location, f"Пустой location в pdf_citations[{cid!r}]"
        source_type = str(cdata.get("source_type") or "").strip()
        assert source_type in {"Книга", "Статья"}, (
            f"Некорректный source_type={source_type!r} в pdf_citations[{cid!r}]"
        )

        quotes_raw = cdata.get("quotes") or []
        quotes: list[dict[str, str]] = []
        for q in quotes_raw:
            assert isinstance(q, dict) and str(q.get("text") or "").strip(), (
                f"Пустая цитата в pdf_citations[{cid!r}]"
            )
            q_obj = {"text": str(q["text"]).strip()}
            if q.get("location"):
                q_obj["location"] = str(q["location"]).strip()
            quotes.append(q_obj)

        table_raw = cdata.get("table_excerpt")
        table_excerpt = None
        if table_raw is not None:
            assert isinstance(table_raw, dict), f"Некорректный table_excerpt в pdf_citations[{cid!r}]"
            t_title = str(table_raw.get("title") or "").strip()
            t_cols = [str(c).strip() for c in (table_raw.get("columns") or []) if str(c).strip()]
            t_rows = [[str(cell).strip() for cell in r] for r in (table_raw.get("rows") or [])]
            assert t_title and t_cols and t_rows, f"Неполный table_excerpt в pdf_citations[{cid!r}]"
            for r in t_rows:
                assert len(r) == len(t_cols), (
                    f"Несовпадение числа колонок в table_excerpt[{cid!r}]: {r!r} vs {t_cols!r}"
                )
            table_excerpt = {
                "title": t_title,
                "columns": t_cols,
                "rows": t_rows,
                "footnote": str(table_raw.get("footnote") or "").strip(),
            }

        assert quotes or table_excerpt, (
            f"Цитата pdf_citations[{cid!r}] должна содержать quotes или table_excerpt"
        )

        compiled[cid] = {
            "id": cid,
            "source_key": src_key,
            "source_type": source_type,
            "short_source": _short_author_year(src_key, sources_map),
            "location": location,
            "bibliographic": bib,
            "url": url,
            "scholar_url": scholar_url,
            "quotes": quotes,
            "table_excerpt": table_excerpt,
            "model_note": str(cdata.get("model_note") or "").strip(),
        }
    return compiled


def _build_reference_params(
    base_params,
    empirical: dict,
    readme_doc: dict,
    csv_headers: dict[str, set[str]],
    json_files: set[str],
    json_keys_by_file: dict[str, set[str]],
) -> dict:
    """Строит параметры всех блоков, глобальную таблицу, заглушку и легенду напрямую из JSON."""
    lit = json.loads(LITERATURE_PARAMS.read_text(encoding="utf-8"))
    ass = json.loads(MODEL_ASSUMPTIONS.read_text(encoding="utf-8"))
    sources_map = lit["sources"]
    pdf_citations = _build_pdf_citations(lit, sources_map)
    verification_legend = dict(ass["verification_legend"])
    assert set(verification_legend.keys()) == {"Литература", "Код", "Подбор по данным", "Допущение"}

    producer_blocks: dict[str, list[dict]] = {}
    global_market_params: list[dict] = []
    v1_stub_params: list[dict] = []

    def _resolve_citation_id(entry: dict, badges: list[str], ctx: str) -> str | None:
        cid = entry.get("citation_id")
        if "Литература" in badges:
            assert cid and cid in pdf_citations, (
                f"Элемент {ctx!r} имеет бейдж Литература, но citation_id={cid!r} отсутствует в pdf_citations"
            )
            return str(cid)
        if cid is not None:
            assert cid in pdf_citations, f"Неизвестный citation_id={cid!r} в {ctx!r}"
            return str(cid)
        return None

    def _add_block_param(block_id: str, row: dict) -> None:
        assert block_id in ALL_15_BLOCK_IDS, f"Неизвестный блок параметра: {block_id!r}"
        assert row["detail_label"] in ("Формула", "Правило", "Источник")
        wf = row["where_file"]
        assert (wf in json_files) or (wf in csv_headers), f"Файл {wf!r} отсутствует в data/"
        for raw_k in row["where_key"].split(","):
            k = raw_k.strip()
            assert _file_has_field(wf, k, csv_headers, json_keys_by_file), (
                f"Ключ {k!r} отсутствует в {wf!r} (блок {block_id!r})"
            )
        producer_blocks.setdefault(block_id, []).append(row)

    # 1. Параметры из literature_params.json (по ключу block и флагу global_table)
    pt = lit["production_timeline"]
    aw = lit["ancillary_windows"]
    rs_tab = lit["rental_share_us_mpaa_pct"]
    win_tab = lit["studio_receipts_by_window_worldwide"]
    cost_tab = lit["mpaa_average_cost_musd"]
    pa_tab = lit["marketing"]["pa_to_negative_ratio_derived"]
    ex_tab = lit["exhibition_terms"]

    # Вычисляемые числовые значения из рядов JSON
    pre_w = float(pt["pre_production_weeks"]["value"])
    post_w = float(pt["post_production_weeks"]["value"])
    shoot = pt["shoot_weeks_rule"]
    shoot_a = float(shoot["shoot_intercept_weeks"])
    shoot_b = float(shoot["shoot_slope_per_ref_budget"])
    shoot_lo, shoot_hi = [float(x) for x in shoot["uniform_multiplier"]]
    shoot_min_base = shoot_a + shoot_b * 0.5
    shoot_mid_base = shoot_a + shoot_b * 1.0
    shoot_max_base = shoot_a + shoot_b * 1.5
    typical_cycle_weeks = int(round(pre_w + shoot_mid_base + post_w))
    typical_cycle_months = int(round(typical_cycle_weeks / 4.0))

    win_min, win_max = [int(x) for x in pt["completion_to_release_window_weeks"]["value"]]
    vid_lag = int(aw["video_lag_weeks"]["value"])
    tv_lag = int(aw["pay_tv_lag_weeks"]["value"])
    min_run = int(ex_tab["min_run_weeks"])

    rental_items = sorted((int(k), float(v)) for k, v in rs_tab["values"].items() if k.isdigit())
    rental_min = min(v for _, v in rental_items)
    rental_max = max(v for _, v in rental_items)

    pa_items = sorted((int(k), float(v)) for k, v in pa_tab.items() if k.isdigit())
    pa_min_yr, pa_min_val = min(pa_items, key=lambda x: x[1])
    pa_max_yr, pa_max_val = max(pa_items, key=lambda x: x[1])
    pa_min_pct = int(round(100 * pa_min_val))
    pa_max_pct = int(round(100 * pa_max_val))

    cost_vals = cost_tab["values"]
    cost_1980 = float(cost_vals["1980"]["negative"])
    cost_1985 = float(cost_vals["1985"]["negative"])
    cost_2005 = float(cost_vals["2005"]["negative"])

    # Реестр литературных записей с автоформатированием числового значения из их собственных данных
    lit_entries = [
        (
            "mpaa_average_cost_musd",
            cost_tab,
            f"${cost_1980:.1f} -> ${cost_1985:.1f} -> ${cost_2005:.1f} млн",
            f"${cost_1980:.1f} млн (1980) -> ${cost_1985:.1f} млн (1985) -> ${cost_2005:.1f} млн (2005)",
            f"{_cap_first(cost_tab['definition'])} ({_format_source_ref(cost_tab, sources_map)}).",
            _badges_from_flag(cost_tab["verified"], verification_legend),
            _format_source_ref(cost_tab, sources_map),
            True,
        ),
        (
            "pre_production_weeks",
            pt["pre_production_weeks"],
            f"{_fmt_num(pre_w)} нед.",
            None,
            _cap_first(pt["pre_production_weeks"]["note"]),
            _badges_from_flag(pt["pre_production_weeks"]["verified"], verification_legend),
            _format_source_ref(pt["pre_production_weeks"], sources_map),
            True,
        ),
        (
            "shoot_weeks_rule",
            shoot,
            f"{_fmt_num(shoot_min_base)}-{_fmt_num(shoot_max_base)} нед. ({_fmt_num(shoot_lo)}-{_fmt_num(shoot_hi)}x)",
            None,
            _cap_first(shoot["note"]),
            _badges_from_flag(shoot["verified"], verification_legend),
            _format_source_ref(shoot, sources_map),
            True,
        ),
        (
            "post_production_weeks",
            pt["post_production_weeks"],
            f"{_fmt_num(post_w)} нед.",
            None,
            _cap_first(pt["post_production_weeks"]["note"]),
            _badges_from_flag(pt["post_production_weeks"]["verified"], verification_legend),
            _format_source_ref(pt["post_production_weeks"], sources_map),
            True,
        ),
        (
            "completion_to_release_window_weeks",
            pt["completion_to_release_window_weeks"],
            f"{win_min}-{win_max} нед.",
            None,
            _cap_first(pt["completion_to_release_window_weeks"]["note"]),
            _badges_from_flag(pt["completion_to_release_window_weeks"]["verified"], verification_legend),
            _format_source_ref(pt["completion_to_release_window_weeks"], sources_map),
            True,
        ),
        (
            "rental_share_us_mpaa_pct",
            rs_tab,
            f"{rental_min:.1f}%-{rental_max:.1f}%",
            (
                f"{rs_tab['values']['1980']:.1f}% (1980) -> "
                f"{rs_tab['values']['1985']:.1f}% (1985) -> "
                f"{rs_tab['values']['2005']:.1f}% (2005)"
            ),
            _cap_first(rs_tab["note"]),
            _badges_from_flag(rs_tab["verified"], verification_legend),
            _format_source_ref(rs_tab, sources_map),
            True,
        ),
        (
            "studio_receipts_by_window_worldwide",
            win_tab,
            f"{win_tab['values']['1980']['theater_share_pct']:.1f}% -> {win_tab['values']['2005']['theater_share_pct']:.1f}%",
            (
                f"{win_tab['values']['1980']['theater_share_pct']:.1f}% (1980) -> "
                f"{win_tab['values']['1985']['theater_share_pct']:.1f}% (1985) -> "
                f"{win_tab['values']['2005']['theater_share_pct']:.1f}% (2005)"
            ),
            _cap_first(win_tab["note"]),
            _badges_from_flag(win_tab["verified"], verification_legend),
            _format_source_ref(win_tab, sources_map),
            False,  # В блоке release объединен с ancillary_windows (в where_key) во избежание дубля
        ),
        (
            "ancillary_windows, studio_receipts_by_window_worldwide",
            aw,
            f"видео +{vid_lag}, ТВ +{tv_lag} нед.",
            f"+{vid_lag} нед. (видео) и +{tv_lag} нед. (платное ТВ)",
            (
                f"{_cap_first(aw['video_lag_weeks']['note'])}; "
                f"{aw['pay_tv_lag_weeks']['note']} "
                f"(мировые доли окон - {_format_source_ref(win_tab, sources_map)})."
            ),
            _badges_from_flag(aw["video_lag_weeks"]["verified"], verification_legend),
            _format_source_ref(aw["video_lag_weeks"], sources_map),
            True,
        ),
        (
            "exhibition_terms.min_run_weeks",
            ex_tab,
            f"{min_run} нед.",
            f"{min_run} нед. (70/70/60/40%)",
            f"{_cap_first(ex_tab['split'])} ({_format_source_ref(ex_tab, sources_map)}).",
            _badges_from_flag(ex_tab["verified"], verification_legend),
            _format_source_ref(ex_tab, sources_map),
            True,
        ),
        (
            "pa_to_negative_ratio_derived",
            pa_tab,
            f"{pa_min_pct}%-{pa_max_pct}%",
            f"{pa_min_pct}%-{pa_max_pct}% (мин. {pa_min_yr} г., пик {pa_max_yr} г.)",
            _cap_first(pa_tab["note"]),
            _badges_from_flag(pa_tab["verified"], verification_legend),
            f"{_short_author_year(pa_tab['source'], sources_map)}, табл. {pa_tab['table']}, с. {cost_tab['page']}",
            True,
        ),
    ]

    # Сначала добавляем параметры model_assumptions.json, которые логически идут первыми (capital, talent),
    # либо собираем все записи и сортируем стабильно внутри блоков.
    # Чтобы соблюсти 1-owner без дублей и аккуратный порядок: сначала добавляем все из model_assumptions.json и lit_entries.
    global_order = [
        "mpaa_average_cost_musd",
        "pa_to_negative_ratio_derived",
        "exhibition_terms.min_run_weeks",
        "rental_share_us_mpaa_pct",
        "studio_receipts_by_window_worldwide",
        "ancillary_windows, studio_receipts_by_window_worldwide",
    ]
    global_by_key: dict[str, dict] = {}

    for where_key, entry, block_val, global_val, justification, badges, src_ref, include_in_block in lit_entries:
        cid = _resolve_citation_id(entry, badges, f"literature_params.json::{where_key}")
        if include_in_block:
            block_row = {
                "key": where_key.split(",")[0].strip(),
                "label": entry["label"],
                "value": block_val,
                "where_file": "literature_params.json",
                "where_key": where_key,
                "detail_label": entry["detail_label"],
                "formula": entry.get("formula"),
                "justification": justification,
                "badges": badges,
                "source_group": "literature",
            }
            if cid:
                block_row["citation_id"] = cid
            _add_block_param(entry["block"], block_row)
        if entry.get("global_table"):
            g_row = {
                "param": entry["label"],
                "value": global_val or block_val,
                "source": src_ref,
                "badges": badges,
            }
            if cid:
                g_row["citation_id"] = cid
            global_by_key[where_key] = g_row

    for gk in global_order:
        assert gk in global_by_key, f"Параметр {gk!r} не попал в global_market_params"
        global_market_params.append(global_by_key[gk])
    assert len(global_market_params) == 6, f"Ожидалось 6 глобальных параметров, получено {len(global_market_params)}"

    # 2. Параметры из model_assumptions.json (calibrated, sensitivity, structural)
    for group_name in ("structural", "sensitivity", "calibrated"):
        group = ass[group_name]
        for key, entry in group.items():
            bid = entry["block"]
            if bid == "system":
                continue
            val_str = _format_assumption_value(key, entry["value"])
            badges = _badges_from_flag(entry["provenance"], verification_legend)
            cid = _resolve_citation_id(entry, badges, f"model_assumptions.json::{group_name}.{key}")
            row = {
                "key": key,
                "label": entry["label"],
                "value": val_str,
                "where_file": "model_assumptions.json",
                "where_key": key,
                "detail_label": entry["detail_label"],
                "formula": entry.get("formula"),
                "justification": entry["justification"],
                "badges": badges,
                "source_group": group_name,
            }
            if cid:
                row["citation_id"] = cid
            _add_block_param(bid, row)
            if entry.get("scope") == "v1_stub":
                # Для компактной сводной таблицы в <dialog> берем первую смысловую клаузу канонического justification
                concise_role = re.split(r":\s+|\s*\(", entry["justification"], maxsplit=1)[0].rstrip(" ,;.") + "."
                stub_row = {
                    "key": key,
                    "param": entry["label"],
                    "value": val_str,
                    "role": concise_role,
                    "badges": badges,
                }
                if cid:
                    stub_row["citation_id"] = cid
                v1_stub_params.append(stub_row)

    assert len(v1_stub_params) == 3, f"Ожидалось 3 параметра заглушки v1.1, получено {len(v1_stub_params)}"
    stub_order = {"delta_level": 0, "decay_gamma_min_year": 1, "competition_dilution": 2}
    v1_stub_params.sort(key=lambda r: stub_order.get(r["key"], 99))

    # Упорядочим карточки внутри блоков (сначала основные параметры/формулы, затем вспомогательные)
    preferred_order = {
        "capital": ["initial_capital_years", "mpaa_average_cost_musd"],
        "talent": ["busy_through_stage", "modal_genre_persistence_scale"],
        "greenlight": ["script_rate_per_week", "launch_threshold"],
        "stages": ["pre_production_weeks", "shoot_weeks_rule", "post_production_weeks", "stage_duration_scale"],
        "calendar": ["completion_to_release_window_weeks", "rs_mean", "rs_sd"],
        "release": [
            "rental_share_us_mpaa_pct",
            "ancillary_windows",
            "exhibition_terms.min_run_weeks",
            "delta_level",
            "decay_gamma_min_year",
            "competition_dilution",
        ],
        "capital_update": ["pa_to_negative_ratio_derived", "talent_returns_to_pool_on_bankruptcy"],
    }
    for bid, order_keys in preferred_order.items():
        if bid in producer_blocks:
            order_idx = {k: i for i, k in enumerate(order_keys)}
            producer_blocks[bid].sort(key=lambda r: order_idx.get(r["key"], 999))

    # Проверка 1-owner: ни один ключ параметра не дублируется между блоками
    seen_param_keys: dict[str, str] = {}
    for bid, items in producer_blocks.items():
        for item in items:
            pk = f"{item['where_file']}::{item['key']}"
            assert pk not in seen_param_keys, (
                f"Дублирование параметра {pk!r} в блоках {seen_param_keys[pk]!r} и {bid!r}"
            )
            seen_param_keys[pk] = bid

    # Вехи Vogel (2020)
    milestone_years = ["1980", "1985", "1990", "1995", "2000", "2005"]
    vogel_milestones_table = []
    for y in milestone_years:
        c_row = cost_tab["values"][y]
        w_row = win_tab["values"][y]
        r_val = float(rs_tab["values"][y])
        pa_val = float(pa_tab[y])
        vogel_milestones_table.append(
            {
                "year": int(y),
                "negative_musd": float(c_row["negative"]),
                "pa_musd": round(float(c_row["ads"]) + float(c_row["prints"]), 1),
                "pa_ratio_pct": int(round(100 * pa_val)),
                "rental_share_pct": round(r_val, 1),
                "theater_window_pct": round(float(w_row["theater_share_pct"]), 1),
                "total_receipts_busd": float(w_row["total"]),
            }
        )

    cap_years = float(ass["sensitivity"]["initial_capital_years"]["value"])
    script_rate = float(ass["calibrated"]["script_rate_per_week"]["value"])
    peers = [base_params.profiles[m] for m in base_params.majors]
    med_n = float(np.median([pr.n_top100 for pr in peers])) if peers else 1.0
    weeks_yr = int(base_params.season.weeks_per_year)
    annual_rates = [(pr.n_top100 / med_n) * script_rate * weeks_yr for pr in peers]

    assert "vogel2020_milestones" in pdf_citations, (
        "Отсутствует vogel2020_milestones в pdf_citations"
    )

    return {
        "producer_blocks": producer_blocks,
        "global_market_params": global_market_params,
        "vogel_milestones": vogel_milestones_table,
        "v1_stub_params": v1_stub_params,
        "pdf_citations": pdf_citations,
        "verification_legend": [
            {"badge": k, "text": v} for k, v in verification_legend.items()
        ],
        "meta": {
            "literature_about": lit["_about"],
            "assumptions_about": ass["_about"],
            "stub_caveat": readme_doc["stub_caveat"],
            "vogel_tables_label": (
                f"Опорные вехи {_short_author_year('vogel2020', sources_map)}, "
                f"табл. {rs_tab['table']}, {win_tab['table']} и {cost_tab['table']}"
            ),
            "vogel_milestones_citation_id": "vogel2020_milestones",
        },
        "summary_numbers": {
            "initial_capital_years": _fmt_num(cap_years),
            "typical_cycle_weeks": typical_cycle_weeks,
            "typical_cycle_months": typical_cycle_months,
            "release_window_min": win_min,
            "release_window_max": win_max,
            "video_lag_weeks": vid_lag,
            "pay_tv_lag_weeks": tv_lag,
            "script_rate_min": int(round(min(annual_rates))),
            "script_rate_max": int(round(max(annual_rates))),
            "script_rate_base": round(script_rate * weeks_yr, 1),
        },
    }


def _build_empirical() -> dict:
    me = json.loads(MARKET_ESTIMATES.read_text(encoding="utf-8"))
    lit = json.loads(LITERATURE_PARAMS.read_text(encoding="utf-8"))

    movies = pd.read_csv(MOVIES_FILE)
    crew = pd.read_csv(REPO_ROOT / "data" / "sources" / "tmdb_crew_1982_2020.csv")
    pre = pd.read_csv(REPO_ROOT / "data" / "sources" / "imdb_talent_credits_pre1982.csv.gz")
    imdb_meta = pd.read_csv(
        REPO_ROOT / "data" / "sources" / "imdb_movies_1982_2020.csv.gz",
        usecols=["tconst", "genres"],
    )
    imdb_tconsts = set(imdb_meta["tconst"].dropna())

    confirmed_movies = int(movies["imdb_tconst"].notna().sum())
    specials = int(movies["imdb_tconst"].isna().sum())
    tv_movies = int(
        (movies["imdb_tconst"].notna() & ~movies["imdb_tconst"].isin(imdb_tconsts)).sum()
        + movies["mpaa_rating"].fillna("").str.startswith("TV").sum()
    )
    adult_titles = int(movies["genres"].fillna("").str.contains(r"\bAdult\b", case=False, regex=True).sum())

    crew_filled = int((movies["crew_unique"].fillna(0) > 0).sum())
    crew_pct = round(100.0 * crew_filled / len(movies), 1)
    crew_depts = int(sum(1 for c in crew.columns if c.startswith("dept_")))

    def _crew_med(lo: int, hi: int) -> float:
        sub = movies[(movies["year"] >= lo) & (movies["year"] <= hi) & (movies["crew_unique"] > 0)]["crew_unique"]
        return round(float(sub.median()), 1)

    m80 = movies[(movies["year"] >= 1982) & (movies["year"] <= 1989)]
    budget_cov_80s = round(100.0 * float(m80["production_budget_usd"].notna().mean()), 1)

    tropes_filled = int(movies["tropes_core"].notna().sum())
    trope_counts = movies["tropes_core"].dropna().apply(lambda s: len([x for x in str(s).split("|") if x.strip()]))
    unique_tropes = len(
        {t.strip() for s in movies["tropes_core"].dropna() for t in str(s).split("|") if t.strip()}
    )

    seas = me["run_dynamics"]["seasonality"]
    woy_list = list(range(1, 53))
    market_idx = [round(float(seas["market_size_index_by_week_of_year"][str(w)]), 3) for w in woy_list]
    market_early = [round(float(seas["market_size_index_1982_1998"][str(w)]), 3) for w in woy_list]
    market_late = [round(float(seas["market_size_index_2002_2019"][str(w)]), 3) for w in woy_list]
    openings_share = [round(float(seas["wide_openings_share_by_week_of_year"][str(w)]), 4) for w in woy_list]

    peak_summer_idx = max(range(19, 32), key=lambda i: market_idx[i])
    peak_christmas_idx = max(range(48, 52), key=lambda i: market_idx[i])
    trough_sept_idx = min(range(33, 40), key=lambda i: market_idx[i])

    gseg = me["market_structure"]["genre_segmentation_5yr"]
    periods = list(gseg["periods_5yr_order"])
    five_yr = gseg["five_year_periods"]
    decades = gseg["decades"]

    top100_5yr = {
        g: [round(100.0 * float(five_yr[p]["top100_sample"]["film_incidence"][g]), 1) for p in periods]
        for g in TOP_GENRES
    }
    imdb_5yr = {
        g: [round(100.0 * float(five_yr[p]["imdb_theatrical_1000v"]["film_incidence"][g]), 1) for p in periods]
        for g in TOP_GENRES
    }
    n_top100_5yr = [int(five_yr[p]["top100_sample"]["n_films"]) for p in periods]
    n_imdb_5yr = [int(five_yr[p]["imdb_theatrical_1000v"]["n_films"]) for p in periods]

    dec_80s = decades["1982-1989"]
    epoch_80s_top100 = {
        g: round(100.0 * float(dec_80s["top100_sample"]["film_incidence"][g]), 1) for g in TOP_GENRES
    }
    epoch_80s_imdb = {
        g: round(100.0 * float(dec_80s["imdb_theatrical_1000v"]["film_incidence"][g]), 1) for g in TOP_GENRES
    }

    mpaa_raw = me["pg13"]["rating_shares_by_year_top100"]
    years_mpaa = sorted(int(y) for y in mpaa_raw)
    mpaa_series = {
        r: [round(100.0 * float(mpaa_raw[str(y)].get(r, 0.0)), 1) for y in years_mpaa]
        for r in ("G", "PG", "PG-13", "R")
    }
    for pre_yr in (1982, 1983):
        if pre_yr in years_mpaa:
            val = mpaa_series["PG-13"][years_mpaa.index(pre_yr)]
            assert val == 0.0, f"Ожидалось PG-13 = 0% в {pre_yr} г., получено {val}%"
    pre_post = me["pg13"]["rating_shares_pre_vs_post3y"]

    vogel_vals = lit["mpaa_average_cost_musd"]["values"]
    vogel_milestones = {
        y: float(vogel_vals[y]["negative"]) for y in ("1980", "1985", "1990", "1995", "2000", "2005")
    }

    spec = me["talent"]["genre_specialization"]
    ms = me["market_structure"]

    return {
        "cleanliness": {
            "total_top100": int(len(movies)),
            "confirmed_movies": confirmed_movies,
            "theatrical_specials": specials,
            "tv_movies": tv_movies,
            "adult_titles": adult_titles,
            "genres_vocab": len(gseg["genres"]),
            "imdb_1000v_total": int(sum(n_imdb_5yr)),
            "pre1982_credits": int(len(pre)),
            "pre1982_unique_people": int(pre["nconst"].nunique()),
            "tropes_films": tropes_filled,
            "tropes_unique": unique_tropes,
            "tropes_median": round(float(trope_counts.median()), 1),
            "crew_films": crew_filled,
            "crew_pct": crew_pct,
            "crew_depts": crew_depts,
            "crew_medians": {
                "1982-1989": _crew_med(1982, 1989),
                "1990-1999": _crew_med(1990, 1999),
                "2000-2009": _crew_med(2000, 2009),
                "2010-2019": _crew_med(2010, 2019),
            },
            "budget_coverage_1982_1989_pct": budget_cov_80s,
            "majors_gross_share_1982_1989_pct": round(100.0 * float(ms["majors_gross_share_1982_1989"]["value"]), 1),
            "wide_releases_per_major_1982_1989": round(
                float(ms["wide_releases_per_major_per_year_1982_1989"]["value"]), 1
            ),
            "genre_persistence_pct": {
                "director": round(100.0 * float(spec["director"]["p_next_film_in_modal_genre"]["value"]), 1),
                "writer": round(100.0 * float(spec["writer"]["p_next_film_in_modal_genre"]["value"]), 1),
                "actor": round(100.0 * float(spec["actor"]["p_next_film_in_modal_genre"]["value"]), 1),
            },
        },
        "seasonality": {
            "woy": woy_list,
            "market_index": market_idx,
            "market_index_early": market_early,
            "market_index_late": market_late,
            "openings_share": openings_share,
            "corr_early_vs_late": round(float(seas["index_corr_1982_1998_vs_2002_2019"]), 2),
            "peak_to_trough": round(float(seas["peak_to_trough_ratio"]), 2),
            "peak_summer_woy": peak_summer_idx + 1,
            "peak_summer_val": market_idx[peak_summer_idx],
            "peak_christmas_woy": peak_christmas_idx + 1,
            "peak_christmas_val": market_idx[peak_christmas_idx],
            "trough_sept_woy": trough_sept_idx + 1,
            "trough_sept_val": market_idx[trough_sept_idx],
        },
        "genre_5yr": {
            "periods": periods,
            "genres": TOP_GENRES,
            "n_top100": n_top100_5yr,
            "n_imdb": n_imdb_5yr,
            "top100": top100_5yr,
            "imdb": imdb_5yr,
            "epoch_1982_1989_top100": epoch_80s_top100,
            "epoch_1982_1989_imdb": epoch_80s_imdb,
        },
        "mpaa_by_year": {
            "years": years_mpaa,
            "series": mpaa_series,
            "pre_pg13": {r: round(100.0 * float(pre_post["pre"][r]["film_share"]), 1) for r in ("G", "PG", "PG-13", "R")},
            "post_3y": {
                r: round(100.0 * float(pre_post["post_3y"][r]["film_share"]), 1) for r in ("G", "PG", "PG-13", "R")
            },
        },
        "vogel_costs_musd": vogel_milestones,
    }


def _compute_block_stats(
    studio_count: int,
    empirical: dict,
    reference_params: dict,
    scenarios: dict,
) -> dict[str, str]:
    """Вычисляет краткие эмпирические и симуляционные сводки для 15 блоков из живых данных."""
    cl = empirical["cleanliness"]
    seas = empirical["seasonality"]
    sn = reference_params["summary_numbers"]
    base_sum = scenarios["base"]["summary"]
    stress = scenarios["stress_1y"]
    stress_sum = stress["summary"]
    bankrupts = sorted(
        [s for s in stress["studios"] if not s["alive"] and s["bankrupt_week"] is not None],
        key=lambda s: s["bankrupt_week"],
    )
    bankrupt_desc = ", ".join(f"{s['name']} (нед. {s['bankrupt_week']})" for s in bankrupts)

    return {
        "capital": (
            f"{studio_count} крупных студий: {cl['majors_gross_share_1982_1989_pct']}% кассы топ-100 в {EPOCH} гг. "
            f"(~{cl['wide_releases_per_major_1982_1989']} широких релизов/год на студию)."
        ),
        "talent": (
            f"Предыстория до 1982 г.: {_fmt_int_ru(cl['pre1982_credits'])} записей по "
            f"{_fmt_int_ru(cl['pre1982_unique_people'])} уникальным участникам; "
            f"повторный жанр: режиссеры {cl['genre_persistence_pct']['director']}%, "
            f"сценаристы {cl['genre_persistence_pct']['writer']}%, актеры {cl['genre_persistence_pct']['actor']}%."
        ),
        "crew": (
            f"Титры TMDB: {_fmt_int_ru(cl['crew_films'])} из {_fmt_int_ru(cl['total_top100'])} фильмов "
            f"({cl['crew_pct']}%, {cl['crew_depts']} цехов); медиана: "
            f"{cl['crew_medians']['1982-1989']} (1980-е) -> {cl['crew_medians']['2000-2009']} (2000-е) -> "
            f"{cl['crew_medians']['2010-2019']} (2010-е)."
        ),
        "greenlight": (
            f"Ориентир {EPOCH} гг.: ~{cl['wide_releases_per_major_1982_1989']} релизов/год на студию; "
            f"база IMDb от 1\u00A0000 голосов - {_fmt_int_ru(cl['imdb_1000v_total'])} фильмов."
        ),
        "vector": (
            f"Словарь: {cl['genres_vocab']} жанр IMDb; ядро тропов: {_fmt_int_ru(cl['tropes_films'])} фильмов "
            f"({_fmt_int_ru(cl['tropes_unique'])} уникальных тропов, медиана {cl['tropes_median']} на фильм)."
        ),
        "stages": (
            f"Типовой цикл: ~{sn['typical_cycle_weeks']} нед. (~{sn['typical_cycle_months']} мес.), "
            f"далее окно выбора премьеры {sn['release_window_min']}-{sn['release_window_max']} нед."
        ),
        "calendar": (
            f"Пики 1982-2019: лето (нед. {seas['peak_summer_woy']}, {seas['peak_summer_val']}), "
            f"Рождество (нед. {seas['peak_christmas_woy']}, {seas['peak_christmas_val']}); "
            f"спад: сентябрь (нед. {seas['trough_sept_woy']}, {seas['trough_sept_val']}, "
            f"размах {seas['peak_to_trough']}x, корр. эпох {seas['corr_early_vs_late']})."
        ),
        "release": (
            f"Базовый прогон {EPOCH}: {_fmt_int_ru(base_sum['total_films'])} релизов, "
            f"корреляция сезонности кассы с данными 1982-2019 = {base_sum['seasonality_corr']:.2f}."
        ),
        "capital_update": (
            f"Стресс-тест (горизонт 1 год): банкротств {stress_sum['bankrupt_count']} из {stress_sum['total_studios']}"
            + (f" ({bankrupt_desc})" if bankrupt_desc else "")
            + f", отменено {_fmt_int_ru(stress_sum['cancelled_projects_on_bankruptcy'])} проектов, "
            f"возвращено {_fmt_int_ru(stress_sum['talents_returned_on_bankruptcy'])} талантов."
        ),
        "fb_eval": (
            f"Подготовлено в витрине: {_fmt_int_ru(cl['tropes_unique'])} сюжетных тропов и оценки IMDb для "
            f"{_fmt_int_ru(cl['confirmed_movies'])} подтвержденных кинофильмов "
            f"({_fmt_int_ru(cl['tv_movies'])} телефильмов)."
        ),
        "fb_shift": (
            f"Стартовая репутационная и кассовая база: {_fmt_int_ru(cl['pre1982_unique_people'])} участников "
            f"({_fmt_int_ru(cl['pre1982_credits'])} записей до 1982 г.)."
        ),
        "fb_return": (
            f"База пула: {_fmt_int_ru(cl['pre1982_unique_people'])} участников до 1982 г. и "
            f"{_fmt_int_ru(cl['total_top100'])} фильмов топ-100 с ежегодным обновлением."
        ),
        "fmt_cinema": (
            f"Витрина: {_fmt_int_ru(cl['confirmed_movies'])} кинофильмов + "
            f"{_fmt_int_ru(cl['theatrical_specials'])} спецпоказов ({_fmt_int_ru(cl['tv_movies'])} телефильмов); "
            f"базовый прогон {EPOCH}: {_fmt_int_ru(base_sum['total_films'])} релизов."
        ),
        "fmt_tv": (
            f"Чистота киновыборки v1.1: {_fmt_int_ru(cl['tv_movies'])} телефильмов и "
            f"{_fmt_int_ru(cl['adult_titles'])} записей Adult в витрине {_fmt_int_ru(cl['total_top100'])} фильмов."
        ),
        "fmt_streaming": (
            f"Опорная доковидная сезонность (1982-2019 без 2020 г.): размах {seas['peak_to_trough']}x, "
            f"межэпохальная корреляция {seas['corr_early_vs_late']:.2f}."
        ),
    }


def main() -> None:
    lit_raw = json.loads(LITERATURE_PARAMS.read_text(encoding="utf-8"))
    ass_raw = json.loads(MODEL_ASSUMPTIONS.read_text(encoding="utf-8"))
    seed = int(ass_raw["run"]["base_seed"]["value"])

    csv_headers, json_files, json_keys_by_file = _load_data_catalog()

    readme_doc = _parse_readme()
    macro_doc = _parse_methodology()
    producer_doc, data_sources_by_block, scenario_meta, producer_connections = _parse_producer_model(
        csv_headers, json_files, json_keys_by_file, lit_raw["sources"]
    )
    data_market_doc = _parse_data_and_market()

    sources = load_sources()
    base_params = build_model_params(EPOCH, sources)
    template = build_template(base_params)
    empirical = _build_empirical()
    reference_params = _build_reference_params(
        base_params, empirical, readme_doc, csv_headers, json_files, json_keys_by_file
    )
    emp_season = empirical["seasonality"]["market_index"]

    scenarios = {
        "base": _run_scenario(
            scenario_id="base",
            title=scenario_meta["base"]["title"],
            description=scenario_meta["base"]["description"],
            seed=seed,
            sources=sources,
            template=template,
            empirical_season=emp_season,
            sensitivity_override=None,
            genre_weight_source="studio_profile",
        ),
        "stress_1y": _run_scenario(
            scenario_id="stress_1y",
            title=scenario_meta["stress_1y"]["title"],
            description=scenario_meta["stress_1y"]["description"],
            seed=seed,
            sources=sources,
            template=template,
            empirical_season=emp_season,
            sensitivity_override={"initial_capital_years": 1.0},
            genre_weight_source="studio_profile",
        ),
        "imdb_weights": _run_scenario(
            scenario_id="imdb_weights",
            title=scenario_meta["imdb_weights"]["title"],
            description=scenario_meta["imdb_weights"]["description"],
            seed=seed,
            sources=sources,
            template=template,
            empirical_season=emp_season,
            sensitivity_override=None,
            genre_weight_source="imdb_population",
        ),
    }

    block_stats = _compute_block_stats(len(base_params.majors), empirical, reference_params, scenarios)
    for bid in ALL_15_BLOCK_IDS:
        producer_doc["blocks"][bid]["stat"] = block_stats[bid]

    weeks_total = len(scenarios["base"]["weekly"]["week"])
    payload = {
        "meta": {
            "epoch": EPOCH,
            "seed": seed,
            "weeks_total": weeks_total,
            "studio_order": list(base_params.majors),
            "studio_colors": STUDIO_COLORS,
            "top_genres": TOP_GENRES,
        },
        "docs": {
            "site": readme_doc,
            "macro": macro_doc,
            "producer": producer_doc,
            "data_and_market": data_market_doc,
        },
        "scenarios": scenarios,
        "empirical": empirical,
        "reference_params": reference_params,
        "data_sources_by_block": data_sources_by_block,
        "producer_connections": producer_connections,
    }

    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    bad_typo = FORBIDDEN_TYPO_RE.findall(serialized)
    assert not bad_typo, f"Найдены запрещенные типографические символы в data.js: {sorted(set(bad_typo))!r}"

    out_path = SITE_DIR / "data.js"
    out_path.write_text(f"window.ABM_SITE_DATA = {serialized};\n", encoding="utf-8")

    # Автоматический cache-busting (?v=<sha256[:8]>) для styles.css, data.js и app.js в site/index.html
    index_path = SITE_DIR / "index.html"
    if index_path.exists():
        html_text = index_path.read_text(encoding="utf-8")
        for asset in ("styles.css", "data.js", "app.js"):
            asset_hash = hashlib.sha256((SITE_DIR / asset).read_bytes()).hexdigest()[:8]
            html_text = re.sub(
                rf'(\./{re.escape(asset)})(?:\?v=[0-9a-f]{{8}})?',
                rf'\1?v={asset_hash}',
                html_text,
            )
        index_path.write_text(html_text, encoding="utf-8")

    print(f"Wrote {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    print(
        f"  SSOT checks OK: macro_versions={len(macro_doc['versions'])}, "
        f"macro_nodes={len(macro_doc['nodes'])}, "
        f"producer_blocks={len(producer_doc['blocks'])}, "
        f"producer_connections={len(producer_connections['edges'])}, "
        f"param_blocks={len(reference_params['producer_blocks'])}, "
        f"verified_fields={producer_doc['verified_fields_count']}, "
        f"global_params={len(reference_params['global_market_params'])}, "
        f"stub_params={len(reference_params['v1_stub_params'])}, "
        f"pdf_citations={len(reference_params['pdf_citations'])}"
    )
    for sid, sc in scenarios.items():
        s = sc["summary"]
        print(
            f"  [{sid}] films={s['total_films']} (maj={s['major_films']}, ind={s['indep_films']}), "
            f"alive={s['alive_count']}/{s['total_studios']}, bankrupt={s['bankrupt_count']}, "
            f"cancelled={s['cancelled_projects_on_bankruptcy']}, returned_talents={s['talents_returned_on_bankruptcy']}, "
            f"season_r={s['seasonality_corr']}"
        )


if __name__ == "__main__":
    main()
