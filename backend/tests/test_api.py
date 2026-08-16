"""Tests for main.py via FastAPI's TestClient.

Covers the whole pipeline: upload -> generate (LLM call mocked, no Ollama
needed to run tests) -> pending -> approve/reject -> quiz/next -> answer ->
report. Each test gets its own throwaway SQLite file so tests never see
each other's data or the real app.db.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    import main  # db.conn()/db.init() read db.DB_PATH at call time, so patching first is enough
    with TestClient(main.app) as c:
        yield c


FAKE_QUESTIONS = [
    {
        "question": "What should you do before crossing a road?",
        "options": ["Stop and look", "Run across", "Close your eyes", "Jump"],
        "correct_index": 0,
        "source_sentence": "Stop at the edge of the footpath.",
        "generator": "llm",
    },
    {
        "question": "What should you use if one is nearby?",
        "options": ["A tunnel", "A bridge", "A zebra crossing", "A ladder"],
        "correct_index": 2,
        "source_sentence": "Use a zebra crossing when one is nearby.",
        "generator": "llm",
    },
]

LESSON_TEXT = (
    "Before crossing a road, stop at the edge of the footpath and look both ways carefully.\n\n"
    "Use a zebra crossing when one is nearby, and always walk instead of running across the road."
)


def upload_lesson(client):
    return client.post(
        "/lessons",
        data={"title": "Road Safety", "subject": "safety"},
        files={"file": ("lesson.txt", LESSON_TEXT.encode("utf-8"), "text/plain")},
    )


def test_upload_lesson(client):
    response = upload_lesson(client)
    assert response.status_code == 200
    body = response.json()
    assert body["topics_created"] == 2
    assert "lesson_id" in body


@patch("main.generator_llm.generate")
def test_generate_questions(mock_generate, client):
    mock_generate.return_value = FAKE_QUESTIONS
    lesson_id = upload_lesson(client).json()["lesson_id"]

    response = client.post(f"/lessons/{lesson_id}/generate?per_topic=2&method=llm")
    assert response.status_code == 200
    body = response.json()
    assert body["topics_processed"] == 2
    assert body["questions_generated"] == 4  # 2 topics x 2 fake questions each
    mock_generate.assert_called()  # confirms Ollama itself was never actually hit


@patch("main.generator_llm.generate")
def test_pending_and_review(mock_generate, client):
    mock_generate.return_value = FAKE_QUESTIONS
    lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{lesson_id}/generate?per_topic=2&method=llm")

    pending = client.get("/questions/pending").json()
    assert len(pending) == 4
    assert all(q["status"] == "pending" for q in pending)

    approve_response = client.post(
        f"/questions/{pending[0]['id']}/review",
        json={"status": "approved", "partition": "practice"},
    )
    assert approve_response.status_code == 200
    assert approve_response.json()["was_edited"] is False

    reject_response = client.post(
        f"/questions/{pending[1]['id']}/review",
        json={"status": "rejected", "reject_reason": "wrong_answer"},
    )
    assert reject_response.status_code == 200

    # the safety gate refuses an approval with no partition
    bad_response = client.post(f"/questions/{pending[2]['id']}/review", json={"status": "approved"})
    assert bad_response.status_code == 400

    # an edited approval is recorded as edited
    edited_response = client.post(
        f"/questions/{pending[3]['id']}/review",
        json={"status": "approved", "partition": "holdback", "question": "Edited question text?"},
    )
    assert edited_response.json()["was_edited"] is True

    pending_after = client.get("/questions/pending").json()
    assert len(pending_after) == 1  # only the one left unreviewed (pending[2], which was rejected as bad)


@patch("main.generator_llm.generate")
def test_quiz_flow_and_report(mock_generate, client):
    mock_generate.return_value = FAKE_QUESTIONS
    lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{lesson_id}/generate?per_topic=2&method=llm")

    for q in client.get("/questions/pending").json():
        client.post(f"/questions/{q['id']}/review", json={"status": "approved", "partition": "practice"})

    child_id = client.post("/children", json={"name": "Test Child", "age": 6}).json()["id"]
    next_q = client.get(f"/quiz/next/{child_id}")
    assert next_q.status_code == 200
    q = next_q.json()
    assert "correct_index" not in q  # answer key must not leak to the child up front

    answer_response = client.post(
        "/answer",
        json={"child_id": child_id, "question_id": q["id"], "chosen_index": 0, "seconds": 4.5},
    )
    assert answer_response.status_code == 200
    assert "correct" in answer_response.json()
    assert "correct_index" in answer_response.json()  # revealed only after answering, for the explanation

    report = client.get(f"/report/{child_id}").json()
    assert len(report) >= 1
    assert "retention_now" in report[0]
    assert "revision_due" in report[0]
    assert "transfer_gap" in report[0]

    daily = client.get(f"/report/{child_id}/daily").json()
    assert len(daily) == 1  # one answer, today, so exactly one day-row
    assert daily[0]["attempts"] == 1
    assert daily[0]["correct"] in (0, 1)
    assert daily[0]["accuracy"] == daily[0]["correct"] / daily[0]["attempts"]

    # /reports (all students) must agree with /report/{child_id} for the same child,
    # since both are built from the same shared row-computation function
    all_reports = client.get("/reports").json()
    this_childs_rows = [r for r in all_reports if r["child_id"] == child_id]
    assert len(this_childs_rows) == len(report)
    assert this_childs_rows[0]["child_name"] == "Test Child"
    assert "subject" in this_childs_rows[0]
    assert "lesson_title" in this_childs_rows[0]
    # retention decays continuously with real elapsed time, and these two
    # requests are milliseconds apart, so exact equality would be testing
    # the wrong thing - approx confirms the two endpoints share the same
    # underlying computation without being sensitive to that gap
    assert this_childs_rows[0]["retention_now"] == pytest.approx(report[0]["retention_now"], abs=1e-4)


@patch("main.generator_llm.generate")
def test_lessons_list_and_quiz_filtered_by_lesson(mock_generate, client):
    mock_generate.return_value = FAKE_QUESTIONS

    # a lesson with no approved questions yet should not appear in the picker
    unreviewed_lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{unreviewed_lesson_id}/generate?per_topic=2&method=llm")

    lessons_before_review = client.get("/lessons").json()
    assert lessons_before_review == []

    for q in client.get("/questions/pending").json():
        client.post(f"/questions/{q['id']}/review", json={"status": "approved", "partition": "practice"})

    lessons = client.get("/lessons").json()
    assert len(lessons) == 1
    assert lessons[0]["id"] == unreviewed_lesson_id
    assert lessons[0]["practice_question_count"] > 0

    child_id = client.post("/children", json={"name": "Subject Picker Test", "age": 7}).json()["id"]

    # a real lesson_id returns a question from that lesson
    matching = client.get(f"/quiz/next/{child_id}", params={"lesson_id": unreviewed_lesson_id})
    assert matching.status_code == 200

    # a lesson_id with no approved questions returns 404, not a question from elsewhere
    other_lesson_id = unreviewed_lesson_id + 999
    none_for_other_lesson = client.get(f"/quiz/next/{child_id}", params={"lesson_id": other_lesson_id})
    assert none_for_other_lesson.status_code == 404


def test_stats_generation_empty(client):
    response = client.get("/stats/generation")
    assert response.status_code == 200
    assert response.json() == []  # isolated test db: nothing generated yet


def test_create_child(client):
    response = client.post("/children", json={"name": "Ava", "age": 7})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Ava"
    assert isinstance(body["id"], int)


def test_quiz_next_with_no_approved_questions(client):
    response = client.get("/quiz/next/1")
    assert response.status_code == 404


def test_teacher_comments(client):
    child_id = client.post("/children", json={"name": "Ravi", "age": 6}).json()["id"]

    empty = client.get(f"/children/{child_id}/comments").json()
    assert empty == []

    add = client.post(f"/children/{child_id}/comments", json={"text": "Needs more practice on road safety."})
    assert add.status_code == 200
    assert add.json()["text"] == "Needs more practice on road safety."

    blank = client.post(f"/children/{child_id}/comments", json={"text": "   "})
    assert blank.status_code == 400

    missing_child = client.post("/children/99999/comments", json={"text": "hello"})
    assert missing_child.status_code == 404

    comments = client.get(f"/children/{child_id}/comments").json()
    assert len(comments) == 1
    assert comments[0]["text"] == "Needs more practice on road safety."


@patch("main.generator_llm.generate")
def test_lessons_ordered_newest_first(mock_generate, client):
    mock_generate.return_value = FAKE_QUESTIONS

    first_lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{first_lesson_id}/generate?per_topic=2&method=llm")
    for q in client.get("/questions/pending").json():
        client.post(f"/questions/{q['id']}/review", json={"status": "approved", "partition": "practice"})

    second_lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{second_lesson_id}/generate?per_topic=2&method=llm")
    for q in client.get("/questions/pending").json():
        client.post(f"/questions/{q['id']}/review", json={"status": "approved", "partition": "practice"})

    lessons = client.get("/lessons").json()
    assert [l["id"] for l in lessons] == [second_lesson_id, first_lesson_id]  # most recently uploaded first


@patch("main.generator_llm.generate")
def test_quiz_next_excludes_already_seen_questions(mock_generate, client):
    # LESSON_TEXT has 2 topics; generate() is mocked per-topic-call, so this
    # produces 2 topics x 2 fake questions = 4 real rows, not 2
    mock_generate.return_value = FAKE_QUESTIONS
    lesson_id = upload_lesson(client).json()["lesson_id"]
    client.post(f"/lessons/{lesson_id}/generate?per_topic=2&method=llm")
    for q in client.get("/questions/pending").json():
        client.post(f"/questions/{q['id']}/review", json={"status": "approved", "partition": "practice"})

    child_id = client.post("/children", json={"name": "Repeat Test", "age": 6}).json()["id"]

    # draw with a growing exclude list until the pool is exhausted (404) -
    # this is the actual guarantee that matters: never the same question id
    # twice while excluded, and a clean 404 once nothing unseen remains
    seen: list[int] = []
    for _ in range(20):  # generous upper bound so a repeat-bug regression fails loudly, not by hanging
        response = client.get(f"/quiz/next/{child_id}", params={"exclude": seen})
        if response.status_code == 404:
            break
        q = response.json()
        assert q["id"] not in seen, f"question {q['id']} was served again despite being excluded"
        seen.append(q["id"])
    else:
        pytest.fail("exclude list never exhausted within 20 draws - looks like a repeat-question bug")

    assert len(seen) == 4  # every approved practice question was reachable, none skipped

    # once everything is excluded, the pool must stay exhausted, not repeat
    still_exhausted = client.get(f"/quiz/next/{child_id}", params={"exclude": seen})
    assert still_exhausted.status_code == 404


def test_daily_report_empty_for_new_child(client):
    # the full shape (day/attempts/correct/accuracy) is exercised in
    # test_quiz_flow_and_report against a real /answer call; this just
    # confirms a child with no attempts gets an empty list, not an error
    child_id = client.post("/children", json={"name": "Daily Test", "age": 7}).json()["id"]
    response = client.get(f"/report/{child_id}/daily")
    assert response.status_code == 200
    assert response.json() == []
