"""FR-8: Applications can store, retrieve, update, and version prompts via the
Langfuse SDK.

Verification approach:
    Create v1 with label `staging`, then v2 with label `production`. Fetch
    each by version and by label and confirm the contents match.
"""

from __future__ import annotations

import sys
import uuid
from typing import Any

from ..common.langfuse_client import make_langfuse
from ..common.runner import Recorder, requirement


def _content(prompt: Any) -> str:
    p = getattr(prompt, "prompt", None)
    if isinstance(p, str):
        return p
    if isinstance(p, list):
        return str(p)
    return str(p)


@requirement(
    "FR-8",
    "Applications can store, retrieve, update, and version prompts via the Langfuse SDK.",
)
def run(rec: Recorder) -> None:
    langfuse = make_langfuse()
    rec.on_cleanup(langfuse.shutdown)

    marker = uuid.uuid4().hex[:8]
    name = f"fr-validation-prompt-{marker}"
    v1_text = f"v1-content-{marker}"
    v2_text = f"v2-content-{marker}"
    rec.record("prompt_name", name)

    # Version 1, labeled staging.
    langfuse.create_prompt(name=name, prompt=v1_text, type="text", labels=["staging"])
    v1 = langfuse.get_prompt(name, version=1)
    rec.record("v1", {"version": getattr(v1, "version", None), "content": _content(v1)[:80]})

    # Version 2, labeled production.
    langfuse.create_prompt(name=name, prompt=v2_text, type="text", labels=["production"])
    v2 = langfuse.get_prompt(name, version=2)
    staging = langfuse.get_prompt(name, label="staging")
    production = langfuse.get_prompt(name, label="production")
    rec.record("v2", {"version": getattr(v2, "version", None), "content": _content(v2)[:80]})
    rec.record("staging", {"version": getattr(staging, "version", None), "content": _content(staging)[:80]})
    rec.record("production", {"version": getattr(production, "version", None), "content": _content(production)[:80]})

    rec.check(
        "Version 1 stored and retrievable",
        expected=f"content={v1_text}", actual=_content(v1),
        passed=_content(v1) == v1_text,
    )
    rec.check(
        "Version 2 stored and retrievable",
        expected=f"content={v2_text}", actual=_content(v2),
        passed=_content(v2) == v2_text,
    )
    rec.check(
        "Label 'staging' resolves to version 1",
        expected=f"content={v1_text}, version=1",
        actual=f"content={_content(staging)}, version={getattr(staging, 'version', None)}",
        passed=_content(staging) == v1_text and getattr(staging, "version", None) == 1,
    )
    rec.check(
        "Label 'production' resolves to version 2",
        expected=f"content={v2_text}, version=2",
        actual=f"content={_content(production)}, version={getattr(production, 'version', None)}",
        passed=_content(production) == v2_text and getattr(production, "version", None) == 2,
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
