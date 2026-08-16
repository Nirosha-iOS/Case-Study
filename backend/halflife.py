"""Estimate how fast a learner forgets a topic — half-life regression.

Follows Settles & Meeder (2016): half_life = 2 ** (theta . x), i.e. the
model predicts log2(half_life) as a linear function of features, so the
half-life itself is always positive no matter what the linear part does.

WHY these particular features: sqrt(n_correct+1) and sqrt(n_wrong+1) give
diminishing returns for repeated practice (matches the empirical finding
that the 10th correct answer teaches less than the 1st); log1p(mean_seconds)
uses response time as a proxy for how effortful recall was, on a comparable
scale to the sqrt counts; the constant 1.0 lets Ridge fit an intercept.

WHY Ridge and not plain linear regression: with few observations per
(learner, topic) early on, unregularised least squares overfits wildly;
Ridge's L2 penalty keeps predictions sane when data is thin, which is the
common case for a topic a child has only answered a few questions on.
"""

import math

import numpy as np
from sklearn.linear_model import Ridge

MIN_HALF_LIFE_HOURS = 0.25       # 15 minutes: shorter is not meaningfully different
MAX_HALF_LIFE_HOURS = 24 * 365   # 1 year: longer is effectively "never forgets"


def features(n_correct: int, n_wrong: int, mean_seconds: float) -> np.ndarray:
    """Build the feature vector x for one (learner, topic) observation."""
    return np.array([
        math.sqrt(n_correct + 1),
        math.sqrt(n_wrong + 1),
        math.log1p(mean_seconds),
        1.0,
    ])


def target_half_life(p_recall: float, elapsed_hours: float) -> float:
    """Recover the half-life implied by one observed (recall probability, elapsed time) pair.

    From the decay law p = 2 ** (-t / h): solving for h gives h = -t / log2(p).
    p must be in (0, 1) for this to be defined; edge values are clipped
    rather than raising, since a training set built from real answers will
    contain some p=0 or p=1 observations (all-wrong or all-right so far).
    """
    p_clamped = min(max(p_recall, 1e-6), 1 - 1e-6)
    if elapsed_hours <= 0:
        return MIN_HALF_LIFE_HOURS
    h = -elapsed_hours / math.log2(p_clamped)
    return min(max(h, MIN_HALF_LIFE_HOURS), MAX_HALF_LIFE_HOURS)


def fit(observations: list[dict]) -> Ridge:
    """Fit Ridge on log2(target half-life) from a list of observation dicts.

    Each observation needs: n_correct, n_wrong, mean_seconds, p_recall, elapsed_hours.
    """
    X = np.array([
        features(o["n_correct"], o["n_wrong"], o["mean_seconds"])
        for o in observations
    ])
    y = np.array([
        math.log2(target_half_life(o["p_recall"], o["elapsed_hours"]))
        for o in observations
    ])
    model = Ridge(alpha=1.0)
    model.fit(X, y)
    return model


def predict_half_life(model: Ridge, n_correct: int, n_wrong: int, mean_seconds: float) -> float:
    """half_life = 2 ** (theta . x), clipped to the same sane range as the targets."""
    x = features(n_correct, n_wrong, mean_seconds).reshape(1, -1)
    log2_h = model.predict(x)[0]
    h = 2 ** log2_h
    return min(max(h, MIN_HALF_LIFE_HOURS), MAX_HALF_LIFE_HOURS)


if __name__ == "__main__":
    # synthetic worked example: learners who practise more and answer faster
    # should be fit to LONGER half-lives (they forget more slowly)
    training_observations = [
        {"n_correct": 1, "n_wrong": 4, "mean_seconds": 20, "p_recall": 0.3, "elapsed_hours": 24},
        {"n_correct": 2, "n_wrong": 3, "mean_seconds": 18, "p_recall": 0.4, "elapsed_hours": 24},
        {"n_correct": 5, "n_wrong": 1, "mean_seconds": 8, "p_recall": 0.8, "elapsed_hours": 48},
        {"n_correct": 6, "n_wrong": 0, "mean_seconds": 6, "p_recall": 0.9, "elapsed_hours": 72},
        {"n_correct": 8, "n_wrong": 1, "mean_seconds": 5, "p_recall": 0.85, "elapsed_hours": 96},
        {"n_correct": 3, "n_wrong": 2, "mean_seconds": 15, "p_recall": 0.5, "elapsed_hours": 36},
        {"n_correct": 1, "n_wrong": 5, "mean_seconds": 25, "p_recall": 0.2, "elapsed_hours": 12},
        {"n_correct": 7, "n_wrong": 0, "mean_seconds": 4, "p_recall": 0.95, "elapsed_hours": 120},
    ]

    print("Training targets (implied half-life per observation):")
    for o in training_observations:
        h = target_half_life(o["p_recall"], o["elapsed_hours"])
        print(
            f"  correct={o['n_correct']}, wrong={o['n_wrong']}, "
            f"mean_seconds={o['mean_seconds']:>2}, p_recall={o['p_recall']}, "
            f"elapsed={o['elapsed_hours']:>3}h  ->  target half_life = {h:.1f}h"
        )

    model = fit(training_observations)
    print(f"\nFitted Ridge coefficients (theta): {model.coef_.round(3)}")
    print(f"Fitted intercept: {model.intercept_:.3f}")

    print("\nPredictions for new learners:")
    fast_learner = predict_half_life(model, n_correct=8, n_wrong=0, mean_seconds=4)
    slow_learner = predict_half_life(model, n_correct=1, n_wrong=5, mean_seconds=25)
    print(f"  strong learner (8 correct, 0 wrong, fast):  half_life = {fast_learner:.1f}h")
    print(f"  struggling learner (1 correct, 5 wrong, slow): half_life = {slow_learner:.1f}h")
