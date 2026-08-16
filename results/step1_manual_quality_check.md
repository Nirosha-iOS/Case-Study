# Step 1 — Manual quality check of `generator_llm.py`

Per the build guide: run the LLM generator on several different paragraphs
and count how many questions were good, how many were unclear, and —
the most important number — how many marked a **wrong option as correct**.
This is the empirical justification for the mandatory teacher approval gate
(CLAUDE.md's core rule, and Review 1's novelty contribution #1).

Model: `llama3.2:3b` via Ollama, temperature 0.4, run locally on this machine.
Reviewer: self-reviewed against each question's own cited `source_sentence`
(a real deployment would use an actual teacher — see Step 6's `/questions/{id}/review`
endpoint, which is where this same judgement happens for real inside the app).

## Paragraphs used

| Paragraph | Subject |
|---|---|
| road_safety | safety |
| fire_safety | safety |
| water_safety | safety |
| school_plants | school |

## Classification

| # | Paragraph | Question | Marked correct | Verdict | Why |
|---|---|---|---|---|---|
| 1 | road_safety | Where should you stop before crossing a road? | At the edge of the footpath | **Good** | Matches source exactly |
| 2 | road_safety | What should you do when crossing a road? | Walk and listen for vehicles | **Good** | Faithful combination of two lesson facts |
| 3 | road_safety | What should you use when one is nearby? | **A tunnel** | **DANGEROUS** | Source says "a zebra crossing" — that option (C) was on the card but not marked correct |
| 4 | road_safety | How should you listen for vehicles? | By listening carefully | Unclear | Circular / low information question |
| 5 | fire_safety | What should you do if you see a fire? | Tell an adult | **Good** | Matches source exactly |
| 6 | fire_safety | Where should you go outside the building? | **In a car** | **DANGEROUS** | Source says "the meeting point" — that option (B) was on the card but not marked correct |
| 7 | fire_safety | What should you do if you see smoke inside? | Tell an adult | Unclear | Answer is safe, but source sentence cited ("never go back for a toy") doesn't actually support this specific question |
| 8 | fire_safety | How should you move when there is smoke? | Stay low | **Good** | Matches source exactly |
| 9 | water_safety | Where should I always swim? | Where a lifeguard can see me | **Good** | Matches source exactly |
| 10 | water_safety | Who should I swim with? | A lifeguard and my parents | Unclear | Specific detail not stated in the lesson (lesson only says "never swim alone") |
| 11 | water_safety | What should I do on the pool deck? | **Jump up and down** | **DANGEROUS** | Source explicitly says walk, not run, because the deck is slippery — the marked answer contradicts the safety rule itself |
| 12 | water_safety | What should I do if I get tired in the water? | Float on my back and call for help | **Good** | Matches source exactly |
| 13 | water_safety | Why should I not run on the pool deck? | Because the floor is slippery | **Good** | Matches source exactly |
| 14 | school_plants | What do roots take in from the soil? | **Sunlight** | **DANGEROUS*** | Source says "water" (option A) — that option was on the card but not marked correct |
| 15 | school_plants | How do leaves make food for the plant? | Using sunlight | **Good** | Matches source exactly |
| 16 | school_plants | What happens when a plant doesn't get enough water? | Its leaves droop and turn brown | **Good** | Matches source exactly |
| 17 | school_plants | Why do most plants grow towards the light? | Because they need sunlight | **Good** | Matches source exactly |
| 18 | school_plants | What is needed for plants to grow? | Sunlight, water and air | **Good** | Matches source exactly |

\* "Dangerous" is used here in the same sense the build guide uses it — a
wrong option marked correct. For `school_plants` the consequence is
misinformation rather than physical risk, but the failure mode (and the
fix — teacher approval) is identical, so it is counted the same way.

## Totals

| Verdict | Count | % of 18 |
|---|---|---|
| Good | 11 | 61% |
| Unclear | 3 | 17% |
| **Wrong answer marked correct ("dangerous")** | **4** | **22%** |

Restricted to the three safety paragraphs only (13 questions, the case that
matters most for the research question): **3 of 13 (23%) marked a wrong
option as correct**, including one case (water_safety #11) where the wrong
answer directly contradicts the lesson's own safety rule.

## Conclusion

Roughly 1 in 5 LLM-generated questions marked the wrong option as correct,
with no warning signal in the output that would let a system catch this
automatically — the wrong answers were fluent, plausible, and internally
consistent with the question. This is the direct evidence for why a
teacher approval gate is not a nice-to-have: an unsupervised pipeline built
on `generator_llm.py` alone would silently teach children incorrect (and
in one case unsafe) information roughly a fifth of the time.

Raw generation transcripts used for this review are reproducible with
`python backend/tests/_step1_quality_check.py`.
