"""Validated collaboration hints carried outside the visible Telegram answer."""

import re

ROLE_HINT = "[[peer:ROLE]]"
OWNER_HINT = "[[owner:decision]]"
HINT = re.compile(r"\[\[(peer|owner):([a-z_]+)\]\]", re.I | re.ASCII)
AUTO_PEER_GAP = 12 * 60
AUTO_PEER_DAILY_LIMIT = 5
OWNER_PING_GAP = 10 * 60


def extract_hint(text):
    """Act only on one unambiguous hint on a line by itself."""
    first, last = text.split("\n", 1)[0].strip(), text.rsplit("\n", 1)[-1].strip()
    matched = HINT.fullmatch(first) or HINT.fullmatch(last)
    visible = HINT.sub("", text).strip()
    if matched and len(HINT.findall(text)) == 1:
        return visible, matched[1].lower(), matched[2].lower()
    return visible, "", ""
