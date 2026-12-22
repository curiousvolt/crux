"""The review queue: stages that took many tries come back a week later as an explain-it-back prompt."""

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import progress
from progress import CruxError

REVIEW_TRIES = progress.HINT_AFTER  # a stage that needed the hint is worth revisiting
REVIEW_AFTER = timedelta(days=7)
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _path():
    return progress.data_dir() / "review.json"


def _done():
    try:
        done = json.loads(_path().read_text(encoding="utf-8")).get("done", {})
        return done if isinstance(done, dict) else {}
    except (FileNotFoundError, ValueError, AttributeError):
        return {}


def queue(now=None):
    """{"due": [...], "upcoming": [...]}, each item {course, stage, title, attempts, passed_at, due_at}."""
    now = now or datetime.now(timezone.utc)
    done, data = _done(), progress.load_progress()
    due, upcoming = [], []
    for slug in progress.list_slugs():
        try:
            course = progress.load_course(slug)
        except CruxError:
            continue
        entry = progress.course_entry(data, slug)
        if not progress.is_enrolled(entry):
            continue
        state = progress.states(course, entry)
        for stage in course["stages"]:
            s = state[stage["id"]]
            if s["status"] != "passed" or s["attempts"] < REVIEW_TRIES or not s.get("passed_at") or f"{slug}/{stage['id']}" in done:
                continue
            try:
                due_at = datetime.strptime(s["passed_at"], FORMAT).replace(tzinfo=timezone.utc) + REVIEW_AFTER
            except ValueError:
                continue
            item = {"course": slug, "stage": stage["id"], "n": stage["n"], "title": stage["title"], "attempts": s["attempts"],
                    "passed_at": s["passed_at"], "due_at": due_at.strftime(FORMAT)}
            (due if due_at <= now else upcoming).append(item)
    key = lambda i: i["due_at"]
    return {"due": sorted(due, key=key), "upcoming": sorted(upcoming, key=key)}


def mark_done(slug, stage_id, now=None):
    if not isinstance(slug, str) or not isinstance(stage_id, str):
        raise CruxError('"course" and "stage" must be text.', 400)
    item = next((i for i in queue(now)["due"] if i["course"] == slug and i["stage"] == stage_id), None)
    if not item:
        raise CruxError("That stage is not due for review.", 404)
    with progress.LOCK:
        done = _done()
        done[f"{slug}/{stage_id}"] = (now or datetime.now(timezone.utc)).strftime(FORMAT)
        _path().parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=_path().parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"done": done}, handle, indent=2)
        os.replace(temp, _path())
    return queue(now)
