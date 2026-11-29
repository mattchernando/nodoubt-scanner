"""Turn OCR text from a card into a title, a set code, a collector number, and a language.

Modern frames print two lines at the bottom left, for example::

    107/281 M
    DMU • EN  CHRIS RAHN

or, since 2023, ``C 0122`` over ``MH3 • EN  ZOLTAN BOROS``. OCR often drops
the bullet, glues the language to the artist, or swaps look-alike characters,
so every reader here is forgiving and the matcher checks the result against
the catalog.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Printed language code -> Scryfall ``lang``.
PRINTED_LANGUAGES = {
    "EN": "en",
    "JP": "ja",
    "FR": "fr",
    "DE": "de",
    "ES": "es",
    "IT": "it",
    "PT": "pt",
    "KR": "ko",
    "RU": "ru",
    "CS": "zhs",
    "CT": "zht",
    "PH": "ph",
}

_LANG_GROUP = "|".join(PRINTED_LANGUAGES)
_SET_LINE = re.compile(rf"^([A-Z0-9]{{3,5}}?)[^A-Z0-9]{{0,3}}({_LANG_GROUP})")
_NUMBER = re.compile(r"(?<![A-Za-z0-9])(\d{1,4})([a-z★]?)(?:\s*/\s*\d{1,4})?(?![A-Za-z0-9])")
_RARITY_PREFIX = re.compile(r"^[CURMLTS]\s*(?=\d)")

# Characters OCR mixes up in a set code.
_LOOK_ALIKES = {
    "0": "O",
    "O": "0",
    "1": "I",
    "I": "1",
    "5": "S",
    "S": "53",
    "3": "S",
    "8": "B",
    "B": "8",
    "2": "Z",
    "Z": "2",
    "6": "G",
    "G": "6",
}


@dataclass(frozen=True)
class CollectorInfo:
    """What the bottom-left lines say. ``set_codes`` are guesses, best first."""

    set_codes: tuple[str, ...] = ()
    number: str | None = None
    language: str | None = None


def parse_collector_lines(texts: list[str]) -> CollectorInfo:
    """Read the set code, collector number, and language out of the bottom-left text."""
    set_codes: list[str] = []
    language: str | None = None
    number: str | None = None
    for raw in texts:
        text = raw.strip()
        if not text:
            continue
        # An artist line such as "STEVEN BELLEDIN" also fits the pattern, so
        # every fit is kept and the matcher checks each against the catalog.
        match = _SET_LINE.match(text.upper().replace(" ", ""))
        if match and not match.group(1).isdigit():
            code = match.group(1).lower()
            if code not in set_codes:
                set_codes.append(code)
            if language is None:
                language = PRINTED_LANGUAGES[match.group(2)]
            continue
        if number is None:
            number = _collector_number(text)
    return CollectorInfo(set_codes=tuple(set_codes), number=number, language=language)


def _collector_number(text: str) -> str | None:
    cleaned = _RARITY_PREFIX.sub("", text.strip())
    match = _NUMBER.search(cleaned)
    if match is None:
        return None
    digits = match.group(1).lstrip("0") or "0"
    return digits + match.group(2)


def set_code_variants(set_code: str) -> list[str]:
    """The code as read, then every code one look-alike swap away."""
    code = set_code.lower()
    variants = [code]
    upper = set_code.upper()
    for index, char in enumerate(upper):
        for swap in _LOOK_ALIKES.get(char, ""):
            candidate = (upper[:index] + swap + upper[index + 1 :]).lower()
            if candidate not in variants:
                variants.append(candidate)
    return variants


def clean_title(fragments: list[tuple[float, str]]) -> str:
    """Join title-bar fragments left to right and drop the mana cost.

    ``fragments`` are (x position, text) pairs. OCR returns the words of one
    line in no fixed order, and reads the mana symbols as stray digits.
    """
    words: list[str] = []
    for _x, text in sorted(fragments, key=lambda pair: pair[0]):
        for word in text.replace("’", "'").split():
            if not any(char.isalpha() for char in word):
                continue
            if len(word) == 1 and word not in {"A", "a", "I"}:
                continue
            words.append(word)
    return " ".join(words).strip(" .,-_|")
