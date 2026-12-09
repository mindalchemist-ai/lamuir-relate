"""Execution record for the graph router (v20110).

Wrapping a public qfref function with `traced` appends one JSON line per call to
$QFREF_TRACE (default /tmp/trace/qfref_calls.jsonl, the run's trace folder) with the function,
the time, whether it raised, and for check functions how many problems it reported. Arguments
and data are never written. If the folder is missing or not writable, nothing is recorded and
the function behaves exactly as before.
"""
import functools
import json
import os
import threading
import time

_PATH = os.environ.get("QFREF_TRACE", "/tmp/trace/qfref_calls.jsonl")
_depth = threading.local()
# Only the outermost wrapped call is recorded: a qfref function calling another (rolling_garch11_forecasts calling
# check_garch_fit on every window) is not recorded as a separate call. So a missing record means "not called directly
# by the model's code", not "never ran".


def _summary(result):
    if isinstance(result, dict) and ("errors" in result or "warnings" in result):
        return {"errors": len(result.get("errors") or []), "warnings": len(result.get("warnings") or []),
                "first_error": (result.get("errors") or [""])[0][:200]}
    if isinstance(result, list) and all(isinstance(x, str) for x in result):
        return {"errors": len(result), "first_error": (result or [""])[0][:200]}
    return None


def _write(make):
    """make() builds the record; nothing it or the write does can change the wrapped function's result."""
    try:
        if not os.path.isdir(os.path.dirname(_PATH)):
            return
        rec = make()
        with open(_PATH, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except Exception:
        pass


def traced(fn, check=False):
    name = f"{fn.__module__}.{fn.__name__}"

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        level = getattr(_depth, "n", 0)
        if level:
            return fn(*args, **kwargs)
        t = time.time()
        _depth.n = 1
        try:
            out = fn(*args, **kwargs)
        except BaseException as exc:
            _depth.n = 0
            _write(lambda: {"fn": name, "t": round(t, 3), "ok": False, "exc": type(exc).__name__})
            raise
        _depth.n = 0
        _write(lambda: {"fn": name, "t": round(t, 3), "ok": True, **({"result": _summary(out)} if check else {})})
        return out

    return wrapper
