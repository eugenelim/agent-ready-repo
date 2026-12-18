"""Tests for the benchmark estimators and state rule (core spec AC42-AC45)."""

from __future__ import annotations

import random
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import stats  # noqa: E402


def test_pass_hat_k_matches_hand_values() -> None:
    assert stats.pass_hat_k(3, 3, 3) == 1.0
    assert stats.pass_hat_k(2, 3, 3) == 0.0
    assert stats.pass_hat_k(2, 4, 2) == pytest.approx(1 / 6)
    assert stats.pass_hat_k(3, 5, 1) == pytest.approx(0.6)


def test_pass_hat_k_rejects_bad_counts() -> None:
    with pytest.raises(ValueError):
        stats.pass_hat_k(4, 3, 1)


def test_holm_known_vector() -> None:
    adjusted = stats.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted["a"] == pytest.approx(0.03)
    assert adjusted["c"] == pytest.approx(0.06)
    assert adjusted["b"] == pytest.approx(0.06)


def test_sign_flip_exact_small_case() -> None:
    diffs = [Fraction(1), Fraction(1), Fraction(1)]
    assert stats.sign_flip_p(diffs) == pytest.approx(2 / 8)
    assert stats.sign_flip_p([Fraction(0)] * 4) == 1.0


def test_t_quantile_matches_reference() -> None:
    assert stats.t_quantile(0.975, 10) == pytest.approx(2.228, abs=1e-3)
    assert stats.t_quantile(0.95, 30) == pytest.approx(1.697, abs=1e-3)
    assert stats.t_quantile(0.975, 1) == pytest.approx(12.706, abs=1e-2)


def _simulate_winner_rate(
    p_a: list[float], p_b: list[float], *, seed: int, sims: int = 2000
) -> tuple[int, int]:
    rng = random.Random(seed)
    trials = 3
    wins_a = wins_b = 0
    for _ in range(sims):
        diffs = []
        for pa, pb in zip(p_a, p_b, strict=False):
            ca = sum(rng.random() < pa for _ in range(trials))
            cb = sum(rng.random() < pb for _ in range(trials))
            diffs.append(Fraction(ca - cb, trials))
        p = stats.sign_flip_p(diffs)
        adjusted = stats.holm({"primary": p})["primary"]
        m = float(sum(diffs)) / len(diffs)
        facts = stats.ContrastFacts(
            0.0, 0.0, True, len(diffs), False, False, False, False, adjusted, m
        )
        if stats.contrast_state(facts) == "winner":
            if m > 0:
                wins_a += 1
            else:
                wins_b += 1
    return wins_a, wins_b


def test_null_false_winner_rate_at_most_five_percent() -> None:
    """AC42: shared per-task probabilities drawn from U[0.2, 0.8]."""
    rng = random.Random(7)
    probs = [rng.uniform(0.2, 0.8) for _ in range(15)]
    wins_a, wins_b = _simulate_winner_rate(probs, probs, seed=11)
    assert (wins_a + wins_b) / 2000 <= 0.05


def test_large_effect_is_detected() -> None:
    """AC43: 0.8 vs 0.2 at 15 tasks x 3 trials names the 0.8 config >= 80%."""
    wins_a, _ = _simulate_winner_rate([0.8] * 15, [0.2] * 15, seed=13)
    assert wins_a / 2000 >= 0.80


BASE = {
    "exclusion_a": 0.0,
    "exclusion_b": 0.0,
    "primary": True,
    "paired_tasks": 20,
    "model_tier_with_mixed": False,
    "cross_harness": False,
    "unconfined_reads": False,
    "cross_run": False,
    "holm_p": 0.001,
    "mean_difference": 0.3,
}


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"exclusion_a": 0.2}, "invalid"),
        ({"primary": False}, "descriptive only"),
        ({"paired_tasks": 14}, "descriptive only"),
        ({"model_tier_with_mixed": True}, "descriptive only"),
        ({"cross_harness": True}, "descriptive only"),
        ({"unconfined_reads": True}, "descriptive only"),
        ({"cross_run": True}, "descriptive only"),
        ({}, "winner"),
        ({"holm_p": 0.2}, "not resolved"),
        ({"exclusion_a": 0.25, "primary": False}, "invalid"),
    ],
)
def test_ordered_state_rule(override: dict[str, object], expected: str) -> None:
    """AC44 arithmetic: every trigger, plus the invalid-over-descriptive precedence case."""
    facts = stats.ContrastFacts(**{**BASE, **override})  # type: ignore[arg-type]
    assert stats.contrast_state(facts) == expected


def test_equivalence_positive_and_negative() -> None:
    """AC45 arithmetic: inside the margin is equivalent; crossing it is not."""
    _, inside = stats.equivalent([0.0, 0.02, -0.02, 0.01, -0.01, 0.0, 0.03, -0.03])
    assert inside
    _, crossing = stats.equivalent([0.0, 0.5, -0.4, 0.3, -0.2])
    assert not crossing


def test_bootstrap_interval_contains_mean() -> None:
    values = [0.0, 0.5, 1.0, 0.5, 1.0, 0.0]
    lo, hi = stats.bootstrap_interval(values, seed=1)
    assert lo <= stats.mean(values) <= hi
