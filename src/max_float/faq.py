"""Build the FAQ page, ui/faq.html, from its source, ui/faq.tex.html, by turning
each formula's LaTeX into MathML, which browsers draw with no script.

    uv run python -m max_float.faq

In the source, <texblock>…</texblock> is a formula on its own line and
<tex>…</tex> one inside a sentence. Edit the source, never faq.html.
"""

import re
from pathlib import Path

from latex2mathml.converter import convert

UI = Path(__file__).parent / "ui"
SOURCE = UI / "faq.tex.html"
PAGE = UI / "faq.html"
BLOCK = re.compile(r"<texblock>(.*?)</texblock>", re.DOTALL)
INLINE = re.compile(r"<tex>(.*?)</tex>", re.DOTALL)


def build(source: str) -> str:
    """The page, with every formula in the source as MathML."""
    page = BLOCK.sub(
        lambda found: convert(found.group(1).strip(), display="block"), source
    )
    return INLINE.sub(lambda found: convert(found.group(1).strip()), page)


def main() -> None:
    PAGE.write_text(build(SOURCE.read_text()))


if __name__ == "__main__":
    main()
