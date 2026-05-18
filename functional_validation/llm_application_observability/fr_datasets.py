"""FR-9: Applications can create and manage datasets via the Langfuse SDK.

Verification approach:
    Create a uniquely-named dataset, attach three items with structured
    input/expected_output, fetch it back, and assert all three items are
    present with correct contents.
"""

from __future__ import annotations

import sys
import uuid

from ..common.langfuse_client import make_langfuse
from ..common.runner import Recorder, requirement


SEED_ITEMS = [
    {"input": {"question": "What is 2+2?"}, "expected_output": {"answer": "4"}},
    {"input": {"question": "Capital of France?"}, "expected_output": {"answer": "Paris"}},
    {"input": {"question": "Sort: 3,1,2"}, "expected_output": {"answer": "1,2,3"}},
]


@requirement("FR-9", "Applications can create and manage datasets via the Langfuse SDK.")
def run(rec: Recorder) -> None:
    langfuse = make_langfuse()
    rec.on_cleanup(langfuse.shutdown)

    marker = uuid.uuid4().hex[:8]
    name = f"fr-validation-dataset-{marker}"
    description = f"Functional validation FR-9 — marker={marker}"
    rec.record("dataset_name", name)

    langfuse.create_dataset(name=name, description=description)
    for item in SEED_ITEMS:
        langfuse.create_dataset_item(
            dataset_name=name,
            input=item["input"],
            expected_output=item["expected_output"],
        )

    fetched = langfuse.get_dataset(name)
    items = list(getattr(fetched, "items", []) or [])
    fetched_name = getattr(fetched, "name", None)
    fetched_desc = getattr(fetched, "description", None)
    rec.record("fetched_name", fetched_name)
    rec.record("fetched_description", fetched_desc)
    rec.record("item_count", len(items))
    rec.record("sample_items", [
        {"input": getattr(it, "input", None), "expected_output": getattr(it, "expected_output", None)}
        for it in items[:3]
    ])

    seen = {repr(getattr(it, "input", None)): getattr(it, "expected_output", None) for it in items}
    all_match = all(
        repr(seed["input"]) in seen and seen[repr(seed["input"])] == seed["expected_output"]
        for seed in SEED_ITEMS
    )

    rec.check(
        "Dataset is fetchable by name with the description we set",
        expected=f"name={name}, description={description}",
        actual=f"name={fetched_name}, description={fetched_desc}",
        passed=fetched_name == name and fetched_desc == description,
    )
    rec.check(
        "Dataset contains exactly 3 items",
        expected="3 items", actual=f"{len(items)} items",
        passed=len(items) == 3,
    )
    rec.check(
        "Item inputs and expected outputs round-trip correctly",
        expected="all 3 seed items present with matching expected_output",
        actual=f"all_match={all_match}",
        passed=all_match,
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
