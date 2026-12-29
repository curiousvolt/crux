"""Tests for the Crux CLI, runner, progress and API, using a tiny fake course.

Run from the project folder:  python -m unittest discover -s cli/tests -v
"""

import http.client
import io
import contextlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CLI))

import crux  # noqa: E402
import progress  # noqa: E402
import runner  # noqa: E402
import server  # noqa: E402
import cruxie  # noqa: E402
import buildlog  # noqa: E402
import review  # noqa: E402
import standard  # noqa: E402
import crux_test  # noqa: E402
from crux import measure_lines as crux_measure_lines  # noqa: E402

COURSE = {
    "slug": "fake", "title": "Fake", "summary": "A tiny course.",
    "stages": [
        {"n": 1, "id": "alpha", "title": "A", "summary": "sa", "lesson": "stages/01-alpha.md", "test": "tests/t_a.py",
         "command": "python main.py a IN", "reading": [], "hint": "", "solution_files": []},
        {"n": 2, "id": "beta", "title": "B", "summary": "sb", "lesson": "stages/02-beta.md", "test": "tests/t_b.py",
         "command": "python main.py b IN", "reading": [{"title": "T", "url": "https://x.test", "where": "w"}],
         "hint": "Try harder.", "solution_files": ["main.py"]},
        {"n": 3, "id": "gamma", "title": "C", "summary": "sc", "lesson": "stages/03-gamma.md", "test": "tests/t_c.py",
         "command": "python main.py c IN", "reading": [], "hint": "", "solution_files": []},
        {"n": 4, "id": "delta", "title": "D", "summary": "sd", "lesson": "stages/04-delta.md", "test": "tests/t_d.py",
         "command": "python main.py d IN", "reading": [], "hint": "", "solution_files": []},
    ],
}

# Each test runs command CMD on the text "Hello" and expects EXPECT. delta has a bug in the tester itself.
TEST_TEMPLATE = '''
from crux_test import Fail

def run(ctx):
    path = ctx.write("in.txt", b"Hello")
    out = ctx.run("{cmd}", path, timeout=3).lines()
    if out != ["{expect}"]:
        raise Fail("Wrong output for {cmd}.", "{expect}", "\\n".join(out))
'''
TESTS = {"t_a.py": ("a", "Hello"), "t_b.py": ("b", "HELLO"), "t_c.py": ("c", "olleH")}
FAULTY_TEST = "def run(ctx):\n    return {}['missing']\n"

SOLUTION = '''# rev {rev}
import sys, time
bad = {bad!r}
cmd = sys.argv[1]
text = open(sys.argv[2]).read()
if "crash" in bad:
    raise RuntimeError("boom")
if "sleep" in bad:
    time.sleep(30)
out = {{"a": text, "b": text.upper(), "c": text[::-1]}}[cmd]
if cmd in bad:
    out += "?"
print(out)
'''


def write_solution(folder, bad=(), rev=0):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "crux.json").write_text(json.dumps({"course": "fake", "run": ["python", "main.py"]}))
    (folder / "main.py").write_text(SOLUTION.format(bad=set(bad), rev=rev))
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.courses, self.data, self.ui = self.tmp / "courses", self.tmp / "data", self.tmp / "web" / "ui"
        course = self.courses / "fake"
        (course / "tests").mkdir(parents=True)
        (course / "stages").mkdir()
        (course / "course.json").write_text(json.dumps(COURSE))
        for name, (cmd, expect) in TESTS.items():
            (course / "tests" / name).write_text(TEST_TEMPLATE.format(cmd=cmd, expect=expect))
        (course / "tests" / "t_d.py").write_text(FAULTY_TEST)
        (course / "stages" / "02-beta.md").write_bytes(b"## Lesson B\n")
        write_solution(course / "reference")
        write_solution(course / "broken" / "wrong-b", bad={"b"})
        (course / "broken" / "wrong-b" / "broken.json").write_text(json.dumps({"fails_stage": "beta", "why": "x"}))
        self.ui.mkdir(parents=True)
        (self.ui / "index.html").write_text("<h1>hi</h1>")
        (self.tmp / "web" / "secret.txt").write_text("secret")
        self.saved = {k: os.environ.get(k) for k in ("CRUX_COURSES", "CRUX_DATA", "CRUX_UI")}
        os.environ.update(CRUX_COURSES=str(self.courses), CRUX_DATA=str(self.data), CRUX_UI=str(self.ui))
        self.sol = write_solution(self.tmp / "mine")

    def tearDown(self):
        for key, value in self.saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
        self._tmp.cleanup()

    def record_solution_dir(self):
        data = progress.load_progress()
        progress.course_entry(data, "fake")["solution_dir"] = str(self.sol)
        progress.save_progress(data)

    def attempts(self, stage="beta"):
        return progress.states(progress.load_course("fake"), progress.course_entry(progress.load_progress(), "fake"))[stage]["attempts"]

    def run_cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(CLI / "crux.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=cwd or self.tmp, env=os.environ.copy())


class RunnerTests(Base):
    def run_runner(self, stage, solution=None):
        done = subprocess.run([sys.executable, str(CLI / "runner.py"), "--course", "fake", "--stage", stage,
                               "--solution", str(solution or self.sol)], capture_output=True, env=os.environ.copy())
        return done.returncode, json.loads(done.stdout.decode("utf-8"))

    def test_pass(self):
        code, result = self.run_runner("alpha")
        self.assertEqual(code, 0)
        self.assertTrue(result["passed"])
        self.assertEqual(result["stage"], "alpha")
        self.assertIn("duration_ms", result)

    def test_fail_has_expected_and_actual(self):
        write_solution(self.sol, bad={"b"})
        code, result = self.run_runner("beta")
        self.assertEqual(code, 1)
        self.assertFalse(result["passed"])
        self.assertEqual((result["expected"], result["actual"]), ("HELLO", "HELLO?"))
        self.assertNotIn("error", result)

    def test_learner_crash_is_exit_1(self):
        write_solution(self.sol, bad={"crash"})
        code, result = self.run_runner("alpha")
        self.assertEqual(code, 1)
        self.assertIn("boom", result["actual"])

    def test_learner_timeout_is_exit_1(self):
        write_solution(self.sol, bad={"sleep"})
        code, result = self.run_runner("alpha")
        self.assertEqual(code, 1)
        self.assertIn("longer than", result["message"])

    def test_tester_fault_is_exit_2(self):
        code, result = self.run_runner("delta")
        self.assertEqual(code, 2)
        self.assertIs(result["error"], True)

    def test_missing_crux_json_is_learner_failure(self):
        (self.sol / "crux.json").unlink()
        code, result = self.run_runner("alpha")
        self.assertEqual(code, 1)
        self.assertIn("crux.json", result["message"])

    def test_unknown_stage_is_tester_fault(self):
        self.assertEqual(self.run_runner("nope")[0], 2)

    def test_temp_folder_is_cleaned_up(self):
        seen = []
        original = runner.tempfile.mkdtemp
        runner.tempfile.mkdtemp = lambda **kw: seen.append(original(**kw)) or seen[-1]
        try:
            runner.execute("fake", "alpha", self.sol, 1)
            runner.execute("fake", "delta", self.sol, 1)
        finally:
            runner.tempfile.mkdtemp = original
        self.assertEqual(len(seen), 2)
        self.assertFalse(any(Path(p).exists() for p in seen))

    def test_long_output_is_cut(self):
        self.assertEqual(len(runner.clip("x" * 5000)), 2000)
        self.assertIsNone(runner.clip(None))


class ProgressTests(Base):
    def test_fingerprint_ignores_pycache_dotfiles_and_changes_with_content(self):
        first = progress.fingerprint(self.sol)
        (self.sol / "__pycache__").mkdir()
        (self.sol / "__pycache__" / "x.pyc").write_bytes(b"1")
        (self.sol / ".hidden").write_text("1")
        (self.sol / ".git").mkdir()
        (self.sol / ".git" / "HEAD").write_text("1")
        self.assertEqual(progress.fingerprint(self.sol), first)
        (self.sol / "main.py").write_text("changed")
        self.assertNotEqual(progress.fingerprint(self.sol), first)

    def test_pass_unlocks_next_and_saves_file(self):
        out = progress.run_tests("fake", self.sol)
        self.assertEqual(out["stage"]["id"], "alpha")
        self.assertEqual(out["unlocked"], "beta")
        saved = json.loads((self.data / "progress.json").read_text())
        self.assertEqual(saved["version"] if "version" in saved else 1, 1)
        stages = saved["courses"]["fake"]["stages"]
        self.assertEqual((stages["alpha"]["status"], stages["beta"]["status"], stages["gamma"]["status"]),
                         ("passed", "current", "locked"))
        self.assertIn("passed_at", stages["alpha"])
        self.assertEqual(list(self.data.glob("*.tmp")), [])

    def test_fail_counts_attempt_only_when_code_changed(self):
        progress.run_tests("fake", self.sol)
        write_solution(self.sol, bad={"b"})
        out = progress.run_tests("fake", self.sol)
        self.assertFalse(out["results"][-1]["passed"])
        self.assertFalse(out["regression"])
        self.assertEqual(self.attempts(), 1)
        progress.run_tests("fake", self.sol)  # same code
        self.assertEqual(self.attempts(), 1)
        write_solution(self.sol, bad={"b"}, rev=1)
        progress.run_tests("fake", self.sol)
        self.assertEqual(self.attempts(), 2)

    def test_untouched_starter_is_not_an_attempt(self):
        progress.run_tests("fake", self.sol)
        write_solution(self.sol, bad={"b"})
        write_solution(self.courses / "fake" / "starter", bad={"b"})
        progress.run_tests("fake", self.sol)
        self.assertEqual(self.attempts(), 0)
        write_solution(self.sol, bad={"b"}, rev=1)
        progress.run_tests("fake", self.sol)
        self.assertEqual(self.attempts(), 1)

    def test_hint_at_7_and_solution_at_10(self):
        progress.run_tests("fake", self.sol)
        for rev in range(1, 11):
            write_solution(self.sol, bad={"b"}, rev=rev)
            out = progress.run_tests("fake", self.sol)["stage"]
            expected = (rev >= 7, rev >= 10)
            self.assertEqual((out["attempts"], out["hint_available"], out["solution_available"]), (rev, *expected))
        self.assertEqual((out["hint_after"], out["solution_after"]), (7, 10))

    def test_tester_fault_is_not_an_attempt(self):
        for name in ("alpha", "beta", "gamma"):
            progress.run_tests("fake", self.sol, name) if name == "alpha" else None
        progress.run_tests("fake", self.sol)  # beta
        progress.run_tests("fake", self.sol)  # gamma
        out = progress.run_tests("fake", self.sol)  # delta: tester raises KeyError
        self.assertTrue(out["results"][-1]["error"])
        self.assertEqual(out["stage"]["status"], "current")
        self.assertEqual(self.attempts("delta"), 0)

    def test_regression_stops_and_keeps_status(self):
        progress.run_tests("fake", self.sol)  # alpha
        progress.run_tests("fake", self.sol)  # beta
        write_solution(self.sol, bad={"a"})  # breaks alpha; gamma is current
        out = progress.run_tests("fake", self.sol)
        self.assertTrue(out["regression"])
        self.assertEqual([r["stage"] for r in out["results"]], ["alpha"])
        self.assertEqual(out["stage"]["id"], "gamma")
        self.assertEqual(self.attempts("gamma"), 0)
        state = progress.states(progress.load_course("fake"), progress.course_entry(progress.load_progress(), "fake"))
        self.assertEqual((state["alpha"]["status"], state["gamma"]["status"]), ("passed", "current"))

    def test_passed_stage_rerun_does_not_change_attempts(self):
        progress.run_tests("fake", self.sol)
        write_solution(self.sol, bad={"b"})
        progress.run_tests("fake", self.sol)
        write_solution(self.sol, rev=2)
        progress.run_tests("fake", self.sol)  # beta passes with 1 attempt
        self.assertEqual(self.attempts(), 1)
        write_solution(self.sol, bad={"b"}, rev=3)
        out = progress.run_tests("fake", self.sol, "beta")  # rerun passed stage, now failing
        self.assertTrue(out["regression"])
        self.assertEqual(out["stage"]["status"], "passed")
        self.assertEqual(self.attempts(), 1)
        self.assertEqual(out["unlocked"], None)

    def test_locked_stage_is_403(self):
        with self.assertRaises(progress.CruxError) as caught:
            progress.run_tests("fake", self.sol, "gamma")
        self.assertEqual(caught.exception.status, 403)

    def test_solution_folder_must_match_course(self):
        (self.sol / "crux.json").write_text(json.dumps({"course": "other", "run": ["python", "main.py"]}))
        with self.assertRaises(progress.CruxError):
            progress.run_tests("fake", self.sol)


class CliTests(Base):
    def setUp(self):
        super().setUp()  # make delta a normal stage so the whole course can be validated
        (self.courses / "fake" / "tests" / "t_d.py").write_text(TEST_TEMPLATE.format(cmd="a", expect="Hello"))

    def test_validate_success(self):
        self.assertTrue(crux.validate("fake"))

    def test_validate_fails_when_broken_solution_fails_elsewhere(self):
        broken = self.courses / "fake" / "broken" / "wrong-b"
        (broken / "broken.json").write_text(json.dumps({"fails_stage": "gamma", "why": "x"}))
        self.assertFalse(crux.validate("fake"))

    def test_validate_fails_when_reference_is_wrong(self):
        write_solution(self.courses / "fake" / "reference", bad={"a"})
        self.assertFalse(crux.validate("fake"))

    def test_validate_exit_codes(self):
        self.assertEqual(self.run_cli("validate", "fake").returncode, 0)
        write_solution(self.courses / "fake" / "reference", bad={"a"})
        self.assertEqual(self.run_cli("validate", "fake").returncode, 1)

    def test_init_and_test_and_status(self):
        starter = self.courses / "fake" / "starter"
        write_solution(starter)
        target = self.tmp / "learner"
        done = self.run_cli("init", "fake", str(target))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((target / "main.py").is_file())
        again = self.run_cli("init", "fake", str(target))  # not empty now
        self.assertEqual(again.returncode, 1)
        passed = self.run_cli("test")  # recorded folder, run outside it
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("PASS alpha", passed.stdout)
        self.assertIn("passed", self.run_cli("status").stdout)
        # inside the folder, with a bad solution: failing exit code
        write_solution(target, bad={"b"})
        self.assertEqual(self.run_cli("test", cwd=target).returncode, 1)  # beta is current and now fails


class ListTests(Base):
    def test_search_enroll_drop(self):
        def out(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(crux.main(list(argv)), 0)
            return buf.getvalue()
        self.assertIn(" fake ", out("list"))
        self.assertIn("No course matches", out("list", "zzzz"))
        out("enroll", "fake")
        self.assertIn("* fake", out("list", "fake"))
        out("drop", "fake")
        self.assertNotIn("* fake", out("list", "fake"))


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.httpd = server.make_server(0)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.record_solution_dir()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def call(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        hdrs = dict(headers or {})
        if body is not None:
            raw = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=raw, headers=hdrs)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        try:
            return response.status, json.loads(data)
        except ValueError:
            return response.status, data

    def test_courses_and_course(self):
        status, data = self.call("GET", "/api/courses")
        self.assertEqual(status, 200)
        self.assertEqual(data["courses"][0]["stages_total"], 4)
        self.assertEqual(data["courses"][0]["stages_passed"], 0)
        status, data = self.call("GET", "/api/courses/fake")
        self.assertEqual([s["status"] for s in data["stages"]], ["current", "locked", "locked", "locked"])
        self.assertEqual(data["solution_dir"], str(self.sol))

    def test_v1_alias_and_catalog(self):
        self.assertEqual(self.call("GET", "/api/v1/courses"), self.call("GET", "/api/courses"))
        status, data = self.call("GET", "/api/v1/courses/fake/stages/alpha")
        self.assertEqual((status, data["id"]), (200, "alpha"))
        status, data = self.call("GET", "/api/v1/catalog")
        self.assertEqual(status, 200)
        self.assertEqual((data["schema"], data["hint_after"], data["solution_after"]), (1, 7, 10))
        course = data["courses"][0]
        self.assertEqual((course["slug"], course["stages_total"], course["stages"][1]["id"]), ("fake", 4, "beta"))
        self.assertNotIn("lesson", course["stages"][0])
        self.assertEqual(self.call("POST", "/api/v1/catalog", {})[0], 405)
        self.assertEqual(self.call("GET", "/api/v1/nothing")[0], 404)

    def test_export_import_reset(self):
        status, data = self.call("GET", "/api/v1/export")
        self.assertEqual((status, data["crux_export"]), (200, 1))
        mine = {"version": 1, "courses": {"fake": {"solution_dir": None, "stages": {"alpha": {"status": "passed", "attempts": 3}}}}}
        self.assertEqual(self.call("POST", "/api/v1/import", {"progress": mine})[1], {"ok": True, "courses": 1})
        status, data = self.call("GET", "/api/v1/courses/fake")
        self.assertEqual([s["status"] for s in data["stages"]][:2], ["passed", "current"])
        for bad in ({"version": 2, "courses": {}}, {"version": 1, "courses": {"../x": {}}},
                    {"version": 1, "courses": {"fake": {"stages": {"alpha": {"attempts": -1}}}}},
                    {"version": 1, "courses": {"fake": {"stages": {"alpha": {"status": "hacked"}}}}}, "nope"):
            self.assertEqual(self.call("POST", "/api/v1/import", {"progress": bad})[0], 400, bad)
        self.assertEqual(self.call("POST", "/api/v1/reset", {})[0], 400)
        self.assertEqual(self.call("POST", "/api/v1/reset", {"confirm": "reset"})[1], {"ok": True})
        status, data = self.call("GET", "/api/v1/courses/fake")
        self.assertEqual(data["stages"][0]["status"], "current")
        self.assertEqual(self.call("GET", "/api/v1/reset")[0], 405)

    def test_stats_and_streaks(self):
        self.assertEqual(progress.streaks(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-09"], "2026-01-10"), (1, 3))
        self.assertEqual(progress.streaks(["2026-01-01", "2026-01-02"], "2026-01-04"), (0, 2))
        self.assertEqual(progress.streaks([], "2026-01-04"), (0, 0))
        mine = {"version": 1, "courses": {"fake": {"enrolled": True, "stages": {"alpha": {"status": "passed", "passed_at": "2026-01-05T12:00:00Z"}}}}}
        self.call("POST", "/api/v1/import", {"progress": mine})
        status, data = self.call("GET", "/api/v1/stats")
        self.assertEqual((status, data["best_streak"], len(data["passed"])), (200, 1, 1))
        self.assertTrue(data["milestones"][0]["earned"])
        self.assertEqual(self.call("POST", "/api/v1/import", {"progress": {"version": 1, "courses": {}, "activity": ["soon"]}})[0], 400)

    def test_enroll(self):
        self.call("POST", "/api/v1/reset", {"confirm": "reset"})
        enrolled = lambda: self.call("GET", "/api/v1/courses")[1]["courses"][0]["enrolled"]
        self.assertFalse(enrolled())
        self.assertEqual(self.call("POST", "/api/v1/courses/fake/enroll", {"enrolled": True}), (200, {"enrolled": True}))
        self.assertTrue(enrolled())
        old = {"version": 1, "courses": {"fake": {"stages": {"alpha": {"status": "passed", "attempts": 1}}}}}
        self.call("POST", "/api/v1/import", {"progress": old})
        self.assertTrue(enrolled())  # a file from before the tick: passed work counts
        self.call("POST", "/api/v1/courses/fake/enroll", {"enrolled": False})
        self.assertFalse(enrolled())  # the tick wins, and the passed stage is kept
        self.assertEqual(self.call("GET", "/api/v1/courses/fake")[1]["stages"][0]["status"], "passed")
        self.assertEqual(self.call("POST", "/api/v1/courses/fake/enroll", {"enrolled": "yes"})[0], 400)
        self.assertEqual(self.call("POST", "/api/v1/courses/none/enroll", {"enrolled": True})[0], 404)

    def test_stage_detail_and_locked(self):
        status, data = self.call("GET", "/api/courses/fake/stages/alpha")
        self.assertEqual(status, 200)
        self.assertIsNone(data["lesson"])
        self.assertEqual((data["hint_after"], data["solution_after"], data["hint_available"]), (7, 10, False))
        self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta")[0], 403)
        self.assertEqual(self.call("GET", "/api/courses/fake/stages/nope")[0], 404)
        self.assertEqual(self.call("GET", "/api/courses/nope")[0], 404)

    def test_test_flow_hint_and_solution(self):
        status, data = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"})
        self.assertEqual(status, 200)
        self.assertEqual((data["unlocked"], data["regression"]), ("beta", False))
        _, data = self.call("GET", "/api/courses/fake/stages/beta")
        self.assertEqual(data["lesson"], "## Lesson B\n")
        self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta/hint")[0], 403)
        self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta/solution")[0], 403)
        for rev in range(1, 11):
            write_solution(self.sol, bad={"b"}, rev=rev)
            status, data = self.call("POST", "/api/courses/fake/test", {})  # no stage = current
            self.assertEqual(status, 200)
            if rev == 6:
                self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta/hint")[0], 403)
            if rev == 7:
                self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta/hint"), (200, {"hint": "Try harder."}))
            if rev == 9:
                self.assertEqual(self.call("GET", "/api/courses/fake/stages/beta/solution")[0], 403)
        status, data = self.call("GET", "/api/courses/fake/stages/beta/solution")
        self.assertEqual(status, 200)
        self.assertEqual(data["files"][0]["name"], "main.py")
        self.assertIn("rev 0", data["files"][0]["content"])  # reference, not the learner's rev 10

    def test_post_locked_stage_is_403_and_passed_rerun_keeps_attempts(self):
        self.assertEqual(self.call("POST", "/api/courses/fake/test", {"stage": "gamma"})[0], 403)
        self.call("POST", "/api/courses/fake/test", {"stage": "alpha"})
        status, data = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"})
        self.assertEqual(status, 200)
        self.assertTrue(data["results"][0]["passed"])
        self.assertEqual(data["stage"]["attempts"], 0)
        self.assertIsNone(data["unlocked"])

    def test_test_without_solution_dir(self):
        data = progress.load_progress()
        progress.course_entry(data, "fake")["solution_dir"] = None
        progress.save_progress(data)
        self.assertEqual(self.call("POST", "/api/courses/fake/test", {})[0], 400)

    def test_bad_host_rejected(self):
        for host in ("evil.example", f"evil.example:{self.port}", "127.0.0.1", f"127.0.0.1:{self.port + 1}"):
            self.assertEqual(self.call("GET", "/api/courses", headers={"Host": host})[0], 403, host)
        self.assertEqual(self.call("GET", "/api/courses", headers={"Host": f"localhost:{self.port}"})[0], 200)

    def test_post_origin_and_content_type(self):
        good = {"Content-Type": "application/json"}
        status, _ = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"}, {"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        status, _ = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"}, {"Origin": "null"})
        self.assertEqual(status, 403)
        status, _ = self.call("POST", "/api/courses/fake/test", raw=b'{"stage": "alpha"}',
                              headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _ = self.call("POST", "/api/courses/fake/test", raw=b'{"stage": "alpha"}')
        self.assertEqual(status, 415)
        status, _ = self.call("POST", "/api/courses/fake/test", raw=b"{not json", headers=good)
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/courses/fake/test", raw=b"[]", headers=good)
        self.assertEqual(status, 400)
        ok = {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json; charset=utf-8"}
        self.assertEqual(self.call("POST", "/api/courses/fake/test", {"stage": "alpha"}, ok)[0], 200)
        self.assertEqual(progress.load_progress()["courses"]["fake"]["stages"]["alpha"]["status"], "passed")

    def test_website_origin_is_allowed_and_others_are_not(self):
        site = "https://crux.curiousvolt.com"
        # preflight from the website: allowed, with the private-network header Chrome asks for
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("OPTIONS", "/api/v1/ping", headers={"Origin": site, "Access-Control-Request-Method": "POST",
                                                          "Access-Control-Request-Private-Network": "true"})
        response = conn.getresponse(); response.read(); conn.close()
        self.assertEqual(response.status, 204)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), site)
        self.assertEqual(response.getheader("Access-Control-Allow-Private-Network"), "true")
        # a simple read from the website carries the allow header
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/api/v1/ping", headers={"Origin": site})
        response = conn.getresponse(); body = json.loads(response.read()); conn.close()
        self.assertEqual(response.status, 200); self.assertTrue(body["crux"])
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), site)
        # a post from the website is accepted (it would be 403 from any other site)
        status, _ = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"}, {"Origin": site})
        self.assertEqual(status, 200)
        # another site gets no allow header and cannot preflight or post
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("OPTIONS", "/api/v1/ping", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        response = conn.getresponse(); response.read(); conn.close()
        self.assertEqual(response.status, 403)
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/api/v1/ping", headers={"Origin": "https://evil.example"})
        response = conn.getresponse(); response.read(); conn.close()
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        status, _ = self.call("POST", "/api/courses/fake/test", {"stage": "alpha"}, {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_body_too_large(self):
        status, _ = self.call("POST", "/api/courses/fake/test", raw=b" " * (server.MAX_BODY + 1),
                              headers={"Content-Type": "application/json"})
        self.assertEqual(status, 413)

    def test_no_cors_headers_and_wrong_methods(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("GET", "/api/courses", headers={"Origin": "http://evil.example"})
        response = conn.getresponse()
        response.read()
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        self.assertEqual(self.call("POST", "/api/courses", {})[0], 405)
        self.assertEqual(self.call("DELETE", "/api/courses/fake")[0], 405)
        self.assertEqual(self.call("GET", "/api/courses/fake/test")[0], 405)
        self.assertEqual(self.call("GET", "/api/other")[0], 404)

    def test_static_files(self):
        status, data = self.call("GET", "/")
        self.assertEqual((status, data), (200, b"<h1>hi</h1>"))
        self.assertEqual(self.call("GET", "/missing.js")[0], 404)

    def test_traversal_is_refused(self):
        for path in ("/../secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret.txt", "/%2e%2e%2fsecret.txt",
                     "/..\\secret.txt", "/%5c..%5csecret.txt", "/ui/../secret.txt", "//secret.txt",
                     "/.hidden", "/index.html::$DATA", "/api/courses/../fake", "/api/courses/%2e%2e",
                     "/api/courses/fake/stages/..", "/api/courses/fake/stages/..%2f..%2fcourse.json",
                     "/api/courses/fake/stages/%2e%2e%2f/hint"):
            status, data = self.call("GET", path)
            self.assertIn(status, (400, 404), path)
            self.assertNotIn(b"secret", data if isinstance(data, bytes) else json.dumps(data).encode(), path)

    def test_concurrent_tests_do_not_corrupt_progress(self):
        statuses = []

        def post():
            statuses.append(self.call("POST", "/api/courses/fake/test", {"stage": "alpha"})[0])

        threads = [threading.Thread(target=post) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(statuses, [200] * 4)
        stages = progress.load_progress()["courses"]["fake"]["stages"]
        self.assertEqual((stages["alpha"]["status"], stages["alpha"]["attempts"]), ("passed", 0))


class FakeProvider:
    """A tiny local stand-in for a model provider. Records every request body and streams a fixed answer."""

    def __init__(self):
        outer = self
        self.requests = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if body.get("model") == "slow":
                    time.sleep(2)
                if body.get("model") == "missing":
                    self.send_response(404); self.send_header("Content-Type", "application/json"); self.end_headers()
                    self.wfile.write(b'{"error": {"message": "no such model"}}'); return
                if self.headers.get("Authorization") == "Bearer leak-me-123":
                    self.send_response(400); self.send_header("Content-Type", "application/json"); self.end_headers()
                    self.wfile.write(b'{"error": {"message": "invalid token leak-me-123"}}'); return
                if self.headers.get("Authorization") == "Bearer bad":
                    self.send_response(401); self.send_header("Content-Type", "application/json"); self.end_headers()
                    self.wfile.write(b'{"error": {"message": "bad key"}}'); return
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
                if self.path.endswith("/chat/completions"):
                    chunks = [{"choices": [{"delta": {"content": t}}]} for t in ("Hello", " world")]
                elif self.path.endswith("/v1/messages"):
                    chunks = [{"type": "message_start"}] + [{"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}} for t in ("Hello", " world")]
                else:
                    chunks = [{"candidates": [{"content": {"parts": [{"text": t}]}}]} for t in ("Hello", " world")]
                for c in chunks:
                    self.wfile.write(b"data: " + json.dumps(c).encode() + b"\n\n")
                if self.path.endswith("/chat/completions"):
                    self.wfile.write(b"data: [DONE]\n\n")

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown(); self.httpd.server_close()

    def system(self):
        body = self.requests[-1]["body"]
        return body["messages"][0]["content"] if "messages" in body and body["messages"][0]["role"] == "system" else body.get("system", "")


class CruxieTests(Base):
    def setUp(self):
        super().setUp()
        self.httpd = server.make_server(0)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.record_solution_dir()
        self.fake = FakeProvider()

    def tearDown(self):
        self.fake.close(); self.httpd.shutdown(); self.httpd.server_close()
        super().tearDown()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        if (response.getheader("Content-Type") or "").startswith("text/event-stream"):
            return response.status, [json.loads(l[6:]) for l in data.decode().split("\n\n") if l.startswith("data: ")]
        return response.status, json.loads(data)

    def setup_model(self, provider="compatible", key=None, **extra):
        body = {"provider": provider, "model": "m", "base_url": self.fake.url + ("/v1" if provider == "compatible" else ""), **extra}
        if key:
            body["api_key"] = key
        self.assertEqual(self.call("POST", "/api/v1/cruxie/config", body)[0], 200)

    def chat(self, stage="beta", mode="coach", text="Why?", **extra):
        return self.call("POST", "/api/v1/cruxie/chat", {"mode": mode, "course": "fake", "stage": stage,
                                                         "messages": [{"role": "user", "content": text}], **extra})

    def pass_alpha(self):
        self.call("POST", "/api/v1/courses/fake/test", {"stage": "alpha"})

    def fail_beta(self, times):
        """Fail stage beta `times` more times, each with changed code so every run counts as a try."""
        for _ in range(times):
            self._rev = getattr(self, "_rev", 0) + 1
            write_solution(self.sol, bad={"b"}, rev=self._rev)
            self.call("POST", "/api/v1/courses/fake/test", {})

    def test_config_never_returns_the_key(self):
        _, cfg = self.call("GET", "/api/v1/cruxie/config")
        self.assertFalse(cfg["configured"])
        self.assertEqual({p["id"] for p in cfg["providers"]}, {"anthropic", "openai", "gemini", "compatible"})
        status, cfg = self.call("POST", "/api/v1/cruxie/config", {"provider": "openai", "model": "m", "api_key": "sk-SECRET-1"})
        self.assertEqual((status, cfg["configured"], cfg["key_saved"]), (200, True, True))
        self.assertNotIn("SECRET", json.dumps(cfg))
        self.assertNotIn("SECRET", json.dumps(self.call("GET", "/api/v1/cruxie/config")[1]))
        self.call("POST", "/api/v1/cruxie/config", {"provider": "openai", "model": "m2", "api_key": "  "})  # blank = keep
        self.assertEqual(cruxie.load_config()["api_key"], "sk-SECRET-1")
        if os.name != "nt":
            self.assertEqual(oct(cruxie.config_path().stat().st_mode & 0o777), "0o600")
        for bad in ({"provider": "nope"}, {"provider": "openai", "model": 5}, {"provider": "openai", "sees": {"code": "yes"}}, {"provider": "openai", "sees": {"x": True}}):
            self.assertEqual(self.call("POST", "/api/v1/cruxie/config", bad)[0], 400, bad)
        self.assertFalse(self.call("POST", "/api/v1/cruxie/config", {"clear": True})[1]["key_saved"])
        self.assertFalse(cruxie.config_path().exists())

    def test_chat_needs_setup_and_valid_input(self):
        self.assertEqual(self.chat()[0], 400)
        self.setup_model()
        self.pass_alpha()
        self.assertEqual(self.call("POST", "/api/v1/cruxie/chat", {"mode": "x", "messages": [{"role": "user", "content": "hi"}]})[0], 400)
        self.assertEqual(self.call("POST", "/api/v1/cruxie/chat", {"mode": "guide", "messages": []})[0], 400)
        self.assertEqual(self.call("POST", "/api/v1/cruxie/chat", {"mode": "guide", "messages": [{"role": "assistant", "content": "hi"}]})[0], 400)
        self.assertEqual(self.chat(stage="gamma")[0], 403)  # locked stage
        self.assertEqual(self.call("GET", "/api/v1/cruxie/chat")[0], 405)
        self.assertEqual(self.call("GET", "/api/v1/cruxie/nothing")[0], 404)

    def test_streams_from_every_provider_shape(self):
        self.pass_alpha()
        for provider, key in (("compatible", None), ("openai", "k"), ("anthropic", "k"), ("gemini", "k")):
            with self.subTest(provider):
                if provider == "openai":
                    self.call("POST", "/api/v1/cruxie/config", {"provider": "openai", "model": "m", "api_key": "k", "base_url": self.fake.url + "/v1"})
                else:
                    self.setup_model(provider, key)
                status, events = self.chat()
                self.assertEqual(status, 200)
                self.assertEqual(events[0]["type"], "context")
                self.assertEqual("".join(e["text"] for e in events if e["type"] == "delta"), "Hello world")
                self.assertEqual(events[-1], {"type": "done"})
        paths = [r["path"] for r in self.fake.requests]
        self.assertTrue(any(p.endswith("/v1/messages") for p in paths) and any(":streamGenerateContent" in p for p in paths))
        anth = next(r for r in self.fake.requests if r["path"].endswith("/v1/messages"))
        self.assertEqual({k.lower(): v for k, v in anth["headers"].items()}["x-api-key"], "k")
        self.assertTrue(anth["body"]["stream"])

    def test_hint_ladder_is_enforced_in_the_prompt(self):
        self.setup_model()
        self.pass_alpha()
        _, events = self.chat()
        system = self.fake.system()
        self.assertIn("Lesson B", system)
        self.assertNotIn("Try harder.", system)
        self.assertNotIn("rev 0", system)
        self.assertEqual([i["kind"] for i in events[0]["items"]], ["progress", "lesson"])
        self.fail_beta(6); self.chat()
        self.assertNotIn("Try harder.", self.fake.system())
        self.fail_beta(1); _, events = self.chat()  # the 7th try
        self.assertIn("Try harder.", self.fake.system())
        self.assertNotIn("rev 0", self.fake.system())
        self.assertIn("hint is unlocked", [i["text"] for i in events[0]["items"]])
        self.fail_beta(3); _, events = self.chat()  # the 10th try
        self.assertIn("rev 0", self.fake.system())
        self.assertIn("solution is unlocked", [i["text"] for i in events[0]["items"]])

    def test_what_cruxie_sees_follows_the_toggles(self):
        self.setup_model()
        self.pass_alpha(); self.fail_beta(1)
        self.chat(notes="MY-NOTE-TEXT")
        self.assertNotIn("MY-NOTE-TEXT", self.fake.system())  # notes are off by default
        self.assertNotIn("# rev 1", self.fake.system())  # code is off by default
        self.assertIn("Latest test result", self.fake.system())
        self.setup_model(sees={"lesson": False, "tests": False, "code": True, "notes": True})
        self.chat(notes="MY-NOTE-TEXT")
        system = self.fake.system()
        self.assertNotIn("Lesson B", system); self.assertNotIn("Latest test result", system)
        self.assertIn("MY-NOTE-TEXT", system); self.assertIn("# rev 1", system)

    def test_guide_mode_has_no_lesson_and_sees_the_goal(self):
        self.setup_model()
        self.pass_alpha()
        self.assertEqual(self.call("POST", "/api/v1/cruxie/goal", {"text": "finish fake by Jan 31"})[1]["goal"]["text"], "finish fake by Jan 31")
        self.assertEqual(self.call("GET", "/api/v1/cruxie/goal")[1]["goal"]["text"], "finish fake by Jan 31")
        _, events = self.call("POST", "/api/v1/cruxie/chat", {"mode": "guide", "messages": [{"role": "user", "content": "what next?"}]})
        system = self.fake.system()
        self.assertIn("finish fake by Jan 31", system); self.assertIn("fake:", system); self.assertNotIn("Lesson B", system)
        self.assertEqual(self.call("POST", "/api/v1/cruxie/goal", {"text": ""})[1], {"goal": None})
        self.assertEqual(self.call("POST", "/api/v1/cruxie/goal", {"text": "x" * 400})[0], 400)

    def check(self, **body):
        status, result = self.call("POST", "/api/v1/cruxie/test", body)
        self.assertEqual(status, 200)
        return result

    def test_connection_success_uses_the_form_values_and_saves_nothing(self):
        result = self.check(provider="compatible", model="m", base_url=self.fake.url + "/v1")
        self.assertTrue(result["ok"], result)
        self.assertRegex(result["message"], r"^Works: m answered in [0-9.]+ s\.$")
        self.assertEqual(self.fake.requests[-1]["body"]["max_tokens"], 16)
        self.assertFalse(cruxie.config_path().exists())

    def test_connection_reports_wrong_key_unknown_model_and_unreachable(self):
        bad_key = self.check(provider="compatible", model="m", base_url=self.fake.url + "/v1", api_key="bad")
        self.assertEqual((bad_key["ok"], bad_key["kind"]), (False, "key"))
        missing = self.check(provider="compatible", model="missing", base_url=self.fake.url + "/v1")
        self.assertEqual((missing["ok"], missing["kind"]), (False, "model"))
        unreachable = self.check(provider="compatible", model="m", base_url="http://127.0.0.1:1/v1")
        self.assertEqual((unreachable["ok"], unreachable["kind"]), (False, "unreachable"))

    def test_connection_times_out(self):
        old = cruxie.TEST_TIMEOUT
        cruxie.TEST_TIMEOUT = 0.5
        try:
            slow = self.check(provider="compatible", model="slow", base_url=self.fake.url + "/v1")
        finally:
            cruxie.TEST_TIMEOUT = old
        self.assertEqual((slow["ok"], slow["kind"]), (False, "timeout"))

    def test_connection_never_echoes_the_key(self):
        leaked = self.check(provider="compatible", model="m", base_url=self.fake.url + "/v1", api_key="leak-me-123")
        self.assertFalse(leaked["ok"])
        self.assertNotIn("leak-me-123", json.dumps(leaked))
        self.assertIn("[key]", leaked["message"])

    def test_saved_key_only_goes_to_the_place_it_was_saved_for(self):
        self.setup_model(key="sk-SAVED-42")
        same = self.check(provider="compatible", model="m", base_url=self.fake.url + "/v1")
        self.assertTrue(same["ok"], same)
        self.assertEqual(self.fake.requests[-1]["headers"].get("Authorization"), "Bearer sk-SAVED-42")
        before = len(self.fake.requests)
        other_address = self.check(provider="compatible", model="m", base_url=self.fake.url + "/other/v1")
        other_provider = self.check(provider="openai", model="m", base_url=self.fake.url + "/v1")
        self.assertEqual(other_provider["kind"], "key")
        self.assertIn("message", other_address)
        sent = [r["headers"].get("Authorization") for r in self.fake.requests[before:]]
        self.assertFalse(any(a and "sk-SAVED-42" in a for a in sent), sent)

    def test_provider_errors_become_readable_events(self):
        self.setup_model(key="bad")
        self.pass_alpha()
        status, events = self.chat()
        self.assertEqual(status, 200)
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("rejected the API key", events[-1]["message"])
        self.call("POST", "/api/v1/cruxie/config", {"provider": "compatible", "base_url": "http://127.0.0.1:1/v1"})
        self.assertIn("Could not reach", self.chat()[1][-1]["message"])



class OpenFolderTests(unittest.TestCase):
    """Opening the code folder and VS Code, per system. Every launcher is mocked; the files are real temp files."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "my code")
        os.makedirs(self.folder)
        from unittest import mock
        self.mock = mock
        self.patches = [
            mock.patch.object(server.progress, "load_progress", return_value={}),
            mock.patch.object(server.progress, "course_entry", return_value={"solution_dir": self.folder}),
            mock.patch.object(server.progress, "load_course", return_value={}),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def proc(self, code=0, wait_error=None, stderr=b""):
        """A fake Popen: exits with `code` (or times out), and writes `stderr` to the stderr file it is given."""
        outer = self
        def popen(argv, **kw):
            outer.argv = argv
            outer.kw = kw
            if stderr:
                kw["stderr"].write(stderr)
            fake = self.mock.MagicMock()
            if wait_error:
                fake.wait.side_effect = wait_error
            else:
                fake.wait.return_value = code
            return fake
        return self.mock.patch.object(subprocess, "Popen", side_effect=popen)

    def open(self, how, system, **extra):
        with self.mock.patch.object(server, "platform_name", return_value=system):
            return server.api_open("fake", {"with": how}), extra

    def test_linux_folder_uses_xdg_open_and_reports_what_ran(self):
        with self.proc(0):
            result, _ = self.open("folder", "linux")
        self.assertEqual(self.argv, ["xdg-open", self.folder])
        self.assertEqual((result["ok"], result["system"]), (True, "linux"))
        self.assertIn(self.folder, result["message"])

    def test_missing_program_is_an_error_with_the_folder(self):
        with self.proc(wait_error=None) as popen:
            popen.side_effect = FileNotFoundError(2, "No such file or directory")
            with self.assertRaises(progress.CruxError) as caught:
                self.open("folder", "linux")
        self.assertIn("Could not run xdg-open", str(caught.exception))
        self.assertIn(self.folder, str(caught.exception))

    def test_nonzero_exit_shows_the_first_line_of_stderr(self):
        with self.proc(3, stderr=b"first problem\nsecond line\n"):
            with self.assertRaises(progress.CruxError) as caught:
                self.open("folder", "linux")
        self.assertIn("first problem", str(caught.exception))
        self.assertNotIn("second line", str(caught.exception))
        self.assertIn(self.folder, str(caught.exception))

    def test_still_running_after_the_wait_counts_as_opened(self):
        with self.proc(wait_error=subprocess.TimeoutExpired("xdg-open", 4)):
            result, _ = self.open("folder", "linux")
        self.assertTrue(result["ok"])

    def test_windows_folder_uses_startfile(self):
        with self.mock.patch.object(server.os, "startfile", create=True) as startfile:
            result, _ = self.open("folder", "windows")
        startfile.assert_called_once_with(self.folder)
        self.assertIn("Asked Windows to open", result["message"])
        self.assertIn("taskbar", result["message"])

    def test_windows_startfile_failure_falls_back_to_explorer_and_ignores_its_code_1(self):
        with self.mock.patch.object(server.os, "startfile", create=True, side_effect=OSError("no")), self.proc(1):
            result, _ = self.open("folder", "windows")
        self.assertEqual(self.argv, ["explorer", self.folder])
        self.assertTrue(result["ok"])

    def test_windows_vscode_found_in_localappdata(self):
        code = os.path.join(self.tmp, "Programs", "Microsoft VS Code", "bin")
        os.makedirs(code)
        Path(code, "code.cmd").write_text("@echo off\n")
        with self.mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp}), self.mock.patch.object(shutil, "which", return_value=None):
            found = server.vscode_path("windows")
            self.assertEqual(found, os.path.join(code, "code.cmd"))
            with self.proc(0):
                result, _ = self.open("code", "windows")
        self.assertIn('cmd /s /c ""' + found + '" "' + self.folder + '""', self.argv)
        self.assertIn("Asked VS Code to open", result["message"])

    def make_vscode(self, exe=True, cmd=True):
        """A fake VS Code install: bin\\code.cmd and, optionally, Code.exe in the install folder."""
        base = os.path.join(self.tmp, "Programs", "Microsoft VS Code")
        os.makedirs(os.path.join(base, "bin"))
        if cmd:
            Path(base, "bin", "code.cmd").write_text("@echo off\n")
        if exe:
            Path(base, "Code.exe").write_text("")
        return base

    def test_windows_folder_is_normalised_before_startfile(self):
        with self.mock.patch.object(server.os, "startfile", create=True) as startfile:
            self.open("folder", "windows")
        startfile.assert_called_once_with(os.path.normpath(self.folder))

    def test_windows_startfile_fallback_and_explorer_missing_is_an_error(self):
        with self.mock.patch.object(server.os, "startfile", create=True, side_effect=OSError("no")), self.proc(wait_error=None) as popen:
            popen.side_effect = FileNotFoundError(2, "missing")
            with self.assertRaises(progress.CruxError) as caught:
                self.open("folder", "windows")
        self.assertIn("Could not run explorer", str(caught.exception))
        self.assertIn(os.path.normpath(self.folder), str(caught.exception))

    def test_windows_code_starts_code_exe_directly_without_electron_variable(self):
        base = self.make_vscode(exe=True, cmd=True)
        with self.mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp, "ELECTRON_RUN_AS_NODE": "1"}), self.mock.patch.object(shutil, "which", return_value=None), self.proc(0):
            result, _ = self.open("code", "windows")
        self.assertEqual(self.argv, [os.path.join(base, "Code.exe"), os.path.normpath(self.folder)])
        self.assertNotIn("ELECTRON_RUN_AS_NODE", self.kw["env"])
        self.assertIn("Asked VS Code to open", result["message"])

    def test_windows_code_falls_back_to_cmd_with_no_window(self):
        base = self.make_vscode(exe=False, cmd=True)
        with self.mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp}), self.mock.patch.object(shutil, "which", return_value=None), self.proc(0):
            self.open("code", "windows")
        self.assertEqual(self.argv, f'cmd /s /c ""{os.path.join(base, "bin", "code.cmd")}" "{os.path.normpath(self.folder)}""')
        self.assertEqual(self.kw["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_windows_log_line_has_the_exact_command_and_the_error(self):
        import contextlib
        out = io.StringIO()
        with self.mock.patch.object(server.os, "startfile", create=True, side_effect=OSError("no")), self.proc(2, stderr=b"explorer broke\n"), contextlib.redirect_stdout(out):
            with self.assertRaises(progress.CruxError):
                self.open("folder", "windows")
        line = [l for l in out.getvalue().splitlines() if l.startswith("open folder")][0]
        self.assertIn("system=windows", line)
        self.assertIn("command=explorer " + os.path.normpath(self.folder), line)
        self.assertIn("failed: explorer broke", line)

    def test_vscode_on_path_wins_over_install_folders(self):
        with self.mock.patch.object(shutil, "which", return_value="/usr/local/bin/code"):
            self.assertEqual(server.vscode_path("linux"), "/usr/local/bin/code")

    def test_vscode_missing_everywhere_is_a_clear_error(self):
        with self.mock.patch.object(shutil, "which", return_value=None), self.mock.patch.object(server, "vscode_candidates", return_value=[]):
            self.assertIsNone(server.vscode_path("linux"))
            with self.assertRaises(progress.CruxError) as caught:
                self.open("code", "linux")
        self.assertIn("VS Code was not found", str(caught.exception))

    def test_macos_without_code_uses_open_dash_a(self):
        plan, message = server.open_plan("code", self.folder, "macos", None)
        self.assertEqual(plan, ["open", "-a", "Visual Studio Code", self.folder])
        plan, message = server.open_plan("folder", self.folder, "macos")
        self.assertEqual(plan, ["open", self.folder])

    def test_macos_app_bundle_code_is_used_when_present(self):
        bundle = os.path.join(self.tmp, "code")
        Path(bundle).write_text("#!/bin/sh\n")
        with self.mock.patch.object(shutil, "which", return_value=None), self.mock.patch.object(server, "vscode_candidates", return_value=[Path(bundle)]):
            self.assertEqual(server.vscode_path("macos"), bundle)

    def test_wsl_folder_uses_explorer_with_a_windows_path(self):
        with self.mock.patch.object(server, "win_path", return_value="C:\\Users\\me\\my code"), self.proc(1):
            result, _ = self.open("folder", "wsl")
        self.assertEqual(self.argv, ["explorer.exe", "C:\\Users\\me\\my code"])
        self.assertEqual((result["ok"], result["system"]), (True, "wsl"))

    def test_each_request_prints_one_line_with_system_command_and_result(self):
        import contextlib
        out = io.StringIO()
        with self.proc(0), contextlib.redirect_stdout(out):
            self.open("folder", "linux")
        lines = [l for l in out.getvalue().splitlines() if l.startswith("open folder")]
        self.assertEqual(len(lines), 1)
        self.assertIn("system=linux", lines[0])
        self.assertIn("command=xdg-open", lines[0])
        self.assertIn("result=ok", lines[0])


class BuildlogReviewTests(Base):
    STAGES = ("alpha", "beta", "gamma", "delta")

    def finish(self, attempts=None, days_ago=0):
        """Mark every stage of the fake course passed, one minute apart, ending `days_ago` days back."""
        from datetime import datetime, timedelta, timezone
        end = datetime.now(timezone.utc) - timedelta(days=days_ago)
        data = progress.load_progress()
        entry = progress.course_entry(data, "fake")
        for i, sid in enumerate(self.STAGES):
            when = (end - timedelta(minutes=len(self.STAGES) - i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            entry["stages"][sid] = {"status": "passed", "passed_at": when, "attempts": (attempts or {}).get(sid, 0)}
        progress.save_progress(data)

    def test_log_needs_a_finished_course(self):
        with self.assertRaises(progress.CruxError) as ctx:
            buildlog.course_log("fake")
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("0 of 4", str(ctx.exception))

    def test_badge_is_deterministic_and_verifies(self):
        self.finish({"beta": 9})
        log = buildlog.course_log("fake")
        self.assertEqual(buildlog.badge_svg(log), buildlog.badge_svg(buildlog.course_log("fake")))
        self.assertEqual(len(buildlog.grid(log["hash"])), buildlog.GRID ** 2)
        self.assertTrue(set(buildlog.grid(log["hash"])) <= set("0123"))
        self.assertEqual(buildlog.grid(log["hash"]), buildlog.grid(log["hash"]))
        self.assertNotEqual(buildlog.grid(log["hash"]), buildlog.grid("0" * 64))
        out = self.tmp / "b.svg"
        buildlog.write_badge("fake", out)
        ok, lines = buildlog.verify_file(out)
        self.assertTrue(ok, lines)
        self.assertTrue(any("all 4 stages" in l for l in lines))
        (self.tmp / "b.json").write_text(json.dumps(log))
        self.assertTrue(buildlog.verify_file(self.tmp / "b.json")[0])  # a plain log verifies too

    def test_verify_catches_tampering(self):
        self.finish({"beta": 9})
        out = self.tmp / "b.svg"
        buildlog.write_badge("fake", out)
        good = out.read_text(encoding="utf-8")

        def bad(text, why):
            out.write_text(text, encoding="utf-8")
            ok, lines = buildlog.verify_file(out)
            self.assertFalse(ok, why)
            return " ".join(lines)

        self.assertIn("edited after", bad(good.replace("&quot;attempts&quot;", "&quot;attempts&quot;") if False else good.replace('"attempts":9', '"attempts":0'), "fewer tries"))
        grid = buildlog.grid(buildlog.course_log("fake")["hash"])
        self.assertIn("dots do not match", bad(good.replace(f'data-grid="{grid}"', f'data-grid="{"3" * len(grid)}"'), "new picture"))
        self.assertIn("Not a valid", bad("hello", "garbage"))
        self.assertIn("Not a valid", bad("<svg xmlns='http://www.w3.org/2000/svg'></svg>", "no log"))
        # a rewritten log with a correct hash still fails against the course's real stage list
        log = buildlog.course_log("fake")
        payload = {**log["payload"], "stages": log["payload"]["stages"][:3]}
        out.write_text(json.dumps({"payload": payload, "hash": buildlog.digest(payload)}))
        ok, lines = buildlog.verify_file(out)
        self.assertFalse(ok); self.assertIn("do not match the course", " ".join(lines))
        # out-of-order timestamps
        stages = [dict(s) for s in log["payload"]["stages"]]
        stages[0]["passed_at"], stages[3]["passed_at"] = stages[3]["passed_at"], stages[0]["passed_at"]
        payload = {**log["payload"], "stages": stages}
        out.write_text(json.dumps({"payload": payload, "hash": buildlog.digest(payload)}))
        self.assertIn("out of order", " ".join(buildlog.verify_file(out)[1]))
        self.assertFalse(buildlog.verify_file(self.tmp / "missing.svg")[0])

    def test_cli_badge_and_verify(self):
        self.finish()
        out = self.tmp / "my.svg"
        done = self.run_cli("badge", "fake", "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.run_cli("verify", str(out)).returncode, 0)
        out.write_text(out.read_text(encoding="utf-8").replace("fake", "fakx", 1), encoding="utf-8")
        failed = self.run_cli("verify", str(out))
        self.assertEqual(failed.returncode, 1)
        self.assertIn("NOT VERIFIED", failed.stdout)
        data = progress.load_progress(); progress.course_entry(data, "fake")["stages"]["delta"]["status"] = "current"; progress.save_progress(data)
        self.assertEqual(self.run_cli("badge", "fake", "--out", str(self.tmp / "x.svg")).returncode, 1)

    def test_review_queue(self):
        from datetime import datetime, timedelta, timezone
        self.finish({"alpha": 2, "beta": 8, "gamma": 12}, days_ago=8)
        q = review.queue()
        self.assertEqual([i["stage"] for i in q["due"]], ["beta", "gamma"])  # tries >= 7 only
        self.assertEqual(q["upcoming"], [])
        self.assertEqual(review.queue(datetime.now(timezone.utc) - timedelta(days=3))["due"], [])
        after = review.mark_done("fake", "beta")
        self.assertEqual([i["stage"] for i in after["due"]], ["gamma"])
        self.assertEqual(review.queue()["due"][0]["stage"], "gamma")  # beta stays done
        with self.assertRaises(progress.CruxError):
            review.mark_done("fake", "alpha")  # not enough tries
        self.finish({"beta": 8, "gamma": 12}, days_ago=1)  # passed yesterday: gamma is not due yet; beta was done already
        q = review.queue()
        self.assertEqual(([i["stage"] for i in q["due"]], [i["stage"] for i in q["upcoming"]]), ([], ["gamma"]))
        data = progress.load_progress(); progress.course_entry(data, "fake")["stages"]["gamma"]["status"] = "current"; progress.save_progress(data)
        q = review.queue()
        self.assertEqual(q["due"] + q["upcoming"], [])  # a stage that is no longer passed leaves the queue

    def test_api(self):
        httpd = server.make_server(0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close()))

        def call(method, path, body=None):
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=30)
            conn.request(method, path, body=json.dumps(body).encode() if body is not None else None,
                         headers={"Content-Type": "application/json"} if body is not None else {})
            r = conn.getresponse(); data = json.loads(r.read()); conn.close()
            return r.status, data

        self.assertEqual(call("GET", "/api/v1/buildlog/fake")[0], 409)
        self.finish({"beta": 8}, days_ago=8)
        status, data = call("GET", "/api/v1/buildlog/fake")
        self.assertEqual(status, 200)
        self.assertTrue(data["svg"].startswith("<svg") and len(data["hash"]) == 64)
        status, q = call("GET", "/api/v1/review")
        self.assertEqual((status, [i["stage"] for i in q["due"]]), (200, ["beta"]))
        self.assertEqual(call("POST", "/api/v1/review", {"course": "fake", "stage": "alpha"})[0], 404)
        self.assertEqual(call("POST", "/api/v1/review", {"course": "fake", "stage": "beta"})[1]["due"], [])
        self.assertEqual(call("DELETE", "/api/v1/review")[0], 405)


COSTLY_TEST = '''
import re
def run(ctx):
    text = (ctx.solution_dir / "main.py").read_text()
    cost = int(re.search(r"# cost (\\d+)", text).group(1))
    ctx.measure("syncs for one change", cost, "syncs", 2, 10, think="Which sync is needed?")
    ctx.measure("room left", 20 - cost, "bytes", at_least=5)
'''

RECORD = """# Decision
## Floor
2 syncs: one for the data, one for the name.
## Chosen
{chosen}
## Rejected
{rejected}
## Why
{why}
## When I would change my mind
{when}
"""


class DecisionTests(Base):
    """A decision stage: floor and prediction first, then two measured designs, then the finished record."""

    def setUp(self):
        super().setUp()
        course = json.loads(json.dumps(COURSE))
        course["stages"][0]["decision"] = True
        (self.courses / "fake" / "course.json").write_text(json.dumps(course))
        (self.courses / "fake" / "tests" / "t_a.py").write_text(COSTLY_TEST)

    def design(self, cost):
        (self.sol / "main.py").write_text(f"# cost {cost}\n")

    def record(self, chosen="One file. I expect 4 syncs.", rejected="", why="", when=""):
        (self.sol / "decisions").mkdir(exist_ok=True)
        (self.sol / "decisions" / "alpha.md").write_text(RECORD.format(chosen=chosen, rejected=rejected, why=why, when=when))

    def run_it(self):
        return progress.run_tests("fake", self.sol)["results"][-1]

    def test_nothing_runs_before_the_floor_and_the_choice_are_written(self):
        self.design(4)
        result = self.run_it()
        self.assertTrue(result["needs_record"])
        self.assertNotIn("measures", result)
        text = (self.sol / "decisions" / "alpha.md").read_text()
        for heading in progress.DECISION_HEADINGS:
            self.assertIn("## " + heading, text)
        self.assertIn("Floor and Chosen", self.run_it()["message"])
        self.record(chosen="The one with a single file.")
        self.assertIn("fill in Chosen", self.run_it()["message"])
        self.assertEqual(self.attempts("alpha"), 0)

    def test_two_designs_and_their_numbers_are_needed(self):
        self.record()
        self.design(4)
        self.assertIn("measured one design", self.run_it()["message"])
        self.design(12)
        self.assertIn("costs too much", self.run_it()["message"])
        self.design(4)
        self.assertIn("fill in Rejected, Why, When", self.run_it()["message"])
        rest = {"why": "The disk is slow, and 4 syncs is close to the floor.", "when": "If a sync cost nothing at all."}
        self.record(rejected="Two files. It was slower, about 30 syncs.", **rest)
        self.assertIn("a number you measured", self.run_it()["message"])
        self.record(rejected="Two files. It needed 12 syncs, over the limit.", **rest)
        self.assertTrue(self.run_it()["passed"])
        self.assertEqual(progress.load_progress()["courses"]["fake"]["stages"]["alpha"]["status"], "passed")

    def test_a_passed_decision_is_not_asked_for_again(self):
        self.test_two_designs_and_their_numbers_are_needed()
        (self.sol / "decisions" / "alpha.md").unlink()
        self.assertTrue(progress.run_tests("fake", self.sol, "alpha")["results"][-1]["passed"])

    def test_limits_and_margins(self):
        self.design(12)
        result = runner.run_stage("fake", "alpha", self.sol)
        self.assertEqual((result["passed"], result["expected"], result["actual"]), (False, "at most 10 syncs", "12 syncs"))
        self.assertEqual([m["value"] for m in result["measures"]], [12, 8])
        self.design(1)  # below the floor: the test is wrong, not the learner
        self.assertTrue(runner.run_stage("fake", "alpha", self.sol)["error"])
        self.assertEqual(crux_measure_lines(result)[0].split(), "syncs for one change 12 syncs limit 10 floor 2 6.0x the floor".split())

    def test_comments_do_not_count_and_a_record_is_not_overwritten(self):
        self.record(chosen="<!-- a comment with the number 4 in it -->")
        before = (self.sol / "decisions" / "alpha.md").read_text()
        self.assertIn("Chosen", self.run_it()["message"])
        self.assertEqual((self.sol / "decisions" / "alpha.md").read_text(), before)
        self.assertIn("It does not check that your choice is the right one.", progress.DECISION_TEMPLATE)


class StandardTests(unittest.TestCase):
    def lesson(self, **changes):
        body = {name: "Some text." for name in standard.DECISION_SECTIONS}
        body["The decision"] = "- **One.** Works.\n\n**Shortcuts that fail:** none."
        body["The limits"] = "**Question the requirement.** Who?"
        body["Measure it, then break it"] = "**Delete.** What?\n\n**Break it.** How?"
        body["How real systems decide"] = "[A tool](https://example.com)"
        body.update(changes)
        return "\n\n".join(f"## {name}\n\n{text}" for name, text in body.items())

    def test_a_good_lesson_and_the_ways_to_miss(self):
        self.assertEqual(standard.lesson_problems(self.lesson()), [])
        for changes, words in ((({"The idea": "word " * 500}), "the decision starts after"),
                               ({"The decision": "- One."}, "Shortcuts"),
                               ({"Measure it, then break it": "Run it."}, "**Delete**"),
                               ({"How real systems decide": "They do."}, "no link"),
                               ({"Your task": "```\n" + "x" * 101 + "\n```"}, "101 characters")):
            self.assertIn(words, " ".join(standard.lesson_problems(self.lesson(**changes))))
        self.assertIn("sections must be", standard.lesson_problems("## The idea\n\nText")[0])

    def test_a_winner_on_every_cost_is_not_a_decision(self):
        cost = lambda *values: [{"value": v} for v in values]  # noqa: E731
        self.assertIsNone(standard.winner({"a": cost(1, 9), "b": cost(5, 2)}))
        self.assertEqual(standard.winner({"a": cost(1, 2), "b": cost(5, 2)}), "a")
        more = [{"value": 30, "at_least": 5}]
        self.assertEqual(standard.winner({"a": more, "b": [{"value": 9, "at_least": 5}]}), "a")


class CountTests(Base):
    def test_steps_and_memory_are_counted(self):
        (self.sol / "main.py").write_text("for i in range(1000):\n    pass\ntext = 'x' * 500_000\nprint('ok')\n")
        ctx = crux_test.Ctx(self.sol, ["python", "main.py"], self.tmp, 1)
        runs = [ctx.run("a", count="steps").steps for _ in range(2)]
        self.assertEqual(runs[0], runs[1])
        self.assertTrue(2000 <= runs[0] <= 2100, runs)
        self.assertGreater(ctx.run("a", count="memory").memory, 500_000)


if __name__ == "__main__":
    unittest.main()
