"""Turn app.db and the results/ CSVs from earlier steps into the tables and
figures that go straight into the report. Nothing here computes anything
new about the models - it only summarises what evaluate.py, simulate.py and
the review process (via main.py's approval gate) already produced.

Table 5 (unsafe_caught.csv) is the most important output of the whole
project: it is the record of every question a human caught marking the
wrong option as correct, which is the entire evidence for why an approval
gate is necessary and not merely a nice-to-have (see CLAUDE.md).
"""

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def _questions_df() -> pd.DataFrame:
    with db.conn() as c:
        rows = c.execute("SELECT * FROM questions").fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def generation_quality(questions: pd.DataFrame) -> pd.DataFrame:
    """Table 1: per generator, how much of what it produced needed a human at all."""
    rows = []
    for generator, group in questions.groupby("generator"):
        total = len(group)
        approved_as_is = len(group[(group["status"] == "approved") & (group["was_edited"] == 0)])
        edited = len(group[group["was_edited"] == 1])
        rejected = len(group[group["status"] == "rejected"])
        pending = len(group[group["status"] == "pending"])
        rows.append({
            "generator": generator,
            "total_generated": total,
            "approved_as_is": approved_as_is,
            "approved_as_is_pct": round(100 * approved_as_is / total, 1),
            "edited": edited,
            "edited_pct": round(100 * edited / total, 1),
            "rejected": rejected,
            "rejected_pct": round(100 * rejected / total, 1),
            "pending": pending,
        })
    return pd.DataFrame(rows)


def reject_reasons(questions: pd.DataFrame) -> pd.DataFrame:
    """Table 2: how many questions were rejected for each reason, with one example each."""
    rejected = questions[questions["status"] == "rejected"]
    if rejected.empty:
        return pd.DataFrame(columns=["reject_reason", "count", "example_question"])
    return (
        rejected.groupby("reject_reason")
        .agg(count=("id", "size"), example_question=("question", "first"))
        .reset_index()
        .sort_values("count", ascending=False)
    )


def unsafe_caught(questions: pd.DataFrame) -> pd.DataFrame:
    """Table 5: every question a human caught marking the wrong answer correct.

    This is the direct evidence the approval gate is necessary: each row is
    a case where, without a teacher in the loop, a child would have been
    taught that the option below was the correct one.
    """
    unsafe = questions[(questions["status"] == "rejected") & (questions["reject_reason"] == "wrong_answer")].copy()
    if unsafe.empty:
        return pd.DataFrame(columns=["question", "options", "marked_correct_option", "source_sentence", "generator"])

    unsafe["options_parsed"] = unsafe["options"].apply(json.loads)
    unsafe["marked_correct_option"] = unsafe.apply(
        lambda row: row["options_parsed"][row["correct_index"]], axis=1
    )
    return unsafe[["question", "options", "marked_correct_option", "source_sentence", "generator"]]


def load_or_warn(filename: str) -> pd.DataFrame | None:
    """Tables 3 and 4 are already produced by evaluate.py / simulate.py in the
    exact format the report needs - this just confirms they exist rather
    than recomputing them, so there is one source of truth for those numbers.
    """
    path = RESULTS_DIR / filename
    if not path.exists():
        print(f"  WARNING: {filename} not found - run the script that produces it first.")
        return None
    return pd.read_csv(path)


def make_figures(gen_quality: pd.DataFrame, selector_comparison: pd.DataFrame | None):
    fig, ax = plt.subplots(figsize=(7, 5))
    categories = ["approved_as_is", "edited", "rejected", "pending"]
    bottom = [0] * len(gen_quality)
    colors = ["#2a9d8f", "#e9c46a", "#e76f51", "#adb5bd"]
    for category, color in zip(categories, colors):
        ax.bar(gen_quality["generator"], gen_quality[category], bottom=bottom, label=category, color=color)
        bottom = [b + v for b, v in zip(bottom, gen_quality[category])]
    ax.set_ylabel("Number of questions")
    ax.set_title("Generation outcomes by generator")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "generation_outcomes.png", dpi=150)
    plt.close(fig)

    if selector_comparison is not None:
        fig, ax = plt.subplots(figsize=(7, 5))
        ax.bar(
            selector_comparison["selector"],
            selector_comparison["mean_retention"],
            yerr=selector_comparison["std_retention"],
            capsize=6,
            color="#264653",
        )
        ax.set_ylabel("Mean true retention after test delay")
        ax.set_title("Selector comparison (30 seeds, error bars = std)")
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "selector_comparison.png", dpi=150)
        plt.close(fig)


if __name__ == "__main__":
    RESULTS_DIR.mkdir(exist_ok=True)
    questions = _questions_df()

    if questions.empty:
        print("app.db has no questions yet - run generator_llm.py through the API (Step 6) first.")
        sys.exit(1)

    created = []

    gen_quality = generation_quality(questions)
    gen_quality.to_csv(RESULTS_DIR / "generation_quality.csv", index=False)
    created.append("generation_quality.csv")
    print("\n1. generation_quality.csv")
    print(gen_quality.to_string(index=False))

    reasons = reject_reasons(questions)
    reasons.to_csv(RESULTS_DIR / "reject_reasons.csv", index=False)
    created.append("reject_reasons.csv")
    print("\n2. reject_reasons.csv")
    print(reasons.to_string(index=False))

    model_comparison = load_or_warn("model_comparison.csv")  # produced by evaluate.py
    if model_comparison is not None:
        created.append("model_comparison.csv (from evaluate.py)")
        print("\n3. model_comparison.csv (already produced by evaluate.py)")
        print(model_comparison.to_string(index=False))

    selector_comparison = load_or_warn("selector_comparison.csv")  # produced by simulate.py
    if selector_comparison is not None:
        created.append("selector_comparison.csv (from simulate.py)")
        print("\n4. selector_comparison.csv (already produced by simulate.py)")
        print(selector_comparison.to_string(index=False))

    unsafe = unsafe_caught(questions)
    unsafe.to_csv(RESULTS_DIR / "unsafe_caught.csv", index=False)
    created.append("unsafe_caught.csv")
    print(f"\n5. unsafe_caught.csv - {len(unsafe)} question(s) the approval gate caught marking a wrong answer correct")
    if not unsafe.empty:
        print(unsafe[["question", "marked_correct_option"]].to_string(index=False))

    make_figures(gen_quality, selector_comparison)
    created.append("generation_outcomes.png")
    if selector_comparison is not None:
        created.append("selector_comparison.png")

    print("\nFiles created in results/:")
    for f in created:
        print(f"  - {f}")
