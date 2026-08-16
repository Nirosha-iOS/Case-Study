"""Evaluate knowledge models on a public dataset: AUC, RMSE, calibration.

WHY calibration matters (and not just AUC): the selector consumes the
model's output as a PROBABILITY that feeds directly into a decision
(select_retention picks the topic closest to a 0.75 threshold). AUC only
measures ranking - it would be unchanged if every prediction were squashed
towards 0.5 or stretched towards the extremes. A miscalibrated model could
rank topics correctly yet tell the selector "0.9" when the true chance is
"0.6", which would make it revisit the wrong topics. RMSE and the
calibration table catch that; AUC alone would not.

Dataset: ASSISTments 2009-2010 skill builder data (data/skill_builder_data.csv).
It has NO wall-clock timestamp column (checked directly - only order_id,
which increases roughly with time but is not a duration). That means
bkt_forget.py, which needs hours_since_success, CANNOT be honestly fit here
- per the build guide, we say so clearly and do not fabricate a time
column. BKT+forgetting is instead evaluated in simulation (see simulate.py
/ results/selector_comparison.csv), where true elapsed time is known
because we generate it.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkt import BKTParams, bkt_update
from dkt import train_dkt, predict_next

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "skill_builder_data.csv"
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"

MIN_GROUP_LEN = 5      # need at least a few interactions for an 80/20 split to mean anything
TRAIN_FRACTION = 0.8

# DKT needs gradient-based training over many sequences, unlike BKT's closed-form
# per-row update, so it is evaluated on a subsample for runtime reasons - this
# is stated explicitly in the printed output rather than left implicit.
DKT_MAX_USERS = 400
DKT_MIN_INTERACTIONS = 10
DKT_MAX_INTERACTIONS = 80
DKT_SEED = 0


def load_data() -> pd.DataFrame:
    """Load and clean the columns the guide specifies: user_id, skill_id, correct."""
    df = pd.read_csv(
        DATA_PATH,
        usecols=["order_id", "user_id", "skill_id", "correct"],
        encoding="latin-1",
    )
    df = df.dropna(subset=["user_id", "skill_id", "correct"])
    df["skill_id"] = df["skill_id"].astype(int)
    df["correct"] = df["correct"].astype(int)
    # order_id is the only ordering signal available; it is not a real
    # timestamp (no duration can be computed from it), but it is monotonic
    # enough within a user's history to stand in for "chronological order"
    df = df.sort_values("order_id").reset_index(drop=True)
    return df


def has_usable_timestamps(df: pd.DataFrame) -> bool:
    """This dataset has none. Kept as an explicit function so the check is visible, not implicit."""
    return False


def evaluate_bkt(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Per (user_id, skill_id) group: train on the first 80%, test-predict-then-update on the last 20%."""
    params = BKTParams()
    y_true, y_pred = [], []

    for _, group in df.groupby(["user_id", "skill_id"]):
        if len(group) < MIN_GROUP_LEN:
            continue

        answers = group["correct"].tolist()
        split = int(len(answers) * TRAIN_FRACTION)
        if split == len(answers):
            continue  # no test rows left after the split

        p_known = params.p_init
        for correct in answers[:split]:
            p_known = bkt_update(p_known, bool(correct), params)

        for correct in answers[split:]:
            y_pred.append(p_known)          # prediction BEFORE seeing this answer
            y_true.append(correct)
            p_known = bkt_update(p_known, bool(correct), params)  # then update

    return np.array(y_true), np.array(y_pred)


def evaluate_dkt(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Train DKT on a user subsample's 80% prefixes, then predict-then-extend on the last 20%."""
    skill_ids_sorted = sorted(df["skill_id"].unique())
    skill_to_index = {s: i for i, s in enumerate(skill_ids_sorted)}
    n_skills = len(skill_ids_sorted)

    user_sizes = df.groupby("user_id").size()
    eligible = user_sizes[
        (user_sizes >= DKT_MIN_INTERACTIONS) & (user_sizes <= DKT_MAX_INTERACTIONS)
    ].index
    rng = np.random.RandomState(DKT_SEED)
    sampled_users = rng.choice(eligible, size=min(DKT_MAX_USERS, len(eligible)), replace=False)

    train_sequences = []
    test_sequences = []  # (train_skills, train_corrects, test_skills, test_corrects) per user
    for user_id in sampled_users:
        group = df[df["user_id"] == user_id]
        skills = [skill_to_index[s] for s in group["skill_id"].tolist()]
        corrects = group["correct"].tolist()

        split = int(len(skills) * TRAIN_FRACTION)
        if split < 2 or split == len(skills):
            continue

        train_sequences.append({"skill_ids": skills[:split], "corrects": corrects[:split]})
        test_sequences.append((skills[:split], corrects[:split], skills[split:], corrects[split:]))

    print(
        f"  DKT: training on {len(train_sequences)} user sequences "
        f"({n_skills} distinct skills), evaluating on their held-out 20%..."
    )
    model = train_dkt(train_sequences, n_skills=n_skills, epochs=15, verbose=False)

    y_true, y_pred = [], []
    for train_skills, train_corrects, test_skills, test_corrects in test_sequences:
        history_skills = list(train_skills)
        history_corrects = list(train_corrects)
        for skill, correct in zip(test_skills, test_corrects):
            p = predict_next(model, history_skills, history_corrects, skill, n_skills)
            y_pred.append(p)
            y_true.append(correct)
            history_skills.append(skill)
            history_corrects.append(correct)

    return np.array(y_true), np.array(y_pred)


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))


def calibration_table(y_true: np.ndarray, y_pred: np.ndarray, n_bins: int = 10) -> pd.DataFrame:
    """10 equal-width bins on predicted probability: mean predicted vs actual accuracy per bin."""
    bin_edges = np.linspace(0, 1, n_bins + 1)
    bin_index = np.clip(np.digitize(y_pred, bin_edges[1:-1]), 0, n_bins - 1)

    rows = []
    for b in range(n_bins):
        mask = bin_index == b
        n = int(mask.sum())
        if n == 0:
            rows.append({"bin": b, "mean_predicted": np.nan, "actual_accuracy": np.nan, "n": 0})
            continue
        rows.append({
            "bin": b,
            "mean_predicted": float(y_pred[mask].mean()),
            "actual_accuracy": float(y_true[mask].mean()),
            "n": n,
        })
    return pd.DataFrame(rows)


def expected_calibration_error(cal_table: pd.DataFrame, total_n: int) -> float:
    """Weighted mean |mean_predicted - actual_accuracy| across bins - a single-number summary."""
    valid = cal_table.dropna(subset=["mean_predicted"])
    if valid.empty or total_n == 0:
        return float("nan")
    weighted_gap = (valid["n"] * (valid["mean_predicted"] - valid["actual_accuracy"]).abs()).sum()
    return float(weighted_gap / total_n)


def run_model(name: str, y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    auc = roc_auc_score(y_true, y_pred) if len(set(y_true.tolist())) > 1 else float("nan")
    error = rmse(y_true, y_pred)
    cal = calibration_table(y_true, y_pred)
    ece = expected_calibration_error(cal, len(y_true))

    print(f"\n{name}")
    print(f"  n_test = {len(y_true)}, AUC = {auc:.4f}, RMSE = {error:.4f}, calibration_error = {ece:.4f}")
    print("  calibration table (bin: mean_predicted vs actual_accuracy, n):")
    for _, row in cal.iterrows():
        if row["n"] == 0:
            continue
        print(f"    bin {int(row['bin'])}: predicted={row['mean_predicted']:.3f}  actual={row['actual_accuracy']:.3f}  n={int(row['n'])}")

    cal.insert(0, "model", name)
    return {"model": name, "n_test": len(y_true), "auc": auc, "rmse": error, "calibration_error": ece}, cal


if __name__ == "__main__":
    if not DATA_PATH.exists():
        print(f"Dataset not found at {DATA_PATH}. Download the ASSISTments 2009-2010 "
              f"skill builder CSV into data/ first.")
        sys.exit(1)

    RESULTS_DIR.mkdir(exist_ok=True)
    df = load_data()
    print(f"Loaded {len(df)} rows, {df['user_id'].nunique()} users, {df['skill_id'].nunique()} skills.")

    if not has_usable_timestamps(df):
        print(
            "\nNo usable timestamp column in this dataset (only order_id, which has no "
            "duration). bkt_forget.py needs hours_since_success, so it is NOT evaluated "
            "here - reporting BKT only for this table, plus DKT as a deep-learning "
            "comparison. BKT+forgetting is evaluated instead in simulation, where "
            "elapsed time is generated and therefore known (see simulate.py)."
        )

    summary_rows = []
    calibration_rows = []

    print("\n--- BKT ---")
    y_true, y_pred = evaluate_bkt(df)
    summary, cal = run_model("bkt", y_true, y_pred)
    summary_rows.append(summary)
    calibration_rows.append(cal)

    print("\n--- DKT (comparison only, subsampled for runtime) ---")
    y_true, y_pred = evaluate_dkt(df)
    summary, cal = run_model("dkt", y_true, y_pred)
    summary_rows.append(summary)
    calibration_rows.append(cal)

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(RESULTS_DIR / "model_comparison.csv", index=False)
    pd.concat(calibration_rows, ignore_index=True).to_csv(RESULTS_DIR / "model_calibration.csv", index=False)

    print(f"\nWrote {RESULTS_DIR / 'model_comparison.csv'}")
    print(f"Wrote {RESULTS_DIR / 'model_calibration.csv'}")
    print("\nSummary:")
    print(summary_df.to_string(index=False))
