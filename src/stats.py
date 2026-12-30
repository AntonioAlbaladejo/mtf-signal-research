"""Statistics the protocol relies on: calendar-block bootstrap, FDR, and performance metrics."""

import math
from collections.abc import Iterable
from statistics import NormalDist

import numpy as np
import polars as pl

N = NormalDist()


def block_bootstrap(values, blocks, reps: int = 2000, seed: int = 0) -> np.ndarray:
    """Bootstrap distribution of the mean of `values`, resampling whole blocks with replacement.

    Blocks are calendar months shared by all assets (PROTOCOL §7), so that events clustered in
    time or across correlated assets are resampled together instead of as independent evidence.
    """
    g = pl.DataFrame({"v": values, "b": blocks}).group_by("b").agg(s=pl.col("v").sum(), n=pl.len())
    g = g.sort("b")  # group order is not deterministic, and the seed draws positions in it
    s, n = g["s"].to_numpy(), g["n"].to_numpy()
    idx = np.random.default_rng(seed).integers(0, len(s), size=(reps, len(s)))
    return s[idx].sum(axis=1) / n[idx].sum(axis=1)


def bootstrap_test(
    values, blocks, alternative: str = "greater", reps: int = 2000, seed: int = 0
) -> dict:
    """Mean effect, 95% percentile interval and a centred bootstrap p-value (H0: mean = 0)."""
    v = np.asarray(values, dtype=float)
    est, boot = float(v.mean()), block_bootstrap(v, blocks, reps, seed)
    return _summary(est, boot, alternative) | {"n": len(v), "blocks": len(set(blocks))}


def bootstrap_difference(
    a, a_blocks, b, b_blocks, alternative: str = "greater", reps: int = 2000, seed: int = 0
) -> dict:
    """mean(a) − mean(b), resampling calendar blocks jointly for both groups (H2b)."""
    va, vb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    g = (
        pl.DataFrame(
            {
                "v": np.r_[va, vb],
                "a": np.r_[np.ones(va.size, bool), np.zeros(vb.size, bool)],
                "blk": list(a_blocks) + list(b_blocks),
            }
        )
        .group_by("blk")
        .agg(
            sa=pl.col("v").filter("a").sum(),
            na=pl.col("a").sum(),
            sb=pl.col("v").filter(~pl.col("a")).sum(),
            nb=(~pl.col("a")).sum(),
        )
        .sort("blk")
    )
    idx = np.random.default_rng(seed).integers(0, g.height, size=(reps, g.height))
    sa, na, sb, nb = (
        g[c].to_numpy().astype(float)[idx].sum(axis=1) for c in ("sa", "na", "sb", "nb")
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        boot = sa / na - sb / nb
    est = float(va.mean() - vb.mean())
    sizes = {"n": va.size + vb.size, "n_a": va.size, "n_b": vb.size, "blocks": g.height}
    return _summary(est, boot[np.isfinite(boot)], alternative) | sizes


def bootstrap_slope(
    x, y, blocks, alternative: str = "two-sided", reps: int = 2000, seed: int = 0
) -> dict:
    """Least-squares slope sum(x·y) / sum(x²), resampling calendar blocks (H3).

    x and y come demeaned within their strata, whose means are then taken as fixed.
    """
    vx, vy = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    g = (
        pl.DataFrame({"xy": vx * vy, "xx": vx * vx, "b": blocks})
        .group_by("b")
        .agg(pl.col("xy", "xx").sum())
        .sort("b")
    )
    idx = np.random.default_rng(seed).integers(0, g.height, size=(reps, g.height))
    xy, xx = (g[c].to_numpy()[idx].sum(axis=1) for c in ("xy", "xx"))
    est = float(g["xy"].sum() / g["xx"].sum())
    return _summary(est, xy / xx, alternative) | {"n": vx.size, "blocks": g.height}


def _summary(est: float, boot: np.ndarray, alternative: str) -> dict:
    """Estimate, 95% percentile interval and a centred bootstrap p-value (H0: effect = 0)."""
    centred = boot - est
    hits = {
        "greater": centred >= est,
        "less": centred <= est,
        "two-sided": np.abs(centred) >= abs(est),
    }[alternative].sum()
    low, high = np.quantile(boot, [0.025, 0.975])
    return {
        "effect": est,
        "ci_low": float(low),
        "ci_high": float(high),
        "p": float((hits + 1) / (len(boot) + 1)),
    }


def student_p(t: float, df: float) -> float:
    """Two-sided p-value of Student's t: with t = sqrt(df) tan(a), its density is cos(a)^(df-1)."""
    a = math.atan(abs(t) / math.sqrt(df))
    tail, half = (np.linspace(low, math.pi / 2, 20_001) for low in (a, 0))
    return float(
        np.trapezoid(np.cos(tail) ** (df - 1), tail) / np.trapezoid(np.cos(half) ** (df - 1), half)
    )


def block_t(groups: list[tuple], signs: tuple[int, ...] = (1,)) -> float:
    """Two-sided p-value of a mean, or of a signed sum of means, with errors shared within blocks.

    `groups` holds (values, blocks) of each mean. The degrees of freedom are those of blocks of
    equal size with the same concentration. The percentile bootstrap ignores that few blocks may
    hold most of the events, and rejects up to twice too often then (ENGINE §6).
    """
    parts = []
    for (values, blocks), sign in zip(groups, signs, strict=True):
        v = np.asarray(values, dtype=float)
        parts.append(pl.DataFrame({"e": sign * (v - v.mean()) / v.size, "b": blocks}))
    g = pl.concat(parts).group_by("b").agg(pl.col("e").sum(), n=pl.len())
    n, blocks = g["n"].to_numpy().astype(float), g.height
    error = math.sqrt(blocks / (blocks - 1) * (g["e"].to_numpy() ** 2).sum())
    if error == 0:
        return 1.0  # every value is the same
    effect = sum(s * np.asarray(v).mean() for (v, _), s in zip(groups, signs, strict=True))
    return student_p(effect / error, max(n.sum() ** 2 / (n**2).sum() - 1, 1.0))


def bootstrap_t(
    values, blocks, alternative: str = "two-sided", reps: int = 2000, seed: int = 0,
    interval: bool = True,
) -> dict:  # fmt: skip
    """Mean effect, its p-value and 95% interval, by a wild cluster bootstrap-t (Cameron, Gelbach
    and Miller, 2008): each block keeps or changes the sign of its distance to the null at random,
    and the mean over its error by blocks is compared with those of the changed samples.

    Unlike bootstrap_test, it keeps its level when few blocks hold most of the events (ENGINE §6).
    The interval holds the means that the two-sided test does not reject. It has no end with fewer
    than 6 blocks, which cannot give a p-value under 0.05. Without `interval` its ends are None.
    """
    g = pl.DataFrame({"v": np.asarray(values, dtype=float), "b": blocks}).group_by("b")
    g = g.agg(s=pl.col("v").sum(), n=pl.len()).sort("b")
    s, n = g["s"].to_numpy(), g["n"].to_numpy().astype(float)
    sign = np.random.default_rng(seed).choice([-1.0, 1.0], (reps, len(s)))

    def t(sums: np.ndarray) -> np.ndarray:
        mean = sums.sum(-1, keepdims=True) / n.sum()
        error = np.sqrt(((sums - mean * n) ** 2).sum(-1))
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(mean[..., 0] == 0, 0.0, mean[..., 0] / error)

    def p(null: float, side: str = "two-sided") -> float:
        change = {"greater": lambda x: x, "less": lambda x: -x, "two-sided": np.abs}[side]
        own, drawn = change(t(s - null * n)), change(t(sign * (s - null * n)))
        near = 1e-9 * abs(own) if np.isfinite(own) else 0.0  # the same signs give the same t
        return float(((drawn >= own - near).sum() + 1) / (reps + 1))

    est = float(s.sum() / n.sum())
    step = max(float(np.sqrt(((s - est * n) ** 2).sum()) / n.sum()), 1e-12)
    ends = [] if interval else [None, None]
    for way in (-1, 1) if interval else ():
        far = step
        while p(est + way * far) >= 0.05 and far < 1e3 * step:
            far *= 2
        near = 0.0
        for _ in range(30):
            middle = (near + far) / 2
            near, far = (middle, far) if p(est + way * middle) >= 0.05 else (near, middle)
        ends.append(est + way * far if far < 1e3 * step else way * math.inf)
    return {"effect": est, "ci_low": ends[0], "ci_high": ends[1], "p": p(0.0, alternative),
            "n": int(n.sum()), "blocks": len(s)}  # fmt: skip


def sequential(
    alarms: Iterable[bool], low: float = 0.05, high: float = 0.075, error: float = 0.02,
    most: int = 6000,
) -> dict:  # fmt: skip
    """Wald's sequential test of a rate of false alarms: `low` against `high`, each wrongly given up
    with probability `error`. It reads one made-up map at a time and stops when it decides. Without
    a decision after `most` maps, the validation does not pass (PROTOCOL §16)."""
    limit, total, found, n = math.log((1 - error) / error), 0.0, 0, 0
    for n, alarm in enumerate(alarms, 1):
        found += bool(alarm)
        total += math.log(high / low) if alarm else math.log((1 - high) / (1 - low))
        if abs(total) >= limit or n == most:
            break
    return {"passed": total <= -limit, "maps": n, "alarms": found / max(n, 1)}


def fdr(p: list[float], q: float = 0.05) -> list[bool]:
    """Benjamini-Hochberg: which hypotheses are discoveries at false discovery rate q."""
    order = sorted(range(len(p)), key=p.__getitem__)
    k = max((i + 1 for i, j in enumerate(order) if p[j] <= q * (i + 1) / len(p)), default=0)
    passed = set(order[:k])
    return [i in passed for i in range(len(p))]


def sharpe(daily: np.ndarray) -> float:
    """Annualised Sharpe ratio of daily returns (crypto trades 365 days a year)."""
    return float(daily.mean() / daily.std(ddof=1) * math.sqrt(365))


def sortino(daily: np.ndarray) -> float:
    return float(daily.mean() / math.sqrt(np.mean(np.minimum(daily, 0) ** 2)) * math.sqrt(365))


def max_drawdown(daily: np.ndarray) -> float:
    """Largest peak-to-trough fall of cumulative (additive) returns."""
    cum = np.cumsum(daily)
    return float(np.max(np.maximum.accumulate(np.concatenate([[0.0], cum]))[1:] - cum))


def calmar(daily: np.ndarray) -> float:
    return float(daily.mean() * 365 / max_drawdown(daily))


def psr(daily: np.ndarray, sr0: float = 0.0) -> float:
    """Probabilistic Sharpe ratio (Bailey & López de Prado): P(true SR > sr0), per-period SR."""
    return N.cdf(psr_z(daily, sr0))


def psr_z(daily: np.ndarray, sr0: float = 0.0) -> float:
    """The normal statistic of the PSR, which takes the returns as independent."""
    sr = daily.mean() / daily.std(ddof=1)
    z = (daily - daily.mean()) / daily.std()
    skew, kurt = np.mean(z**3), np.mean(z**4)
    spread = math.sqrt(1 - skew * sr + (kurt - 1) / 4 * sr**2)
    return float((sr - sr0) * math.sqrt(len(daily) - 1) / spread)


def variance_ratio(daily: np.ndarray, days: int = 28) -> float:
    """Variance of the sums over consecutive `days`-long blocks, from the first day and without the
    incomplete last one, over `days` times the daily variance: 1 if days are independent."""
    n = len(daily) // days * days
    sums = daily[:n].reshape(-1, days).sum(axis=1)
    return float(sums.var(ddof=1) / (days * daily.var(ddof=1)))


def expected_max(trials: int) -> float:
    """Expected maximum of `trials` standard normal draws (Bailey & López de Prado); 0 for one."""
    if trials == 1:
        return 0.0
    g = 0.5772156649  # Euler-Mascheroni
    return (1 - g) * N.inv_cdf(1 - 1 / trials) + g * N.inv_cdf(1 - 1 / (trials * math.e))


def dsr(daily: np.ndarray, trials: int, trial_sr_var: float) -> float:
    """Deflated Sharpe ratio: PSR against the best SR expected from `trials` unskilled attempts.

    `trial_sr_var` is the variance of the per-period Sharpe ratios across all trials tried.
    """
    return psr(daily, math.sqrt(trial_sr_var) * expected_max(trials))
