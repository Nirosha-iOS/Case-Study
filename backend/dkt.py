"""Deep Knowledge Tracing (Piech et al., 2015) - comparison model only.

This is NOT the proposed system. bkt.py and bkt_forget.py are the models
the app actually runs, because the selector and the teacher report both
need one interpretable per-topic number, which a neural sequence model does
not give you. DKT exists purely so evaluate.py can report whether a deep
model beats the simple ones on the public dataset - and Gervet et al.
(2020) found that it usually does not, which is the whole reason the
simple models are kept as the production choice (see CLAUDE.md).

WHY PyTorch only here: everything else in this project uses scikit-learn
and numpy; PyTorch is added only for this one comparison model, because an
LSTM cannot be expressed with the sklearn API.
"""

import torch
import torch.nn as nn


class DKTModel(nn.Module):
    """Input: one-hot (skill, correctness) per step. Output: per-skill P(correct), per step."""

    def __init__(self, n_skills: int, hidden_size: int = 32):
        super().__init__()
        self.n_skills = n_skills
        self.lstm = nn.LSTM(input_size=2 * n_skills, hidden_size=hidden_size, batch_first=True)
        self.output = nn.Linear(hidden_size, n_skills)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.lstm(x)
        return torch.sigmoid(self.output(out))  # (batch, seq_len, n_skills)


def encode_sequence(skill_ids: list[int], corrects: list[int], n_skills: int) -> torch.Tensor:
    """One interaction (skill_id, correct) -> a length 2*n_skills one-hot vector.

    Slot skill_id is set if the answer was wrong; slot skill_id + n_skills is
    set if it was correct. This is the standard DKT input encoding: it lets
    the LSTM see both which skill was attempted and whether it was correct.
    """
    seq_len = len(skill_ids)
    x = torch.zeros(seq_len, 2 * n_skills)
    for t, (skill, correct) in enumerate(zip(skill_ids, corrects)):
        x[t, skill + (n_skills if correct else 0)] = 1.0
    return x


def train_dkt(
    sequences: list[dict],
    n_skills: int,
    epochs: int = 20,
    hidden_size: int = 32,
    lr: float = 0.01,
    verbose: bool = True,
) -> DKTModel:
    """Train on [{"skill_ids": [...], "corrects": [...]}, ...] per-student sequences.

    Standard DKT training target: at step t the model has seen interactions
    0..t and must predict correctness of skill_ids[t+1] - i.e. input is the
    sequence shifted one step earlier than the target, exactly matching how
    evaluate.py scores "prediction BEFORE seeing the answer." The loss for
    each step only touches the ONE skill actually answered next; the rest of
    that step's output vector is ignored, since we have no label for it.
    """
    model = DKTModel(n_skills, hidden_size)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = nn.BCELoss()

    for epoch in range(epochs):
        total_loss, n_batches = 0.0, 0
        for seq in sequences:
            skill_ids, corrects = seq["skill_ids"], seq["corrects"]
            if len(skill_ids) < 2:
                continue  # need at least one input step and one target step

            x = encode_sequence(skill_ids[:-1], corrects[:-1], n_skills).unsqueeze(0)
            preds = model(x).squeeze(0)  # (seq_len - 1, n_skills)

            target_skills = skill_ids[1:]
            target_correct = torch.tensor(corrects[1:], dtype=torch.float32)
            predicted_correct = preds[range(len(target_skills)), target_skills]

            loss = loss_fn(predicted_correct, target_correct)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            total_loss += loss.item()
            n_batches += 1

        if verbose and n_batches and (epoch % 5 == 0 or epoch == epochs - 1):
            print(f"  epoch {epoch:>3}: mean BCE loss = {total_loss / n_batches:.4f}")

    return model


def predict_next(
    model: DKTModel, skill_ids: list[int], corrects: list[int], next_skill: int, n_skills: int
) -> float:
    """P(correct) on next_skill given the history seen so far, called BEFORE the answer is known.

    Same calling convention as bkt_update/retention: this is what evaluate.py
    calls at each held-out row to score AUC/RMSE without peeking at the label.
    """
    model.eval()
    with torch.no_grad():
        if not skill_ids:
            return 0.5  # no history yet: uninformative prior, same convention as p_init in bkt.py
        x = encode_sequence(skill_ids, corrects, n_skills).unsqueeze(0)
        preds = model(x).squeeze(0)
        return preds[-1, next_skill].item()


if __name__ == "__main__":
    # tiny synthetic worked example: 3 skills, students who mostly improve
    # on skill 0 with practice
    torch.manual_seed(0)
    n_skills = 3
    sequences = [
        {"skill_ids": [0, 0, 1, 0, 2, 0], "corrects": [0, 1, 0, 1, 0, 1]},
        {"skill_ids": [1, 1, 0, 1, 2, 1], "corrects": [0, 0, 1, 1, 0, 1]},
        {"skill_ids": [2, 0, 2, 1, 2, 0], "corrects": [0, 0, 1, 0, 1, 1]},
        {"skill_ids": [0, 1, 2, 0, 1, 2], "corrects": [1, 0, 0, 1, 1, 0]},
    ]

    print("Training DKT on 4 synthetic student sequences, 3 skills:")
    model = train_dkt(sequences, n_skills=n_skills, epochs=20)

    print("\nWorked example: predicted P(correct) on skill 0 as history accumulates:")
    history_skills: list[int] = []
    history_correct: list[int] = []
    for skill, correct in zip([0, 0, 1, 0], [0, 1, 0, 1]):
        p = predict_next(model, history_skills, history_correct, next_skill=0, n_skills=n_skills)
        print(f"  after {len(history_skills)} answer(s): P(correct on skill 0) = {p:.3f}")
        history_skills.append(skill)
        history_correct.append(correct)
