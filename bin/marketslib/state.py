"""Where the helper keeps its files, and how it writes them.

State dir: ${XDG_STATE_HOME:-~/.local/state}/omarchy/costafot.omarchy-markets/
(override with MARKETS_STATE_DIR — tests point it at a temp dir).
Every write is atomic (temp file + os.replace) and 0600, so a crash
mid-write never leaves a half-written watchlist behind.

Several helpers can run at once: one per monitor's bar, a CLI call, a
background poll. Every read-modify-write therefore happens under one
exclusive lock on the state dir (`locked`, an flock on `.lock`), and
re-reads the file under it before applying its change (`merge_json`, and
the stores' own `_mutate`), so a change another process saved after this
one started is kept, never overwritten. Nothing holds the lock across a
network request: it covers a local read and a local write.

The first run under the current ID, with no state dir of its own yet,
copies the files of the old ID's dir (`costafot.markets`, before 2.0.0)
across, so a reinstall under the new ID keeps the watchlist, favorites and
portfolio. A copy, not a move: an old install still on the bar keeps
working, and nothing is ever deleted.
"""

import contextlib
import fcntl
import json
import os
import shutil
import tempfile

from . import LEGACY_PLUGIN_IDS, PLUGIN_ID


def state_dir():
    d = os.environ.get("MARKETS_STATE_DIR")
    if not d:
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        d = os.path.join(base, "omarchy", PLUGIN_ID)
        if not os.path.isdir(d):
            adopt_legacy_state(os.path.join(base, "omarchy"), d)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def adopt_legacy_state(parent, d):
    """Copy the legacy state dir's regular files into `d`, once.

    The copy is built in a temp dir next to `d` and renamed into place, so a
    second bar starting at the same moment either sees the whole copy or
    none of it. Any failure leaves `d` absent and the caller starts fresh:
    losing the old watchlist is better than not starting.
    """
    sources = [os.path.join(parent, old) for old in LEGACY_PLUGIN_IDS]
    sources = [s for s in sources if os.path.isdir(s) and not os.path.islink(s)]
    if not sources:
        return False
    src = sources[0]
    tmp = None
    try:
        os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".adopt-", dir=parent)
        os.chmod(tmp, 0o700)
        for name in os.listdir(src):
            path = os.path.join(src, name)
            if name.startswith(".") or os.path.islink(path) or not os.path.isfile(path):
                continue
            target = os.path.join(tmp, name)
            shutil.copyfile(path, target)
            os.chmod(target, 0o600)
        os.rename(tmp, d)
        return True
    except OSError:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        return False


LOCK_NAME = ".lock"
_held = {}  # lock file path -> times this process has entered it


@contextlib.contextmanager
def locked(path):
    """Hold the exclusive lock of the state dir that contains `path`.

    Reentrant within a process (a store's mutation reloads the file, which
    may itself need the lock to seed or quarantine it); across processes it
    blocks until the holder is done, which is a local read and write. The
    kernel drops an flock when its holder dies, so a killed helper never
    leaves the dir locked, and the helper's own deadline bounds the wait.
    """
    lock_path = os.path.join(os.path.dirname(os.path.abspath(path)), LOCK_NAME)
    if _held.get(lock_path):
        _held[lock_path] += 1
        try:
            yield
        finally:
            _held[lock_path] -= 1
        return
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _held[lock_path] = 1
        try:
            yield
        finally:
            _held.pop(lock_path, None)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def merge_json(path, apply):
    """Under the lock: read the dict at `path` fresh (missing, corrupt or not
    a dict reads as {}), let `apply` change it in place, write it back.
    Returns the dict that was written."""
    with locked(path):
        try:
            data = read_json(path, {})
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        apply(data)
        write_json_atomic(path, data)
        return data


def read_json(path, default=None):
    """Parsed JSON, or `default` when the file does not exist.

    A corrupt file raises ValueError (json.JSONDecodeError) — callers decide
    whether that means "start over" (see store.Watchlist) or "ignore" (caches).
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json_atomic(path, data):
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
