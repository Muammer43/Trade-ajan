"""Statistics helpers with a pure-Python fallback when SciPy is unavailable."""
from __future__ import annotations

import math

import numpy as np

try:  # pragma: no cover - optional dependency
    from scipy import stats as _sps
except Exception:  # pragma: no cover
    _sps = None


def norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def norm_ppf(p: float) -> float:
    if _sps is not None:
        return float(_sps.norm.ppf(p))
    # Acklam's approximation
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02,
         -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01,
         -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00,
         4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    p = min(max(p, 1e-12), 1 - 1e-12)
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > 1 - 0.02425:
        return -norm_ppf(1 - p)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
        (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def t_pvalue_two_sided(t: float, df: int) -> float:
    if not math.isfinite(t):
        return 1.0
    if _sps is not None and df > 0:
        return float(2 * _sps.t.sf(abs(t), df))
    return 2 * (1 - norm_cdf(abs(t)))


def one_sample_t(x: np.ndarray) -> tuple[float, float, int]:
    x = x[np.isfinite(x)]
    n = x.size
    if n < 3 or np.std(x, ddof=1) == 0:
        return 0.0, 1.0, n
    t = float(np.mean(x) / (np.std(x, ddof=1) / math.sqrt(n)))
    return t, t_pvalue_two_sided(t, n - 1), n


def welch_t(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if a.size < 3 or b.size < 3:
        return 0.0, 1.0
    va, vb = np.var(a, ddof=1) / a.size, np.var(b, ddof=1) / b.size
    if va + vb == 0:
        return 0.0, 1.0
    t = float((a.mean() - b.mean()) / math.sqrt(va + vb))
    df = (va + vb) ** 2 / ((va ** 2) / (a.size - 1) + (vb ** 2) / (b.size - 1))
    return t, t_pvalue_two_sided(t, int(df))


def autocorr(x: np.ndarray, lag: int = 1) -> float:
    x = x[np.isfinite(x)]
    if x.size <= lag + 2:
        return 0.0
    a, b = x[:-lag] - x.mean(), x[lag:] - x.mean()
    den = np.sqrt((a ** 2).sum() * (b ** 2).sum())
    return float((a * b).sum() / den) if den > 0 else 0.0


def variance_ratio(r: np.ndarray, q: int) -> tuple[float, float]:
    """Lo-MacKinlay variance ratio with heteroskedasticity-robust z statistic."""
    r = r[np.isfinite(r)]
    n = r.size
    if n < q * 10:
        return 1.0, 0.0
    mu = r.mean()
    var1 = ((r - mu) ** 2).sum() / (n - 1)
    rq = np.convolve(r, np.ones(q), "valid")
    m = q * (n - q + 1) * (1 - q / n)
    varq = ((rq - q * mu) ** 2).sum() / m
    vr = varq / var1 if var1 > 0 else 1.0
    # heteroskedasticity-consistent asymptotic variance
    dev2 = (r - mu) ** 2
    denom = (dev2.sum()) ** 2
    theta = 0.0
    for j in range(1, q):
        delta = (dev2[j:] * dev2[:-j]).sum() / denom * n
        theta += (2 * (q - j) / q) ** 2 * delta
    z = (vr - 1) / math.sqrt(theta / n) if theta > 0 else 0.0
    return float(vr), float(z)


def benjamini_hochberg(pvalues: list[float], alpha: float = 0.05) -> list[bool]:
    m = len(pvalues)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvalues[i])
    passed = [False] * m
    max_k = -1
    for rank, i in enumerate(order, start=1):
        if pvalues[i] <= alpha * rank / m:
            max_k = rank
    for rank, i in enumerate(order, start=1):
        if rank <= max_k:
            passed[i] = True
    return passed


def spearman(x: np.ndarray, y: np.ndarray) -> tuple[float, float, int]:
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    n = x.size
    if n < 10:
        return 0.0, 1.0, n
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    rho = float(np.corrcoef(rx, ry)[0, 1])
    if not math.isfinite(rho):
        return 0.0, 1.0, n
    t = rho * math.sqrt((n - 2) / max(1e-12, 1 - rho ** 2))
    return rho, t_pvalue_two_sided(t, n - 2), n


def thin_events(idx: np.ndarray, min_gap: int) -> np.ndarray:
    """Keep events at least ``min_gap`` bars apart (avoids overlapping forward windows)."""
    out = []
    last = -10 ** 9
    for i in idx:
        if i - last >= min_gap:
            out.append(i)
            last = i
    return np.array(out, dtype=int)
