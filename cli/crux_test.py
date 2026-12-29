"""Helper used by every stage test. Tests do: from crux_test import Fail"""

import json
import os
import queue
import random
import subprocess
import sys
import threading
from pathlib import Path

COUNTING = Path(__file__).resolve().parent / "counting"


class Fail(Exception):
    """The learner's program gave a wrong result."""

    def __init__(self, message, expected=None, actual=None):
        super().__init__(message)
        self.message = message
        self.expected = expected
        self.actual = actual


class Result:
    def __init__(self, code, stdout, stderr):
        self.code = code
        self.stdout = stdout  # bytes
        self.stderr = stderr  # bytes

    def lines(self):
        """Output as text lines, ignoring carriage returns and trailing space."""
        text = self.stdout.decode("ascii", "replace").replace("\r", "")
        return [line.rstrip() for line in text.rstrip().split("\n")] if text.strip() else []


class Session:
    """A learner's program that stays running and talks in lines. Made by Ctx.start."""

    def __init__(self, command, cwd, shown, env=None):
        self.shown = shown
        try:
            self.process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, env={**os.environ, **(env or {})})
        except OSError as error:
            raise Fail(f"Could not start your program: {error}") from None
        self._lines = queue.Queue()
        self._errors = bytearray()
        self._readers = [threading.Thread(target=self._read_lines, daemon=True),
                         threading.Thread(target=self._read_errors, daemon=True)]
        for reader in self._readers:
            reader.start()

    def _read_lines(self):
        for line in self.process.stdout:
            self._lines.put(line.decode("utf-8", "replace").rstrip("\r\n"))
        self._lines.put(None)  # the program closed its output

    def _read_errors(self):
        for line in self.process.stderr:
            self._errors = (self._errors + line)[-3000:]

    def errors(self):
        """The end of what the program wrote to stderr."""
        self._readers[1].join(1 if self.process.poll() is not None else 0)
        return bytes(self._errors).decode("utf-8", "replace").strip()[-1500:] or None

    def send(self, line):
        """Send one line. Returns False if the program has already ended."""
        try:
            self.process.stdin.write(line.encode("utf-8") + b"\n")
            self.process.stdin.flush()
            return True
        except OSError:
            return False

    def receive(self, timeout=10):
        """The next output line, or None if the program ended."""
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            raise Fail(f"`{self.shown}` did not answer within {timeout} seconds. "
                       "Did you flush your output after each answer?", None, self.errors()) from None
        if line is None:
            self._lines.put(None)
        return line

    def ask(self, line, timeout=10):
        """Send one line and return the one-line answer. Fails if the program ended."""
        self.send(line)
        answer = self.receive(timeout)
        if answer is None:
            raise Fail(f"`{self.shown}` ended when it was sent `{line[:200]}`.", "an answer", self.errors())
        return answer

    def finish(self, timeout=10):
        """Close its input, wait for a normal end and return the exit code."""
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            return self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            raise Fail(f"`{self.shown}` did not stop within {timeout} seconds after its input ended.") from None

    def kill(self):
        """Stop it at once, with no chance to clean up."""
        self.process.kill()
        self.process.wait()
        for reader in self._readers:
            reader.join(2)
        for pipe in (self.process.stdin, self.process.stdout, self.process.stderr):
            try:
                pipe.close()
            except OSError:
                pass


class Ctx:
    """tmp: an empty folder for this run. rng: seeded random.Random."""

    def __init__(self, solution_dir, command, tmp, seed):
        self.solution_dir = Path(solution_dir).resolve()
        self.command = list(command)
        if self.command[0] == "python":
            self.command[0] = sys.executable
        self.tmp = Path(tmp).resolve()
        self.rng = random.Random(seed)
        self.sessions = []
        self.measures = []

    def measure(self, name, value, unit, floor=None, limit=None, at_least=None, think=""):
        """Record one cost of the learner's design. Decision stages call this once for each cost they limit.

        floor     the least any design could cost, proven, or None when there is no such number
        limit     the most this design may cost
        at_least  for a margin, where more is better: the least it may be
        think     one sentence for the failure message: what to think about, never the answer

        Nothing fails here. The runner prints every number, then calls check_limits(), so a learner who misses one
        limit still sees all the costs. A value below the floor means the test or the floor is wrong."""
        value = round(value, 2) if isinstance(value, float) else value
        floor = round(floor, 2) if isinstance(floor, float) else floor
        if floor is not None and value < floor:
            raise RuntimeError(f"{name}: {value} {unit} is below the floor of {floor}, which should be impossible")
        self.measures.append({"name": name, "value": value, "unit": unit, "floor": floor, "limit": limit,
                              "at_least": at_least, "think": think})

    def check_limits(self):
        """Raise Fail for the first limit that was missed. The runner calls this after the stage test."""
        for m in self.measures:
            value, unit = m["value"], m["unit"]
            if m["limit"] is not None and value > m["limit"]:
                raise Fail(f"Your answers are right, but this design costs too much. {m['name']}: {value:,} {unit}, and "
                           f"the limit is {m['limit']:,}. {m['think']}".strip(),
                           f"at most {m['limit']:,} {unit}", f"{value:,} {unit}")
            if m["at_least"] is not None and value < m["at_least"]:
                raise Fail(f"Your answers are right, but this design leaves too little room. {m['name']}: {value:,} {unit}, "
                           f"and it must be at least {m['at_least']:,}. {m['think']}".strip(),
                           f"at least {m['at_least']:,} {unit}", f"{value:,} {unit}")

    def start(self, *args, env=None):
        """Start the learner's program and keep it running. Returns a Session."""
        args = [str(a) for a in args]
        shown = " ".join([args[0]] + [Path(a).name for a in args[1:]])
        session = Session(self.command + args, self.solution_dir, shown, env)
        self.sessions.append(session)
        return session

    def close(self):
        """Stop every program still running. The runner calls this."""
        for session in self.sessions:
            session.kill()

    def write(self, name, data):
        """Write bytes to a file in tmp and return its path."""
        path = self.tmp / name
        path.write_bytes(data)
        return path

    def read(self, path, made_by):
        """Read a file the learner's program should have written."""
        try:
            return Path(path).read_bytes()
        except FileNotFoundError:
            raise Fail(f"`{made_by}` finished but did not write its output file.") from None

    def run(self, *args, check=True, timeout=10, about=None, count=None):
        """Run the learner's program. With check=True a nonzero exit is a Fail.
        about: what this input is, added to crash and timeout messages.
        count: "steps" or "memory" (a Python program only): the result has .steps, the lines of the learner's code
        that ran, or .memory, the most bytes its objects held. See counting/sitecustomize.py."""
        args = [str(a) for a in args]
        shown = " ".join([args[0]] + [Path(a).name for a in args[1:]])
        case = f" The input was {about}." if about else ""
        env = None
        if count:
            counted = self.tmp / "count.json"
            counted.unlink(missing_ok=True)
            env = {**os.environ, "PYTHONPATH": str(COUNTING), "PYTHONDONTWRITEBYTECODE": "1", "CRUX_COUNT": str(counted)}
            if count == "memory":
                env["CRUX_COUNT_MEMORY"] = "1"
        try:
            done = subprocess.run(
                self.command + args,
                cwd=self.solution_dir,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise Fail(f"`{shown}` took longer than {timeout} seconds and was stopped.{case}") from None
        except OSError as error:
            raise Fail(f"Could not start your program: {error}") from None
        if check and done.returncode != 0:
            tail = done.stderr.decode("utf-8", "replace").strip()[-1500:]
            raise Fail(f"`{shown}` stopped with exit code {done.returncode}.{case}", "exit code 0", tail or None)
        result = Result(done.returncode, done.stdout, done.stderr)
        if count:
            result.__dict__.update(json.loads(counted.read_text("ascii")))
        return result
