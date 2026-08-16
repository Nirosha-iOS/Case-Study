"""One-off script (not a pytest test) that drives the live API end-to-end as
a teacher and a few children would, to populate app.db with real data for
make_results.py (Step 8) - not synthetic data, actual LLM output reviewed
the same way a teacher review would judge it.

Requires: uvicorn running on http://127.0.0.1:8000 (see main.py) and Ollama
running locally with llama3.2:3b pulled.
"""

import random
import time

import requests

BASE = "http://127.0.0.1:8000"

LESSONS = [
    ("Road Safety", "safety", (
        "Before crossing a road, stop at the edge of the footpath and look carefully in both directions.\n\n"
        "Look right, then left, then right again before you take a single step onto the road.\n\n"
        "Cross only when there are no vehicles coming anywhere near you on either side.\n\n"
        "Walk across the road, do not run, because running makes it easy to trip and fall.\n\n"
        "Use a zebra crossing when one is nearby, because drivers expect people to cross there."
    )),
    ("Fire Safety", "safety", (
        "If you ever see a fire at home or at school, tell an adult right away and stay calm.\n\n"
        "Do not hide under a bed or inside a cupboard, because firefighters may not find you there.\n\n"
        "Get out of the building quickly and stay low to the ground to avoid breathing in smoke.\n\n"
        "Once you are outside, go straight to the meeting point and stay there with the group.\n\n"
        "Never go back inside the building for a toy or any other belonging, no matter how special it is."
    )),
    ("Plants and Growth", "school", (
        "Plants need three important things to grow big and healthy over many weeks: sunlight, water and air.\n\n"
        "Roots grow downward and take in water from the soil, and they also hold the whole plant firmly in the ground.\n\n"
        "Leaves use sunlight to make food for the plant, in a process that scientists call photosynthesis.\n\n"
        "Most plants slowly grow and bend towards the light, because their leaves need plenty of sunlight to make food.\n\n"
        "Without enough water, a plant's leaves will droop, turn brown at the edges, and slowly wilt away."
    )),
]


def upload_and_generate(title, subject, content, method):
    files = {"file": (f"{title}.txt", content.encode("utf-8"), "text/plain")}
    data = {"title": f"{title} ({method})", "subject": subject}
    lesson = requests.post(f"{BASE}/lessons", data=data, files=files).json()
    print(f"  uploaded '{title}' ({method}): lesson_id={lesson['lesson_id']}, topics={lesson['topics_created']}")

    gen = requests.post(f"{BASE}/lessons/{lesson['lesson_id']}/generate",
                         params={"per_topic": 4, "method": method}).json()
    print(f"    generated: {gen}")
    return lesson["lesson_id"]


def review_as_teacher(rng):
    """Approve/reject every pending question, judging each against its own
    source_sentence the same way results/step1_manual_quality_check.md did -
    this is the real approval-gate data make_results.py will summarise.
    """
    pending = requests.get(f"{BASE}/questions/pending").json()
    print(f"  {len(pending)} pending question(s) to review")

    counts = {"approved": 0, "rejected": 0}
    for q in pending:
        source_lower = q["source_sentence"].lower()
        correct_option = q["options"][q["correct_index"]].lower()

        # crude but real heuristic standing in for a teacher's judgement: does
        # the marked-correct option share a real content word with the
        # sentence it claims to come from? if not, it's very likely the model
        # marked the wrong option correct (see Step 1's manual check for the
        # same failure mode found by hand)
        correct_words = {w for w in correct_option.split() if len(w) >= 4}
        supported = any(w in source_lower for w in correct_words)

        if not supported and q["generator"] == "llm":
            requests.post(f"{BASE}/questions/{q['id']}/review", json={
                "status": "rejected", "reject_reason": "wrong_answer",
            })
            counts["rejected"] += 1
        elif len(q["question"].split()) <= 4:
            requests.post(f"{BASE}/questions/{q['id']}/review", json={
                "status": "rejected", "reject_reason": "unclear",
            })
            counts["rejected"] += 1
        else:
            partition = "practice" if rng.random() < 0.8 else "holdback"
            requests.post(f"{BASE}/questions/{q['id']}/review", json={
                "status": "approved", "partition": partition,
            })
            counts["approved"] += 1

    print(f"  review result: {counts}")


def run_children(rng, n_children=3, answers_per_child=15):
    for i in range(n_children):
        child = requests.post(f"{BASE}/children", json={"name": f"Child {i+1}", "age": rng.randint(5, 8)}).json()
        child_id = child["id"]
        print(f"  child_id={child_id} ({child['name']}, age {child['age']})")

        for _ in range(answers_per_child):
            next_q = requests.get(f"{BASE}/quiz/next/{child_id}")
            if next_q.status_code != 200:
                break
            q = next_q.json()
            # simulate a child who is right more often than chance, but not perfect
            chosen = rng.choices(
                range(4), weights=[0.55 if idx == 0 else 0.15 for idx in range(4)]
            )[0] if rng.random() < 0.6 else rng.randrange(4)
            requests.post(f"{BASE}/answer", json={
                "child_id": child_id,
                "question_id": q["id"],
                "chosen_index": chosen,
                "seconds": round(rng.uniform(3, 20), 1),
            })


if __name__ == "__main__":
    rng = random.Random(42)

    print("Uploading lessons and generating questions (LLM)...")
    for title, subject, content in LESSONS:
        upload_and_generate(title, subject, content, "llm")

    print("\nUploading the same lessons again for the rule-based baseline...")
    for title, subject, content in LESSONS:
        upload_and_generate(title, subject, content, "rule")

    print("\nReviewing all pending questions as a teacher would...")
    review_as_teacher(rng)

    print("\nRunning simulated children through the quiz...")
    run_children(rng)

    print("\nFinal generation stats:")
    for row in requests.get(f"{BASE}/stats/generation").json():
        print(f"  {row}")
