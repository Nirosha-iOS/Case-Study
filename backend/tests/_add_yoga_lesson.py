"""One-off script: add a real 'Simple Yoga for Kids' lesson through the live
API (upload -> generate -> print for manual review), the same way a teacher
would. Content is deliberately gentle: no advanced poses, no breath-holding,
explicit stop-if-it-hurts guidance - this is a wellbeing lesson, not a
fitness routine, so nothing here should ever strain a child physically or
mentally. Requires uvicorn running on http://127.0.0.1:8000.
"""

import requests

BASE = "http://127.0.0.1:8000"

TITLE = "Simple Yoga for Kids"
SUBJECT = "school"  # a healthy-habits/school-type lesson, not a danger-avoidance one

CONTENT = (
    "Yoga is a gentle way to stretch your body and calm your mind. It uses slow "
    "movements, quiet breathing, and simple poses that anyone can try. You do not "
    "need to be flexible or strong to enjoy yoga, just comfortable clothes and a "
    "soft mat or rug.\n\n"
    "Before you start, take three slow breaths in through your nose and out through "
    "your mouth. Slow breathing helps your body feel calm and ready. If you ever "
    "feel dizzy or out of breath, stop and sit down quietly until you feel better.\n\n"
    "Tree pose helps you practise balance and focus. Stand on one leg, place your "
    "other foot gently against your ankle or calf, and stretch your arms up like "
    "branches. If you wobble, that is okay, just try again slowly or hold a wall "
    "for support.\n\n"
    "Child's pose is a resting position that helps you feel calm and safe. Kneel "
    "down, sit back on your heels, and stretch your arms forward on the mat with "
    "your forehead resting down. Stay in child's pose for a few slow breaths "
    "whenever you need a rest.\n\n"
    "Yoga should always feel gentle and should never hurt. Only stretch as far as "
    "feels comfortable, and never force your body into a position. Always practise "
    "with a grown-up nearby, on a soft surface, and stop right away if any pose "
    "causes pain."
)


if __name__ == "__main__":
    files = {"file": (f"{TITLE}.txt", CONTENT.encode("utf-8"), "text/plain")}
    data = {"title": TITLE, "subject": SUBJECT}
    lesson = requests.post(f"{BASE}/lessons", data=data, files=files).json()
    print(f"Uploaded '{TITLE}': lesson_id={lesson['lesson_id']}, topics={lesson['topics_created']}")

    gen = requests.post(
        f"{BASE}/lessons/{lesson['lesson_id']}/generate",
        params={"per_topic": 3, "method": "llm"},
    ).json()
    print(f"Generated: {gen}")

    pending = requests.get(f"{BASE}/questions/pending").json()
    ours = [q for q in pending if q["topic_name"] and any(
        kw in q["topic_name"] for kw in ["Yoga", "breath", "Tree", "Child", "gentle", "yoga"]
    )]
    print(f"\n{len(ours)} question(s) generated for manual review:\n")
    for q in pending:
        print(f"[{q['id']}] topic: {q['topic_name']}")
        print(f"  Q: {q['question']}")
        for i, opt in enumerate(q["options"]):
            marker = " <-- marked correct" if i == q["correct_index"] else ""
            print(f"     {chr(65+i)}. {opt}{marker}")
        print(f"  source: \"{q['source_sentence']}\"\n")
