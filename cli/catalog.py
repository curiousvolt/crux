"""The course catalog: one JSON document that describes every course in courses/.

The website and the app are built from this file, so adding a course means adding a folder under courses/ and
nothing else. It holds no learner data and no lesson text, only what is needed to list, link and explain a course.

    python cli/catalog.py [OUT.json]      # writes the catalog (default: stdout)
"""

import json
import sys
from pathlib import Path

import progress

SCHEMA = 1


def broken_versions(course):
    """The deliberately wrong solutions a course ships. Each one must fail at one named stage (CONTRACT.md section 2)."""
    out = []
    folder = course["_dir"] / "broken"
    if not folder.is_dir():
        return out
    for path in sorted(folder.iterdir()):
        info = path / "broken.json"
        if not info.is_file():
            continue
        try:
            data = json.loads(info.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out.append({"name": path.name, "fails_stage": data.get("fails_stage"), "why": data.get("why", "")})
    return out


def part_of(parts, n):
    """The title of the part a stage belongs to, from the course's "parts" list."""
    title = None
    for part in sorted(parts, key=lambda p: p["from"]):
        if part["from"] <= n:
            title = part["title"]
    return title


def course_entry(course):
    parts = course.get("parts", [])
    stages = [{"n": s["n"], "id": s["id"], "title": s["title"], "summary": s["summary"],
               "command": s.get("command", ""), "part": part_of(parts, s["n"]),
               "has_lesson": bool(s.get("lesson")), "reading": len(s.get("reading", []))}
              for s in course["stages"]]
    broken = broken_versions(course)
    return {"slug": course["slug"], "title": course["title"], "summary": course["summary"],
            "language": course.get("language"),
            "added": course.get("added", ""), "track": course.get("track", "Other"), "level": course.get("level", ""), "checked_against": course.get("checked_against", []),
            "parts": parts, "stages_total": len(stages), "stages": stages,
            "has_future": (course["_dir"] / "future.md").is_file(),
            "trust": {"reference_stages": len(stages), "broken_versions": broken}}


def build_catalog():
    courses = []
    for slug in progress.list_slugs():
        try:
            courses.append(course_entry(progress.load_course(slug)))
        except progress.CruxError as error:
            print(f"skipped {slug}: {error}", file=sys.stderr)
    return {"schema": SCHEMA, "hint_after": progress.HINT_AFTER, "solution_after": progress.SOLUTION_AFTER,
            "stages_total": sum(c["stages_total"] for c in courses), "courses": courses}


def main(argv):
    text = json.dumps(build_catalog(), ensure_ascii=False, indent=1) + "\n"
    if argv:
        out = Path(argv[0])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Wrote {out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
