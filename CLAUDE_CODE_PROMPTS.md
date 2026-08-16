# Claude Code Prompts — Build Guide

## Before you start

Create the folder and open it in VS Code:

```bash
mkdir quiz-project && cd quiz-project
git init
code .
```

Then open Claude Code in the terminal (`claude`) or the VS Code extension.

**Two rules that will save you hours:**

1. **One phase at a time.** Do not paste all nine prompts at once. Finish a phase, run it, commit, then move on.
2. **Commit after every phase.** `git add -A && git commit -m "phase N done"`. If a later phase breaks something you can go back.

---

# STEP 0 — Set up project context (do this first)

Paste this as your very first prompt:

```
Create a file called CLAUDE.md in the project root with the content below,
exactly as written. Then create the folder structure listed at the end.
Do not write any other code yet.

---CLAUDE.md CONTENT---

# Project: Teacher-Approved Automatic Quiz System

M.Tech case study. Generates quiz questions from an uploaded lesson using a
local LLM, requires teacher approval before any question reaches a child,
then selects questions based on modelled forgetting.

## Hard rules

- NO model training and NO fine-tuning. Use Llama 3.2 3B pre-trained via
  Ollama at http://localhost:11434 with prompting only.
- Everything runs locally. No cloud services, no API keys, no paid services.
- SQLite only. No Postgres, no Docker, no Firebase.
- No question may reach a child without passing through teacher approval.
  This is the core research contribution, not a feature.
- Keep code simple and readable. This is a student project that must be
  explained to an examiner. Prefer plain functions over classes and
  frameworks. No abstractions added "for later".
- Every module must be runnable standalone with `python module.py` for testing.
- Add short comments explaining WHY, not what.

## Stack

- Backend: Python 3.11+, FastAPI, uvicorn
- LLM runner: Ollama, model llama3.2:3b
- ML: scikit-learn, numpy, pandas. PyTorch only for the DKT comparison model.
- Database: SQLite via the built-in sqlite3 module
- App: Flutter (Dart), targets Android and web
- Testing: pytest

## Repository layout

quiz-project/
  backend/
    generator_llm.py      # Ollama question generation
    generator_rule.py     # rule-based baseline
    db.py                 # schema and connection
    bkt.py                # Bayesian Knowledge Tracing baseline
    bkt_forget.py         # BKT + forgetting (the contribution)
    halflife.py           # forgetting-speed estimation
    selectors.py          # four question-selection methods
    simulate.py           # simulated learners for policy comparison
    evaluate.py           # AUC / RMSE / calibration on public dataset
    main.py               # FastAPI app
    tests/
  app/                    # Flutter project
  data/                   # public dataset goes here (gitignored)
  results/                # generated tables and figures
  CLAUDE.md

## Terminology to use in code and comments

- "retention" = probability the child answers correctly if asked right now
- "practice" items = used for learning, feed the knowledge model
- "holdback" items = never practised, used only to measure transfer
- "transfer gap" = practice accuracy minus holdback accuracy

---END CLAUDE.md---

After creating CLAUDE.md, create the folder structure above with empty
placeholder files, plus .gitignore (ignore data/, __pycache__/, *.db,
.venv/, app/build/), and requirements.txt with: fastapi, uvicorn,
python-multipart, pypdf, requests, scikit-learn, pandas, numpy, pytest.

Then stop and tell me what you created.
```

**Why this matters:** Claude Code reads CLAUDE.md on every request. Without it, by phase 5 it will have forgotten that you are not allowed to train a model, and will try to fine-tune something.

---

# STEP 1 — Question generation

Install Ollama first, outside Claude Code:

```bash
# download from ollama.com, then:
ollama pull llama3.2:3b
ollama run llama3.2:3b "say hello"    # confirm it works
```

Then prompt:

```
Implement backend/generator_llm.py.

Goal: take a block of lesson text, return a list of multiple-choice questions.

Requirements:
- POST to http://localhost:11434/api/generate with model llama3.2:3b,
  stream False, temperature 0.4.
- The prompt must ask for ONLY a JSON array, no markdown, no explanation.
- Each item: question (string), options (exactly 4 strings), correct_index
  (int 0-3), source_sentence (string, quoted from the lesson).
- The prompt must say: simple words for children aged 5 to 8; the three wrong
  options must be believable, not silly; only ask about facts stated in the
  lesson.
- The model WILL sometimes wrap JSON in ```json fences and WILL sometimes
  return malformed items. Strip fences, extract the outermost [...] with a
  regex, and validate every item. Silently drop items that fail validation
  and log how many were dropped.
- Function signature: generate(lesson_text: str, n: int = 5) -> list[dict]
- Add a __main__ block that runs it on this road-safety paragraph and prints
  each question with the correct option marked:

  "Before crossing a road, stop at the edge of the footpath. Look right, then
  left, then right again. Listen for vehicles. Cross only when there are no
  vehicles coming. Walk, do not run. Use a zebra crossing when one is nearby."

Then run it with `python backend/generator_llm.py` and show me the actual
output. If the model returns nothing usable, adjust the prompt and retry
until you get at least 3 valid questions.
```

Then:

```
Implement backend/generator_rule.py — the non-ML baseline.

Take a sentence, remove one content word (skip stopwords, skip words under
4 letters), turn it into a fill-in-the-blank question. Distractors are other
content words drawn from elsewhere in the lesson.

Same output format as generator_llm.py so both are interchangeable.
Same __main__ test block with the same paragraph.

Run it and show me the output.
```

**Then do this yourself, and write down the answer:** run the LLM generator on three or four different safety paragraphs. Count how many questions were good, how many were unclear, and **how many marked a wrong answer as correct**. That last number is your most important result and the whole justification for the approval gate.

---

# STEP 2 — Database

```
Implement backend/db.py.

SQLite, file app.db in the project root. Use sqlite3 with
row_factory = sqlite3.Row. Provide conn() and init().

Tables:

lessons(id, title, content, subject, created_at)
  subject is 'safety' or 'school'

topics(id, lesson_id FK, name)

questions(id, topic_id FK, question, options TEXT as JSON,
  correct_index INT, source_sentence, generator TEXT 'llm' or 'rule',
  status TEXT default 'pending' -- pending/approved/rejected,
  partition TEXT -- 'practice' or 'holdback',
  reject_reason TEXT, was_edited INT default 0, reviewed_at)

children(id, name, age)

attempts(id, child_id FK, question_id FK, chosen_index, correct INT,
  seconds REAL, answered_at)

knowledge(child_id, topic_id, p_known REAL, half_life_hours REAL,
  last_success TEXT, PRIMARY KEY (child_id, topic_id))

The questions table columns status, was_edited and reject_reason are how the
research measures question quality, so do not simplify them away.

Add a __main__ block that calls init() and prints the created tables.
Run it.
```

---

# STEP 3 — Knowledge models

```
Implement three files. Keep the maths visible and commented — an examiner
will ask me to explain these.

backend/bkt.py — Bayesian Knowledge Tracing baseline.
  Dataclass BKTParams: p_init 0.25, p_learn 0.15, p_guess 0.25, p_slip 0.10.
  p_guess is 0.25 because there are 4 options.
  Function bkt_update(p_known, correct, params) -> new p_known.
  Apply Bayes on the observation, then apply the learning transition.

backend/bkt_forget.py — the contribution.
  retention(p_known, hours_since_success, half_life_hours) -> float
  Use exponential decay: p_known * 2 ** (-hours / half_life).
  Comment clearly that standard BKT cannot produce this number because it
  has no time term, and that this is the quantity the selector needs.
  Also provide hours_since(iso_timestamp) -> float.

backend/halflife.py — estimate forgetting speed per learner and topic.
  Follow Settles & Meeder half-life regression: half_life = 2 ** (theta . x).
  Features: sqrt(n_correct+1), sqrt(n_wrong+1), log1p(mean_seconds), 1.0.
  Fit with sklearn Ridge on log2(half_life) targets, where the target is
  derived from observed recall p and elapsed time t via h = -t / log2(p).
  Clip half-life to [0.25 hours, 1 year].

Each file needs a __main__ block with a small worked example printed to
screen. Run all three and show me the output.
```

---

# STEP 4 — Evaluate on real data

Download the dataset yourself first: search "ASSISTments 2009 2010 skill builder dataset", put the CSV in `data/`.

```
Implement backend/evaluate.py.

Load the ASSISTments CSV from data/. Columns needed: user_id, skill_id,
correct. Drop rows with nulls in those.

For each (user_id, skill_id) group in chronological order:
  - split 80/20
  - for test rows, record the model's prediction BEFORE seeing the answer
  - update the model after each row

Report for each model: AUC (roc_auc_score), RMSE, and a 10-bin calibration
table showing mean predicted probability vs actual accuracy per bin.

Calibration matters because the selector consumes the probability as a
number, not a ranking. Explain that in a comment.

Run for two models: bkt.py, and bkt_forget.py if the dataset has usable
timestamps. If it has no timestamps, print a clear message saying so and
report BKT only — do not fabricate a time column.

Write the results to results/model_comparison.csv and print them.
Run it and show me the numbers.
```

---

# STEP 5 — Selectors and simulation

```
Implement backend/selectors.py with four functions, all taking
(topics, state, position) and returning one topic id:

- select_book_order: fixed curricular order (what most classes do now)
- select_random: uniform random (controls for adaptivity itself)
- select_mastery: lowest p_known among topics below 0.95 (what a normal
  adaptive tutoring app does)
- select_retention: MY METHOD. Pick the topic whose retention is closest to
  a target threshold (default 0.75) FROM ABOVE. If none are above the
  threshold, pick the lowest. Comment why: a topic that has already
  collapsed and one that is securely held both yield little information
  from another presentation.

Then implement backend/simulate.py:

- make_learner(topics, rng): each topic gets true_known (0.05-0.4),
  learn_rate (0.08-0.30), true_halflife hours (24 to 720).
- run(selector, topics, n_sessions=20, items_per_session=6,
  hours_between=24, seed=0, test_delay_hours=720) -> float
  Simulate answers from the TRUE parameters (with 0.25 guess floor), update
  the estimated model, advance time between sessions.
  Return mean TRUE retention after test_delay_hours. That is the outcome
  being measured.
- __main__: run all four selectors over 30 seeds, print
  "name: mean ± std" and also the number of presentations used.

Reporting mean without standard deviation across seeds would be
meaningless, so always print both.

Write results to results/selector_comparison.csv. Run it and show me.
```

---

# STEP 6 — Backend API

```
Implement backend/main.py with FastAPI. Enable permissive CORS with a
comment saying it is for local development only.

Teacher endpoints:
- POST /lessons  (title, subject, file upload) — extract text from PDF with
  pypdf or decode as UTF-8; split into topics by paragraph (>15 words);
  store lesson and topics; return counts.
- POST /lessons/{id}/generate?per_topic=4&method=llm — generate questions
  for every topic, store them with status 'pending'.
- GET /questions/pending — all pending questions with their topic name,
  options parsed from JSON.
- POST /questions/{id}/review — body: status ('approved'/'rejected'),
  partition ('practice'/'holdback'), reject_reason, and optionally edited
  question/options/correct_index. Set was_edited=1 if edits were supplied.
  THIS IS THE SAFETY GATE. Nothing reaches a child without it.
- GET /stats/generation — counts grouped by generator, status, was_edited.
  This endpoint produces the headline research result.

Child endpoints:
- GET /quiz/next/{child_id} — compute retention per topic from the knowledge
  table, pick a topic with select_retention, return one random approved
  practice question from it.
- POST /answer — record the attempt with correctness and seconds, update
  p_known with bkt_update, set last_success if correct.

Report endpoint:
- GET /report/{child_id} — per topic: p_known, retention now, whether
  revision is due (retention < 0.7), practice accuracy, holdback accuracy,
  and transfer gap (practice minus holdback).

Then write backend/tests/test_api.py using FastAPI TestClient covering:
upload, generate (mock the Ollama call), pending, approve, reject,
quiz/next, answer, report.

Run uvicorn, then run pytest, and show me both results.
```

---

# STEP 7 — Flutter app

```
Create the Flutter project in app/ targeting Android and web.

flutter create app
cd app && flutter pub add http flutter_tts

Build THREE screens in this order of priority. The approval screen is the
research contribution so it must work first and best.

1. lib/approval_screen.dart — teacher reviews generated questions.
   For each pending question show: topic name, question text, all 4 options
   with a tick on the marked-correct one, and the source sentence it came
   from. Four actions: Approve (practice), Approve as test item (holdback),
   Reject - wrong answer, Reject - unclear. Refresh the list after each
   decision.

2. lib/quiz_screen.dart — child answers questions.
   Large tappable option cards. Use flutter_tts to read the question aloud.
   NO score display, NO countdown timer, NO red X, NO negative sound.
   A wrong answer shows the correct one with a gentle explanation and moves
   on. Session ends after a fixed 7 minutes, not a fixed question count.

3. lib/report_screen.dart — teacher view.
   Table of topics with retention now, revision due flag, and transfer gap.
   A plain table is fine; do not spend time on charts.

Also lib/api.dart with the HTTP client. Base URL http://10.0.2.2:8000 for
the Android emulator, with a comment explaining that a real device needs the
laptop's LAN IP instead.

Run `flutter run -d chrome` and confirm the approval screen loads data from
the backend. Show me any errors.
```

---

# STEP 8 — Results for the report

```
Create backend/make_results.py.

Read from app.db and the results/ CSVs, produce these tables as CSV files
in results/, ready to paste into my report:

1. generation_quality.csv — per generator: total generated, approved as-is,
   edited, rejected, and the percentage of each.
2. reject_reasons.csv — count per reject_reason, plus one example question
   text for each reason.
3. model_comparison.csv — AUC, RMSE, calibration error per knowledge model.
4. selector_comparison.csv — mean and std retention per selector over 30
   seeds, plus presentations used.
5. unsafe_caught.csv — every question rejected with reason 'wrong_answer',
   with its full text, options, and which option the model marked correct.

Table 5 is the most important output of the whole project. It is the
evidence that the approval gate is necessary rather than merely prudent.

Also generate two matplotlib figures saved as PNG in results/:
- a bar chart of generation outcomes by generator
- a bar chart of selector retention with error bars

Run it and list the files created.
```

---

# Useful commands inside Claude Code

| Command | What it does |
|---|---|
| `/init` | Scans the repo and writes/updates CLAUDE.md |
| `/clear` | Clears context. Use between phases to avoid confusion |
| Shift+Tab | Toggles plan mode — Claude proposes before editing |
| `/model` | Switch model if a task needs more reasoning |

**Ask it to run things.** "Write the file" produces code that may not work. "Write the file, run it, and show me the output" produces code that does. Always ask for the second.

**When something breaks,** paste the actual error text rather than describing it. "It doesn't work" wastes a turn; the traceback fixes it in one.

---

# Two things to be careful about

**You must be able to explain this code.** At Review 2 you will demonstrate it live, and at Review 3 an examiner may ask how the retention formula works or why you kept BKT alongside the neural models. After each phase, read what was written and make sure you follow it. If a function is unclear, ask Claude Code to explain it line by line — that is a good use of the tool.

**Do not let it expand the scope.** Claude Code will happily suggest Docker, a proper ORM, authentication, a nicer state management library. Say no. Every one of those is a week you do not have, and none of them appear in your results tables. The hard rules in CLAUDE.md exist to push back on this, but you will still need to decline occasionally.

---

# Phase checklist

```
[ ] Step 0 — CLAUDE.md and folder structure, committed
[ ] Step 1 — both generators run; I have counted the good/bad/dangerous questions
[ ] Step 2 — app.db created with all six tables
[ ] Step 3 — bkt, bkt_forget, halflife all run standalone
[ ] Step 4 — AUC and RMSE numbers obtained on the real dataset
[ ] Step 5 — four selectors compared over 30 seeds with std
[ ] Step 6 — uvicorn runs, /docs works, pytest passes
[ ] Step 7 — approval screen loads real data in Chrome
[ ] Step 8 — all five results CSVs and two figures generated
```

Steps 1 to 5 are the research. Steps 6 to 8 are the demonstration. If time
runs short in September, a complete Steps 1-5 with a working approval screen
defends far better than a polished app with no numbers.
