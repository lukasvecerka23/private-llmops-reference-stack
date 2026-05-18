"""Example 07 — Dataset + evaluation run.

Demonstrates the full evaluation loop:
    1. Create a dataset of (input, expected_output) items.
    2. Define a `task` (the system under test) and an `evaluator` (a scorer).
    3. Run the experiment — Langfuse iterates the dataset, calls task,
       collects scores, and persists everything as a run for analysis.

This is exactly the kind of structured evaluation you'd run nightly to detect
quality regressions.

Maps to: FR-9 (datasets) + FR-10 (evaluation runs).

Run:
    uv run python examples/07_dataset_evaluation.py
"""

import uuid

from langfuse import Evaluation, Langfuse
from openai import OpenAI

from _config import (
    LITELLM_URL, LITELLM_KEY, MODEL_OPENAI,
    LANGFUSE_URL, LANGFUSE_PK, LANGFUSE_SK,
)


CAPITALS = [
    {"input": {"country": "France"},      "expected_output": {"answer": "Paris"}},
    {"input": {"country": "Japan"},       "expected_output": {"answer": "Tokyo"}},
    {"input": {"country": "Egypt"},       "expected_output": {"answer": "Cairo"}},
    {"input": {"country": "Australia"},   "expected_output": {"answer": "Canberra"}},
]


def main() -> None:
    langfuse = Langfuse(public_key=LANGFUSE_PK, secret_key=LANGFUSE_SK, host=LANGFUSE_URL)
    gateway = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")

    dataset_name = f"example-capitals-{uuid.uuid4().hex[:8]}"
    run_name = f"baseline-{uuid.uuid4().hex[:8]}"

    # 1. Build a dataset.
    langfuse.create_dataset(name=dataset_name, description="Country → capital lookup")
    for item in CAPITALS:
        langfuse.create_dataset_item(
            dataset_name=dataset_name,
            input=item["input"],
            expected_output=item["expected_output"],
        )
    print(f"Created dataset {dataset_name} with {len(CAPITALS)} items")

    # 2. The "system under test" — what your application does for each input.
    def task(*, item, **_):
        country = item.input["country"]
        resp = gateway.chat.completions.create(
            model=MODEL_OPENAI,
            messages=[{"role": "user", "content": f"What is the capital of {country}? One word."}],
            max_tokens=10,
        )
        return (resp.choices[0].message.content or "").strip()

    # 3. The scorer — a simple substring match in this example. In practice
    # this can be an LLM-as-judge, exact match, embedding similarity, etc.
    def accuracy(*, output, expected_output, **_):
        expected = expected_output["answer"]
        match = expected.lower() in (output or "").lower()
        return Evaluation(
            name="accuracy",
            value=1.0 if match else 0.0,
            comment=f"expected={expected!r}, got={output!r}",
        )

    # 4. Run the experiment — Langfuse iterates, scores, and persists.
    dataset = langfuse.get_dataset(dataset_name)
    result = dataset.run_experiment(
        name=run_name,
        description="Baseline prompt against gpt-4o-mini",
        task=task,
        evaluators=[accuracy],
    )
    langfuse.flush()

    print(result.format())
    print(f"\nDataset:    {LANGFUSE_URL}/project/my-project/datasets/{dataset_name}")


if __name__ == "__main__":
    main()
