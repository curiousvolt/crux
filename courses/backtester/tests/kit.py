"""Shared helpers for backtester stage tests.

Downloads and verifies the pinned pure-Python backtrader wheel once into CRUX_VENDOR or ~/.crux/vendor,
and imports backtrader directly from the wheel without pip or extraction.
"""
import contextlib
import hashlib
import os
import sys
import threading
import urllib.request
import warnings
from pathlib import Path

VENDOR = {
    "backtrader-1.9.78.123-py2.py3-none-any.whl": (
        "https://files.pythonhosted.org/packages/f3/ef/"
        "328c6ec332435f63b3e18febd263686b8ba07e990676a862cc8522ba38f5/"
        "backtrader-1.9.78.123-py2.py3-none-any.whl",
        "9a07a516b0de9155539a35c56e9404d8711dd7020b3d37b30495e83e1b9d5dfd",
    ),
}
BACKTRADER_WHEEL = "backtrader-1.9.78.123-py2.py3-none-any.whl"
BINANCE_BASE_URL = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/"
BINANCE_MANIFEST = Path(__file__).resolve().parent / "binance.sha256"
_lock = threading.Lock()


def load_binance_manifest():
    """Return list of (filename, sha256) pairs from tests/binance.sha256."""
    entries = []
    with open(BINANCE_MANIFEST, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            sha, filename = line.split()
            entries.append((filename, sha))
    return entries


for _name, _sha in load_binance_manifest():
    VENDOR[_name] = (BINANCE_BASE_URL + _name, _sha)


def vendor_dir():
    folder = Path(os.environ.get("CRUX_VENDOR") or Path.home() / ".crux" / "vendor")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextlib.contextmanager
def _vendor_lock():
    """Serialize vendor downloads across parallel test worker processes (cross-platform)."""
    with _lock, open(vendor_dir() / ".lock", "a+b") as f:
        if sys.platform == "win32":
            import msvcrt

            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    pass
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def vendor(name):
    """Return path to a pinned file, downloading and verifying SHA-256 the first time."""
    url, sha = VENDOR[name]
    path = vendor_dir() / name
    ok = path.with_name(path.name + ".ok")
    with _vendor_lock():
        if path.exists() and ok.exists() and ok.read_text(encoding="utf-8").strip() == f"{sha} {path.stat().st_size}":
            return path
        if path.exists() and _sha256(path) == sha:
            ok.write_text(f"{sha} {path.stat().st_size}", encoding="utf-8")
            return path
        print(f"Downloading {name} (once) from {url} ...", file=sys.stderr)
        tmp = path.with_name(path.name + ".part")
        h = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=120) as response, open(tmp, "wb") as f:
                for chunk in iter(lambda: response.read(1 << 20), b""):
                    f.write(chunk)
                    h.update(chunk)
        except OSError as error:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise RuntimeError(
                f"Could not download {name} from {url}: {error}. The tests need it once; after "
                f"that it is kept in {vendor_dir()}. This is a problem with the connection, not "
                "with your code."
            ) from None
        if h.hexdigest() != sha:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise RuntimeError(
                f"{name} downloaded from {url} is not the pinned version (SHA-256 {h.hexdigest()}, "
                f"expected {sha}). This is a problem with the course, not with your code."
            )
        os.replace(tmp, path)
        ok.write_text(f"{sha} {path.stat().st_size}", encoding="utf-8")
        return path


def load_backtrader():
    """Ensure the pinned backtrader wheel is cached, add it to sys.path, and import it."""
    wheel = vendor(BACKTRADER_WHEEL)
    wheel_s = str(wheel)
    if wheel_s not in sys.path:
        sys.path.insert(0, wheel_s)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        import backtrader
    return backtrader
