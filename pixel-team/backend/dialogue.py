"""One short role and turn example, selected without a provider call."""

import json
import re
from collections import defaultdict
from pathlib import Path
from zlib import crc32

CASUAL = re.compile(
    r"\b(?:salom|assalomu|rahmat|qalesiz\w*|qalaysiz\w*|qale|qaley|nima gap|zo[rʻ‘’']+|bormisiz\w*)\b"
)
DEBUG = re.compile(
    r"\b(?:xato\w*|yiqil\w*|ishlamay\w*|qolyapti|ochilmay\w*|tushmay\w*|ketmay\w*|qotib)\b"
)


def words(text):
    return set(re.findall(r"\w{3,}", text.casefold()))


EXAMPLES = defaultdict(list)
with (Path(__file__).parent / "skills" / "style_examples.jsonl").open(
    encoding="utf-8"
) as stream:
    for row in map(json.loads, stream):
        if row["split"] == "training_candidate" and row["lang"] == "uz":
            EXAMPLES[(row["agent_role"], row["intent"])].append(
                (words(row["input"]), row["input"], row["reference_reply"])
            )


def style_example(role, text, *, reviewing=False, peer=False):
    normalized = text.casefold()
    if peer:
        intent = "peer"
    elif reviewing:
        intent = "review"
    elif len(normalized.split()) <= 6 and CASUAL.search(normalized):
        intent = "casual"
    elif DEBUG.search(normalized):
        intent = "clarify"
    elif normalized.endswith("?"):
        intent = "answer"
    else:
        intent = "chat"
    candidates = EXAMPLES.get((role, intent)) or EXAMPLES[(role, "chat")]
    tokens = words(normalized)
    _, question, answer = max(
        candidates,
        key=lambda row: (
            len(tokens & row[0]),
            crc32(f"{normalized[:600]} {row[1]}".encode()),
        ),
    )
    return f"User: {question}\nAgent: {answer}"
