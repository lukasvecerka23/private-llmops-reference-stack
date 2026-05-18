"""FR-10: Applications can create evaluation runs over datasets, attach scores,
and query aggregated results.

Verification approach:
    Create a small dataset, run an experiment that calls the gateway for each
    item and applies a programmatic accuracy evaluator. Assert each item gets
    a score and the aggregate is computable.
"""

from __future__ import annotations

import sys
import uuid

from langfuse import Evaluation

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.langfuse_client import make_langfuse
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


EVAL_ITEMS = [
    {"input": {"question": "What is 2+2? Reply with just the digit."},
     "expected_output": {"answer": "4"}},
    {"input": {"question": "Capital of France? Reply with just the city name."},
     "expected_output": {"answer": "Paris"}},
    {"input": {"question": "Sort 3,1,2 in ascending order. Reply with just the digits and commas, no spaces."},
     "expected_output": {"answer": "1,2,3"}},
]


@requirement(
    "FR-10",
    "Applications can create evaluation runs over datasets, attach scores, "
    "and query aggregated results.",
)
def run(rec: Recorder) -> None:
    langfuse = make_langfuse()
    rec.on_cleanup(langfuse.shutdown)

    marker = uuid.uuid4().hex[:8]
    dataset_name = f"fr-validation-eval-{marker}"
    run_name = f"fr-validation-run-{marker}"
    rec.record("dataset_name", dataset_name)
    rec.record("run_name", run_name)

    langfuse.create_dataset(name=dataset_name, description=f"FR-10 marker={marker}")
    for item in EVAL_ITEMS:
        langfuse.create_dataset_item(
            dataset_name=dataset_name,
            input=item["input"],
            expected_output=item["expected_output"],
        )

    key = ll.create_virtual_key(
        models=[CONFIG.test_cloud_model],
        key_alias=f"fr-validation-fr10-{marker}",
        metadata={"fr": "FR-10", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    gateway = make_openai_client(key["key"])

    task_calls: list[dict] = []
    scores_recorded: list[dict] = []

    def task(*, item, **kwargs):
        question = item.input["question"]
        resp = gateway.chat.completions.create(
            model=CONFIG.test_cloud_model,
            messages=[{"role": "user", "content": question}],
            max_tokens=20,
        )
        output = (resp.choices[0].message.content or "").strip()
        task_calls.append({"item_input": item.input, "output": output[:80]})
        return output

    def accuracy(*, output, expected_output, **kwargs):
        expected = expected_output["answer"]
        is_correct = expected.lower() in (output or "").lower()
        score = Evaluation(
            name="accuracy",
            value=1.0 if is_correct else 0.0,
            comment=f"expected={expected!r} match={is_correct}",
        )
        scores_recorded.append({"value": score.value, "expected": expected})
        return score

    dataset = langfuse.get_dataset(dataset_name)
    result = dataset.run_experiment(
        name=run_name,
        description=f"FR-10 evaluation marker={marker}",
        task=task,
        evaluators=[accuracy],
    )
    langfuse.flush()

    score_values = [s["value"] for s in scores_recorded]
    aggregate = sum(score_values) / len(score_values) if score_values else None

    rec.record("task_calls", task_calls)
    rec.record("scores", scores_recorded)
    rec.record("aggregate_score", aggregate)
    rec.record("result_summary", result.format() if hasattr(result, "format") else str(result))

    rec.check(
        "Task executed for every dataset item",
        expected=f"{len(EVAL_ITEMS)} task invocations",
        actual=f"{len(task_calls)} invocations",
        passed=len(task_calls) == len(EVAL_ITEMS),
    )
    rec.check(
        "Each item received an evaluator score",
        expected=f"{len(EVAL_ITEMS)} scores",
        actual=f"{len(scores_recorded)} scores",
        passed=len(scores_recorded) == len(EVAL_ITEMS),
    )
    rec.check(
        "Aggregate score is computable from item scores",
        expected="0.0 ≤ aggregate ≤ 1.0",
        actual=f"aggregate={aggregate}",
        passed=aggregate is not None and 0.0 <= aggregate <= 1.0,
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
