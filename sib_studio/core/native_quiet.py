"""Hide console chatter printed by native plug-in code (e.g. Dexed's ASCII banner on every render).

Python's sys.stdout redirect can't catch printf() from a DLL, so this points the process-level
stdout handle (fd 1) at the null device for the duration of the block. Nested and multi-threaded
use is safe: a counter keeps fd 1 silenced until the last block exits. If the process has no
usable stdout (windowed exe), it does nothing.
"""
from __future__ import annotations

import contextlib
import os
import sys
import threading

_lock = threading.Lock()
_depth = 0
_saved = None
_null = None


@contextlib.contextmanager
def quiet_native_stdout():
    global _depth, _saved, _null
    entered = False
    try:
        with _lock:
            if _depth == 0:
                try:
                    sys.stdout.flush()
                except Exception:
                    pass
                _saved = os.dup(1)
                _null = os.open(os.devnull, os.O_WRONLY)
                os.dup2(_null, 1)
            _depth += 1
            entered = True
    except OSError:          # no real stdout (GUI exe) - nothing to hide
        pass
    try:
        yield
    finally:
        if entered:
            with _lock:
                _depth -= 1
                if _depth == 0 and _saved is not None:
                    try:
                        os.dup2(_saved, 1)
                    finally:
                        os.close(_saved)
                        os.close(_null)
                        _saved = _null = None
