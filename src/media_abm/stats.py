"""Статистические примитивы: распределения, концентрация, хвосты и регрессии."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from scipy import optimize, stats

DEFAULT_TAIL_MIN_N = 50
DEFAULT_TAIL_XMIN_GRID = 400
MAX_ITER_MLE = 5000
SIGMA_CLIP_EPS = 1e-6


def gini(values: np.ndarray | Sequence[float]) -> float:
    """Коэффициент Джини неотрицательной выборки."""
    x = np.sort(np.asarray(values, dtype=float))
    x = x[np.isfinite(x) & (x >= 0)]
    n = len(x)
    if n < 2 or x.sum() <= 0:
        return float("nan")
    i = np.arange(1, n + 1)
    return float(((2 * i - n - 1) * x).sum() / (n * x.sum()))


def top_share(values: np.ndarray | Sequence[float], frac: float) -> float:
    """Доля суммы, приходящаяся на верхние frac (доля) наблюдений."""
    x = np.sort(np.asarray(values, dtype=float))[::-1]
    if len(x) == 0 or x.sum() <= 0:
        return float("nan")
    k = max(1, int(round(frac * len(x))))
    return float(x[:k].sum() / x.sum())


def powerlaw_alpha(
    values: np.ndarray | Sequence[float],
    tail_min_n: int = DEFAULT_TAIL_MIN_N,
    tail_xmin_grid: int = DEFAULT_TAIL_XMIN_GRID,
) -> float:
    """Оценка индекса хвоста alpha в нотации CCDF по Clauset, Shalizi, Newman (2009)."""
    s = np.sort(np.asarray(values, dtype=float))
    s = s[s > 0]
    if len(s) <= tail_min_n:
        return float("nan")
    cands = np.unique(s[: len(s) - tail_min_n])
    if len(cands) > tail_xmin_grid:
        cands = np.quantile(cands, np.linspace(0, 1, tail_xmin_grid))
    best_ks, best_a = np.inf, float("nan")
    for xm in cands:
        t = s[s >= xm]
        n = len(t)
        if n < tail_min_n:
            continue
        a = 1 + n / np.sum(np.log(t / xm))
        emp = np.arange(n) / n
        theo = 1 - (t / xm) ** (1 - a)
        ks = np.max(np.abs(emp - theo))
        if ks < best_ks:
            best_ks, best_a = ks, a
    return float(best_a - 1)


@dataclass
class OLSResult:
    """Результат МНК-оценки."""

    beta: np.ndarray
    sigma: float
    bse: np.ndarray | None = None
    params: np.ndarray | None = None

    def __iter__(self):
        yield self.beta
        yield self.sigma


def ols_fit(y: np.ndarray | Sequence[float], x: np.ndarray | Sequence[float], compute_se: bool = False) -> OLSResult:
    """Оценка МНК-регрессии y на x."""
    X = np.asarray(x, dtype=float)
    y_arr = np.asarray(y, dtype=float)
    n, k = X.shape
    beta, *_ = np.linalg.lstsq(X, y_arr, rcond=None)
    resid = y_arr - X @ beta
    dof = max(1, n - k)
    sigma = float(np.sqrt(np.sum(resid ** 2) / dof))
    bse = None
    if compute_se:
        try:
            cov = np.linalg.inv(X.T @ X) * (sigma ** 2)
            bse = np.sqrt(np.diag(cov))
        except np.linalg.LinAlgError:
            bse = np.full_like(beta, np.nan)
    return OLSResult(beta=beta, sigma=sigma, bse=bse, params=beta)


@dataclass
class TruncatedMLEResult:
    """Результат усеченной нормальной регрессии."""

    beta: np.ndarray
    sigma: float
    bse: np.ndarray | None = None
    params: np.ndarray | None = None
    llf: float = 0.0
    converged: bool = True

    def __iter__(self):
        yield self.beta
        yield self.sigma


def truncated_normal_mle(
    y: np.ndarray | Sequence[float],
    x: np.ndarray | Sequence[float],
    trunc: np.ndarray | Sequence[float],
    compute_se: bool = False,
) -> TruncatedMLEResult:
    """Усеченная нормальная регрессия методом максимального правдоподобия (y >= trunc)."""
    X = np.asarray(x, dtype=float)
    y_arr = np.asarray(y, dtype=float)
    trunc_arr = np.asarray(trunc, dtype=float)
    n, k = X.shape

    if n <= k + 2 or np.linalg.matrix_rank(X) < k:
        fb = ols_fit(y_arr, X, compute_se=compute_se)
        params_fb = np.append(fb.beta, np.log(max(SIGMA_CLIP_EPS, fb.sigma)))
        bse_fb = np.append(fb.bse, np.nan) if fb.bse is not None else None
        return TruncatedMLEResult(beta=fb.beta, sigma=fb.sigma, bse=bse_fb, params=params_fb, llf=0.0, converged=False)

    ols = ols_fit(y_arr, X, compute_se=False)
    if not np.isfinite(ols.sigma) or ols.sigma <= 0.0:
        params_fb = np.append(ols.beta, np.log(SIGMA_CLIP_EPS))
        return TruncatedMLEResult(beta=ols.beta, sigma=ols.sigma, bse=None, params=params_fb, converged=False)

    x0 = np.append(ols.beta, np.log(ols.sigma))

    def nll_and_grad(theta: np.ndarray) -> tuple[float, np.ndarray]:
        beta, ls = theta[:-1], theta[-1]
        sigma = float(np.exp(ls))
        if not np.isfinite(sigma) or sigma <= 0.0:
            return float("inf"), np.zeros_like(theta)
        xb = X @ beta
        z = (y_arr - xb) / sigma
        zc = (trunc_arr - xb) / sigma
        log_sf = stats.norm.logsf(zc)
        ll = -(z * z) / 2.0 - ls - log_sf
        if not np.all(np.isfinite(ll)):
            return float("inf"), np.zeros_like(theta)
        mills = np.exp(stats.norm.logpdf(zc) - log_sf)
        if not np.all(np.isfinite(mills)):
            return float("inf"), np.zeros_like(theta)
        g_beta = -(X.T @ (z - mills)) / sigma
        g_ls = -float(np.sum(z * z - 1.0 - mills * zc))
        return -float(np.sum(ll)), np.append(g_beta, g_ls)

    opt = optimize.minimize(
        lambda th: nll_and_grad(th)[0],
        x0,
        jac=lambda th: nll_and_grad(th)[1],
        method="BFGS",
    )
    b_hat = opt.x[:-1]
    s_hat = float(np.exp(opt.x[-1]))
    if not (np.all(np.isfinite(b_hat)) and np.isfinite(s_hat) and s_hat > 0.0):
        params_fb = np.append(ols.beta, np.log(ols.sigma))
        return TruncatedMLEResult(beta=ols.beta, sigma=ols.sigma, bse=None, params=params_fb, llf=0.0, converged=False)

    llf = -float(opt.fun) if opt.success else 0.0

    bse = None
    if compute_se:
        try:
            import statsmodels.api as sm
            from statsmodels.base.model import GenericLikelihoodModel

            class _SMTrunc(GenericLikelihoodModel):
                def __init__(self, endog, exog, tr_arr, **kw):
                    self.trunc = tr_arr
                    super().__init__(endog, exog, **kw)

                def loglikeobs(self, params):
                    b, lgs = params[:-1], params[-1]
                    sig = np.exp(lgs)
                    xbeta = self.exog @ b
                    z_obs = (self.endog - xbeta) / sig
                    z_c = (self.trunc - xbeta) / sig
                    return stats.norm.logpdf(z_obs) - lgs - stats.norm.logsf(z_c)

            sm_mod = _SMTrunc(y_arr, X, trunc_arr)
            sm_res = sm_mod.fit(start_params=opt.x, maxiter=MAX_ITER_MLE, disp=0)
            bse = np.asarray(sm_res.bse)
        except Exception:
            bse = None

    return TruncatedMLEResult(beta=b_hat, sigma=s_hat, bse=bse, params=opt.x, llf=llf, converged=bool(opt.success))


__all__ = [
    "DEFAULT_TAIL_MIN_N",
    "DEFAULT_TAIL_XMIN_GRID",
    "gini",
    "top_share",
    "powerlaw_alpha",
    "ols_fit",
    "OLSResult",
    "truncated_normal_mle",
    "TruncatedMLEResult",
]
