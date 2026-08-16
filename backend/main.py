"""FastAPI backend tying every other module together.

Route groups: teacher (upload, generate, review, stats), child (get a
question, submit an answer), report (per-topic progress for the teacher).

POST /questions/{id}/review is the safety gate described in CLAUDE.md: it
is the only path by which a question's status can become 'approved', and
nothing else in this file ever hands a question to a child without first
checking status='approved'.
"""

import io
import json
import random
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db
import generator_llm
import generator_rule
from bkt import BKTParams, bkt_update
from bkt_forget import retention as compute_retention
from topic_selectors import select_retention


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    yield


app = FastAPI(title="Teacher-Approved Automatic Quiz System", lifespan=lifespan)

# permissive CORS - fine for local development only (Flutter web dev server
# and the FastAPI server run on different localhost ports); a real
# deployment would need to lock this down to a known origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DEFAULT_P_KNOWN = BKTParams().p_init
DEFAULT_HALF_LIFE_HOURS = 72.0
REVISION_DUE_THRESHOLD = 0.7  # per Step 6 spec: revision is due when retention drops below this


# ---------- shared helpers ----------

def split_into_topics(content: str) -> list[str]:
    """Split lesson text into paragraphs of more than 15 words.

    Used both when a lesson is first uploaded (to create topic rows) and
    again when generating questions (to recover each topic's source text).
    The topics table only stores a short name, not the full paragraph (see
    db.py's schema), so re-splitting the same way each time - rather than
    storing the paragraph twice - keeps topic text and lesson text as a
    single source of truth.
    """
    paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
    if len(paragraphs) <= 1:
        # a lesson pasted as one block with single newlines, not blank-line
        # separated paragraphs - fall back to splitting on single newlines
        paragraphs = [p.strip() for p in content.split("\n") if p.strip()]
    return [p for p in paragraphs if len(p.split()) > 15]


def topic_name_from_text(text: str, max_words: int = 8) -> str:
    """A short label for the approval screen - not the full paragraph."""
    words = text.split()
    label = " ".join(words[:max_words])
    return label + ("..." if len(words) > max_words else "")


def row_to_question_dict(row) -> dict:
    return {
        "id": row["id"],
        "topic_id": row["topic_id"],
        "question": row["question"],
        "options": json.loads(row["options"]),
        "correct_index": row["correct_index"],
        "source_sentence": row["source_sentence"],
        "generator": row["generator"],
        "status": row["status"],
        "partition": row["partition"],
    }


# ---------- children ----------
# Not in the original Step 6 spec, but attempts.child_id is a hard foreign
# key to children(id) (db.py), so something has to create that row before
# /answer can ever succeed. This is the minimal endpoint for that - a
# teacher adds a child once, the Flutter app stores the returned id locally.

class ChildBody(BaseModel):
    name: str
    age: int


@app.post("/children")
def create_child(body: ChildBody):
    with db.conn() as c:
        cur = c.execute("INSERT INTO children (name, age) VALUES (?, ?)", (body.name, body.age))
        child_id = cur.lastrowid
    return {"id": child_id, "name": body.name, "age": body.age}


@app.get("/children")
def list_children():
    """Lets the report screen offer a picker instead of asking the teacher to remember an id."""
    with db.conn() as c:
        rows = c.execute("SELECT * FROM children ORDER BY id").fetchall()
    return [dict(r) for r in rows]


class CommentBody(BaseModel):
    text: str


@app.post("/children/{child_id}/comments")
def add_comment(child_id: int, body: CommentBody):
    """A teacher's note attached to a child's report - never shown to the child."""
    if not body.text.strip():
        raise HTTPException(400, "Comment text cannot be empty.")
    with db.conn() as c:
        if c.execute("SELECT 1 FROM children WHERE id = ?", (child_id,)).fetchone() is None:
            raise HTTPException(404, "Child not found")
        cur = c.execute(
            "INSERT INTO comments (child_id, text) VALUES (?, ?)", (child_id, body.text.strip())
        )
        comment_id = cur.lastrowid
        row = c.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
    return dict(row)


@app.get("/children/{child_id}/comments")
def list_comments(child_id: int):
    with db.conn() as c:
        rows = c.execute(
            "SELECT * FROM comments WHERE child_id = ? ORDER BY created_at DESC", (child_id,)
        ).fetchall()
    return [dict(r) for r in rows]


# ---------- teacher: upload ----------

@app.post("/lessons")
def create_lesson(
    title: str = Form(...),
    subject: Literal["safety", "school"] = Form(...),
    file: UploadFile = File(...),
):
    raw = file.file.read()
    if file.filename and file.filename.lower().endswith(".pdf"):
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(raw))
        content = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        # best-effort decode: a teacher's pasted text file may not be strictly
        # UTF-8 (curly quotes from Word, etc.), so we don't want an upload to
        # fail outright over one bad byte
        content = raw.decode("utf-8", errors="replace")

    paragraphs = split_into_topics(content)
    if not paragraphs:
        raise HTTPException(400, "No paragraph in this lesson has more than 15 words.")

    with db.conn() as c:
        cur = c.execute(
            "INSERT INTO lessons (title, content, subject) VALUES (?, ?, ?)",
            (title, content, subject),
        )
        lesson_id = cur.lastrowid
        for paragraph in paragraphs:
            c.execute(
                "INSERT INTO topics (lesson_id, name) VALUES (?, ?)",
                (lesson_id, topic_name_from_text(paragraph)),
            )

    return {"lesson_id": lesson_id, "topics_created": len(paragraphs)}


# ---------- teacher: generate ----------

@app.post("/lessons/{lesson_id}/generate")
def generate_questions(lesson_id: int, per_topic: int = 4, method: Literal["llm", "rule"] = "llm"):
    with db.conn() as c:
        lesson = c.execute("SELECT * FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
        if lesson is None:
            raise HTTPException(404, "Lesson not found")
        topics = c.execute(
            "SELECT * FROM topics WHERE lesson_id = ? ORDER BY id", (lesson_id,)
        ).fetchall()

    # topics were created from these same paragraphs, in this same order
    # (see split_into_topics's docstring), so zipping recovers each topic's text
    paragraphs = split_into_topics(lesson["content"])
    if len(paragraphs) != len(topics):
        raise HTTPException(
            409, "Lesson content has changed since topics were created; re-upload the lesson."
        )

    generate_fn = generator_llm.generate if method == "llm" else generator_rule.generate

    topics_processed = 0
    questions_generated = 0
    with db.conn() as c:
        for topic, paragraph in zip(topics, paragraphs):
            questions = generate_fn(paragraph, n=per_topic)
            for q in questions:
                c.execute(
                    """INSERT INTO questions
                       (topic_id, question, options, correct_index, source_sentence, generator, status)
                       VALUES (?, ?, ?, ?, ?, ?, 'pending')""",
                    (
                        topic["id"],
                        q["question"],
                        json.dumps(q["options"]),
                        q["correct_index"],
                        q["source_sentence"],
                        q["generator"],
                    ),
                )
                questions_generated += 1
            topics_processed += 1

    return {"topics_processed": topics_processed, "questions_generated": questions_generated}


# ---------- teacher: approval (the safety gate) ----------

@app.get("/questions/pending")
def list_pending_questions():
    with db.conn() as c:
        rows = c.execute(
            """SELECT q.*, t.name AS topic_name
               FROM questions q JOIN topics t ON t.id = q.topic_id
               WHERE q.status = 'pending'
               ORDER BY q.id"""
        ).fetchall()
    return [{**row_to_question_dict(r), "topic_name": r["topic_name"]} for r in rows]


class ReviewBody(BaseModel):
    status: Literal["approved", "rejected"]
    partition: Optional[Literal["practice", "holdback"]] = None
    reject_reason: Optional[str] = None
    question: Optional[str] = None
    options: Optional[list[str]] = None
    correct_index: Optional[int] = None


@app.post("/questions/{question_id}/review")
def review_question(question_id: int, body: ReviewBody):
    """THE SAFETY GATE. This is the only endpoint that can set status='approved',
    and every other endpoint in this file only ever serves questions where
    status='approved' - so a question the model got wrong can only reach a
    child if a human explicitly approved it here, edits included.
    """
    if body.status == "approved" and body.partition is None:
        raise HTTPException(400, "An approved question needs a partition (practice or holdback).")
    if body.status == "rejected" and not body.reject_reason:
        raise HTTPException(400, "A rejected question needs a reject_reason.")

    was_edited = 1 if (body.question is not None or body.options is not None or body.correct_index is not None) else 0

    with db.conn() as c:
        existing = c.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
        if existing is None:
            raise HTTPException(404, "Question not found")

        new_question = body.question if body.question is not None else existing["question"]
        new_options = json.dumps(body.options) if body.options is not None else existing["options"]
        new_correct_index = body.correct_index if body.correct_index is not None else existing["correct_index"]

        c.execute(
            """UPDATE questions SET
                 question = ?, options = ?, correct_index = ?,
                 status = ?, partition = ?, reject_reason = ?,
                 was_edited = ?, reviewed_at = ?
               WHERE id = ?""",
            (
                new_question, new_options, new_correct_index,
                body.status, body.partition, body.reject_reason,
                was_edited, datetime.now(timezone.utc).isoformat(),
                question_id,
            ),
        )

    return {"id": question_id, "status": body.status, "was_edited": bool(was_edited)}


@app.get("/stats/generation")
def generation_stats():
    """The headline research result: how much of what the LLM produced needed a human at all."""
    with db.conn() as c:
        rows = c.execute(
            """SELECT generator, status, was_edited, COUNT(*) AS n
               FROM questions
               GROUP BY generator, status, was_edited
               ORDER BY generator, status, was_edited"""
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/lessons")
def list_lessons():
    """Lets the child screen offer a subject picker: only lessons that actually
    have at least one approved practice question are worth showing - a lesson
    stuck at 'pending' has nothing for a child to answer yet.

    Newest first: a student opening the app right after a teacher approves a
    fresh batch should see that topic at the top, not have to scroll past
    every older lesson to find it.
    """
    with db.conn() as c:
        rows = c.execute(
            """SELECT l.id, l.title, l.subject, l.created_at, COUNT(q.id) AS practice_question_count
               FROM lessons l
               JOIN topics t ON t.lesson_id = l.id
               JOIN questions q ON q.topic_id = t.id AND q.status = 'approved' AND q.partition = 'practice'
               GROUP BY l.id
               ORDER BY l.created_at DESC, l.id DESC"""
        ).fetchall()
    return [dict(r) for r in rows]


# ---------- child: quiz ----------

@app.get("/quiz/next/{child_id}")
def next_question(child_id: int, lesson_id: Optional[int] = None, exclude: list[int] = Query(default=[])):
    """lesson_id lets the child pick a subject first (see GET /lessons); within
    that subject, which TOPIC comes next is still decided by select_retention,
    not the child - narrowing by subject doesn't override the adaptive
    selection, it just scopes which topics it is allowed to choose among.

    exclude is the list of question ids already served this session (the
    Flutter quiz screen tracks this) - without it, a topic with only one or
    two approved questions gets re-served verbatim every time the selector
    picks it, which reads as a broken repeat rather than "revisit this topic."
    We still let select_retention pick the topic; we only skip a question the
    child has already seen THIS session, falling back to the next-best topic
    if the chosen one has nothing unseen left.
    """
    with db.conn() as c:
        query = "SELECT DISTINCT q.topic_id FROM questions q WHERE q.status = 'approved' AND q.partition = 'practice'"
        params: list = []
        if lesson_id is not None:
            query += " AND q.topic_id IN (SELECT id FROM topics WHERE lesson_id = ?)"
            params.append(lesson_id)

        topic_rows = c.execute(query, params).fetchall()
        topics = [r["topic_id"] for r in topic_rows]
        if not topics:
            raise HTTPException(404, "No approved practice questions are available yet.")

        knowledge_rows = c.execute(
            "SELECT * FROM knowledge WHERE child_id = ?", (child_id,)
        ).fetchall()
        known = {r["topic_id"]: r for r in knowledge_rows}

        state = {}
        for topic_id in topics:
            row = known.get(topic_id)
            if row is None:
                state[topic_id] = {
                    "p_known": DEFAULT_P_KNOWN,
                    "half_life_hours": DEFAULT_HALF_LIFE_HOURS,
                    "hours_since_success": 0.0,
                }
            else:
                hours_since = 0.0
                if row["last_success"]:
                    then = datetime.fromisoformat(row["last_success"])
                    hours_since = (datetime.now(timezone.utc) - then).total_seconds() / 3600
                state[topic_id] = {
                    "p_known": row["p_known"],
                    "half_life_hours": row["half_life_hours"],
                    "hours_since_success": hours_since,
                }

        # try the selector's top pick first; if every question in that topic
        # has already been seen this session, drop it and ask again among
        # what's left, rather than force a repeat or abandon adaptivity
        remaining_topics = list(topics)
        question_row = None
        while remaining_topics:
            chosen_topic = select_retention(remaining_topics, state, position=0)

            exclude_clause = ""
            q_params: list = [chosen_topic]
            if exclude:
                exclude_clause = f" AND q.id NOT IN ({','.join('?' * len(exclude))})"
                q_params.extend(exclude)

            question_row = c.execute(
                f"""SELECT q.*, t.name AS topic_name FROM questions q
                    JOIN topics t ON t.id = q.topic_id
                    WHERE q.topic_id = ? AND q.status = 'approved' AND q.partition = 'practice'{exclude_clause}
                    ORDER BY RANDOM() LIMIT 1""",
                q_params,
            ).fetchone()

            if question_row is not None:
                break
            remaining_topics.remove(chosen_topic)

        if question_row is None:
            # every approved practice question in scope has already been seen
            # this session - not an error, just "nothing new left to serve"
            raise HTTPException(404, "No approved practice questions are available yet.")

    result = row_to_question_dict(question_row)
    result["topic_name"] = question_row["topic_name"]
    del result["correct_index"]  # the child should not be able to see the answer key up front
    return result


class AnswerBody(BaseModel):
    child_id: int
    question_id: int
    chosen_index: int
    seconds: float


@app.post("/answer")
def submit_answer(body: AnswerBody):
    with db.conn() as c:
        question = c.execute("SELECT * FROM questions WHERE id = ?", (body.question_id,)).fetchone()
        if question is None:
            raise HTTPException(404, "Question not found")

        # correctness is decided server-side from the stored answer key, never
        # trusted from the client, so the child cannot spoof a correct answer
        correct = int(body.chosen_index == question["correct_index"])
        now_iso = datetime.now(timezone.utc).isoformat()

        c.execute(
            """INSERT INTO attempts (child_id, question_id, chosen_index, correct, seconds, answered_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (body.child_id, body.question_id, body.chosen_index, correct, body.seconds, now_iso),
        )

        topic_id = question["topic_id"]
        existing = c.execute(
            "SELECT * FROM knowledge WHERE child_id = ? AND topic_id = ?", (body.child_id, topic_id)
        ).fetchone()

        p_known_before = existing["p_known"] if existing else DEFAULT_P_KNOWN
        half_life = existing["half_life_hours"] if existing else DEFAULT_HALF_LIFE_HOURS
        last_success = existing["last_success"] if existing else None

        p_known_after = bkt_update(p_known_before, bool(correct), BKTParams())
        if correct:
            last_success = now_iso

        if existing:
            c.execute(
                """UPDATE knowledge SET p_known = ?, half_life_hours = ?, last_success = ?
                   WHERE child_id = ? AND topic_id = ?""",
                (p_known_after, half_life, last_success, body.child_id, topic_id),
            )
        else:
            c.execute(
                """INSERT INTO knowledge (child_id, topic_id, p_known, half_life_hours, last_success)
                   VALUES (?, ?, ?, ?, ?)""",
                (body.child_id, topic_id, p_known_after, half_life, last_success),
            )

    return {
        "correct": bool(correct),
        "correct_index": question["correct_index"],
        "explanation": question["source_sentence"],
    }


# ---------- report ----------

def _topic_accuracy(c, child_id: int, topic_id: int, partition: str) -> Optional[float]:
    row = c.execute(
        """SELECT AVG(a.correct) AS acc, COUNT(*) AS n FROM attempts a
           JOIN questions q ON q.id = a.question_id
           WHERE a.child_id = ? AND q.topic_id = ? AND q.partition = ?""",
        (child_id, topic_id, partition),
    ).fetchone()
    return float(row["acc"]) if row["n"] else None


def _knowledge_row_to_report_row(c, child_id: int, k) -> dict:
    """Shared by /report/{child_id} and /reports (all students) so the two
    endpoints can never disagree about how retention or transfer gap is computed.
    """
    hours_since = 0.0
    if k["last_success"]:
        then = datetime.fromisoformat(k["last_success"])
        hours_since = (datetime.now(timezone.utc) - then).total_seconds() / 3600
    retention_now = compute_retention(k["p_known"], hours_since, k["half_life_hours"])

    practice_acc = _topic_accuracy(c, child_id, k["topic_id"], "practice")
    holdback_acc = _topic_accuracy(c, child_id, k["topic_id"], "holdback")
    transfer_gap = practice_acc - holdback_acc if practice_acc is not None and holdback_acc is not None else None

    return {
        "topic_id": k["topic_id"],
        "topic_name": k["topic_name"],
        "p_known": k["p_known"],
        "retention_now": retention_now,
        "revision_due": retention_now < REVISION_DUE_THRESHOLD,
        "practice_accuracy": practice_acc,
        "holdback_accuracy": holdback_acc,
        "transfer_gap": transfer_gap,
    }


@app.get("/report/{child_id}")
def child_report(child_id: int):
    with db.conn() as c:
        knowledge_rows = c.execute(
            """SELECT k.*, t.name AS topic_name FROM knowledge k
               JOIN topics t ON t.id = k.topic_id
               WHERE k.child_id = ?""",
            (child_id,),
        ).fetchall()
        return [_knowledge_row_to_report_row(c, child_id, k) for k in knowledge_rows]


@app.get("/report/{child_id}/daily")
def child_daily_report(child_id: int):
    """Date-wise progress: one row per day the child answered anything, newest
    first. The per-topic report above answers "where do they stand right
    now"; this answers "is it trending up" - a teacher reading top-to-bottom
    sees the most recent day's accuracy first, not buried under history.
    """
    with db.conn() as c:
        rows = c.execute(
            """SELECT date(answered_at) AS day, COUNT(*) AS attempts, SUM(correct) AS correct
               FROM attempts
               WHERE child_id = ?
               GROUP BY day
               ORDER BY day DESC""",
            (child_id,),
        ).fetchall()
    return [
        {
            "day": r["day"],
            "attempts": r["attempts"],
            "correct": r["correct"],
            "accuracy": r["correct"] / r["attempts"] if r["attempts"] else None,
        }
        for r in rows
    ]


@app.get("/reports")
def all_reports():
    """One flat table across every child, every subject - the teacher's
    class-wide view. Not in the original Step 6/7 spec: added so a teacher
    can see everyone's progress at a glance instead of one child at a time.
    """
    with db.conn() as c:
        knowledge_rows = c.execute(
            """SELECT k.*, ch.name AS child_name, t.name AS topic_name,
                      l.title AS lesson_title, l.subject AS subject
               FROM knowledge k
               JOIN children ch ON ch.id = k.child_id
               JOIN topics t ON t.id = k.topic_id
               JOIN lessons l ON l.id = t.lesson_id
               ORDER BY ch.name, l.subject, l.title"""
        ).fetchall()

        report = []
        for k in knowledge_rows:
            row = _knowledge_row_to_report_row(c, k["child_id"], k)
            row["child_id"] = k["child_id"]
            row["child_name"] = k["child_name"]
            row["lesson_title"] = k["lesson_title"]
            row["subject"] = k["subject"]
            report.append(row)

    return report


if __name__ == "__main__":
    import uvicorn
    db.init()
    uvicorn.run(app, host="127.0.0.1", port=8000)
