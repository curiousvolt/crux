"""Loaded by Python before the learner's program when a test asks for a count (Ctx.run with count=True).

It counts two costs that are the same on every machine with the same Python version:
  steps   lines of the learner's own code that ran. A loop of 1,000 turns counts each turn.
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

    if os.environ.get("CRUX_COUNT_MEMORY"):
        import tracemalloc
        tracemalloc.start()
    else:
        _mon.use_tool_id(_mon.PROFILER_ID, "crux")
        _mon.register_callback(_mon.PROFILER_ID, _mon.events.LINE, _line)
        _mon.set_events(_mon.PROFILER_ID, _mon.events.LINE)

    @atexit.register
    def _save():
        found = {"steps": _steps}
        if os.environ.get("CRUX_COUNT_MEMORY"):
            found = {"memory": tracemalloc.get_traced_memory()[1]}
        with open(_out, "w", encoding="ascii") as file:
            json.dump(found, file)
