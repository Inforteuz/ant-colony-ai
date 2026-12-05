"""One short role and turn example, selected without a provider call."""

import json
from pathlib import Path

with (Path(__file__).parent / "skills" / "style_examples.jsonl").open(
    encoding="utf-8"
) as stream:
    samples = [json.loads(line) for line in stream]

EXAMPLES = {
    (row["agent_role"], row["intent"]): row["reference_reply"]
    for row in samples
    if row["split"] == "training_candidate" and row["lang"] == "uz"
}


def style_example(role, *, reviewing):
    return EXAMPLES[(role, "review" if reviewing else "chat")]
