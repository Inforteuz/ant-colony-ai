"""Render Markdown into the small HTML vocabulary supported by Telegram."""

from html import escape
import re
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("strikethrough")
INLINE_TAGS = {
    "strong_open": "<b>",
    "strong_close": "</b>",
    "em_open": "<i>",
    "em_close": "</i>",
    "s_open": "<s>",
    "s_close": "</s>",
    "softbreak": "\n",
    "hardbreak": "\n",
}
AT_MENTION = re.compile(r"(?<![\w@])@(?=[a-zA-Z0-9_]{5,32}\b)")


def neutralize_mentions(text):
    return AT_MENTION.sub("@\u2060", text)


def inline(tokens):
    output, links = [], []
    for token in tokens:
        kind = token.type
        if kind in INLINE_TAGS:
            output.append(INLINE_TAGS[kind])
        elif kind == "code_inline":
            output.append(f"<code>{escape(token.content, quote=False)}</code>")
        elif kind == "link_open":
            href = token.attrGet("href") or ""
            try:
                parsed = urlsplit(href)
                safe = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
            except ValueError:
                safe = False
            links.append(safe)
            if safe:
                output.append(f'<a href="{escape(href)}">')
        elif kind == "link_close":
            if links.pop():
                output.append("</a>")
        else:
            output.append(escape(neutralize_mentions(token.content), quote=False))
    return "".join(output)


def telegram_text(text):
    """Keep within Telegram's UTF-16 limit before adding formatting."""
    return text.encode("utf-16-le")[:7800].decode("utf-16-le", errors="ignore")


def telegram_html(text):
    output, lists = [], []
    for token in MARKDOWN.parse(text):
        kind = token.type
        if kind == "inline":
            output.append(inline(token.children or []))
        elif kind in {"fence", "code_block"}:
            output.append(f"<pre>{escape(token.content.rstrip(), quote=False)}</pre>\n")
        elif kind in {"bullet_list_open", "ordered_list_open"}:
            lists.append(
                int(token.attrGet("start") or 1)
                if kind == "ordered_list_open"
                else None
            )
        elif kind in {"bullet_list_close", "ordered_list_close"}:
            lists.pop()
            if not lists:
                output.append("\n")
        elif kind == "list_item_open":
            number = lists[-1]
            output.append(
                "  " * (len(lists) - 1)
                + (f"{number}. " if number is not None else "• ")
            )
            if number is not None:
                lists[-1] += 1
        elif kind == "heading_open":
            output.append("<b>")
        elif kind == "heading_close":
            output.append("</b>\n")
        elif kind == "blockquote_open":
            output.append("<blockquote>")
        elif kind == "blockquote_close":
            output.append("</blockquote>\n")
        elif kind == "paragraph_close":
            output.append("\n" if lists else "\n\n")
        elif kind == "hr":
            output.append("────────\n")
    return "".join(output).strip() or escape(text, quote=False)
