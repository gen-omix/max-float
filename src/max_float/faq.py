"""Build the FAQ page, ui/faq.html, from its source, ui/faq.tex.html, by turning
each formula's LaTeX into MathML, which browsers draw with no script, and giving
each figure's address its contents' hash, so a changed figure is never shown
from a browser's cache.

    uv run python -m max_float.faq

In the source, <texblock>…</texblock> is a formula on its own line and
<tex>…</tex> one inside a sentence. Edit the source, never faq.html, and build
again after a figure changes.
"""

import hashlib
import re
from pathlib import Path

from latex2mathml.converter import convert

UI = Path(__file__).parent / "ui"
SOURCE = UI / "faq.tex.html"
PAGE = UI / "faq.html"
FIGURES = UI / "figures"
BLOCK = re.compile(r"<texblock>(.*?)</texblock>", re.DOTALL)
INLINE = re.compile(r"<tex>(.*?)</tex>", re.DOTALL)
FIGURE = re.compile(r'src="/figures/([^"?]+)"')


def versioned(name: str) -> str:
    """A figure's address, with the start of its contents' hash."""
    digest = hashlib.sha256((FIGURES / name).read_bytes()).hexdigest()[:10]
    return f'src="/figures/{name}?v={digest}"'


def build(source: str) -> str:
    """The page, with every formula in the source as MathML and every figure's
    address versioned."""
    page = BLOCK.sub(
        lambda found: convert(found.group(1).strip(), display="block"), source
    )
    page = INLINE.sub(lambda found: convert(found.group(1).strip()), page)
    return FIGURE.sub(lambda found: versioned(found.group(1)), page)


def main() -> None:
    PAGE.write_text(build(SOURCE.read_text()))


if __name__ == "__main__":
    main()
