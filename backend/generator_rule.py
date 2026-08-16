"""Generate fill-in-the-blank questions from lesson text with no ML at all.

WHY this exists alongside the LLM generator: it is the non-ML baseline. It
can never mark a wrong answer as correct in the way a language model can,
so comparing the two generators' approval rates is how the project shows
what an LLM buys you (more natural questions) and what it costs (occasional
wrong answers) versus a method that is safe but mechanical.

Method: pick a content word from a sentence (skip stopwords and short
words), blank it out, and offer other content words from the lesson as
distractors. This has the same output shape as generator_llm.py so either
one can feed the rest of the pipeline unchanged.
"""

import random
import re

# a short, fixed stopword list is enough here: this baseline is deliberately
# simple, not a general-purpose NLP pipeline (see CLAUDE.md: no abstractions
# added "for later")
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that",
    "this", "these", "those", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "shall", "should", "may", "might", "must", "can", "could", "to", "of",
    "in", "on", "at", "by", "for", "with", "about", "against", "between",
    "into", "through", "during", "before", "after", "above", "below",
    "from", "up", "down", "out", "off", "over", "under", "again", "further",
    "once", "here", "there", "when", "where", "why", "how", "all", "any",
    "both", "each", "few", "more", "most", "other", "some", "such", "no",
    "nor", "not", "only", "own", "same", "so", "too", "very", "just",
    "you", "your", "they", "them", "their", "it", "its", "as", "not", "do",
}


def _split_sentences(text: str) -> list[str]:
    """Split on sentence-ending punctuation. Good enough for short lessons."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _content_words(sentence: str) -> list[str]:
    """Words that are candidates for blanking: real words, not stopwords, len >= 4."""
    words = re.findall(r"[A-Za-z]+", sentence)
    return [w for w in words if len(w) >= 4 and w.lower() not in STOPWORDS]


def generate(lesson_text: str, n: int = 5) -> list[dict]:
    """Turn up to n sentences into fill-in-the-blank MCQs. Same shape as generator_llm.generate."""
    sentences = _split_sentences(lesson_text)

    # the full pool of content words across the lesson, used as a source of
    # distractors so wrong options still look like they belong to the topic
    lesson_word_pool = []
    for s in sentences:
        lesson_word_pool.extend(_content_words(s))

    rng = random.Random(0)  # fixed seed: deterministic output for the same lesson
    questions = []

    for sentence in sentences:
        if len(questions) >= n:
            break

        candidates = _content_words(sentence)
        if not candidates:
            continue  # no word in this sentence is a good blank, skip it

        answer = rng.choice(candidates)

        # distractors: other content words from elsewhere in the lesson,
        # excluding the answer itself and case-duplicates
        other_words = [
            w for w in lesson_word_pool
            if w.lower() != answer.lower()
        ]
        # de-duplicate while keeping order, then sample
        seen = set()
        unique_others = []
        for w in other_words:
            if w.lower() not in seen:
                seen.add(w.lower())
                unique_others.append(w)

        if len(unique_others) < 3:
            continue  # not enough distractors in this lesson, skip

        distractors = rng.sample(unique_others, 3)
        options = distractors + [answer]
        rng.shuffle(options)
        correct_index = options.index(answer)

        blanked = re.sub(rf"\b{re.escape(answer)}\b", "_____", sentence, count=1)

        questions.append({
            "question": blanked,
            "options": options,
            "correct_index": correct_index,
            "source_sentence": sentence,
            "generator": "rule",
        })

    return questions


if __name__ == "__main__":
    lesson = (
        "Before crossing a road, stop at the edge of the footpath. Look right, then "
        "left, then right again. Listen for vehicles. Cross only when there are no "
        "vehicles coming. Walk, do not run. Use a zebra crossing when one is nearby."
    )

    questions = generate(lesson, n=5)
    print(f"{len(questions)} question(s) generated:\n")
    for i, q in enumerate(questions, 1):
        print(f"{i}. {q['question']}")
        for idx, option in enumerate(q["options"]):
            marker = " <-- correct" if idx == q["correct_index"] else ""
            print(f"   {chr(65 + idx)}. {option}{marker}")
        print(f"   source: \"{q['source_sentence']}\"\n")
