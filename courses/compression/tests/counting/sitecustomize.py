"""Loaded by Python before the learner's program when a decision stage of this course asks for a count (see kit.py).

It does the job of cli/counting/sitecustomize.py, with three differences that matter for loops over bytes:
  steps     lines of the learner's own code that ran, plus each turn of a loop that is written on one line (a list
            comprehension, `while a: b`) and each call of a function that is written on one line. So the same work
            counts about the same, however it is spread over lines. Work inside a built-in is part of its line.
  memory    the most bytes that Python objects held, less what they held when the input file was opened. So the size
            of the learner's source code does not count.
  searches  names of the built-ins that look through many bytes in one call (find, index, re) and were called by
            the learner's code. One such call can hide more work than all other lines together.
Steps and memory are counted from the moment the program opens its input file."""
import atexit
import json
import os
import re
import sys

_out = os.environ.get("CRUX_COUNT")
if _out:
    _home = os.path.join(os.getcwd(), "")
    _input = os.environ.get("CRUX_INPUT")
    _mon = sys.monitoring
    _steps = 0
    _searches = set()
    _lines = {}  # code object -> {offset: line}

    def _line_of(code, offset):
        if code not in _lines:
            _lines[code] = {at: line for start, end, line in code.co_lines() for at in range(start, end, 2)}
        return _lines[code].get(offset)

    def _line(code, line):
        global _steps
        if not code.co_filename.startswith(_home):
            return _mon.DISABLE
        _steps += 1

    def _jump(code, offset, destination):
        global _steps
        if (not code.co_filename.startswith(_home) or destination > offset
                or _line_of(code, offset) != _line_of(code, destination)):
            return _mon.DISABLE  # a loop over several lines: its lines are counted already
        _steps += 1

    def _call(code, offset):
        global _steps
        if not code.co_filename.startswith(_home) or any(line not in (None, code.co_firstlineno)
                                                         for _, _, line in code.co_lines()):
            return _mon.DISABLE
        _steps += 1

    _SEARCHES = {"find", "rfind", "index", "rindex"}

    def _built_in(code, offset, function, first):
        if not code.co_filename.startswith(_home):
            return _mon.DISABLE
        name = getattr(function, "__name__", "")
        owner = getattr(function, "__objclass__", None) or type(getattr(function, "__self__", None))
        if owner is re.Pattern or (name in _SEARCHES and owner in (bytes, bytearray, str)):
            _searches.add(name)

    _memory = bool(os.environ.get("CRUX_COUNT_MEMORY"))
    _base = None  # bytes held when the input file was opened; None until then

    def _opened(event, args):
        """Counting starts when the program opens its input: what it does once, when it starts, is not counted."""
        global _base, _steps
        if (event == "open" and _base is None and isinstance(args[0], (str, bytes))
                and os.path.abspath(os.fsdecode(args[0])) == _input):
            _base, _steps = 0, 0
            if _memory:
                tracemalloc.reset_peak()
                _base = tracemalloc.get_traced_memory()[0]

    if _memory:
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
        _ev = _mon.events
        for _event, _do in ((_ev.LINE, _line), (_ev.JUMP, _jump), (_ev.PY_START, _call), (_ev.CALL, _built_in)):
            _mon.register_callback(_mon.PROFILER_ID, _event, _do)
        _mon.set_events(_mon.PROFILER_ID, _ev.LINE | _ev.JUMP | _ev.PY_START
                        | (_ev.CALL if os.environ.get("CRUX_COUNT_SEARCHES") else 0))
    sys.addaudithook(_opened)

    @atexit.register
    def _save():
        if _memory:
            found = {"memory": tracemalloc.get_traced_memory()[1] - (_base or 0)}
        else:
            _mon.set_events(_mon.PROFILER_ID, 0)
            found = {"steps": _steps, "searches": sorted(_searches)}
        with open(_out, "w", encoding="ascii") as file:
            json.dump(found, file)
