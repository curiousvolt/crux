"""Courses, the progress file, code fingerprints, and the test-and-record flow.

Paths come from the environment when set (CRUX_COURSES, CRUX_DATA), which is how
the automated tests point Crux at a fake course.
"""

import calendar
import datetime
import hashlib
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HINT_AFTER = 7
SOLUTION_AFTER = 10
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")  # slugs and stage ids

# Only one test run may read-modify-write progress at a time.
LOCK = threading.RLock()


class CruxError(Exception):
    """An error with an HTTP-style status the server can send back."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def courses_dir():
    return Path(os.environ.get("CRUX_COURSES") or ROOT / "courses")


def data_dir():
    return Path(os.environ.get("CRUX_DATA") or ROOT / "data")


# ---------- courses ----------

def load_course(slug):
    """Read course.json. The returned dict gets a "_dir" key with the course folder."""
    if not isinstance(slug, str) or not NAME_RE.match(slug):
        raise CruxError("No such course.", 404)
    folder = courses_dir() / slug
    try:
        course = json.loads((folder / "course.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CruxError("No such course.", 404) from None
    except ValueError as error:
        raise CruxError(f"course.json for {slug} is broken: {error}", 500) from None
    course["_dir"] = folder
    return course


def list_slugs():
    root = courses_dir()
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if NAME_RE.match(p.name) and (p / "course.json").is_file())


def find_stage(course, stage_id):
    if isinstance(stage_id, str) and NAME_RE.match(stage_id):
        for stage in course["stages"]:
            if stage["id"] == stage_id:
                return stage
    raise CruxError("No such stage.", 404)


def read_inside(folder, relative):
    """Bytes of folder/relative, or None if missing. Refuses to leave the folder."""
    base = Path(folder).resolve()
    path = (base / relative).resolve()
    if base != path and base not in path.parents:
        raise CruxError("Bad file name.", 400)
    return path.read_bytes() if path.is_file() else None


# ---------- progress file ----------

def load_progress():
    path = data_dir() / "progress.json"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"version": 1, "courses": {}}
    try:
        data = json.loads(text)
    except ValueError:
        raise CruxError(f"{path} is not valid JSON. Fix or delete it.", 500) from None
    data.setdefault("courses", {})
    return data


def validate_progress(data):
    """Check an imported progress file. Raises CruxError (400) if it is not one this version can read."""
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("courses"), dict):
        raise CruxError('That is not a Crux progress file: it needs "version": 1 and a "courses" object.', 400)
    days = data.get("activity", [])
    if not isinstance(days, list) or not all(isinstance(d, str) and re.match(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$", d) for d in days):
        raise CruxError("Bad activity list.", 400)
    for slug, entry in data["courses"].items():
        if not isinstance(slug, str) or not NAME_RE.match(slug) or not isinstance(entry, dict):
            raise CruxError(f"Bad course entry: {slug!r}.", 400)
        stages = entry.get("stages", {})
        if not isinstance(stages, dict):
            raise CruxError(f"Bad stages for {slug}.", 400)
        if not isinstance(entry.get("enrolled", False), bool):
            raise CruxError(f"Bad enrolled for {slug}.", 400)
        folder = entry.get("solution_dir")
        if folder is not None and not isinstance(folder, str):
            raise CruxError(f"Bad solution_dir for {slug}.", 400)
        for stage_id, state in stages.items():
            if not NAME_RE.match(str(stage_id)) or not isinstance(state, dict):
                raise CruxError(f"Bad stage entry: {slug}/{stage_id}.", 400)
            if state.get("status") not in (None, "passed", "current", "locked"):
                raise CruxError(f"Bad status for {slug}/{stage_id}.", 400)
            attempts = state.get("attempts", 0)
            if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 0:
                raise CruxError(f"Bad attempts for {slug}/{stage_id}.", 400)
    return data


def save_progress(data):
    """Write to a temporary file, then replace, so a crash never leaves half a file."""
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        for _ in range(10):  # Windows refuses the replace while a reader has the file open
            try:
                os.replace(temp, folder / "progress.json")
                return
            except PermissionError:
                time.sleep(0.05)
        os.replace(temp, folder / "progress.json")
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def course_entry(data, slug):
    return data["courses"].setdefault(slug, {"solution_dir": None, "stages": {}})


def is_enrolled(entry):
    """Whether the learner is working on this course. Their own tick wins; a progress file from before the tick
    existed counts a course as theirs if it has a code folder or any passed or tried stage."""
    if "enrolled" in entry:
        return entry["enrolled"]
    return bool(entry.get("solution_dir")) or any(
        s.get("status") == "passed" or s.get("attempts") for s in entry.get("stages", {}).values())


def today():
    return time.strftime("%Y-%m-%d")  # the learner's own calendar day


def active_days(data):
    """Days with a recorded test run or a passed stage, oldest first."""
    days = set(data.get("activity", []))
    for entry in data["courses"].values():
        for state in entry.get("stages", {}).values():
            stamp = state.get("passed_at")
            if stamp:
                utc = calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
                days.add(time.strftime("%Y-%m-%d", time.localtime(utc)))
    return sorted(days)


def streaks(days, now=None):
    """(current, best) run of days in a row. The current run survives until a whole day is missed."""
    ordinals = [datetime.date.fromisoformat(d).toordinal() for d in days]
    best = run = 0
    for i, day in enumerate(ordinals):
        run = run + 1 if i and day == ordinals[i - 1] + 1 else 1
        best = max(best, run)
    alive = ordinals and datetime.date.fromisoformat(now or today()).toordinal() - ordinals[-1] <= 1
    return (run if alive else 0), best


def set_enrolled(slug, enrolled):
    """Tick or untick a course. Unticking only stops tracking it; nothing is deleted."""
    with LOCK:
        data = load_progress()
        course_entry(data, slug)["enrolled"] = enrolled
        save_progress(data)


def states(course, entry):
    """Per stage: saved fields plus a derived status. The first stage not passed is current."""
    saved = entry.get("stages", {})
    out, found_current = {}, False
    for stage in course["stages"]:
        state = dict(saved.get(stage["id"], {}))
        if state.get("status") == "passed":
            status = "passed"
        elif not found_current:
            status, found_current = "current", True
        else:
            status = "locked"
        state["status"] = status
        state["attempts"] = state.get("attempts", 0)
        out[stage["id"]] = state
    return out


def stage_summary(stage, state):
    return {"n": stage["n"], "id": stage["id"], "title": stage["title"], "summary": stage["summary"],
            "status": state["status"], "attempts": state["attempts"]}


def stage_detail(course, stage, state):
    passed = state["status"] == "passed"
    lesson = read_inside(course["_dir"], stage["lesson"]) if stage.get("lesson") else None
    return {
        **stage_summary(stage, state),
        "lesson": lesson.decode("utf-8", "replace") if lesson is not None else None,
        "reading": stage.get("reading", []),
        "command": stage.get("command", ""),
        "hint_available": passed or state["attempts"] >= HINT_AFTER,
        "hint_after": HINT_AFTER,
        "solution_available": passed or state["attempts"] >= SOLUTION_AFTER,
        "solution_after": SOLUTION_AFTER,
        "last_result": state.get("last_result"),
    }


# ---------- fingerprint ----------

def starter_fingerprint(slug):
    """Running the untouched starter code is not a try."""
    folder = load_course(slug)["_dir"] / "starter"
    return fingerprint(folder) if folder.is_dir() else None


def fingerprint(folder):
    """SHA-256 over file names and contents, skipping __pycache__, .git and dotfiles."""
    digest = hashlib.sha256()
    folder = Path(folder)
    for where, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        for name in sorted(f for f in files if not f.startswith(".")):
            path = Path(where) / name
            digest.update(path.relative_to(folder).as_posix().encode("utf-8") + b"\0")
            digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


# ---------- solution folders ----------

def read_crux_json(folder):
    """The solution's crux.json as a dict. Raises ValueError with a plain message."""
    path = Path(folder) / "crux.json"
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{path} is missing. A solution folder needs a crux.json file.") from None
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from None
    run = info.get("run") if isinstance(info, dict) else None
    if not (isinstance(run, list) and run and all(isinstance(x, str) for x in run)):
        raise ValueError(f'{path} needs "run" to be a list of words, like ["python", "main.py"].')
    return info


def solution_for(slug, folder):
    """Check a solution folder belongs to this course. Returns it as a Path."""
    folder = Path(folder)
    if not folder.is_dir():
        raise CruxError(f"Solution folder {folder} does not exist.", 400)
    try:
        info = read_crux_json(folder)
    except ValueError as error:
        raise CruxError(str(error), 400) from None
    if info.get("course") != slug:
        raise CruxError(f'{folder / "crux.json"} is for course "{info.get("course")}", not "{slug}".', 400)
    return folder.resolve()


# ---------- testing and recording ----------

DECISION_FIRST = ["Floor", "Chosen"]  # written before the first run, so that they are the learner's own
DECISION_HEADINGS = DECISION_FIRST + ["Rejected", "Why", "When I would change my mind"]
DECISION_TEMPLATE = """# Decision: {title}

Fill in "Floor" and "Chosen" before you run the tests. Fill in the rest when you have measured two designs.
Crux checks that the sections are filled in and that your numbers are ones you measured.
It does not check that your choice is the right one.

## Floor

<!-- The least any design could cost here. Work it out from the lesson and show the arithmetic. -->

## Chosen

<!-- Which design do you pick, and what do you expect it to cost? Write the number you predict. -->

## Rejected

<!-- Which other design did you build and measure? What did it cost, and why did you not keep it? -->

## Why

<!-- The numbers you measured for both designs, and which cost mattered more here. -->

## When I would change my mind

<!-- Name a case in which the other design would be the better one. -->
"""


def numbers_in(text):
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def quotes(text, measures):
    """True if the text gives at least one of these measured values (a rounded one counts)."""
    return any(abs(n - m["value"]) <= max(0.5 if isinstance(m["value"], float) else 0, 0.01 * abs(m["value"]))
               for n in numbers_in(text) for m in measures)


def decision_problem(stage, solution_dir, runs=None, before_run=False):
    """Return None when decisions/<stage>.md is good enough, else a message saying what is missing.

    before_run: only "Floor" and "Chosen" are needed, because nothing has been measured yet.
    runs: the measures of every design tested on this stage, oldest first (each a list from Ctx.measure). When
    given, two designs must have been measured and the record must quote a number from each.
    A missing record is created from the template. This never judges whether the choice is right."""
    rel = Path("decisions") / f"{stage['id']}.md"
    path = Path(solution_dir) / rel
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DECISION_TEMPLATE.format(title=stage["title"]), encoding="utf-8")
        return (f"This stage is a decision, so write it down before you measure it. I made {rel}. Fill in Floor and "
                "Chosen, with the number you expect, then run the tests again. Nothing was run, and this was not a try.")
    sections, current = {}, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    missing, bodies = [], {}
    for heading in DECISION_FIRST if before_run else DECISION_HEADINGS:
        # "## Why" and "## Why, with a number I measured" are the same section: the key word before any comma counts
        lines = [b for name, body_lines in sections.items() if name.split(",")[0].strip() == heading for b in body_lines]
        body = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S).strip()
        bodies[heading] = body
        if len(body) < 20 or (heading in ("Floor", "Chosen", "Why") and not re.search(r"\d", body)):
            missing.append(heading)
    if missing and before_run:
        return (f"Write your decision down before you measure it. In {rel}, fill in {' and '.join(missing)}, each "
                "with a number: the floor you worked out, and what you expect the design you pick to cost. Nothing was run, and this was not "
                "a try.")
    designs = [m for i, m in enumerate(runs or []) if m not in runs[:i]]
    if runs is not None and len(designs) < 2:
        return ("Your design meets every limit. You have measured one design so far, and a decision compares two. "
                "Change the design, not only the code, and run the tests again. A design that misses a limit counts too.")
    if missing:
        return (f"Your design meets every limit. Now finish the record: in {rel}, fill in {', '.join(missing)}. "
                "Floor, Chosen and Why each need a number. (Crux does not judge your choice.)")
    if runs is not None:
        text = bodies["Rejected"] + "\n" + bodies["Why"]
        if not quotes(text, runs[-1]) or not any(quotes(text, m) for m in designs if m != runs[-1]):
            return (f"Your design meets every limit. In {rel}, Rejected and Why must give a number you measured for the "
                    "design you kept and one for the design you rejected. The numbers are the ones the tests print.")
    return None


def run_tests(slug, solution_dir, stage_id=None):
    """Run every earlier stage, then the target stage, and record the outcome.

    stage_id None means the current stage. Returns {"results", "regression", "unlocked", "stage"}.
    """
    import runner  # imported late: runner imports this module

    with LOCK:
        course = load_course(slug)
        stages = course["stages"]
        data = load_progress()
        entry = course_entry(data, slug)
        before = states(course, entry)
        if stage_id is None:
            current = [s for s in stages if before[s["id"]]["status"] == "current"]
            stage = current[0] if current else stages[-1]  # all passed: rerun the last one
        else:
            stage = find_stage(course, stage_id)
        if before[stage["id"]]["status"] == "locked":
            raise CruxError("That stage is locked. Pass the stages before it first.", 403)
        solution = solution_for(slug, solution_dir)
        fp = fingerprint(solution)

        results, regression, reached_target = [], False, False
        first_pass = stage.get("decision") and before[stage["id"]]["status"] != "passed"
        for earlier in stages[: stages.index(stage) + 1]:
            if earlier is stage and first_pass:
                problem = decision_problem(stage, solution, before_run=True)
                if problem:
                    results.append({"stage": stage["id"], "passed": False, "message": problem, "needs_record": True})
                    break
            result = runner.run_stage(slug, earlier["id"], solution)
            results.append(result)
            if result.get("error"):
                break  # tester fault: nothing is recorded
            if earlier is stage:
                reached_target = True
            if not result["passed"]:
                regression = earlier is not stage or before[stage["id"]]["status"] == "passed"
                break

        if reached_target and stage.get("decision") and results[-1].get("measures"):
            target = entry["stages"].setdefault(stage["id"], {})
            seen = [r for r in target.get("runs", []) if r["fingerprint"] != fp]
            target["runs"] = (seen + [{"fingerprint": fp, "measures": [
                {k: m[k] for k in ("name", "value", "unit")} for m in results[-1]["measures"]]}])[-20:]
        if reached_target and results[-1]["passed"] and first_pass:
            problem = decision_problem(stage, solution,
                                       [r["measures"] for r in entry["stages"][stage["id"]].get("runs", [])])
            if problem:
                results[-1] = dict(results[-1], passed=False, message=problem, needs_record=True)

        unlocked = None
        if reached_target:
            target = entry["stages"].setdefault(stage["id"], {})
            was = before[stage["id"]]
            target["attempts"] = was["attempts"]
            target["last_result"] = results[-1]
            if results[-1]["passed"]:
                if was["status"] != "passed":
                    target["passed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    target["last_fingerprint"] = fp
                    later = stages[stages.index(stage) + 1:]
                    unlocked = later[0]["id"] if later else None
            elif (was["status"] == "current" and not results[-1].get("needs_record") and fp != was.get("last_fingerprint")
                  and fp != starter_fingerprint(slug)):
                target["attempts"] += 1
                target["last_fingerprint"] = fp
            if results[-1]["passed"] and was["status"] != "passed":
                target["status"] = "passed"
            for sid, state in states(course, entry).items():  # write every status for readability
                entry["stages"].setdefault(sid, {})["status"] = state["status"]
            entry["enrolled"] = True  # testing a course means working on it
            data["activity"] = sorted(set(data.get("activity", [])) | {today()})
            save_progress(data)

        after = states(course, entry)
        return {"results": results, "regression": regression, "unlocked": unlocked,
                "stage": stage_detail(course, stage, after[stage["id"]])}
