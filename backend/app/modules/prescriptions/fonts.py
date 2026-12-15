"""Fonts for PDF documents: Latin plus the major Indian scripts, from the bundled Noto Sans family.

A PDF font covers one script, so text is split into runs and each run is set in the matching font. Shaping
(vowel-sign reordering and conjuncts) is done by HarfBuzz through reportlab. Characters no bundled font
covers (other scripts, emoji) are printed as '?' so nothing fails or silently disappears.
"""

from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
BASE = "NotoSans"

# (first code point, last code point, font family)
SCRIPTS = (
    (0x0900, 0x097F, "NotoSansDevanagari"),
    (0xA8E0, 0xA8FF, "NotoSansDevanagari"),
    (0x0980, 0x09FF, "NotoSansBengali"),
    (0x0A00, 0x0A7F, "NotoSansGurmukhi"),
    (0x0A80, 0x0AFF, "NotoSansGujarati"),
    (0x0B00, 0x0B7F, "NotoSansOriya"),
    (0x0B80, 0x0BFF, "NotoSansTamil"),
    (0x0C00, 0x0C7F, "NotoSansTelugu"),
    (0x0C80, 0x0CFF, "NotoSansKannada"),
    (0x0D00, 0x0D7F, "NotoSansMalayalam"),
)
FAMILIES = (BASE, *dict.fromkeys(f for _, _, f in SCRIPTS))
JOINERS = (0x200C, 0x200D)  # zero-width (non-)joiner: must stay inside the run they shape
DANDAS = (0x0964, 0x0965)  # punctuation shared by several Indian scripts


@lru_cache(maxsize=1)
def register() -> dict[str, TTFont]:
    """Registers every family once per process and returns the regular faces."""
    faces: dict[str, TTFont] = {}
    for family in FAMILIES:
        for suffix, bold in (("Regular", 0), ("Bold", 1)):
            name = f"{family}-{suffix}" if bold else family
            font = TTFont(name, str(FONT_DIR / f"{family}-{suffix}.ttf"))
            pdfmetrics.registerFont(font)
            addMapping(family, bold, 0, name)
            addMapping(family, bold, 1, name)  # no italics bundled
            if not bold:
                faces[family] = font
    return faces


def _family_for(cp: int) -> str | None:
    for lo, hi, family in SCRIPTS:
        if lo <= cp <= hi:
            return family
    return None


def runs(text: str) -> list[tuple[str, str]]:
    """Splits text into (font family, text) runs. Spaces, digits and punctuation stay with the current run
    when that font has them, so shaping is not broken up needlessly."""
    faces = register()
    out: list[tuple[str, str]] = []
    current = BASE
    buf = ""
    for ch in text:
        cp = ord(ch)
        script = None if cp in DANDAS else _family_for(cp)
        if script:
            family = script
        elif cp in JOINERS or cp in DANDAS or (not ch.isalpha() and cp in faces[current].face.charToGlyph):
            family = current
        else:
            family = BASE
        if family != BASE or cp >= 0x20:
            if cp not in faces[family].face.charToGlyph and cp not in JOINERS and cp != 0x0A:
                ch = "?"
        if family != current and buf:
            out.append((current, buf))
            buf = ""
        current = family
        buf += ch
    if buf:
        out.append((current, buf))
    return out


def markup(value: object) -> str:
    """Escaped paragraph markup with the right font for each run."""
    text = "" if value is None else str(value)
    return "".join(
        escape(part) if family == BASE else f'<font face="{family}">{escape(part)}</font>'
        for family, part in runs(text)
    )
