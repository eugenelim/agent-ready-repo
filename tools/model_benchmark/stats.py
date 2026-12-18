"""Estimators and the contrast-state rule for the model benchmark.

Every function here is pure. The README's "Scoring" and "Reading a report"
sections own the definitions; this module implements them.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

WINNER_FLOOR = 15
EXCLUSION_GAP = 0.10
ALPHA = 0.05
EQUIVALENCE_MARGIN = 0.10
BOOTSTRAP_RESAMPLES = 2000


def pass_hat_k(c: int, n: int, k: int) -> float:
    """Return the unbiased pass^k estimate C(c,k)/C(n,k) for one cell."""
    if not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError(f"need 0 <= c <= n and 1 <= k <= n, got c={c} n={n} k={k}")
    return math.comb(c, k) / math.comb(n, k)


def mean(values: Sequence[float]) -> float:
    """Return the arithmetic mean; an empty sequence is an error."""
    if not values:
        raise ValueError("mean of an empty sequence")
    return sum(values) / len(values)


def bootstrap_interval(
    values: Sequence[float],
    *,
    seed: int,
    resamples: int = BOOTSTRAP_RESAMPLES,
    level: float = 0.95,
) -> tuple[float, float]:
    """Return a percentile bootstrap interval for the mean, resampling tasks."""
    if not values:
        raise ValueError("bootstrap of an empty sequence")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))
    tail = (1 - level) / 2
    lo = means[int(math.floor(tail * (resamples - 1)))]
    hi = means[int(math.ceil((1 - tail) * (resamples - 1)))]
    return lo, hi


def sign_flip_p(differences: Sequence[Fraction]) -> float:
    """Return the exact two-sided sign-flip p-value for the sum of differences.

    Differences are exact fractions (multiples of 1/trials), so the null
    distribution of the signed sum is computed exactly by convolution over the
    non-zero differences rather than by sampling.
    """
    nonzero = [d for d in differences if d != 0]
    if not nonzero:
        return 1.0
    scale = math.lcm(*(d.denominator for d in nonzero))
    ints = [int(d * scale) for d in nonzero]
    observed = abs(sum(ints))
    dist: dict[int, int] = {0: 1}
    for value in ints:
        nxt: dict[int, int] = {}
        for total, count in dist.items():
            nxt[total + value] = nxt.get(total + value, 0) + count
            nxt[total - value] = nxt.get(total - value, 0) + count
        dist = nxt
    extreme = sum(count for total, count in dist.items() if abs(total) >= observed)
    return extreme / (2 ** len(ints))


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Return Holm step-down adjusted p-values, capped at 1 and kept monotone."""
    ordered = sorted(p_values.items(), key=lambda item: item[1])
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running = 0.0
    for rank, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (m - rank) * p))
        adjusted[name] = running
    return adjusted


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularized incomplete beta function."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def _betai(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_front = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(log_front) * _betacf(a, b, x) / a
    return 1.0 - math.exp(log_front) * _betacf(b, a, 1.0 - x) / b


def t_cdf(t: float, df: int) -> float:
    """Student t cumulative distribution function."""
    x = df / (df + t * t)
    tail = 0.5 * _betai(df / 2.0, 0.5, x)
    return 1.0 - tail if t > 0 else tail


def t_quantile(probability: float, df: int) -> float:
    """Return the Student t quantile by bisection on the CDF."""
    lo, hi = -1000.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < probability:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


@dataclass(frozen=True)
class Interval:
    """A mean with its standard error and a two-sided t-interval."""

    mean: float
    se: float
    lo: float
    hi: float


def t_interval(values: Sequence[float], level: float) -> Interval:
    """Return the t-interval of the mean; a single value has zero width."""
    n = len(values)
    if n == 0:
        raise ValueError("t-interval of an empty sequence")
    m = mean(values)
    if n == 1:
        return Interval(m, 0.0, m, m)
    var = sum((v - m) ** 2 for v in values) / (n - 1)
    se = math.sqrt(var / n)
    q = t_quantile(1 - (1 - level) / 2, n - 1)
    return Interval(m, se, m - q * se, m + q * se)


def resolvable_effect(se: float) -> float:
    """Return the smallest effect the suite can resolve, 2.8 standard errors."""
    return 2.8 * se


@dataclass(frozen=True)
class ContrastFacts:
    """Inputs the ordered state rule reads for one contrast."""

    exclusion_a: float
    exclusion_b: float
    primary: bool
    paired_tasks: int
    model_tier_with_mixed: bool
    cross_harness: bool
    unconfined_reads: bool
    cross_run: bool
    holm_p: float | None
    mean_difference: float


def contrast_state(facts: ContrastFacts) -> str:
    """Apply the README's ordered state table; the first matching row wins."""
    if abs(facts.exclusion_a - facts.exclusion_b) > EXCLUSION_GAP + 1e-12:
        return "invalid"
    if (
        not facts.primary
        or facts.paired_tasks < WINNER_FLOOR
        or facts.model_tier_with_mixed
        or facts.cross_harness
        or facts.unconfined_reads
        or facts.cross_run
    ):
        return "descriptive only"
    if facts.holm_p is not None and facts.holm_p < ALPHA and facts.mean_difference != 0:
        return "winner"
    return "not resolved"


def equivalent(differences: Sequence[float]) -> tuple[Interval, bool]:
    """Return the 90% run-to-run interval and whether it lies within the margin."""
    interval = t_interval(differences, 0.90)
    inside = interval.lo >= -EQUIVALENCE_MARGIN and interval.hi <= EQUIVALENCE_MARGIN
    return interval, inside
