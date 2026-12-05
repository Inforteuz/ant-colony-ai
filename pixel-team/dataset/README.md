# Uzbek / Andijon developer chat

225 synthetic scenarios, 45 per role: 175 Uzbek, 25 Russian, 25 mixed.
All three supplied keys were used against Google's Gemini API. The accepted
batches were generated with Gemini 3.5 Flash (117) and 3.6 Flash (108) using
HIGH thinking. The API advertised 3.7 and 3.8 Flash but generation returned
timeouts or HTTP 503. Per-record provenance states which model supplied the draft.

The checker validates shape and flags common problematic advice. Three sampled
replies were manually corrected and labeled. Remaining examples need human
review for accuracy and regional voice. Fifty scenarios are tagged for
evaluation, and the others are draft training candidates. This is a public
dataset, so the evaluation split is not suitable as a blind benchmark.

The runtime selects one short example by role, conversational intent and
similarity to the owner’s message from
[`backend/skills/style_examples.jsonl`](../backend/skills/style_examples.jsonl).
The 70 editorially written Uzbek examples use light Andijon phrasing.
They include casual replies, short technical answers, concrete debugging
questions, review and peer discussion. They use the training-candidate split
and still need native speaker review. The generated responses and existing
evaluation set remain available for offline review.

Run structural checks without credentials:

    python dataset/check.py dataset/uz-andijan.jsonl

To regenerate, pass three keys via stdin:

    python dataset/generate.py path/to/output.jsonl

The generator resumes successful batches. Pass --fallback to run missing
batches on 3.5 or 3.6 Flash. Use only synthetic prompts.

The [curated Andijon additions](andijon-curated.jsonl) contain 20 hand-written
synthetic draft cases covering chat-versus-command, direct questions, focused
clarification and bounded handoffs. The dialect still needs native speaker
review. Use the [Gemini prompt](GEMINI-PROMPT.md) to generate more batches
with consistent intent, route and style labels. Keep review/evaluation examples
separate from future few-shot or training examples.
