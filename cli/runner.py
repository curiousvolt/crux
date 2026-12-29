"""Run one stage test against one solution folder.

    python cli/runner.py --course compression --stage ID --solution DIR [--seed N]

Prints one JSON object on stdout. Exit code: 0 passed, 1 failed, 2 fault in the
tester itself (the JSON then has "error": true).
"""

import argparse
import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True  # do not litter tests/ with __pycache__
CLI_DIR = Path(__file__).resolve().parent
if str(CLI_DIR) not in sys.path:
    sys.path.insert(0, str(CLI_DIR))  # so test modules can `from crux_test import Fail`

import progress  # noqa: E402
from crux_test import Ctx, Fail  # noqa: E402

CLIP = 2000
STAGE_TIMEOUT = 300  # seconds for a whole stage, as seen by run_stage()


def utf8_console():
    """Stop a cp1252 Windows console from crashing on non-ASCII output."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def clip(value):
    return None if value is None else str(value)[:CLIP]


def load_test(path):
    spec = importlib.util.spec_from_file_location("crux_stage_" + Path(path).stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.run


def execute(slug, stage_id, solution, seed):
    """Returns (result dict, exit code)."""
    started = time.monotonic()
    ctx = None

    def done(passed, message, expected=None, actual=None, error=False):
        result = {"stage": stage_id, "passed": passed, "message": clip(message), "expected": clip(expected),
                  "actual": clip(actual), "duration_ms": int((time.monotonic() - started) * 1000)}
        if ctx and ctx.measures:
            result["measures"] = ctx.measures
        if error:
            result["error"] = True
        return result, (2 if error else 0 if passed else 1)

    try:  # anything wrong in here is the tester's fault, not the learner's
        course = progress.load_course(slug)
        stage = progress.find_stage(course, stage_id)
        run_test = load_test(course["_dir"] / stage["test"])
    except Exception as error:
        traceback.print_exc()
        return done(False, f"The tester for this stage could not be loaded: {error}", error=True)

    try:
        command = progress.read_crux_json(solution)["run"]
    except ValueError as error:
        return done(False, str(error))

    tmp = tempfile.mkdtemp(prefix="crux-")
    try:
        ctx = Ctx(solution, command, tmp, seed)
        with contextlib.redirect_stdout(sys.stderr):  # a test's prints must not break our JSON
            run_test(ctx)
        ctx.check_limits()
        return done(True, "Passed.")
    except Fail as fail:
        return done(False, fail.message, fail.expected, fail.actual)
    except UnicodeError as error:
        return done(False, f"Your program's output could not be read as text: {error}")
    except Exception as error:
        traceback.print_exc()
        return done(False, f"The stage test itself crashed ({type(error).__name__}: {error}). "
                           "This is a bug in Crux, not in your program.", error=True)
    finally:
        if ctx:
            ctx.close()
        shutil.rmtree(tmp, ignore_errors=True)


def run_stage(slug, stage_id, solution, seed=1):
    """Run runner.py in a fresh process and return its result dict. Never raises."""
    started = time.monotonic()
    command = [sys.executable, str(Path(__file__).resolve()), "--course", slug, "--stage", stage_id,
               "--solution", str(solution), "--seed", str(seed)]

    def fake(passed, message, error=False):
        result = {"stage": stage_id, "passed": passed, "message": message, "expected": None, "actual": None,
                  "duration_ms": int((time.monotonic() - started) * 1000)}
        if error:
            result["error"] = True
        return result

    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=STAGE_TIMEOUT,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return fake(False, f"The tests took longer than {STAGE_TIMEOUT} seconds and were stopped.")
    log = done.stderr.decode("utf-8", "replace").strip()
    if log:
        print(log[-3000:], file=sys.stderr)
    try:
        result = json.loads(done.stdout.decode("utf-8", "replace"))
        if not isinstance(result, dict) or "passed" not in result:
            raise ValueError("not a result")
    except ValueError:
        return fake(False, "The test runner gave no usable answer. " + log[-500:], error=True)
    return result


def main(argv=None):
    utf8_console()
    parser = argparse.ArgumentParser(description="Run one Crux stage test.")
    parser.add_argument("--course", required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--solution", required=True)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    result, code = execute(args.course, args.stage, args.solution, args.seed)
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
