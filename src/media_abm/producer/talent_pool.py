"""Пул талантов: режиссеры, сценаристы и актеры по nconst IMDb."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from ..entities import Role, Talent, Team
from ..params import IMDB_MOVIES, IMDB_PRE, MOVIES_FILE, ModelParams

ROLE_ORDER = [Role.DIRECTOR, Role.WRITER, Role.ACTOR]
TEAM_TROPE_WEIGHT = 0.5


def split_ids(value) -> list[str]:
    """Список nconst из строки с разделителем | без дублей с сохранением порядка."""
    if not isinstance(value, str) or not value.strip():
        return []
    seen, out = set(), []
    for p in value.replace(";", "|").split("|"):
        p = p.strip()
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def split_pipe(value) -> list[str]:
    """Список непустых уникальных токенов из строки с разделителем | с сохранением порядка."""
    if not isinstance(value, str) or not value.strip():
        return []
    seen, out = set(), []
    for part in value.split("|"):
        token = part.strip()
        if token and token not in seen:
            seen.add(token)
            out.append(token)
    return out


def genre_key(name: str) -> str:
    """Ключ сопоставления жанров витрины (SciFi) и IMDb (Sci-Fi)."""
    return re.sub(r"[^a-z]", "", name.lower())


def split_genres(value) -> list[str]:
    if not isinstance(value, str) or not value.strip():
        return []
    return [g.strip() for g in value.replace(";", "|").replace(",", "|").split("|") if g.strip()]


@lru_cache(maxsize=None)
def _imdb_movies() -> pd.DataFrame:
    return pd.read_csv(
        IMDB_MOVIES,
        usecols=["tconst", "year", "genres", "imdb_rating", "num_votes", "director_nconsts", "writer_nconsts", "cast_nconsts"],
    ).rename(columns={"imdb_rating": "average_rating"})


@lru_cache(maxsize=None)
def _imdb_pre() -> pd.DataFrame:
    return pd.read_csv(IMDB_PRE).rename(columns={"imdb_rating": "average_rating"})


@lru_cache(maxsize=None)
def _movies_processed() -> pd.DataFrame:
    return pd.read_csv(MOVIES_FILE)


def _credit_rows(m: pd.DataFrame, top_n: int) -> pd.DataFrame:
    """Записи (nconst, role, tconst, year, rating, genres) из каталога IMDb: режиссеры и сценаристы все, актеры первые top_n."""
    recs = []
    for row in m.itertuples(index=False):
        for nc in split_ids(row.director_nconsts):
            recs.append((nc, Role.DIRECTOR.value, row.tconst, row.year, row.average_rating, row.genres))
        for nc in split_ids(row.writer_nconsts):
            recs.append((nc, Role.WRITER.value, row.tconst, row.year, row.average_rating, row.genres))
        for nc in split_ids(row.cast_nconsts)[:top_n]:
            recs.append((nc, Role.ACTOR.value, row.tconst, row.year, row.average_rating, row.genres))
    return pd.DataFrame(recs, columns=["nconst", "role", "tconst", "year", "rating", "genres"])


@dataclass
class PoolTemplate:
    """Неизменяемое начальное состояние пула для эпохи (строится один раз и копируется на прогон)."""

    nconst: list[str]
    role: np.ndarray  # индекс в ROLE_ORDER
    person: np.ndarray
    n_persons: int
    n_prior: np.ndarray
    rating_sum: np.ndarray
    rating_cnt: np.ndarray
    cash_sum: np.ndarray
    cash_cnt: np.ndarray
    genre_w: np.ndarray
    genre_films: np.ndarray
    genres: list[str]
    genre_index: dict[str, int]
    writers_count_p: np.ndarray  # распределение числа сценаристов в команде (позиция = число)
    cast_count_p: np.ndarray
    genre_trope_weights: dict[str, dict[str, float]]
    trope_count_p: np.ndarray
    global_trope_weights: dict[str, float]


@lru_cache(maxsize=None)
def _build_template_cached(start_year: int, end_year: int, top_n: int, min_votes: int) -> PoolTemplate:
    d = _movies_processed()
    ep = d[(d["year"] >= start_year) & (d["year"] <= end_year)]
    entries: dict[tuple[str, int], int] = {}
    order: list[tuple[str, int]] = []

    def add(nc: str, role: Role):
        key = (nc, ROLE_ORDER.index(role))
        if key not in entries:
            entries[key] = len(order)
            order.append(key)

    writers_counts, cast_counts = [], []
    for row in ep.itertuples(index=False):
        for nc in split_ids(row.director_nconsts):
            add(nc, Role.DIRECTOR)
        ws_all = split_ids(row.writer_nconsts)
        cs = split_ids(row.cast_nconsts)[:top_n]
        for nc in ws_all:
            add(nc, Role.WRITER)
        for nc in cs:
            add(nc, Role.ACTOR)
        if ws_all:
            writers_counts.append(min(len(ws_all), top_n))
        if cs:
            cast_counts.append(len(cs))

    nconst = [k[0] for k in order]
    role = np.asarray([k[1] for k in order], dtype=int)
    persons: dict[str, int] = {}
    person = np.asarray([persons.setdefault(nc, len(persons)) for nc in nconst], dtype=int)

    # История до года старта: каталог IMDb (с 1982) и до-1982 фильмография, фильмы с min_votes+ голосов
    m = _imdb_movies()
    m = m[(m["year"] < start_year) & (m["num_votes"] >= min_votes)]
    hist = _credit_rows(m, top_n)
    pre = _imdb_pre()
    pre = pre[(pre["year"] < start_year) & (pre["num_votes"].fillna(0) >= min_votes)]
    hist = pd.concat(
        [hist, pre.rename(columns={"average_rating": "rating"})[["nconst", "role", "tconst", "year", "rating", "genres"]]],
        ignore_index=True,
    ).drop_duplicates(subset=["nconst", "role", "tconst"])
    hist["role_i"] = hist["role"].map({r.value: i for i, r in enumerate(ROLE_ORDER)})
    hist["entry"] = [entries.get((nc, ri), -1) for nc, ri in zip(hist["nconst"], hist["role_i"])]
    hist = hist[hist["entry"] >= 0]

    # Жанровый словарь: жанры IMDb истории и жанры каталога
    vocab: dict[str, str] = {}
    for gs in hist["genres"].dropna().unique():
        for g in split_genres(gs):
            vocab.setdefault(genre_key(g), g)
    for gs in d["genres"].dropna().unique():
        for g in split_genres(gs):
            vocab.setdefault(genre_key(g), g)
    genres = sorted(vocab.values())
    genre_index = {genre_key(g): i for i, g in enumerate(genres)}

    n = len(order)
    n_prior = np.zeros(n, dtype=int)
    rating_sum = np.zeros(n)
    rating_cnt = np.zeros(n, dtype=int)
    genre_w = np.zeros((n, len(genres)))
    genre_films = np.zeros(n, dtype=int)
    for row in hist.itertuples(index=False):
        e = row.entry
        n_prior[e] += 1
        if pd.notna(row.rating):
            rating_sum[e] += float(row.rating)
            rating_cnt[e] += 1
        gl = split_genres(row.genres)
        if gl:
            genre_films[e] += 1
            for g in gl:
                genre_w[e, genre_index[genre_key(g)]] += 1 / len(gl)

    # Кассовая история: фильмы топ-100 до года старта (ln доли в сумме сборов топ-100 года)
    cash_sum = np.zeros(n)
    cash_cnt = np.zeros(n, dtype=int)
    prev = d[d["year"] < start_year].dropna(subset=["domestic_gross_usd"])
    if len(prev):
        share = np.log(prev["domestic_gross_usd"] / prev.groupby("year")["domestic_gross_usd"].transform("sum"))
        for row, ls in zip(prev.itertuples(index=False), share):
            ids = [(nc, Role.DIRECTOR) for nc in split_ids(row.director_nconsts)]
            ids += [(nc, Role.WRITER) for nc in split_ids(row.writer_nconsts)]
            ids += [(nc, Role.ACTOR) for nc in split_ids(row.cast_nconsts)[:top_n]]
            for nc, r in ids:
                e = entries.get((nc, ROLE_ORDER.index(r)))
                if e is not None:
                    cash_sum[e] += ls
                    cash_cnt[e] += 1

    def dist(counts: list[int]) -> np.ndarray:
        c = np.bincount(np.asarray(counts, dtype=int), minlength=top_n + 1).astype(float)
        return c / c.sum()

    # Эмпирические частоты сюжетных тропов tropes_core по жанрам (фильмы <= end_year)
    tropes_slice = d[d["year"] <= end_year]
    raw_genre_tropes: dict[str, Counter[str]] = defaultdict(Counter)
    global_tropes: Counter[str] = Counter()
    trope_counts: list[int] = []
    for row in tropes_slice.itertuples(index=False):
        ts = split_pipe(getattr(row, "tropes_core", ""))
        if not ts:
            continue
        trope_counts.append(len(ts))
        for t in ts:
            global_tropes[t] += 1
        for g in split_genres(row.genres):
            gk = genre_key(g)
            for t in ts:
                raw_genre_tropes[gk][t] += 1

    def _normalize_counter(cnt: Counter[str]) -> dict[str, float]:
        tot = float(sum(cnt.values()))
        if tot <= 0.0:
            return {}
        return {k: cnt[k] / tot for k in sorted(cnt)}

    genre_trope_weights = {gk: _normalize_counter(cnt) for gk, cnt in sorted(raw_genre_tropes.items())}
    global_trope_weights = _normalize_counter(global_tropes)
    if trope_counts:
        tc = np.bincount(np.asarray(trope_counts, dtype=int)).astype(float)
        trope_count_p = tc / tc.sum()
    else:
        trope_count_p = np.asarray([0.0, 1.0], dtype=float)

    return PoolTemplate(
        nconst=nconst, role=role, person=person, n_persons=len(persons), n_prior=n_prior, rating_sum=rating_sum,
        rating_cnt=rating_cnt, cash_sum=cash_sum, cash_cnt=cash_cnt, genre_w=genre_w, genre_films=genre_films,
        genres=genres, genre_index=genre_index, writers_count_p=dist(writers_counts), cast_count_p=dist(cast_counts),
        genre_trope_weights=genre_trope_weights, trope_count_p=trope_count_p, global_trope_weights=global_trope_weights,
    )


def build_template(params: ModelParams) -> PoolTemplate:
    return _build_template_cached(
        params.epoch.start_year,
        params.epoch.end_year,
        params.team_top_n,
        params.imdb_min_votes,
    )


def pool_coverage(params: ModelParams) -> dict[str, float]:
    """Доля людей с фильмами min_votes+ голосов IMDb эпохи (в той же роли), попавших в пул."""
    t = build_template(params)
    m = _imdb_movies()
    m = m[(m["year"] >= params.epoch.start_year) & (m["year"] <= params.epoch.end_year) & (m["num_votes"] >= params.imdb_min_votes)]
    rows = _credit_rows(m, params.team_top_n)
    pool_keys = {(nc, ROLE_ORDER[r].value) for nc, r in zip(t.nconst, t.role)}
    out = {}
    for r in ROLE_ORDER:
        ids = set(rows.loc[rows["role"] == r.value, "nconst"])
        out[r.value] = len([i for i in ids if (i, r.value) in pool_keys]) / len(ids)
        out[f"{r.value}_n_imdb"] = len(ids)
        out[f"{r.value}_n_pool"] = int((t.role == ROLE_ORDER.index(r)).sum())
    return out


class TalentPool:
    """Изменяемое состояние пула в одном прогоне."""

    def __init__(
        self,
        template: PoolTemplate,
        params: ModelParams,
        start_week: int,
        pool_fraction: float = 1.0,
        rng: np.random.Generator | None = None,
    ):
        self.t = template
        self.params = params
        self.role = template.role
        self.person = template.person
        self.n_prior = template.n_prior.copy()
        self.rating_sum = template.rating_sum.copy()
        self.rating_cnt = template.rating_cnt.copy()
        self.cash_sum = template.cash_sum.copy()
        self.cash_cnt = template.cash_cnt.copy()
        self.genre_w = template.genre_w.copy()
        self.genre_films = template.genre_films.copy()
        self.busy_until = np.full(template.n_persons, start_week - 1, dtype=int)
        if pool_fraction < 1.0:
            gen = np.random.default_rng(0) if rng is None else rng
            k_persons = max(1, min(template.n_persons, int(round(template.n_persons * pool_fraction))))
            active_person = np.zeros(template.n_persons, dtype=bool)
            active_person[gen.choice(template.n_persons, size=k_persons, replace=False)] = True
            min_per_role = params.team_top_n * 2
            for ri in range(len(ROLE_ORDER)):
                role_entries = np.flatnonzero(template.role == ri)
                active_cnt = int(active_person[template.person[role_entries]].sum())
                if active_cnt < min_per_role:
                    inactive_persons = np.unique(template.person[role_entries[~active_person[template.person[role_entries]]]])
                    need = min(min_per_role - active_cnt, len(inactive_persons))
                    if need > 0:
                        active_person[gen.choice(inactive_persons, size=need, replace=False)] = True
            self.active_entry = active_person[self.person]
        else:
            self.active_entry = np.ones(len(template.nconst), dtype=bool)
        self._pending_films: list[tuple[int, list[int], float, list[str]]] = []
        self._pending_cash: list[tuple[int, list[int], float]] = []
        self.films_made = np.zeros(len(template.nconst), dtype=int)
        mu = params.gross.centering
        self._mu = mu
        gc = params.gross.coefs
        self._score_coefs = {
            Role.DIRECTOR: (gc["ln1p_dir_n_prior"], gc["dir_rating_prior_has"], gc["dir_rating_prior_c"], gc["dir_cash_prior_has"],
                            gc["dir_cash_prior_c"], mu["dir_rating_prior"], mu["dir_cash_prior"]),
            Role.WRITER: (gc["ln1p_wri_n_prior_max"], gc["wri_rating_prior_mean_has"], gc["wri_rating_prior_mean_c"],
                          gc["wri_cash_prior_max_has"], gc["wri_cash_prior_max_c"], mu["wri_rating_prior_mean"], mu["wri_cash_prior_max"]),
            Role.ACTOR: (gc["ln1p_cast_n_prior_max"], gc["cast_rating_prior_mean_has"], gc["cast_rating_prior_mean_c"],
                         gc["cast_cash_prior_max_has"], gc["cast_cash_prior_max_c"], mu["cast_rating_prior_mean"], mu["cast_cash_prior_max"]),
        }

    # --- состояние и снимки -------------------------------------------------
    def __len__(self) -> int:
        return len(self.t.nconst)

    def rating_mean(self, e) -> np.ndarray:
        e = np.asarray(e)
        cnt = self.rating_cnt[e]
        return np.where(cnt > 0, self.rating_sum[e] / np.maximum(cnt, 1), np.nan)

    def cash_mean(self, e) -> np.ndarray:
        e = np.asarray(e)
        cnt = self.cash_cnt[e]
        return np.where(cnt > 0, self.cash_sum[e] / np.maximum(cnt, 1), np.nan)

    def talent(self, e: int) -> Talent:
        w = self.genre_w[e]
        aff = {self.t.genres[i]: float(w[i]) for i in np.flatnonzero(w)}
        rep = self.rating_mean([e])[0]
        cash = self.cash_mean([e])[0]
        return Talent(
            nconst=self.t.nconst[e], role=ROLE_ORDER[self.role[e]], busy_until=int(self.busy_until[self.person[e]]),
            n_prior=int(self.n_prior[e]), reputation_index=None if np.isnan(rep) else float(rep),
            cash_index=None if np.isnan(cash) else float(cash), genre_affinity=aff,
        )

    def is_available(self, e: int, week: int) -> bool:
        return bool(self.active_entry[e] and self.busy_until[self.person[e]] < week)

    def genre_indices(self, genres: tuple[str, ...]) -> np.ndarray:
        return np.asarray([self.t.genre_index[genre_key(g)] for g in genres], dtype=int)

    def sample_tropes(
        self,
        genres: tuple[str, ...],
        team: Team | None,
        rng: np.random.Generator,
    ) -> tuple[str, ...]:
        """Сэмплирует сюжетные тропы (tropes_core) условно на жанрах проекта и специализации команды."""
        genre_weights: dict[str, float] = {}
        for g in genres:
            gk = genre_key(g)
            genre_weights[gk] = genre_weights.get(gk, 0.0) + 1.0
        if team is not None:
            for e in team.all_entries():
                if self.genre_films[e] > 0:
                    modal_g = self.t.genres[int(np.argmax(self.genre_w[e]))]
                    mgk = genre_key(modal_g)
                    genre_weights[mgk] = genre_weights.get(mgk, 0.0) + TEAM_TROPE_WEIGHT

        trope_scores: dict[str, float] = {}
        for gk, gw in genre_weights.items():
            dist = self.t.genre_trope_weights.get(gk)
            if not dist:
                continue
            for trope, freq in dist.items():
                trope_scores[trope] = trope_scores.get(trope, 0.0) + gw * freq

        if not trope_scores:
            trope_scores = dict(self.t.global_trope_weights)
        if not trope_scores:
            return ()

        cand = sorted(trope_scores)
        p = np.asarray([trope_scores[t] for t in cand], dtype=float)
        total = float(p.sum())
        if total <= 0.0:
            return ()
        p /= total

        k = int(rng.choice(len(self.t.trope_count_p), p=self.t.trope_count_p))
        k = max(1, min(k, len(cand)))
        chosen = rng.choice(len(cand), size=k, replace=False, p=p)
        return tuple(cand[int(i)] for i in chosen)

    # --- найм ------------------------------------------------------------------
    def individual_score(self, role: Role, e: np.ndarray) -> np.ndarray:
        """Вклад таланта в ожидаемый ln сборов при найме в команду (коэффициенты gross_with_budget_season)."""
        c_n, c_rh, c_r, c_ch, c_c, mu_r, mu_c = self._score_coefs[role]
        rep = self.rating_mean(e)
        cash = self.cash_mean(e)
        has_r = ~np.isnan(rep)
        has_c = ~np.isnan(cash)
        return (np.where(has_c, c_n * np.log1p(self.n_prior[e]), 0.0) + c_rh * has_r
                + c_r * np.where(has_r, rep - mu_r, 0.0) + c_ch * has_c + c_c * np.where(has_c, cash - mu_c, 0.0))

    def select(self, role: Role, k: int, week: int, genres: tuple[str, ...], rng: np.random.Generator,
               exclude_persons: set[int] | None = None) -> list[int]:
        """Выбор k свободных талантов роли под жанры проекта.

        Кандидаты - свободные на неделе week. Для каждого из k мест в команде с вероятностью
        ``min(1.0, max(0.0, modal_genre_persistence[role] * sensitivity.modal_genre_persistence_scale))``
        отбор ограничивается кандидатами без жанровой истории или с модальным жанром среди жанров
        проекта; иначе рассматриваются все свободные кандидаты роли. Внутри выбранного подмножества
        берется лучший по ``individual_score``, равные значения упорядочиваются случайно.
        """
        if k <= 0:
            return []
        ri = ROLE_ORDER.index(role)
        cand = np.flatnonzero(self.active_entry & (self.role == ri) & (self.busy_until[self.person] < week))
        if exclude_persons:
            cand = cand[~np.isin(self.person[cand], list(exclude_persons))]
        if len(cand) == 0:
            return []
        gi = self.genre_indices(genres)
        no_hist = self.genre_films[cand] == 0
        modal = np.argmax(self.genre_w[cand], axis=1)
        fit = no_hist | np.isin(modal, gi)
        score = self.individual_score(role, cand)
        pm = min(1.0, max(0.0, self.params.modal_genre_persistence[role.value] * self.params.sensitivity.modal_genre_persistence_scale))
        chosen, seen = [], set(exclude_persons or ())
        for _ in range(k):
            use_fit = (rng.random() < pm) and fit.any()
            sub = np.flatnonzero(fit) if use_fit else np.arange(len(cand))
            order = np.lexsort((rng.random(len(sub)), -score[sub]))
            for idx in order:
                e = int(cand[sub[idx]])
                p = int(self.person[e])
                if p not in seen:
                    chosen.append(e)
                    seen.add(p)
                    break
        return chosen

    def occupy(self, entries: list[int], until_week: int) -> None:
        for e in entries:
            p = self.person[e]
            self.busy_until[p] = max(int(self.busy_until[p]), int(until_week))

    def free(self, entries: list[int], week: int) -> None:
        """Освобождает людей с недели week (используется при отмене проекта)."""
        for e in entries:
            p = self.person[e]
            self.busy_until[p] = min(int(self.busy_until[p]), week - 1)

    # --- признаки команды -------------------------------------------------------
    def team_features(self, team: Team) -> dict[str, float]:
        """Признаки истории команды в определениях оценки talent.history_effects (по истории до текущего года)."""
        mu = self._mu
        f: dict[str, float] = {}

        def one(prefix: str, entries: list[int], rating_key: str, cash_key: str, n_name: str, agg_rating, agg_cash):
            if entries:
                e = np.asarray(entries)
                n_max = int(self.n_prior[e].max())
                rep = self.rating_mean(e)
                cash = self.cash_mean(e)
                r_val = agg_rating(rep) if np.isfinite(rep).any() else np.nan
                c_val = agg_cash(cash) if np.isfinite(cash).any() else np.nan
            else:
                n_max, r_val, c_val = 0, np.nan, np.nan
            f[n_name] = float(np.log1p(n_max))
            f[f"{prefix}{rating_key}_has"] = float(np.isfinite(r_val))
            f[f"{prefix}{rating_key}_c"] = float(r_val - mu[f"{prefix}{rating_key}"]) if np.isfinite(r_val) else 0.0
            f[f"{prefix}{cash_key}_has"] = float(np.isfinite(c_val))
            f[f"{prefix}{cash_key}_c"] = float(c_val - mu[f"{prefix}{cash_key}"]) if np.isfinite(c_val) else 0.0

        one("dir_", team.director[:1], "rating_prior", "cash_prior", "ln1p_dir_n_prior", np.nanmean, np.nanmax)
        one("cast_", team.cast, "rating_prior_mean", "cash_prior_max", "ln1p_cast_n_prior_max", np.nanmean, np.nanmax)
        one("wri_", team.writers, "rating_prior_mean", "cash_prior_max", "ln1p_wri_n_prior_max", np.nanmean, np.nanmax)
        return f

    # --- обновление истории ---------------------------------------------------------
    def record_release(self, team: Team, year: int, quality: float, genres: tuple[str, ...]) -> None:
        self._pending_films.append((year, team.all_entries(), float(quality), list(genres)))

    def record_top100(self, entries: list[int], year: int, ln_share: float) -> None:
        self._pending_cash.append((year, list(entries), float(ln_share)))

    def advance_to_year(self, year: int) -> None:
        """Применяет накопленную историю фильмов годов < year."""
        keep = []
        for y, entries, q, genres in self._pending_films:
            if y < year:
                gi = self.genre_indices(tuple(genres))
                for e in entries:
                    self.n_prior[e] += 1
                    self.rating_sum[e] += q
                    self.rating_cnt[e] += 1
                    self.films_made[e] += 1
                    if len(gi):
                        self.genre_films[e] += 1
                        self.genre_w[e, gi] += 1 / len(gi)
            else:
                keep.append((y, entries, q, genres))
        self._pending_films = keep
        keep_c = []
        for y, entries, ls in self._pending_cash:
            if y < year:
                for e in entries:
                    self.cash_sum[e] += ls
                    self.cash_cnt[e] += 1
            else:
                keep_c.append((y, entries, ls))
        self._pending_cash = keep_c

    def flush_all(self) -> None:
        years = [y for y, *_ in self._pending_films] + [y for y, *_ in self._pending_cash]
        if years:
            self.advance_to_year(max(years) + 1)

    # --- метрики ---------------------------------------------------------------------
    def main_genre_share(self, role: Role, min_films: int) -> float:
        """Средняя доля главного жанра у талантов роли с min_films+ фильмами с жанрами."""
        ri = ROLE_ORDER.index(role)
        m = self.active_entry & (self.role == ri) & (self.genre_films >= min_films)
        if not m.any():
            m = (self.role == ri) & (self.genre_films >= min_films)
        w = self.genre_w[m]
        return float(np.mean(w.max(axis=1) / w.sum(axis=1)))
