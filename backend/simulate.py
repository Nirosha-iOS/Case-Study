"""Simulated learners, used to compare the four selectors from topic_selectors.py
without needing real children to answer thousands of questions.

Each simulated learner has TRUE parameters the selector never sees (that's
the point - the selector only ever sees the ESTIMATED model, exactly like
the real system would). The outcome measured is mean TRUE retention after
a long delay (test_delay_hours) with no more practice: whichever selector
leaves the learner remembering the most, several weeks later, wins. This
directly operationalises Duperrex et al. (2002)'s finding that safety
education gains decline without repetition - it is the number a selector
should be trying to protect.
"""

import csv
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkt import BKTParams, bkt_update
from topic_selectors import select_book_order, select_mastery, select_random, select_retention

GUESS_FLOOR = 0.25  # 4-option MCQ: even a completely unknown topic is answered right 1/4 of the time


def make_learner(topics: list, rng: random.Random) -> dict:
    """Sample TRUE (hidden) parameters for one learner, one set of values per topic."""
    return {
        "true_known": {t: rng.uniform(0.05, 0.4) for t in topics},
        "learn_rate": {t: rng.uniform(0.08, 0.30) for t in topics},
        "true_halflife": {t: rng.uniform(24, 720) for t in topics},
    }


def _true_retention(learner: dict, topic, last_success_hours: float | None, now_hours: float) -> float:
    """Same exponential decay law as bkt_forget.retention(), applied to the TRUE parameters."""
    elapsed = 0.0 if last_success_hours is None else now_hours - last_success_hours
    half_life = learner["true_halflife"][topic]
    return learner["true_known"][topic] * (2 ** (-elapsed / half_life))


def run(
    selector,
    topics: list,
    n_sessions: int = 20,
    items_per_session: int = 6,
    hours_between: int = 24,
    seed: int = 0,
    test_delay_hours: int = 720,
) -> float:
    """Simulate one learner through n_sessions sessions under `selector`.

    Each item presentation: the selector picks a topic from the ESTIMATED
    state, an answer is drawn from the TRUE model (with a guess floor), then
    both the true parameters (via learning growth) and the estimated model
    (via bkt_update, exactly as the real API does in POST /answer) update.
    After all sessions, time advances by test_delay_hours with no further
    practice, and mean TRUE retention across topics is returned - the
    number that answers "did this selection policy produce lasting
    learning, or just short-term correct answers."
    """
    rng = random.Random(seed)
    learner = make_learner(topics, rng)

    true_p_known = dict(learner["true_known"])
    true_last_success = {t: None for t in topics}

    est_p_known = {t: BKTParams().p_init for t in topics}
    est_half_life = {t: 72.0 for t in topics}  # generic starting prior, adjusted below per answer
    est_last_success = {t: None for t in topics}

    time_hours = 0.0
    position = 0

    for _session in range(n_sessions):
        for _item in range(items_per_session):
            # the selector only ever sees the ESTIMATED state - never true_p_known etc.
            state = {
                t: {
                    "p_known": est_p_known[t],
                    "half_life_hours": est_half_life[t],
                    "hours_since_success": 0.0 if est_last_success[t] is None else time_hours - est_last_success[t],
                }
                for t in topics
            }
            state["_rng"] = rng

            topic = selector(topics, state, position)
            position += 1

            true_ret = _true_retention(learner, topic, true_last_success[topic], time_hours)
            p_correct = max(true_ret, GUESS_FLOOR)
            correct = rng.random() < p_correct

            if correct:
                true_last_success[topic] = time_hours
                est_last_success[topic] = time_hours

            # learning happens from the act of practising, regardless of the
            # outcome - the same convention bkt.py's own p_learn transition uses
            true_p_known[topic] += learner["learn_rate"][topic] * (1 - true_p_known[topic])
            est_p_known[topic] = bkt_update(est_p_known[topic], correct, BKTParams())

            # lightweight proxy for halflife.py's regression: refitting Ridge on
            # every single answer (30 seeds x 4 selectors x 120 items) would be
            # slow and halflife.py needs several observations to fit meaningfully
            # anyway, so the estimate here is nudged multiplicatively instead -
            # halflife.py itself is exercised standalone in Step 3 and would run
            # periodically in the real API, not on every single answer
            if correct:
                est_half_life[topic] = min(est_half_life[topic] * 1.1, 24 * 365)
            else:
                est_half_life[topic] = max(est_half_life[topic] * 0.9, 0.25)

        time_hours += hours_between

    final_time = time_hours + test_delay_hours
    true_retentions = [
        _true_retention(learner, t, true_last_success[t], final_time) for t in topics
    ]
    return float(np.mean(true_retentions))


if __name__ == "__main__":
    topics = list(range(6))
    n_sessions, items_per_session = 20, 6
    presentations = n_sessions * items_per_session
    n_seeds = 30

    selectors = {
        "book_order": select_book_order,
        "random": select_random,
        "mastery": select_mastery,
        "retention": select_retention,
    }

    results = {}
    for name, fn in selectors.items():
        outcomes = [run(fn, topics, n_sessions=n_sessions, items_per_session=items_per_session, seed=seed)
                    for seed in range(n_seeds)]
        results[name] = outcomes
        mean, std = np.mean(outcomes), np.std(outcomes)
        print(f"{name:>12}: {mean:.4f} +/- {std:.4f}  (mean true retention after test delay, {n_seeds} seeds)")

    print(f"\npresentations per run: {presentations} ({n_sessions} sessions x {items_per_session} items/session)")

    results_dir = Path(__file__).resolve().parent.parent / "results"
    results_dir.mkdir(exist_ok=True)
    out_path = results_dir / "selector_comparison.csv"
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["selector", "mean_retention", "std_retention", "n_seeds", "presentations_per_run"])
        for name, outcomes in results.items():
            writer.writerow([name, np.mean(outcomes), np.std(outcomes), n_seeds, presentations])

    print(f"Wrote {out_path}")
