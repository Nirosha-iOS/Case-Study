"""Bayesian Knowledge Tracing (Corbett & Anderson, 1995) — the baseline.

One number, p_known, is maintained per (child, topic): the model's belief
that the child has mastered the topic (a latent state), NOT the chance of
answering correctly right now (that's retention — see bkt_forget.py; BKT
alone has no way to compute it, because it has no time term).

WHY keep this simple baseline instead of only the improved version: the
knowledge model with forgetting is the contribution, and a contribution
only means something relative to a baseline. This file IS that baseline,
and it also supplies the correct/slip/guess maths bkt_forget.py builds on.
"""

from dataclasses import dataclass


@dataclass
class BKTParams:
    p_init: float = 0.25   # belief the topic is already known before any evidence
    p_learn: float = 0.15  # chance of transitioning unknown -> known after one opportunity
    p_guess: float = 0.25  # chance of a correct answer while still unknown (1/4 options)
    p_slip: float = 0.10   # chance of a wrong answer despite being known


def bkt_update(p_known: float, correct: bool, params: BKTParams = BKTParams()) -> float:
    """One BKT step: a Bayesian update on the observation, then a learning transition.

    Step 1 (Bayes' rule) revises the belief in "known" using the answer just
    observed, weighted by how likely that answer is under each hypothesis
    (known vs unknown).
    Step 2 (learning transition) accounts for the chance that practising
    this item taught the child something regardless of whether they knew it
    already — knowledge can only move towards "known" here, never away
    (that loss is what bkt_forget.py adds separately, as elapsed time, not
    as part of this update).
    """
    if correct:
        # P(known | correct) = P(correct | known) * P(known) / P(correct)
        p_correct_given_known = 1 - params.p_slip
        p_correct_given_unknown = params.p_guess
    else:
        # P(known | wrong) = P(wrong | known) * P(known) / P(wrong)
        p_correct_given_known = params.p_slip
        p_correct_given_unknown = 1 - params.p_guess

    numerator = p_correct_given_known * p_known
    denominator = numerator + p_correct_given_unknown * (1 - p_known)
    p_known_given_evidence = numerator / denominator if denominator > 0 else p_known

    # learning transition: even if still unknown, this practice opportunity
    # may have taught it
    p_known_after_learning = p_known_given_evidence + (1 - p_known_given_evidence) * params.p_learn

    return p_known_after_learning


if __name__ == "__main__":
    params = BKTParams()
    p = params.p_init
    print(f"BKTParams: {params}")
    print(f"\nWorked example: p_known starts at {p:.3f} (p_init)\n")

    # a learner who answers correctly three times in a row
    answers = [True, True, True]
    for i, correct in enumerate(answers, 1):
        p = bkt_update(p, correct, params)
        print(f"after answer {i} ({'correct' if correct else 'wrong'}): p_known = {p:.3f}")

    print()
    # a learner who then gets one wrong — p_known should dip, not collapse,
    # because p_slip allows a known learner to still miss one
    p_after_slip = bkt_update(p, False, params)
    print(f"then one wrong answer (a 'slip'): p_known = {p_after_slip:.3f} (was {p:.3f})")
