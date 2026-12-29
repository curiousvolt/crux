"""Checks that a course follows COURSE_STANDARD.md. `crux validate` runs them; nothing here runs a learner's code."""

import json
import re

# A decision lesson has these sections, with these names, in this order. The app splits a lesson at "Your task"
# and shows "Explain it back" in the notes panel, so those two names matter to it as well.
DECISION_SECTIONS = ["The situation", "The idea", "The decision", "The floor", "The limits", "Your task",
                     "How it is tested", "Measure it, then break it", "How real systems decide", "Common mistakes",
                     "Explain it back"]
WORDS_BEFORE_DECISION = 450  # a learner must reach the choice early
CODE_WIDTH = 100             # a longer line in a code block is cut off on the site


def sections(text):
    """The level-two headings of a lesson with the text under each, ignoring headings inside code blocks."""
    found, fence = [], False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("```"):
            fence = not fence
        if not fence and line.startswith("## "):
            found.append([line[3:].strip(), ""])
        elif found:
            found[-1][1] += line + "\n"
    return found


def lesson_problems(text):
    """What is wrong with one decision lesson, as a list of sentences."""
    found, problems = sections(text), []
    names = [name for name, _ in found]
    if names != DECISION_SECTIONS:
        problems.append(f"its sections must be {', '.join(DECISION_SECTIONS)}, but they are {', '.join(names)}")
        return problems
    body = dict(found)
    early = len((body["The situation"] + body["The idea"]).split())
    if early > WORDS_BEFORE_DECISION:
        problems.append(f"the decision starts after {early} words, and the most allowed is {WORDS_BEFORE_DECISION}")
    if "**Shortcuts" not in body["The decision"]:
        problems.append("The decision must list the designs that work, then a line starting with **Shortcuts")
    for name in ("Question the requirement", "Delete", "Break it"):
        if not re.search(r"\*\*" + name + r"[^*]*\*\*", text):
            problems.append(f"it has no **{name}** part")
    if "](http" not in body["How real systems decide"]:
        problems.append("How real systems decide has no link")
    fence = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("```"):
            fence = not fence
        elif fence and len(line) > CODE_WIDTH:
            problems.append(f"a code line has {len(line)} characters, and the most allowed is {CODE_WIDTH}: {line[:60]}...")
    return problems


def course_problems(course):
    """What is wrong with the decision stages of a course: the lessons and the solutions that prove the limits."""
    folder, problems = course["_dir"], []
    declared = {}
    for kind, file, key in (("alternatives", "alternative.json", "stage"), ("broken", "broken.json", "fails_stage")):
        for path in sorted((folder / kind).glob("*/" + file)):
            info = json.loads(path.read_text(encoding="utf-8"))
            if kind == "alternatives" or info.get("limit"):
                declared.setdefault((kind, info.get(key)), []).append(path.parent.name)
    for stage in course["stages"]:
        if not stage.get("decision"):
            continue
        lesson = (folder / stage["lesson"]).read_text(encoding="utf-8")
        problems += [f"{stage['lesson']}: {p}" for p in lesson_problems(lesson)]
        if not declared.get(("alternatives", stage["id"])):
            problems.append(f"{stage['id']}: no alternatives/<name>/alternative.json names this stage")
        if len(declared.get(("broken", stage["id"]), [])) < 2:
            problems.append(f"{stage['id']}: fewer than two broken solutions have \"limit\": true for this stage")
    return problems


def cost(measure):
    """A measure as a number where less is better."""
    return -measure["value"] if measure.get("at_least") is not None else measure["value"]


def winner(designs):
    """The design that is at least as good as every other one on every cost, or None. `designs` is {name: measures}.
    When there is one, the stage has a right answer and is not a decision."""
    for name, mine in designs.items():
        if all(cost(a) <= cost(b) for other, theirs in designs.items() if other != name for a, b in zip(mine, theirs)):
            return name
    return None
