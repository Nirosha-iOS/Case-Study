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
    bkt_forget.py          # BKT + forgetting (the contribution)
    halflife.py            # forgetting-speed estimation
    topic_selectors.py      # four question-selection methods (named topic_selectors,
                             # not selectors, to avoid colliding with Python's stdlib
                             # selectors module that asyncio/anyio import internally)
    simulate.py             # simulated learners for policy comparison
    evaluate.py             # AUC / RMSE / calibration on public dataset
    main.py                 # FastAPI app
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
