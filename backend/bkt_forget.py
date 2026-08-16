"""BKT extended with forgetting — the project's main contribution.

Standard BKT (bkt.py) tracks p_known but has no notion of elapsed time: once
p_known rises, it never falls just because the child stopped practising.
That is the exact limitation Duperrex et al. (2002) describe for safety
education — gains decline and must be repeated — and standard BKT cannot
express it because it has no time term at all.

retention() is the number the rest of the system actually needs: not "does
the child know this topic in some abstract sense" but "would the child get
it right if asked right now." That is what topic_selectors.py consumes.
"""

from datetime import datetime, timezone


def retention(p_known: float, hours_since_success: float, half_life_hours: float) -> float:
    """Probability of a correct answer right now, given knowledge decays over time.

    Exponential decay: retention halves every half_life_hours of no practice.
    At hours_since_success = 0 this equals p_known (no decay yet); as time
    grows, retention falls towards 0 no matter how high p_known once was.
    This is the number standard BKT cannot produce, because p_known alone
    carries no information about when the child last succeeded.
    """
    if half_life_hours <= 0:
        return 0.0
    return p_known * (2 ** (-hours_since_success / half_life_hours))


def hours_since(iso_timestamp: str) -> float:
    """Hours elapsed between an ISO timestamp and now (UTC)."""
    then = datetime.fromisoformat(iso_timestamp)
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    return (now - then).total_seconds() / 3600


if __name__ == "__main__":
    p_known = 0.9  # the child mastered this topic in the last session
    half_life = 72.0  # forgets this topic with a 3-day half-life

    print(f"p_known = {p_known}, half_life_hours = {half_life}\n")
    print("Retention falls over time even though p_known never changes:")
    for hours in [0, 24, 72, 144, 288, 720]:
        r = retention(p_known, hours, half_life)
        days = hours / 24
        print(f"  {hours:>4} hours ({days:>4.1f} days) since last success: retention = {r:.3f}")

    print(
        "\nStandard BKT (bkt.py) has no time term, so p_known stays 0.9 at "
        "every one of these points - it cannot produce the numbers above. "
        "That is the quantity topic_selectors.py needs to know when to revisit a topic."
    )

    print("\nhours_since() worked example:")
    an_hour_ago = datetime.now(timezone.utc).isoformat()
    print(f"  hours_since(now) = {hours_since(an_hour_ago):.4f} (should be ~0)")
