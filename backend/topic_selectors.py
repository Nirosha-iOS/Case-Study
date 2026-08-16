"""Four ways to pick the next topic to show a child. All four functions share
one signature so simulate.py can swap them without special-casing any of
them: (topics, state, position) -> one topic id.

state is a dict: topic_id -> {"p_known": float, "half_life_hours": float,
"hours_since_success": float} (the system's ESTIMATED values - it never
sees the true parameters, only what bkt.py/bkt_forget.py have inferred from
observed answers), plus a reserved key "_rng" holding a shared
random.Random instance for select_random.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkt_forget import retention

RETENTION_TARGET = 0.75  # the threshold select_retention aims to catch topics falling through


def select_book_order(topics: list, state: dict, position: int):
    """Fixed curricular order - what most classrooms already do. Cycles through the list."""
    return topics[position % len(topics)]


def select_random(topics: list, state: dict, position: int):
    """Uniform random pick - controls for adaptivity itself: is ANY targeting better than none?"""
    rng = state["_rng"]
    return rng.choice(topics)


def select_mastery(topics: list, state: dict, position: int):
    """Lowest p_known among topics not yet mastered (p_known < 0.95) - a normal adaptive app.

    WHY this is the baseline for "adaptive" and not the proposed method: it
    optimises for reaching mastery, then stops - it has no mechanism to
    notice a topic decaying again after being marked known, because
    p_known alone carries no time information (see bkt_forget.py).
    """
    unmastered = [t for t in topics if state[t]["p_known"] < 0.95]
    pool = unmastered if unmastered else topics  # everyone's mastered: fall back to all
    return min(pool, key=lambda t: state[t]["p_known"])


def select_retention(topics: list, state: dict, position: int):
    """MY METHOD: pick the topic whose retention is closest to RETENTION_TARGET from above.

    WHY "closest from above" and not "lowest retention outright": a topic
    that has already collapsed (retention near 0) and a topic that is
    still securely held (retention near 1) both yield little information
    from another presentation - one is already lost, the other doesn't
    need it yet. The topic just about to cross the threshold is the one
    where practice right now has the most effect on whether it is
    remembered. If every topic has already fallen below the threshold,
    there is no "about to fall" candidate left, so we fall back to
    rescuing the worst one.
    """
    scores = {
        t: retention(state[t]["p_known"], state[t]["hours_since_success"], state[t]["half_life_hours"])
        for t in topics
    }
    above = [t for t in topics if scores[t] >= RETENTION_TARGET]
    if above:
        return min(above, key=lambda t: scores[t])  # smallest retention that still clears the bar
    return min(topics, key=lambda t: scores[t])      # everything has collapsed: rescue the worst


if __name__ == "__main__":
    import random

    topics = list(range(5))
    # topic 0: very safe margin above threshold; topic 1: just barely above threshold
    # (this is the one select_retention should pick); topic 2 and 3: below threshold
    # but not yet collapsed; topic 4: collapsed long ago
    state = {
        0: {"p_known": 0.98, "half_life_hours": 200, "hours_since_success": 5},
        1: {"p_known": 0.85, "half_life_hours": 60, "hours_since_success": 10},
        2: {"p_known": 0.6, "half_life_hours": 96, "hours_since_success": 10},
        3: {"p_known": 0.3, "half_life_hours": 60, "hours_since_success": 5},
        4: {"p_known": 0.95, "half_life_hours": 24, "hours_since_success": 500}, # collapsed long ago
        "_rng": random.Random(0),
    }

    print("state (estimated p_known, half_life_hours, hours_since_success):")
    for t in topics:
        r = retention(state[t]["p_known"], state[t]["hours_since_success"], state[t]["half_life_hours"])
        print(f"  topic {t}: {state[t]}  -> retention = {r:.3f}")

    print(f"\nselect_book_order(position=0): topic {select_book_order(topics, state, 0)}")
    print(f"select_book_order(position=1): topic {select_book_order(topics, state, 1)}")
    print(f"select_random: topic {select_random(topics, state, 0)}")
    print(f"select_mastery: topic {select_mastery(topics, state, 0)}")
    print(f"select_retention: topic {select_retention(topics, state, 0)}  "
          f"(closest to {RETENTION_TARGET} from above)")

    print("\nDegenerate case - every topic already collapsed below threshold:")
    collapsed_state = {t: {"p_known": 0.3, "half_life_hours": 20, "hours_since_success": 200} for t in topics}
    collapsed_state["_rng"] = random.Random(0)
    print(f"select_retention: topic {select_retention(topics, collapsed_state, 0)} (picks the lowest, per spec)")
