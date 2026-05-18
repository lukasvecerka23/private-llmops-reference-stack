"""Functional validation orchestrator.

Discovers `fr_*.py` scripts under the three category packages, runs each as a
subprocess, aggregates the per-script JSON results into a `summary.json`, and
prints a one-row-per-script table.

Usage::

    uv run fr-validate
    uv run fr-validate --only gateway.fr_rate_limiting
    uv run fr-validate --skip llm_application_observability.fr_evaluations
    uv run fr-validate --output-dir results/manual-2026-04-25
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

CATEGORY_PACKAGES = [
    "gateway",
    "security_governance_audit",
    "llm_application_observability",
]

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except Exception:  # noqa: BLE001
        return "unknown"


def _collect_environment() -> dict[str, Any]:
    """Capture platform / SDK / gateway versions for reproducibility."""
    # Lazy-import CONFIG: importing top-level requires .env to be loaded.
    from .common.config import CONFIG

    env: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "sdk": {
            "openai": _pkg_version("openai"),
            "langfuse": _pkg_version("langfuse"),
            "httpx": _pkg_version("httpx"),
        },
        "endpoints": {
            "litellm": CONFIG.litellm_base_url,
            "langfuse": CONFIG.langfuse_host,
        },
        "test_models": {
            "local": CONFIG.test_local_model,
            "cloud": CONFIG.test_cloud_model,
            "secondary": CONFIG.test_model_b,
        },
    }
    # LiteLLM proxy version from its readiness probe (returns it in the body).
    try:
        r = httpx.get(
            f"{CONFIG.litellm_base_url}/health/readiness",
            headers={"Authorization": f"Bearer {CONFIG.litellm_master_key}"},
            timeout=5.0,
        )
        env["litellm_proxy"] = r.json().get("litellm_version", "unknown")
    except Exception as e:  # noqa: BLE001
        env["litellm_proxy"] = f"unreachable ({type(e).__name__})"
    return env


def _discover() -> list[str]:
    """Return module specs like 'gateway.fr_rate_limiting' for each FR script."""
    specs: list[str] = []
    for cat in CATEGORY_PACKAGES:
        cat_dir = PACKAGE_ROOT / cat
        if not cat_dir.is_dir():
            continue
        for path in sorted(cat_dir.glob("fr_*.py")):
            specs.append(f"{cat}.{path.stem}")
    return specs


def _filter(specs: list[str], only: list[str], skip: list[str]) -> list[str]:
    def matches(spec: str, patterns: list[str]) -> bool:
        # Match either the full dotted name or just the module stem (fr_*).
        stem = spec.rsplit(".", 1)[-1]
        return any(p in (spec, stem) for p in patterns)

    if only:
        specs = [s for s in specs if matches(s, only)]
    if skip:
        specs = [s for s in specs if not matches(s, skip)]
    return specs


def _run_one(spec: str, output_dir: Path) -> tuple[int, str]:
    cmd = [sys.executable, "-m", f"functional_validation.{spec}", str(output_dir)]
    proc = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    tail = (proc.stderr or proc.stdout or "").strip().splitlines()
    last = tail[-1] if tail else ""
    return proc.returncode, last


def _load_result(spec: str, output_dir: Path) -> dict[str, Any] | None:
    stem = spec.rsplit(".", 1)[-1]
    path = output_dir / f"{stem}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", action="append", default=[], help="run only matching scripts (repeatable)")
    parser.add_argument("--skip", action="append", default=[], help="skip matching scripts (repeatable)")
    parser.add_argument("--output-dir", type=Path, default=None, help="override results directory")
    args = parser.parse_args()

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S")
    output_dir = args.output_dir or (PACKAGE_ROOT / "results" / timestamp)
    output_dir.mkdir(parents=True, exist_ok=True)

    specs = _filter(_discover(), args.only, args.skip)
    if not specs:
        print("No validation scripts matched.")
        return 2

    print(f"Running {len(specs)} script(s) → {output_dir}")
    print()

    started_at = datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    total_assertions = 0
    passed_assertions = 0
    width = max(len(s) for s in specs)
    for i, spec in enumerate(specs, start=1):
        prefix = f"  [{i:>2}/{len(specs)}] {spec:<{width}}"
        print(f"{prefix} … running", end="", flush=True)
        t0 = datetime.now(timezone.utc)
        rc, last_line = _run_one(spec, output_dir)
        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
        result = _load_result(spec, output_dir) or {}
        passed = bool(result.get("passed")) if result else False
        status = "PASS" if passed else "FAIL"
        assertions = result.get("assertions", []) or []
        n_assert = len(assertions)
        n_pass = sum(1 for a in assertions if a.get("passed"))
        total_assertions += n_assert
        passed_assertions += n_pass
        # Carriage return to overwrite the "… running" line.
        print(f"\r{prefix} {status} ({elapsed:5.1f}s, {n_pass}/{n_assert} asserts)")
        if not passed and last_line:
            print(f"      ↳ {last_line[:160]}")
        rows.append({
            "script_name": result.get("script_name", f"{spec.rsplit('.', 1)[-1]}.py"),
            "requirement_id": result.get("requirement_id", "?"),
            "requirement_description": result.get("requirement_description", ""),
            "passed": passed,
            "duration_seconds": float(result.get("duration_seconds", elapsed)),
            "assertion_count": n_assert,
            "passed_assertion_count": n_pass,
            "exit_code": rc,
            "stderr_tail": last_line[:200],
        })
    completed_at = datetime.now(timezone.utc)

    print()

    summary = {
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "wall_clock_seconds": round((completed_at - started_at).total_seconds(), 2),
        "total_scripts": len(rows),
        "passed": sum(1 for r in rows if r["passed"]),
        "failed": sum(1 for r in rows if not r["passed"]),
        "total_assertions": total_assertions,
        "passed_assertions": passed_assertions,
        "failed_assertions": total_assertions - passed_assertions,
        "environment": _collect_environment(),
        "results": rows,
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2))

    print(f"{'REQ':<6} {'SCRIPT':<48} {'STATUS':<7} {'TIME':>8}  {'ASSERTS':>8}")
    print("-" * 84)
    for r in rows:
        status = "PASS" if r["passed"] else "FAIL"
        print(
            f"{r['requirement_id']:<6} "
            f"{r['script_name']:<48.48} "
            f"{status:<7} "
            f"{r['duration_seconds']:>6.2f}s  "
            f"{r['assertion_count']:>8}"
        )
    print("-" * 84)
    print(
        f"{summary['passed']}/{summary['total_scripts']} scripts passed, "
        f"{summary['passed_assertions']}/{summary['total_assertions']} assertions passed, "
        f"wall-clock {summary['wall_clock_seconds']:.1f}s"
    )
    print(f"  → {output_dir / 'summary.json'}")

    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
