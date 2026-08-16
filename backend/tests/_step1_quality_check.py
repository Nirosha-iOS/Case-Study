"""One-off script (not a pytest test) for the Step 1 manual quality check
called for in the build guide: run the LLM generator on several different
paragraphs and print everything needed to count good / unclear / dangerous
questions by hand. Not part of the app; kept for the record of how the
Step 1 numbers in results/generation_quality.csv were first obtained.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from generator_llm import generate

PARAGRAPHS = {
    "road_safety": (
        "Before crossing a road, stop at the edge of the footpath. Look right, then "
        "left, then right again. Listen for vehicles. Cross only when there are no "
        "vehicles coming. Walk, do not run. Use a zebra crossing when one is nearby."
    ),
    "fire_safety": (
        "If you see a fire, tell an adult right away. Do not hide under a bed or in a "
        "cupboard. Get out of the building and stay low to avoid smoke. Once outside, "
        "go to the meeting point and stay there. Never go back inside for a toy."
    ),
    "water_safety": (
        "Always swim where a lifeguard can see you. Never swim alone, even in a "
        "shallow pool. Walk on the pool deck instead of running, because the floor "
        "is slippery. If you get tired in the water, float on your back and call for "
        "help instead of thrashing your arms."
    ),
    "school_plants": (
        "Plants need sunlight, water and air to grow. Roots take in water from the "
        "soil. Leaves use sunlight to make food for the plant. Most plants grow "
        "towards the light. Without enough water, a plant's leaves droop and turn "
        "brown."
    ),
}

if __name__ == "__main__":
    for name, paragraph in PARAGRAPHS.items():
        print(f"\n{'=' * 70}\n{name}\n{'=' * 70}")
        questions = generate(paragraph, n=5)
        for i, q in enumerate(questions, 1):
            print(f"\n{i}. {q['question']}")
            for idx, option in enumerate(q["options"]):
                marker = " <-- correct" if idx == q["correct_index"] else ""
                print(f"   {chr(65 + idx)}. {option}{marker}")
            print(f"   source: \"{q['source_sentence']}\"")
