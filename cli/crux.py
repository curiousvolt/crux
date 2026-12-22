"""Crux commands: init, test, validate, serve, status, list, enroll, drop. See CONTRACT.md section 6."""

import os
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import threading
import shutil
import sys
from pathlib import Path

import buildlog
import progress
import runner
from progress import CruxError


def init(slug, folder):
    course = progress.load_course(slug)
    starter = course["_dir"] / "starter"
    folder = Path(folder).resolve()
    if not starter.is_dir():
        raise CruxError(f"Course {slug} has no starter folder.")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise CruxError(f"{folder} is not empty. Pick a new or empty folder.")
    shutil.copytree(starter, folder, dirs_exist_ok=True)
    with progress.LOCK:
        data = progress.load_progress()
        progress.course_entry(data, slug).update(solution_dir=str(folder), enrolled=True)
        progress.save_progress(data)
    print(f"Created {folder}. Open it and start with stage 1: {course['stages'][0]['title']}.")
    print(f"Check your work with: python {Path(__file__).resolve()} test")


def pick_course_and_folder(course_arg):
    """The current folder wins if it has crux.json; otherwise the recorded folder."""
    here = Path.cwd()
    if (here / "crux.json").is_file():
        try:
            slug = course_arg or progress.read_crux_json(here).get("course")
        except ValueError as error:
            raise CruxError(str(error)) from None
        return slug, here
    data = progress.load_progress()
    recorded = {s: e["solution_dir"] for s, e in data["courses"].items() if e.get("solution_dir")}
    slug = course_arg or (next(iter(recorded)) if len(recorded) == 1 else None)
    if slug not in recorded:
        raise CruxError("No solution folder found. Run `init` first, or run this inside a folder with crux.json.")
    return slug, Path(recorded[slug])


def show(result):
    print(("PASS " if result["passed"] else "FAIL ") + f"{result['stage']}: {result['message']}")
    if not result["passed"]:
        for label in ("expected", "actual"):
            if result.get(label):
                print(f"  {label}: {result[label]}")


def test(stage, course_arg):
    slug, folder = pick_course_and_folder(course_arg)
    outcome = progress.run_tests(slug, folder, stage)
    for result in outcome["results"]:
        show(result)
    last = outcome["results"][-1]
    if last.get("error"):
        print("The tester itself had a problem. That is not your fault and does not count as a try.")
        return 2
    if outcome["regression"]:
        print(f"Stage {last['stage']} used to pass and now fails, so the next stage was not run.")
        return 1
    if last["passed"]:
        print(f"Unlocked next stage: {outcome['unlocked']}" if outcome["unlocked"] else "Stage passed.")
    else:
        detail = outcome["stage"]
        print(f"Tries so far: {detail['attempts']}. Hint after {detail['hint_after']}, "
              f"solution after {detail['solution_after']}.")
    return 0 if last["passed"] else 1


def ensure_folder(slug, folder=None):
    """Make sure the course has a solution folder, and return it. Reuses the recorded folder if it still exists;
    otherwise copies the starter into FOLDER, or into solutions/<course> here when no folder is given."""
    course = progress.load_course(slug)
    with progress.LOCK:
        known = progress.course_entry(progress.load_progress(), slug).get("solution_dir")
    if folder is None and known and Path(known).is_dir():
        progress.set_enrolled(slug, True)
        print(f"Continuing {course['title']}. Your code is in {known}")
        return Path(known)
    target = Path(folder) if folder else progress.ROOT / "solutions" / slug
    if folder is None and target.is_dir() and any(target.iterdir()):
        with progress.LOCK:
            data = progress.load_progress()
            progress.course_entry(data, slug).update(solution_dir=str(target.resolve()), enrolled=True)
            progress.save_progress(data)
        print(f"Continuing {course['title']}. Your code is in {target.resolve()}")
    else:
        init(slug, target)
    return target.resolve()


def fetch_course(slug):
    """In a one-course download (a git sparse checkout), add another course's folder. Returns True if it did."""
    import subprocess
    if not progress.NAME_RE.match(slug) or not (progress.ROOT / ".git").exists():
        return False
    listed = subprocess.run(["git", "-C", str(progress.ROOT), "sparse-checkout", "list"],
                            capture_output=True, text=True)
    if listed.returncode != 0:
        return False
    exists = subprocess.run(["git", "-C", str(progress.ROOT), "ls-tree", "-d", "HEAD", f"courses/{slug}"],
                            capture_output=True, text=True)
    if not exists.stdout.strip():
        return False
    print(f"Downloading the {slug} course...")
    added = subprocess.run(["git", "-C", str(progress.ROOT), "sparse-checkout", "add", f"courses/{slug}"])
    return added.returncode == 0 and (progress.courses_dir() / slug / "course.json").is_file()


def start(slug, folder=None, port=8787, open_browser=True):
    """One command to begin or continue a course: set up its folder, start the local site, open the course.
    If the course is not here yet and Crux was downloaded one course at a time, it is downloaded first."""
    try:
        progress.load_course(slug)
    except CruxError:
        if not fetch_course(slug):
            have = ", ".join(progress.list_slugs()) or "none"
            raise CruxError(f"There is no course called {slug!r} here. Courses here: {have}.") from None
    ensure_folder(slug, folder)
    url = f"http://127.0.0.1:{port}/#/c/{slug}"
    import server
    try:
        httpd = server.make_server(port)
    except OSError:
        print(f"Crux already seems to be running. Open {url}")
        if open_browser:
            import webbrowser
            webbrowser.open(url)
        return
    print(f"Crux is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        import webbrowser
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()


def validate(slug):
    """Reference must pass every stage; each broken solution must fail exactly where it says."""
    course = progress.load_course(slug)
    ids = [s["id"] for s in course["stages"]]

    # Stages marked "timing" in course.json measure speed, so they run alone: a timing stage waits until no
    # other test is running and nothing else starts until it is done. Other stages run side by side.
    timing = {s["id"] for s in course["stages"] if s.get("timing")}
    # CRUX_SKIP_TIMING=1 leaves the timing stages out, for shared machines such as CI runners where speed
    # numbers mean nothing. Correctness stages still run in full.
    skip_timing = os.environ.get("CRUX_SKIP_TIMING") == "1"
    gate = threading.Condition()
    state = {"running": 0, "exclusive": False, "waiting": 0}

    def run_one(stage_id, folder):
        exclusive = stage_id in timing
        with gate:
            if exclusive:
                state["waiting"] += 1
                gate.wait_for(lambda: state["running"] == 0 and not state["exclusive"])
                state["waiting"] -= 1
                state["exclusive"] = True
            else:
                gate.wait_for(lambda: not state["exclusive"] and state["waiting"] == 0)
                state["running"] += 1
        try:
            return runner.run_stage(slug, stage_id, folder)
        finally:
            with gate:
                if exclusive:
                    state["exclusive"] = False
                else:
                    state["running"] -= 1
                gate.notify_all()

    def check(folder, label, fails_stage=None):
        """Return None if the solution behaves as declared, else what went wrong."""
        for stage_id in ids:
            if skip_timing and stage_id in timing:
                continue
            result = run_one(stage_id, folder)
            should_fail = stage_id == fails_stage
            if result["passed"] == should_fail or result.get("error"):
                what = "tester fault" if result.get("error") else ("passed" if result["passed"] else "failed")
                return (f"{label}: stage {stage_id} {what}, expected "
                        f"{'a failure' if should_fail else 'a pass'}. {result['message']}")
            if should_fail:
                return None
        return None

    def check_broken(folder):
        label = f"broken/{folder.name}"
        try:
            fails = json.loads((folder / "broken.json").read_text(encoding="utf-8"))["fails_stage"]
        except (OSError, ValueError, KeyError):
            return f"{label}: broken.json missing or without fails_stage"
        if fails not in ids:
            return f"{label}: fails_stage {fails!r} is not a stage"
        if skip_timing and fails in timing:
            print(f"skip  {label}: fails at timing stage {fails}, and CRUX_SKIP_TIMING is set")
            return None
        return check(folder, label, fails)

    reference = course["_dir"] / "reference"
    broken_root = course["_dir"] / "broken"
    broken = sorted(p for p in broken_root.iterdir() if p.is_dir()) if broken_root.is_dir() else []
    ok = True
    # Each check waits on its own child processes, so threads are enough.
    with ThreadPoolExecutor(max_workers=int(os.environ.get("CRUX_JOBS") or min(6, os.cpu_count() or 1))) as pool:
        if reference.is_dir():
            jobs = [("reference", pool.submit(check, reference, "reference"))]
        else:
            ok = False
            jobs = []
            print("BAD  reference: folder missing")
        jobs += [(f"broken/{f.name}", pool.submit(check_broken, f)) for f in broken]
        for label, job in jobs:
            problem = job.result()
            ok = ok and problem is None
            print(f"BAD  {problem}" if problem else f"ok   {label}", flush=True)
    # Checks of the testers themselves against real tools, e.g. the linearizability checker against Porcupine.
    import subprocess
    for script in course.get("self_checks", []):
        done = subprocess.run([sys.executable, str(course["_dir"] / script)], capture_output=True, text=True)
        last = (done.stdout.strip().splitlines() or ["(no output)"])[-1]
        if done.returncode == 0:
            print(f"ok   self check {script}: {last}", flush=True)
        else:
            ok = False
            print(f"BAD  self check {script}:\n{done.stdout}{done.stderr}", flush=True)
    print("All good." if ok else "Validation failed.")
    return ok


def banner():
    """The Crux mark in the terminal: the corner and the dot, the dot in amber."""
    colour = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    if colour and os.name == "nt":
        os.system("")  # switches on colour codes in the Windows console
    dot = "\033[38;2;245;165;36m\u25cf\033[0m" if colour else "\u25cf"
    print(f"\n  \u2588\u2580\u2580\u2580\u2580   crux\n  \u2588   {dot}   build the real thing\n")


def list_courses(query=None):
    """Every course, or those whose name, summary, language or checked-against tools contain every word asked for."""
    data = progress.load_progress()
    words, shown = (query or "").lower().split(), 0
    for slug in progress.list_slugs():
        course = progress.load_course(slug)
        text = " ".join([slug, course["title"], course["summary"], course.get("language") or "",
                         course.get("track", ""), course.get("level", ""), *course.get("checked_against", [])]).lower()
        if not all(w in text for w in words):
            continue
        entry = progress.course_entry(data, slug)
        passed = sum(s["status"] == "passed" for s in progress.states(course, entry).values())
        mine = f"{passed}/{len(course['stages'])} passed" if progress.is_enrolled(entry) else f"{len(course['stages'])} stages"
        print(f"{'*' if progress.is_enrolled(entry) else ' '} {slug:<16} {course.get('track', ''):<4} {course.get('level', ''):<13} "
              f"{course.get('language') or '':<8} {mine:<14} {course['title']}")
        shown += 1
    print("\n* = you are working on it" if shown else f"No course matches {query!r}.")


def status():
    data = progress.load_progress()
    slugs = progress.list_slugs()
    if not slugs:
        print("No courses found.")
    now, best = progress.streaks(progress.active_days(data))
    print(f"Streak: {now} day(s), best {best}")
    for slug in slugs:
        course = progress.load_course(slug)
        entry = progress.course_entry(data, slug)
        if not progress.is_enrolled(entry):
            print(f"{course['title']} ({slug})  not enrolled")
            continue
        state = progress.states(course, entry)
        print(f"{course['title']} ({slug})  folder: {entry.get('solution_dir') or 'not set, run init'}")
        for stage in course["stages"]:
            s = state[stage["id"]]
            print(f"  {stage['n']:>2}. {stage['id']:<16} {s['status']:<8} tries: {s['attempts']}")


def badge(slug, out):
    out = out or f"crux-{slug}.svg"
    log = buildlog.write_badge(slug, out)
    print(f"Wrote {out}: {log['payload']['title']}, sha256 {log['hash'][:16]}...")
    print(f"Check it any time with: python cli/crux.py verify {out}")


def verify(path):
    ok, lines = buildlog.verify_file(path)
    for line in lines:
        print(("  " if ok or not line.startswith("FAILED") else "") + line)
    print("VERIFIED" if ok else "NOT VERIFIED")
    return 0 if ok else 1


def main(argv=None):
    runner.utf8_console()
    parser = argparse.ArgumentParser(prog="crux.py", description="Crux: learn by building.")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("list", help="show all courses, or search them")
    p.add_argument("query", nargs="*")
    for name, text in (("enroll", 'tick a course as "I\'m working on this"'), ("drop", "stop tracking a course (nothing is deleted)")):
        p = sub.add_parser(name, help=text)
        p.add_argument("course")
    p = sub.add_parser("start", help="begin or continue a course: set up its folder, start the site, open it")
    p.add_argument("course")
    p.add_argument("dir", nargs="?", help="where your code goes (default: solutions/COURSE)")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--no-browser", action="store_true")
    p = sub.add_parser("init", help="copy a course's starter into a new folder")
    p.add_argument("course")
    p.add_argument("dir")
    p = sub.add_parser("test", help="test your solution")
    p.add_argument("--stage")
    p.add_argument("--course")
    p = sub.add_parser("validate", help="check a course's reference and broken solutions")
    p.add_argument("course")
    p = sub.add_parser("serve", help="start the local site")
    p.add_argument("--port", type=int, default=8787)
    sub.add_parser("status", help="show progress")
    p = sub.add_parser("badge", help="write the dot-gradient badge for a finished course")
    p.add_argument("course")
    p.add_argument("--out", help="file to write (default: crux-COURSE.svg)")
    p = sub.add_parser("verify", help="check a badge or build log made by Crux")
    p.add_argument("file")
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "list", "serve", "start", "status"):
            banner()
        if args.command is None:
            parser.print_help()
        elif args.command == "list":
            list_courses(" ".join(args.query))
        elif args.command in ("enroll", "drop"):
            progress.load_course(args.course)
            progress.set_enrolled(args.course, args.command == "enroll")
            print(f"{'Tracking' if args.command == 'enroll' else 'No longer tracking'} {args.course}.")
        elif args.command == "start":
            start(args.course, args.dir, args.port, not args.no_browser)
        elif args.command == "init":
            init(args.course, args.dir)
        elif args.command == "test":
            return test(args.stage, args.course)
        elif args.command == "validate":
            return 0 if validate(args.course) else 1
        elif args.command == "badge":
            badge(args.course, args.out)
        elif args.command == "verify":
            return verify(args.file)
        elif args.command == "serve":
            import server
            server.serve(args.port)
        else:
            status()
    except CruxError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
