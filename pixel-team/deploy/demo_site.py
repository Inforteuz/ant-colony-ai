"""Build a sandboxed static preview from an owner-reviewed HTML draft."""

import hashlib
import os
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

SOURCE = Path("source.html")
TESTED = Path("tested.sha256")
BUILD = Path("build/index.html")
LIVE = Path("preview/index.html")
PREVIOUS = Path("previous.html")
MAX_BYTES = 64_000
AVAILABLE_TAGS = {
    "html",
    "head",
    "title",
    "meta",
    "style",
    "body",
    "main",
    "header",
    "footer",
    "nav",
    "section",
    "article",
    "aside",
    "div",
    "span",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "ul",
    "ol",
    "li",
    "strong",
    "em",
    "b",
    "i",
    "small",
    "blockquote",
    "pre",
    "code",
    "a",
    "br",
    "hr",
    "table",
    "caption",
    "thead",
    "tbody",
    "tfoot",
    "th",
    "tr",
    "td",
    "figure",
    "figcaption",
    "dl",
    "dt",
    "dd",
}
ATTRS = {
    "id",
    "class",
    "lang",
    "style",
    "role",
    "charset",
    "name",
    "content",
    "scope",
    "colspan",
    "rowspan",
}
DEMO = """<!doctype html>
<html lang="uz">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pixel Team sinovi</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#10221e;color:#ecf7e4;font:18px system-ui}
main{width:min(34rem,82vw);padding:2rem;border:1px solid #4f796b;border-radius:1rem;background:#17332a}
h1{font-size:clamp(2rem,7vw,3.25rem);line-height:1.1;margin:.25rem 0 1rem}
p{line-height:1.6;color:#c7dfd0}
</style></head>
<body><main><h1>Staging ishlayapti</h1>
<p>Pixel Team bu sahifani tayyorladi, tekshirdi va sinov muhitiga chiqardi.</p>
</main></body></html>
"""


class StaticPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()

    def handle_starttag(self, tag, attrs):
        if tag not in AVAILABLE_TAGS:
            raise ValueError(f"Static preview ichida ruxsat etilmagan teg: {tag}")
        for attr, value in attrs:
            if attr in ATTRS or attr.startswith("aria-"):
                continue
            if tag == "a" and attr == "href" and value and value.startswith("#"):
                continue
            raise ValueError(f"Static preview ichida ruxsat etilmagan atribut: {attr}")
        self.tags.add(tag)


def validate(source):
    if not source or len(source) > MAX_BYTES:
        raise ValueError("HTML manbasi 1–64000 bayt bo‘lishi kerak.")
    parser = StaticPage()
    parser.feed(source.decode("utf-8"))
    parser.close()
    if not {"html", "head", "title", "body", "h1"}.issubset(parser.tags):
        raise ValueError("HTML ichida html, head, title, body va h1 kerak.")


def replace(path, content):
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def digest(source):
    return hashlib.sha256(source).hexdigest().encode()


def prepare():
    source = sys.stdin.buffer.read(MAX_BYTES + 1) or DEMO.encode()
    validate(source)
    replace(SOURCE, source)
    print(f"HTML manbasi saqlandi ({len(source)} bayt).")


def test():
    source = SOURCE.read_bytes()
    validate(source)
    replace(TESTED, digest(source))
    print("HTML tuzilishi va statik sahifa cheklovlari tekshirildi.")


def checked_source():
    source = SOURCE.read_bytes()
    if not TESTED.is_file() or TESTED.read_bytes() != digest(source):
        raise ValueError("Avval joriy manbani QA tekshiruvidan o‘tkazing.")
    return source


def build():
    source = checked_source()
    replace(BUILD, source)
    print(f"Build tayyor. SHA-256: {digest(source).decode()}")


def publish():
    artifact = checked_source()
    if not BUILD.is_file() or BUILD.read_bytes() != artifact:
        raise ValueError("Avval joriy manbaning build’ini tayyorlang.")
    if LIVE.is_file() and LIVE.read_bytes() != artifact:
        replace(PREVIOUS, LIVE.read_bytes())
    replace(LIVE, artifact)
    print(f"Staging sahifasi chiqarildi. SHA-256: {digest(artifact).decode()}")


def rollback():
    prior = PREVIOUS.read_bytes()
    validate(prior)
    replace(LIVE, prior)
    print(f"Oldingi reliz tiklandi. SHA-256: {digest(prior).decode()}")


COMMANDS = {
    "prepare": prepare,
    "test": test,
    "build": build,
    "publish": publish,
    "rollback": rollback,
}

if __name__ == "__main__":
    try:
        COMMANDS[sys.argv[1]]()
    except (FileNotFoundError, KeyError, IndexError):
        sys.exit("Oldingi bosqich uchun kerakli fayl topilmadi.")
    except ValueError as error:
        sys.exit(str(error))
