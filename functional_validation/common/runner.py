"""Recorder + @requirement decorator that wraps each FR script.

The goal is to hide the boilerplate — timing, exception handling, result
construction, cleanup ordering — so each FR script reads as straightforward
platform usage with explicit `rec.check(...)` and `rec.record(...)` lines.
"""

from __future__ import annotations

import functools
import inspect
import sys
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .recorder import ValidationResult, write_result


class Recorder:
    """Holds assertions, evidence, error state, and cleanup hooks for one run."""

    def __init__(self, requirement_id: str, requirement_description: str, script_name: str):
        self.requirement_id = requirement_id
        self.requirement_description = requirement_description
        self.script_name = script_name
        self.assertions: list[dict[str, Any]] = []
        self.evidence: dict[str, Any] = {}
        self.error: str | None = None
        self._cleanups: list[Callable[[], None]] = []

    def check(self, description: str, *, expected: Any, actual: Any, passed: bool) -> bool:
        """Record one assertion. Returns the boolean for chaining if needed."""
        self.assertions.append({
            "description": description,
            "expected": str(expected),
            "actual": str(actual),
            "passed": bool(passed),
        })
        return bool(passed)

    def record(self, key: str, value: Any) -> None:
        """Add a value to the evidence dict."""
        self.evidence[key] = value

    def on_cleanup(self, fn: Callable[[], None]) -> None:
        """Register a cleanup hook. Hooks run in reverse order on script exit."""
        self._cleanups.append(fn)

    def _run_cleanups(self) -> None:
        for fn in reversed(self._cleanups):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass

    def _result(self, started: datetime) -> ValidationResult:
        return ValidationResult(
            requirement_id=self.requirement_id,
            requirement_description=self.requirement_description,
            script_name=self.script_name,
            passed=bool(self.assertions) and all(a["passed"] for a in self.assertions),
            assertions=self.assertions,
            evidence=self.evidence,
            timestamp=started.isoformat(),
            duration_seconds=(datetime.now(timezone.utc) - started).total_seconds(),
            error=self.error,
        )


def requirement(requirement_id: str, requirement_description: str):
    """Decorate the per-FR `run` function. The wrapped callable returns a
    ValidationResult and exposes `.standalone_main()` for `python -m` usage.
    """
    def decorator(fn: Callable[[Recorder], None]):
        script_name = Path(inspect.getfile(fn)).name

        @functools.wraps(fn)
        def wrapped() -> ValidationResult:
            rec = Recorder(requirement_id, requirement_description, script_name)
            started = datetime.now(timezone.utc)
            try:
                fn(rec)
            except Exception:  # noqa: BLE001
                rec.error = traceback.format_exc()
            finally:
                rec._run_cleanups()
            return rec._result(started)

        wrapped.standalone_main = lambda: _standalone_main(wrapped)  # type: ignore[attr-defined]
        return wrapped

    return decorator


def _standalone_main(run_fn: Callable[[], ValidationResult]) -> int:
    output_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results/standalone")
    result = run_fn()
    write_result(result, output_dir)
    return 0 if result.passed else 1
