# Build Guide — Local Development

Everything runs on your own laptop. No cloud, no cost, no internet needed after setup.

```
┌─────────────────┐     HTTP      ┌──────────────────┐    HTTP    ┌─────────────┐
│  Flutter app    │ ───────────►  │  FastAPI backend │ ─────────► │   Ollama    │
│  (phone + web)  │ ◄─────────    │   (Python)       │ ◄───────── │ llama3.2:3b │
└─────────────────┘               └────────┬─────────┘            └─────────────┘
                                           │
                                     ┌─────▼─────┐
                                     │  SQLite   │
                                     │  app.db   │
                                     └───────────┘
```

Build in this order. Each step works on its own before you add the next.

---

# PART 1 — Ollama (Week of Aug 10)

## 1.1 Install

**Windows / Mac:** download from ollama.com and run the installer.
**Linux:** `curl -fsSL https://ollama.com/install.sh | sh`

Then pull the model:

```bash
ollama pull llama3.2:3b        # ~2 GB, needs 8 GB RAM
# If you have 16 GB RAM, better quality:
# ollama pull mistral:7b
```

Test it:

```bash
ollama run llama3.2:3b "Write one multiple choice question about road safety for a 6 year old."
```

If that prints a question, you're done. Ollama now runs a local server at `http://localhost:11434`.

## 1.2 Generate questions from Python

**No training. Only prompting.** The whole trick is asking for JSON so you can parse it.

```python
# generator.py
import requests, json, re

OLLAMA = "http://localhost:11434/api/generate"
MODEL = "llama3.2:3b"

PROMPT = """You are helping a teacher make a quiz for children aged 5 to 8.

Read the lesson below. Write exactly {n} multiple choice questions about it.

Rules:
- Use simple words a young child understands.
- Each question has exactly 4 options.
- Exactly one option is correct.
- The 3 wrong options must be believable, not silly.
- Only ask about things stated in the lesson.
- Reply with ONLY a JSON array. No explanation, no markdown.

Format:
[
  {{"question": "...", "options": ["A","B","C","D"], "correct_index": 0, "source_sentence": "..."}}
]

LESSON:
{lesson}
"""

def generate(lesson_text, n=5):
    r = requests.post(OLLAMA, json={
        "model": MODEL,
        "prompt": PROMPT.format(n=n, lesson=lesson_text),
        "stream": False,
        "options": {"temperature": 0.4}      # lower = more consistent
    }, timeout=300)
    raw = r.json()["response"]

    # the model sometimes wraps JSON in ```json fences — strip them
    raw = re.sub(r"```(json)?", "", raw).strip()
    # grab the outermost array
    m = re.search(r"\[.*\]", raw, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []

    # validate — never trust the model's output shape
    good = []
    for q in items:
        if (isinstance(q.get("options"), list) and len(q["options"]) == 4
                and isinstance(q.get("correct_index"), int)
                and 0 <= q["correct_index"] <= 3
                and q.get("question")):
            good.append(q)
    return good

if __name__ == "__main__":
    lesson = """Before crossing a road, stop at the edge of the footpath.
    Look right, then left, then right again. Listen for vehicles.
    Cross only when there are no vehicles coming. Walk, do not run.
    Use a zebra crossing when one is nearby."""
    for q in generate(lesson, 5):
        print(q["question"])
        for i, o in enumerate(q["options"]):
            print(f"   {'*' if i == q['correct_index'] else ' '} {o}")
        print()
```

**Do this in your first week.** Run it, look at the output, and write down how many questions were good. That number is your first result and it justifies your whole approval-gate argument.

## 1.3 The rule-based comparison

You need this as a baseline, and it takes 30 minutes.

```python
# simple_generator.py
import random, re

STOPWORDS = {"the","a","an","and","or","but","is","are","was","to","of","in","on","when"}

def generate_simple(lesson_text, n=5):
    sentences = [s.strip() for s in re.split(r"[.!?]", lesson_text) if len(s.split()) > 5]
    out = []
    for sent in sentences[:n]:
        words = [w for w in sent.split() if w.lower() not in STOPWORDS and len(w) > 3]
        if not words:
            continue
        answer = random.choice(words)
        question = sent.replace(answer, "______", 1) + "?"
        # distractors: other content words from the lesson
        pool = [w for w in re.findall(r"\b[a-z]{4,}\b", lesson_text.lower())
                if w != answer.lower()]
        distractors = random.sample(list(set(pool)), min(3, len(set(pool))))
        options = [answer] + distractors
        random.shuffle(options)
        out.append({"question": question, "options": options,
                    "correct_index": options.index(answer),
                    "source_sentence": sent})
    return out
```

Now you can report: *"the LLM produced X% usable questions, the rule-based method Y%."* That is a real finding.

---

# PART 2 — Database (Week of Aug 10)

SQLite is a single file. No server to install.

```python
# db.py
import sqlite3
from pathlib import Path

DB = Path("app.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons (
  id INTEGER PRIMARY KEY, title TEXT, content TEXT,
  subject TEXT,                                  -- 'safety' or 'school'
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS topics (
  id INTEGER PRIMARY KEY, lesson_id INTEGER, name TEXT,
  FOREIGN KEY(lesson_id) REFERENCES lessons(id)
);

CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY,
  topic_id INTEGER,
  question TEXT, options TEXT,                   -- JSON array
  correct_index INTEGER,
  source_sentence TEXT,
  generator TEXT,                                -- 'llm' or 'rule'
  status TEXT DEFAULT 'pending',                 -- pending/approved/rejected
  partition TEXT,                                -- 'practice' or 'holdback'
  reject_reason TEXT,
  was_edited INTEGER DEFAULT 0,
  reviewed_at TEXT,
  FOREIGN KEY(topic_id) REFERENCES topics(id)
);

CREATE TABLE IF NOT EXISTS children (
  id INTEGER PRIMARY KEY, name TEXT, age INTEGER
);

CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY,
  child_id INTEGER, question_id INTEGER,
  chosen_index INTEGER, correct INTEGER,
  seconds REAL,
  answered_at TEXT DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(child_id) REFERENCES children(id),
  FOREIGN KEY(question_id) REFERENCES questions(id)
);

CREATE TABLE IF NOT EXISTS knowledge (
  child_id INTEGER, topic_id INTEGER,
  p_known REAL,                                  -- BKT mastery estimate
  half_life_hours REAL,                          -- forgetting speed
  last_success TEXT,
  PRIMARY KEY (child_id, topic_id)
);
"""

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with conn() as c:
        c.executescript(SCHEMA)

if __name__ == "__main__":
    init()
    print("app.db created")
```

**Note the `questions` table.** `status`, `was_edited` and `reject_reason` are how you measure question quality. That table *is* your main result.

---

# PART 3 — Knowledge model (Weeks of Aug 24 – Sep 13)

## 3.1 Plain BKT (your baseline)

Four parameters per topic. Pure Python, no library needed.

```python
# bkt.py
from dataclasses import dataclass

@dataclass
class BKTParams:
    p_init: float = 0.25    # chance child already knows it
    p_learn: float = 0.15   # chance of learning after one attempt
    p_guess: float = 0.25   # 4 options, so guessing = 0.25
    p_slip: float  = 0.10   # knows it but answers wrong

def bkt_update(p_known, correct, prm=BKTParams()):
    """One observation -> updated mastery estimate."""
    if correct:
        num = p_known * (1 - prm.p_slip)
        den = num + (1 - p_known) * prm.p_guess
    else:
        num = p_known * prm.p_slip
        den = num + (1 - p_known) * (1 - prm.p_guess)
    p_post = num / den if den > 0 else p_known
    # learning happens after the attempt
    return p_post + (1 - p_post) * prm.p_learn
```

## 3.2 BKT + forgetting (your contribution)

One extra function. This is the novelty, and it is genuinely small in code — say so honestly.

```python
# bkt_forget.py
from datetime import datetime

def retention(p_known, hours_since_success, half_life_hours):
    """
    Chance the child would answer correctly RIGHT NOW.
    Standard BKT cannot produce this number because it has no time term.
    """
    if half_life_hours <= 0:
        return p_known
    decay = 2 ** (-hours_since_success / half_life_hours)
    return p_known * decay

def hours_since(iso_timestamp):
    if not iso_timestamp:
        return 0.0
    last = datetime.fromisoformat(iso_timestamp)
    return (datetime.now() - last).total_seconds() / 3600.0
```

## 3.3 Estimating the half-life

Follow Settles & Meeder. Fit `half_life = 2^(θ·x)` with features from the child's history.

```python
# halflife.py
import numpy as np
from sklearn.linear_model import Ridge

def features(n_correct, n_wrong, mean_seconds):
    return [np.sqrt(n_correct + 1), np.sqrt(n_wrong + 1),
            np.log1p(mean_seconds), 1.0]

class HalfLifeModel:
    def __init__(self):
        self.m = Ridge(alpha=0.1, fit_intercept=False)

    def fit(self, X, observed_recall, delta_hours):
        """
        observed_recall: 1 if remembered, 0 if not
        delta_hours: time since last practice
        Target: the half-life that would predict this recall.
        """
        eps = 1e-3
        p = np.clip(observed_recall, eps, 1 - eps)
        # from p = 2^(-t/h)  ->  h = -t / log2(p)
        h = -np.asarray(delta_hours) / np.log2(p)
        h = np.clip(h, 0.25, 24 * 365)
        self.m.fit(np.asarray(X), np.log2(h))
        return self

    def predict(self, X):
        return np.clip(2 ** self.m.predict(np.asarray(X)), 0.25, 24 * 365)
```

## 3.4 Testing against a public dataset

Download **ASSISTments 2009-2010 skill builder** (search "assistments 2009 skill builder dataset"). Columns you need: `user_id`, `skill_id`, `correct`, and a timestamp if available.

```python
# evaluate_model.py
import pandas as pd, numpy as np
from sklearn.metrics import roc_auc_score, mean_squared_error
from bkt import bkt_update

df = pd.read_csv("assistments.csv")
df = df.dropna(subset=["skill_id", "correct", "user_id"])

# chronological split per user: first 80% train, last 20% test
preds, truth = [], []
for (uid, sid), g in df.groupby(["user_id", "skill_id"]):
    g = g.sort_index()
    p = 0.25
    split = int(len(g) * 0.8)
    for i, row in enumerate(g.itertuples()):
        if i >= split:
            preds.append(p)                 # predict BEFORE seeing the answer
            truth.append(int(row.correct))
        p = bkt_update(p, bool(row.correct))

print("AUC :", roc_auc_score(truth, preds))
print("RMSE:", np.sqrt(mean_squared_error(truth, preds)))

# calibration — needed because your selector uses the probability as a number
bins = pd.cut(preds, 10)
cal = pd.DataFrame({"p": preds, "y": truth, "bin": bins})
print(cal.groupby("bin", observed=True).agg(mean_pred=("p","mean"),
                                            actual=("y","mean"),
                                            n=("y","size")))
```

Run the same script with your forgetting version and compare. **Both numbers go in Review 2.**

---

# PART 4 — The selector and the simulation (Week of Sep 7)

## 4.1 Four selectors

```python
# selectors.py
import random

def select_book_order(topics, state, position):
    return topics[position % len(topics)]

def select_random(topics, state, position):
    return random.choice(topics)

def select_mastery(topics, state, position):
    """Normal tutoring app: pick the weakest unmastered topic."""
    unmastered = [t for t in topics if state[t]["p_known"] < 0.95]
    if not unmastered:
        return random.choice(topics)
    return min(unmastered, key=lambda t: state[t]["p_known"])

def select_retention(topics, state, position, target=0.75):
    """
    YOUR method: pick the topic whose current retention is closest to
    the target from above. Topics already collapsed get retaught, not tested.
    """
    above = [t for t in topics if state[t]["retention"] >= target]
    if above:
        return min(above, key=lambda t: state[t]["retention"])
    return min(topics, key=lambda t: state[t]["retention"])
```

## 4.2 Simulated learners

```python
# simulate.py
import numpy as np, random
from bkt import bkt_update
from bkt_forget import retention

def make_learner(topics, rng):
    return {t: {"true_known": rng.uniform(0.05, 0.4),
                "learn_rate": rng.uniform(0.08, 0.30),
                "true_halflife": rng.uniform(24, 24 * 30),   # 1 to 30 days
                "p_known": 0.25,
                "retention": 0.25,
                "hours_since": 0.0} for t in topics}

def run(selector, topics, n_sessions=20, items_per_session=6,
        hours_between=24, seed=0, test_delay_hours=24 * 30):
    rng = random.Random(seed)
    npr = np.random.default_rng(seed)
    st = make_learner(topics, rng)

    for s in range(n_sessions):
        for i in range(items_per_session):
            t = selector(topics, st, s * items_per_session + i)
            true_p = st[t]["true_known"] * 2 ** (-st[t]["hours_since"] / st[t]["true_halflife"])
            correct = npr.random() < max(true_p, 0.25)     # 0.25 = guessing
            if correct:
                st[t]["true_known"] = min(1.0, st[t]["true_known"] + st[t]["learn_rate"])
                st[t]["hours_since"] = 0.0
            st[t]["p_known"] = bkt_update(st[t]["p_known"], correct)
            st[t]["retention"] = retention(st[t]["p_known"], st[t]["hours_since"],
                                           st[t]["true_halflife"])
        # time passes between sessions
        for t in topics:
            st[t]["hours_since"] += hours_between
            st[t]["retention"] = retention(st[t]["p_known"], st[t]["hours_since"],
                                           st[t]["true_halflife"])

    # MEASURE: true retention after a long delay — this is the whole point
    final = []
    for t in topics:
        h = st[t]["hours_since"] + test_delay_hours
        final.append(st[t]["true_known"] * 2 ** (-h / st[t]["true_halflife"]))
    return float(np.mean(final))


if __name__ == "__main__":
    from selectors import (select_book_order, select_random,
                           select_mastery, select_retention)
    topics = [f"topic_{i}" for i in range(8)]
    for name, sel in [("book order", select_book_order),
                      ("random", select_random),
                      ("mastery only", select_mastery),
                      ("retention (mine)", select_retention)]:
        scores = [run(sel, topics, seed=s) for s in range(30)]   # 30 seeds
        print(f"{name:>18}: {np.mean(scores):.3f} ± {np.std(scores):.3f}")
```

**Always report the standard deviation across seeds.** A single run proves nothing, and a panel member who knows statistics will ask.

---

# PART 5 — FastAPI backend (Week of Sep 14)

```bash
pip install fastapi uvicorn python-multipart pypdf requests scikit-learn pandas
```

```python
# main.py
import json
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import db, generator, simple_generator
from bkt import bkt_update
from bkt_forget import retention, hours_since

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])   # dev only

db.init()

# ---------- TEACHER ----------
@app.post("/lessons")
async def upload_lesson(title: str, subject: str, file: UploadFile = File(...)):
    raw = await file.read()
    if file.filename.lower().endswith(".pdf"):
        from pypdf import PdfReader
        import io
        text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)
    else:
        text = raw.decode("utf-8", errors="ignore")

    with db.conn() as c:
        cur = c.execute("INSERT INTO lessons (title, content, subject) VALUES (?,?,?)",
                        (title, text, subject))
        lesson_id = cur.lastrowid
        # one topic per paragraph — simple and good enough
        paras = [p.strip() for p in text.split("\n\n") if len(p.split()) > 15]
        topic_ids = []
        for i, para in enumerate(paras):
            t = c.execute("INSERT INTO topics (lesson_id, name) VALUES (?,?)",
                          (lesson_id, f"{title} — part {i+1}")).lastrowid
            topic_ids.append((t, para))
    return {"lesson_id": lesson_id, "topics": len(topic_ids)}


@app.post("/lessons/{lesson_id}/generate")
def generate_questions(lesson_id: int, per_topic: int = 4, method: str = "llm"):
    made = 0
    with db.conn() as c:
        lesson = c.execute("SELECT content FROM lessons WHERE id=?", (lesson_id,)).fetchone()
        topics = c.execute("SELECT id, name FROM topics WHERE lesson_id=?", (lesson_id,)).fetchall()
        paras = [p.strip() for p in lesson["content"].split("\n\n") if len(p.split()) > 15]

        for topic, para in zip(topics, paras):
            fn = generator.generate if method == "llm" else simple_generator.generate_simple
            for q in fn(para, per_topic):
                c.execute("""INSERT INTO questions
                    (topic_id, question, options, correct_index, source_sentence, generator)
                    VALUES (?,?,?,?,?,?)""",
                    (topic["id"], q["question"], json.dumps(q["options"]),
                     q["correct_index"], q.get("source_sentence", ""), method))
                made += 1
    return {"generated": made}


@app.get("/questions/pending")
def pending():
    with db.conn() as c:
        rows = c.execute("""SELECT q.*, t.name AS topic FROM questions q
                            JOIN topics t ON t.id=q.topic_id
                            WHERE q.status='pending'""").fetchall()
    return [dict(r) | {"options": json.loads(r["options"])} for r in rows]


class Decision(BaseModel):
    status: str                 # 'approved' or 'rejected'
    partition: str = "practice" # 'practice' or 'holdback'
    reject_reason: str | None = None
    question: str | None = None       # set if the teacher edited it
    options: list[str] | None = None
    correct_index: int | None = None

@app.post("/questions/{qid}/review")
def review(qid: int, d: Decision):
    """THE SAFETY GATE. Nothing reaches a child without passing through here."""
    edited = 1 if d.question is not None else 0
    with db.conn() as c:
        if edited:
            c.execute("""UPDATE questions SET question=?, options=?, correct_index=?
                         WHERE id=?""",
                      (d.question, json.dumps(d.options), d.correct_index, qid))
        c.execute("""UPDATE questions
                     SET status=?, partition=?, reject_reason=?, was_edited=?,
                         reviewed_at=CURRENT_TIMESTAMP
                     WHERE id=?""",
                  (d.status, d.partition, d.reject_reason, edited, qid))
    return {"ok": True}


@app.get("/stats/generation")
def generation_stats():
    """This endpoint produces your headline result."""
    with db.conn() as c:
        rows = c.execute("""SELECT generator, status, was_edited, COUNT(*) n
                            FROM questions WHERE status != 'pending'
                            GROUP BY generator, status, was_edited""").fetchall()
    return [dict(r) for r in rows]


# ---------- CHILD ----------
@app.get("/quiz/next/{child_id}")
def next_question(child_id: int, target: float = 0.75):
    with db.conn() as c:
        topics = c.execute("""SELECT DISTINCT t.id, t.name FROM topics t
                              JOIN questions q ON q.topic_id=t.id
                              WHERE q.status='approved' AND q.partition='practice'"""
                           ).fetchall()
        if not topics:
            return {"done": True}

        scored = []
        for t in topics:
            k = c.execute("SELECT * FROM knowledge WHERE child_id=? AND topic_id=?",
                          (child_id, t["id"])).fetchone()
            p = k["p_known"] if k else 0.25
            hl = k["half_life_hours"] if k else 24 * 7
            hrs = hours_since(k["last_success"]) if k else 0.0
            scored.append((t["id"], retention(p, hrs, hl)))

        above = [s for s in scored if s[1] >= target]
        topic_id = min(above or scored, key=lambda s: s[1])[0]

        q = c.execute("""SELECT * FROM questions WHERE topic_id=? AND status='approved'
                         AND partition='practice' ORDER BY RANDOM() LIMIT 1""",
                      (topic_id,)).fetchone()
    return dict(q) | {"options": json.loads(q["options"])}


class Answer(BaseModel):
    child_id: int
    question_id: int
    chosen_index: int
    seconds: float

@app.post("/answer")
def submit(a: Answer):
    with db.conn() as c:
        q = c.execute("SELECT topic_id, correct_index FROM questions WHERE id=?",
                      (a.question_id,)).fetchone()
        correct = int(a.chosen_index == q["correct_index"])
        c.execute("""INSERT INTO attempts
                     (child_id, question_id, chosen_index, correct, seconds)
                     VALUES (?,?,?,?,?)""",
                  (a.child_id, a.question_id, a.chosen_index, correct, a.seconds))

        k = c.execute("SELECT * FROM knowledge WHERE child_id=? AND topic_id=?",
                      (a.child_id, q["topic_id"])).fetchone()
        p = bkt_update(k["p_known"] if k else 0.25, bool(correct))
        hl = (k["half_life_hours"] if k else 24 * 7)
        last = "CURRENT_TIMESTAMP" if correct else None

        if k:
            if correct:
                c.execute("""UPDATE knowledge SET p_known=?, last_success=CURRENT_TIMESTAMP
                             WHERE child_id=? AND topic_id=?""", (p, a.child_id, q["topic_id"]))
            else:
                c.execute("UPDATE knowledge SET p_known=? WHERE child_id=? AND topic_id=?",
                          (p, a.child_id, q["topic_id"]))
        else:
            c.execute("""INSERT INTO knowledge
                         (child_id, topic_id, p_known, half_life_hours, last_success)
                         VALUES (?,?,?,?, CASE WHEN ? THEN CURRENT_TIMESTAMP END)""",
                      (a.child_id, q["topic_id"], p, hl, correct))
    return {"correct": bool(correct), "correct_index": q["correct_index"]}


# ---------- REPORT ----------
@app.get("/report/{child_id}")
def report(child_id: int):
    with db.conn() as c:
        rows = c.execute("""
            SELECT t.name AS topic, k.p_known, k.half_life_hours, k.last_success,
              (SELECT AVG(a.correct) FROM attempts a JOIN questions q ON q.id=a.question_id
                 WHERE a.child_id=k.child_id AND q.topic_id=k.topic_id
                   AND q.partition='practice') AS practice_acc,
              (SELECT AVG(a.correct) FROM attempts a JOIN questions q ON q.id=a.question_id
                 WHERE a.child_id=k.child_id AND q.topic_id=k.topic_id
                   AND q.partition='holdback') AS holdback_acc
            FROM knowledge k JOIN topics t ON t.id=k.topic_id
            WHERE k.child_id=?""", (child_id,)).fetchall()

    out = []
    for r in rows:
        d = dict(r)
        d["retention_now"] = retention(r["p_known"], hours_since(r["last_success"]),
                                        r["half_life_hours"])
        d["due_for_revision"] = d["retention_now"] < 0.7
        if r["practice_acc"] is not None and r["holdback_acc"] is not None:
            d["transfer_gap"] = r["practice_acc"] - r["holdback_acc"]
        out.append(d)
    return out
```

Run it:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000/docs` — FastAPI gives you a free test interface. **Test every endpoint here before touching Flutter.**

---

# PART 6 — Flutter app (Week of Sep 14)

```bash
flutter create quiz_app
cd quiz_app
flutter pub add http flutter_tts
```

Build the screens in this order: **approval → child quiz → report**. If you run out of time, a rough report screen is acceptable; a missing approval screen is not, because it's your novelty.

```dart
// lib/api.dart
import 'dart:convert';
import 'package:http/http.dart' as http;

class Api {
  // Android emulator: 10.0.2.2   Real phone: your laptop's LAN IP
  static const base = 'http://10.0.2.2:8000';

  static Future<List<dynamic>> pending() async {
    final r = await http.get(Uri.parse('$base/questions/pending'));
    return jsonDecode(r.body);
  }

  static Future<void> review(int id, String status, String partition,
      {String? reason}) async {
    await http.post(Uri.parse('$base/questions/$id/review'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'status': status, 'partition': partition,
                          'reject_reason': reason}));
  }

  static Future<Map<String, dynamic>> nextQuestion(int childId) async {
    final r = await http.get(Uri.parse('$base/quiz/next/$childId'));
    return jsonDecode(r.body);
  }

  static Future<Map<String, dynamic>> answer(
      int childId, int qid, int chosen, double seconds) async {
    final r = await http.post(Uri.parse('$base/answer'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'child_id': childId, 'question_id': qid,
                          'chosen_index': chosen, 'seconds': seconds}));
    return jsonDecode(r.body);
  }

  static Future<List<dynamic>> report(int childId) async {
    final r = await http.get(Uri.parse('$base/report/$childId'));
    return jsonDecode(r.body);
  }
}
```

```dart
// lib/approval_screen.dart  — the safety gate
import 'package:flutter/material.dart';
import 'api.dart';

class ApprovalScreen extends StatefulWidget {
  const ApprovalScreen({super.key});
  @override State<ApprovalScreen> createState() => _S();
}

class _S extends State<ApprovalScreen> {
  List<dynamic> qs = [];
  bool loading = true;

  @override void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => loading = true);
    final data = await Api.pending();
    setState(() { qs = data; loading = false; });
  }

  Future<void> _decide(int id, String status, String partition,
      {String? reason}) async {
    await Api.review(id, status, partition, reason: reason);
    _load();
  }

  @override Widget build(BuildContext c) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (qs.isEmpty) return const Center(child: Text('No questions waiting'));

    return Scaffold(
      appBar: AppBar(title: Text('Review questions (${qs.length})')),
      body: ListView.builder(
        itemCount: qs.length,
        itemBuilder: (c, i) {
          final q = qs[i];
          final opts = (q['options'] as List).cast<String>();
          return Card(
            margin: const EdgeInsets.all(12),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(q['topic'] ?? '', style: const TextStyle(fontSize: 12,
                    color: Colors.teal, fontWeight: FontWeight.bold)),
                const SizedBox(height: 6),
                Text(q['question'], style: const TextStyle(
                    fontSize: 17, fontWeight: FontWeight.w600)),
                const SizedBox(height: 10),
                ...opts.asMap().entries.map((e) {
                  final isCorrect = e.key == q['correct_index'];
                  return Row(children: [
                    Icon(isCorrect ? Icons.check_circle : Icons.circle_outlined,
                         size: 18, color: isCorrect ? Colors.green : Colors.grey),
                    const SizedBox(width: 8),
                    Expanded(child: Text(e.value)),
                  ]);
                }),
                const Divider(height: 22),
                Text('From: "${q['source_sentence'] ?? ''}"',
                     style: const TextStyle(fontSize: 11, fontStyle: FontStyle.italic,
                                            color: Colors.black54)),
                const SizedBox(height: 10),
                Wrap(spacing: 8, children: [
                  ElevatedButton.icon(
                    icon: const Icon(Icons.check, size: 18),
                    label: const Text('Approve'),
                    onPressed: () => _decide(q['id'], 'approved', 'practice')),
                  OutlinedButton(
                    child: const Text('Approve as test item'),
                    onPressed: () => _decide(q['id'], 'approved', 'holdback')),
                  TextButton(
                    style: TextButton.styleFrom(foregroundColor: Colors.red),
                    child: const Text('Wrong answer'),
                    onPressed: () => _decide(q['id'], 'rejected', 'practice',
                                             reason: 'wrong_answer')),
                  TextButton(
                    child: const Text('Unclear'),
                    onPressed: () => _decide(q['id'], 'rejected', 'practice',
                                             reason: 'unclear')),
                ]),
              ]),
            ),
          );
        },
      ),
    );
  }
}
```

For the child screen, use large picture buttons, `flutter_tts` to read the question aloud, and **no score, no timer, no red X**. Correct the wrong answer gently and move on.

Run on web: `flutter run -d chrome`. Run on phone: `flutter run`.

---

# PART 7 — What to have ready for each review

| Review | Date | You must show |
|---|---|---|
| **II** | 27 Sep | Ollama generating; approval screen working live; % usable questions; BKT fitted on ASSISTments with AUC/RMSE; first simulation numbers; report 50% written |
| **III** | 11 Oct | All three screens; both generators compared; both knowledge models compared; four selectors compared over 30 seeds; teacher review results; final report |

## Order of priority if time runs short

1. Approval screen + generation stats — **this is your novelty, never cut it**
2. BKT and BKT+forgetting on the public dataset
3. Simulation with four selectors
4. Child quiz screen
5. Report screen (can be a plain table)

## The three numbers that matter most

- **% of generated questions approved without editing** — your generation result
- **Number of wrong or unsafe answers caught at approval** — your safety argument, with evidence
- **Retention after delay, your selector vs three baselines, mean ± std over 30 seeds** — your main claim

If a negative result appears, report it. "The forgetting-aware selector did not beat mastery-only selection under these simulation assumptions" is a legitimate M.Tech finding and defends better than a number nobody believes.

---

# Setup checklist

```
[ ] Ollama installed, llama3.2:3b pulled, test prompt works
[ ] Python venv created, packages installed
[ ] python db.py  -> app.db exists
[ ] python generator.py -> prints questions from a road-safety paragraph
[ ] Count how many were good. Write the number down. This is result #1.
[ ] ASSISTments dataset downloaded
[ ] uvicorn running, /docs page opens
[ ] flutter create done, flutter run -d chrome works
[ ] Approval screen shows pending questions from the backend
```
