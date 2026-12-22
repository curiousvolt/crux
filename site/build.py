"""Build the public, read-only Crux website into dist/.

The website is static: the same UI as `crux serve`, but its JSON comes from files made here, every stage is
open to read, and tests, hints and solutions stay on the learner's own computer. No data is stored anywhere.

    python site/build.py            # writes dist/
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cli"))
import progress  # noqa: E402

OPEN = {"status": "open", "attempts": 0}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def future_of(course):
    """The course's future scope page, future.md in the course folder."""
    path = course["_dir"] / "future.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def build(out):
    # Empty the folder rather than delete it, so a preview server running inside it does not block the build.
    out.mkdir(exist_ok=True)
    for child in out.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    shutil.copytree(ROOT / "site" / "legacy-ui", out, dirs_exist_ok=True)  # the read-only copy of the old app, kept until the new site replaces it

    index = out / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace('<html lang="en">', '<html lang="en" data-mode="static">', 1)
    html = html.replace('<meta name="robots" content="noindex, nofollow">\n', "", 1)
    html = html.replace("<title>Crux</title>",
                        "<title>Crux</title>\n<meta name=\"description\" content=\"Build real systems stage by stage: "
                        "gzip, a crash-proof database, a low-latency message bus and an agent energy calculator, "
                        "tested on your own computer against real tools.\">", 1)
    assert 'data-mode="static"' in html
    index.write_text(html, encoding="utf-8")

    api = out / "api"
    courses = []
    for slug in progress.list_slugs():
        course = progress.load_course(slug)
        stages = course["stages"]
        meta = {"language": course.get("language"), "checked_against": course.get("checked_against", []),
                "parts": course.get("parts", [])}
        courses.append({"slug": slug, "title": course["title"], "summary": course["summary"], **meta,
                        "stages_total": len(stages), "stages_passed": 0})
        write(api / "courses" / f"{slug}.json",
              {"slug": slug, "title": course["title"], "summary": course["summary"], **meta, "solution_dir": None,
               "editor": False, "future": future_of(course),
               "stages": [progress.stage_summary(s, OPEN) for s in stages]})
        for stage in stages:
            detail = progress.stage_detail(course, stage, OPEN)
            detail.update(hint_available=False, solution_available=False, last_result=None)
            write(api / "courses" / slug / "stages" / f"{stage['id']}.json", detail)
    write(api / "courses.json", {"courses": courses})
    write(api / "guide.json", {"guide": (ROOT / "GUIDE.md").read_text(encoding="utf-8")})
    return len(courses)


if __name__ == "__main__":
    out = ROOT / "dist"
    n = build(out)
    print(f"Built {n} courses into {out}")
