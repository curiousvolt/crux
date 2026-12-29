"""Loaded by Python before the learner's program when a test asks for a count (Ctx.run with count=True).

It counts two costs that are the same on every machine with the same Python version:
  steps   lines of the learner's own code that ran. A loop of 1,000 turns counts each turn,
          also when the whole loop or comprehension is written on one line.
          Work that a built-in does in C (slicing, bytes.find, sorted) is one step, as it is for the clock too:
          it is many times cheaper.
  memory  the most bytes that Python objects held at one moment, counted only when the test asks for it.
The result goes to the file named in CRUX_COUNT, as JSON."""
import atexit
import json
import os
import sys

_out = os.environ.get("CRUX_COUNT")
if _out:
    _home = os.path.join(os.getcwd(), "")
    _steps = 0
    _mon = sys.monitoring

    def _line(code, line):
        global _steps
        if not code.co_filename.startswith(_home):
            return _mon.DISABLE
        _steps += 1

    _same = {}  # (code, from, to) -> whether the jump goes back inside one line

    def _jump(code, start, end):
        """A loop on one line never starts a new line, so its turns are counted by the jump back."""
        global _steps
        if not code.co_filename.startswith(_home):
            return _mon.DISABLE
        key = (code, start, end)
        if key not in _same:
            line = {at: number for first, last, number in code.co_lines() for at in range(first, last, 2)}
            _same[key] = end <= start and line.get(start) == line.get(end)
        if not _same[key]:
            return _mon.DISABLE
        _steps += 1

    if os.environ.get("CRUX_COUNT_MEMORY"):
        import tracemalloc
        # Python 3.14 gives every opened file a buffer of 128 KB, and older versions 8 KB. That is Python's choice and
        # not the learner's, so while memory is counted every version uses the small one.
        import builtins
        import io
        _open = io.open

        def _small(file, mode="r", buffering=-1, *args, **kwargs):
            return _open(file, mode, 8192 if buffering == -1 else buffering, *args, **kwargs)

        builtins.open = io.open = _small
        tracemalloc.start()
    else:
        _mon.use_tool_id(_mon.PROFILER_ID, "crux")
        _mon.register_callback(_mon.PROFILER_ID, _mon.events.LINE, _line)
        _mon.register_callback(_mon.PROFILER_ID, _mon.events.JUMP, _jump)
        _mon.set_events(_mon.PROFILER_ID, _mon.events.LINE | _mon.events.JUMP)

    @atexit.register
    def _save():
        found = {"steps": _steps}
        if os.environ.get("CRUX_COUNT_MEMORY"):
            found = {"memory": tracemalloc.get_traced_memory()[1]}
        with open(_out, "w", encoding="ascii") as file:
            json.dump(found, file)
