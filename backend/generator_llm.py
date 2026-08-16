"""Generate multiple-choice questions from lesson text using a local LLM.

WHY a local LLM via Ollama and not a hosted API: the hard rule is no cloud
services and no paid services (see CLAUDE.md). Ollama runs llama3.2:3b on
this machine only; nothing about the lesson or the child ever leaves it.

WHY we ask for ONLY a JSON array: the model is not fine-tuned for this task,
so the prompt does all the work. Asking for prose explanations invites the
model to wrap the JSON in commentary that then has to be stripped anyway,
so we ask for JSON only and still defensively strip fences below.
"""

import json
import re

import requests

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "llama3.2:3b"

PROMPT_TEMPLATE = """You are helping a teacher make a quiz for children aged 5 to 8.

Read the lesson below. Write exactly {n} multiple choice questions about it.

Rules:
- Use simple words a young child aged 5 to 8 understands.
- Each question has exactly 4 options.
- Exactly one option is correct.
- The 3 wrong options must be believable, not silly.
- Only ask about facts stated in the lesson.
- Reply with ONLY a JSON array. No explanation, no markdown, no code fences.

Format:
[
  {{"question": "...", "options": ["A", "B", "C", "D"], "correct_index": 0, "source_sentence": "..."}}
]

LESSON:
{lesson}
"""

# a fenced ```json ... ``` or ``` ... ``` block, in case the model adds one anyway
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
# the outermost [ ... ] array, used to find the JSON payload inside any stray text
_ARRAY_RE = re.compile(r"\[.*\]", re.DOTALL)


def _strip_fences(text: str) -> str:
    """Pull the content out of a markdown code fence if the model added one."""
    match = _FENCE_RE.search(text)
    return match.group(1) if match else text


def _extract_json_array(text: str) -> str | None:
    """Find the outermost [...] in free text. Returns None if no array is present."""
    match = _ARRAY_RE.search(text)
    return match.group(0) if match else None


def _split_top_level_objects(array_text: str) -> list[str]:
    """Split '[...]' into the text of each top-level {...} object.

    WHY: json.loads on the whole array fails completely if even one item has
    a syntax error (observed in practice — an unescaped quote in one item
    zeroed out an entire batch of otherwise-good questions). Scanning brace
    depth lets one bad item be skipped without discarding its siblings.
    """
    objects = []
    depth = 0
    start = None
    in_string = False
    escape = False

    for i, ch in enumerate(array_text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                objects.append(array_text[start:i + 1])
                start = None

    return objects


def _is_valid_item(item: dict) -> bool:
    """Check one generated item has the exact shape the app needs.

    WHY validate rather than trust the model: an LLM prompted for JSON will
    still occasionally omit a field, return the wrong number of options, or
    put correct_index out of range. A malformed item would crash the teacher
    approval screen, so we drop it here instead.
    """
    if not isinstance(item, dict):
        return False
    if not isinstance(item.get("question"), str) or not item["question"].strip():
        return False
    options = item.get("options")
    if not isinstance(options, list) or len(options) != 4:
        return False
    if not all(isinstance(o, str) and o.strip() for o in options):
        return False
    correct_index = item.get("correct_index")
    if not isinstance(correct_index, int) or not (0 <= correct_index <= 3):
        return False
    if not isinstance(item.get("source_sentence"), str) or not item["source_sentence"].strip():
        return False
    return True


def generate(lesson_text: str, n: int = 5) -> list[dict]:
    """Ask the local LLM for n MCQs about lesson_text. Returns only valid items."""
    prompt = PROMPT_TEMPLATE.format(n=n, lesson=lesson_text)

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.4},
        },
        timeout=120,
    )
    response.raise_for_status()
    raw_output = response.json()["response"]

    cleaned = _strip_fences(raw_output).strip()
    array_text = _extract_json_array(cleaned)
    if array_text is None:
        print(f"generator_llm: no JSON array found in model output, 0 questions returned")
        return []

    # try the fast path first: the whole array parses as one JSON document
    try:
        candidates = json.loads(array_text)
        if not isinstance(candidates, list):
            raise ValueError("parsed JSON was not a list")
    except (json.JSONDecodeError, ValueError):
        # fall back to parsing each {...} object separately, so one malformed
        # item (e.g. an unescaped quote) does not zero out the whole batch
        candidates = []
        for obj_text in _split_top_level_objects(array_text):
            try:
                candidates.append(json.loads(obj_text))
            except json.JSONDecodeError:
                candidates.append(None)  # counted as dropped below

    total = len(candidates)
    valid = [item for item in candidates if item is not None and _is_valid_item(item)]
    dropped = total - len(valid)
    if dropped:
        print(f"generator_llm: dropped {dropped} malformed item(s) out of {total}")

    # normalise: tag generator + default status/partition fields the DB expects
    for item in valid:
        item["generator"] = "llm"

    return valid


if __name__ == "__main__":
    lesson = (
        "Before crossing a road, stop at the edge of the footpath. Look right, then "
        "left, then right again. Listen for vehicles. Cross only when there are no "
        "vehicles coming. Walk, do not run. Use a zebra crossing when one is nearby."
    )

    questions = generate(lesson, n=5)
    print(f"\n{len(questions)} valid question(s) generated:\n")
    for i, q in enumerate(questions, 1):
        print(f"{i}. {q['question']}")
        for idx, option in enumerate(q["options"]):
            marker = " <-- correct" if idx == q["correct_index"] else ""
            print(f"   {chr(65 + idx)}. {option}{marker}")
        print(f"   source: \"{q['source_sentence']}\"\n")
