"""ValidationResult dataclass + JSON writer."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ValidationResult:
    requirement_id: str
    requirement_description: str
    script_name: str
    passed: bool
    assertions: list[dict[str, Any]] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""
    duration_seconds: float = 0.0
    error: str | None = None


def write_result(result: ValidationResult, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{result.script_name.removesuffix('.py')}.json"
    out_path.write_text(json.dumps(asdict(result), indent=2, default=str))
    return out_path
