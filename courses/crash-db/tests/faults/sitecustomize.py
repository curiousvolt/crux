"""Loaded by Python before the learner's program, only during tests.

It watches the calls that make data safe on disk, so a test can
  - act out a power cut: CRUX_SYNC_LOG names a file that records how much of each file was synced;
  - stop the program at an exact moment: CRUX_CRASH_AT=N ends it at the Nth disk step,
    CRUX_CRASH_WHEN=before or after that step.
CRUX_SIZE_LOG names a file that records, at every sync, the file's size and the size of the whole folder
CRUX_SIZE_DIR, so a test can add up the bytes written and find the largest size on disk. Such a run only counts and
never loses power, so it leaves out the real sync, which takes most of the time on a slow disk.
CRUX_SEED makes the `random` module repeatable.
"""
import os

_log = os.environ.get("CRUX_SYNC_LOG")
_size_log, _size_dir = os.environ.get("CRUX_SIZE_LOG"), os.environ.get("CRUX_SIZE_DIR")
_crash_at = int(os.environ.get("CRUX_CRASH_AT") or 0)
_crash_before = os.environ.get("CRUX_CRASH_WHEN") != "after"
_steps = 0

if os.environ.get("CRUX_SEED"):
    import random
    random.seed(int(os.environ["CRUX_SEED"]))


def _note(text):
    if _log:
        with open(_log, "a", encoding="ascii") as file:
            file.write(text + "\n")


def _watch(name):
    real = getattr(os, name)

    def step(*args, **kwargs):
        global _steps
        _steps += 1
        if _steps == _crash_at and _crash_before:
            os._exit(86)
        size = None
        if name == "fsync":
            fd = args[0] if isinstance(args[0], int) else args[0].fileno()
            size = os.fstat(fd)
        result = None if size is not None and _size_log else real(*args, **kwargs)
        if size is not None and _size_log:
            total = sum(os.stat(e.path).st_size for e in os.scandir(_size_dir) if e.is_file())
            with open(_size_log, "a", encoding="ascii") as file:
                file.write(f"{size.st_ino} {size.st_size} {total}\n")
        if size is not None:
            _note(f"sync {size.st_ino} {size.st_size}")
        else:
            _note(name)
        if _steps == _crash_at:
            os._exit(86)
        return result

    setattr(os, name, step)


if _log or _size_log or _crash_at:
    for _name in ("fsync", "replace", "rename", "remove", "unlink", "truncate", "ftruncate"):
        if hasattr(os, _name):
            _watch(_name)
