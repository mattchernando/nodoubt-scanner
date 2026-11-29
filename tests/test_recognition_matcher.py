"""Matching OCR'd text and a capture to one Scryfall printing."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from nodoubt_scanner.models import Card
from nodoubt_scanner.recognition.matcher import (
    AUTO_ADD_CONFIDENCE,
    NameIndex,
    Recognizer,
)
from nodoubt_scanner.recognition.ocr import OcrLine

BLANK = np.zeros((680, 488, 3), np.uint8)


class ScriptedOcr:
    """Returns one scripted answer per call: title, then collector lines, per view."""

    def __init__(self, *answers: list[str]):
        self.answers = list(answers)
        self.calls = 0

    def read(self, image) -> list[OcrLine]:
        index = self.calls
        self.calls += 1
        texts = self.answers[index] if index < len(self.answers) else []
        return [
            OcrLine(text=text, score=0.9, x=float(position * 100), y=float(position * 40))
            for position, text in enumerate(texts)
        ]


def _card(name: str, set_code: str, number: str, *, lang: str = "en", ident: str = "") -> Card:
    return Card(
        scryfall_id=ident or f"{set_code}-{number}-{lang}",
        name=name,
        set_code=set_code,
        set_name=set_code.upper(),
        collector_number=number,
        lang=lang,
        finishes=("nonfoil",),
        rarity="rare",
        tcgplayer_id=None,
        tcgplayer_etched_id=None,
        image_uris={},
        card_faces=(),
        usd=None,
        usd_foil=None,
        usd_etched=None,
        type_line="",
    )


class MemoryCatalog:
    def __init__(self, cards: list[Card], images: dict[str, np.ndarray] | None = None, folder: Path | None = None):
        self.cards = cards
        self.images = images or {}
        self.folder = folder

    def card_count(self) -> int:
        return len(self.cards)

    def all_names(self) -> list[str]:
        return sorted({card.name for card in self.cards})

    def printings_by_name(self, name: str) -> list[Card]:
        found = [card for card in self.cards if card.name.lower() == name.lower()]
        return sorted(found, key=lambda card: (card.lang != "en", card.set_code, card.collector_number))

    def get_by_set_code_and_number(self, set_code: str, collector_number: str) -> Card | None:
        for card in self.cards:
            if card.set_code == set_code.lower() and card.collector_number == collector_number:
                return card
        return None

    def cache_image(self, card: Card, size: str = "small") -> Path | None:
        image = self.images.get(card.scryfall_id)
        if image is None or self.folder is None:
            return None
        path = self.folder / f"{card.scryfall_id}.png"
        cv2.imwrite(str(path), image)
        return path


SHEOLDRED = _card("Sheoldred, the Apocalypse", "dmu", "107")
SHEOLDRED_PROMO = _card("Sheoldred, the Apocalypse", "pdmu", "107p")
SHEOLDRED_BORDERLESS = _card("Sheoldred, the Apocalypse", "dmu", "290")
DISCHARGE = _card("Galvanic Discharge", "mh3", "122")
OFFICIAL = _card("Corrupt Court Official", "tla", "92")
YANGCHEN = _card("The Legend of Yangchen // Avatar Yangchen", "tla", "27")
CATALOG = [SHEOLDRED, SHEOLDRED_PROMO, SHEOLDRED_BORDERLESS, DISCHARGE, OFFICIAL, YANGCHEN]


def _recognize(*answers: list[str], catalog: MemoryCatalog | None = None):
    recognizer = Recognizer(catalog or MemoryCatalog(CATALOG), ScriptedOcr(*answers))
    return recognizer.recognize(BLANK)


def test_set_code_and_number_pick_the_exact_printing():
    result = _recognize(["Sheoldred, the Apocalypse", "2"], ["107/281 M", "DMU • EN CHRIS RAHN"])
    assert result.card is SHEOLDRED
    assert result.is_confident
    assert result.language == "en"


def test_misread_set_code_is_corrected_when_the_title_agrees():
    result = _recognize(["Galvanic Discharge"], ["C0122", "MHSENZoLtAN Boros"])
    assert result.card is DISCHARGE
    assert result.is_confident


def test_set_code_and_number_alone_are_not_enough_to_auto_add():
    result = _recognize([], ["C 0092", "TLA • EN"])
    assert result.card is OFFICIAL
    assert 0 < result.confidence < AUTO_ADD_CONFIDENCE


def test_title_and_number_pick_among_printings():
    result = _recognize(["Sheoldred, the Apocalypse"], ["290/281"])
    assert result.card is SHEOLDRED_BORDERLESS
    assert result.is_confident
    assert SHEOLDRED in result.candidates


def test_title_with_a_single_printing_is_confident():
    result = _recognize(["Corrupt Court 0fficial"], [])
    assert result.card is OFFICIAL
    assert result.is_confident


def test_title_with_several_printings_waits_for_a_pick():
    result = _recognize(["Sheoldred, the Apocalypse"], [])
    assert result.card is not None
    assert not result.is_confident
    assert sorted(card.scryfall_id for card in result.candidates) == sorted(
        card.scryfall_id for card in (SHEOLDRED, SHEOLDRED_PROMO, SHEOLDRED_BORDERLESS)
    )


def test_front_face_of_a_two_sided_card_matches_the_full_name():
    result = _recognize(["The Legend of Yangchen"], ["R 0027", "TLA • EN"])
    assert result.card is YANGCHEN
    assert result.is_confident


def test_nothing_readable_matches_nothing():
    result = _recognize([], [], [], [])
    assert result.card is None
    assert result.confidence == 0
    assert result.candidates == []


def test_unknown_title_matches_nothing():
    result = _recognize(["Completely Unknown Thing"], [])
    assert result.card is None


def test_upside_down_card_is_read_on_the_second_view():
    result = _recognize([], [], ["Galvanic Discharge"], ["C 0122", "MH3 • EN"])
    assert result.card is DISCHARGE
    assert result.is_confident


def test_wrong_set_and_number_do_not_override_the_title():
    result = _recognize(["Galvanic Discharge"], ["C 0092", "TLA • EN"])
    assert result.card is DISCHARGE


def test_non_english_printing_is_preferred_when_the_card_says_so():
    japanese = _card("Galvanic Discharge", "mh3", "122", lang="ja")
    catalog = MemoryCatalog(CATALOG + [japanese])
    result = _recognize(["Galvanic Discharge"], ["C 0122", "XXX • JP"], catalog=catalog)
    assert result.card is japanese
    assert result.language == "ja"


def _picture(seed: int) -> np.ndarray:
    random = np.random.default_rng(seed)
    blocks = random.integers(0, 255, size=(17, 12, 3), dtype=np.uint8)
    return cv2.resize(blocks, (488, 680), interpolation=cv2.INTER_NEAREST)


def test_image_ranking_picks_the_printing_that_looks_like_the_capture(tmp_path):
    images = {
        SHEOLDRED.scryfall_id: _picture(1),
        SHEOLDRED_PROMO.scryfall_id: _picture(2),
        SHEOLDRED_BORDERLESS.scryfall_id: _picture(3),
    }
    catalog = MemoryCatalog(CATALOG, images, tmp_path)
    recognizer = Recognizer(catalog, ScriptedOcr(["Sheoldred, the Apocalypse"], []))
    result = recognizer.recognize(_picture(3))
    assert result.card is SHEOLDRED_BORDERLESS
    assert result.is_confident


def test_same_art_printings_are_not_auto_added(tmp_path):
    same = _picture(7)
    images = {
        SHEOLDRED.scryfall_id: same,
        SHEOLDRED_PROMO.scryfall_id: same.copy(),
        SHEOLDRED_BORDERLESS.scryfall_id: _picture(3),
    }
    catalog = MemoryCatalog(CATALOG, images, tmp_path)
    recognizer = Recognizer(catalog, ScriptedOcr(["Sheoldred, the Apocalypse"], []))
    result = recognizer.recognize(same)
    assert result.card in (SHEOLDRED, SHEOLDRED_PROMO)
    assert not result.is_confident


def test_name_index_scores():
    index = NameIndex(["Sol Ring", "The Legend of Yangchen // Avatar Yangchen"])
    assert index.best("sol ring") == ("Sol Ring", 1.0)
    name, score = index.best("So1 Ring")
    assert name == "Sol Ring" and 0.8 < score < 1.0
    assert index.best("Avatar Yangchen")[0] == "The Legend of Yangchen // Avatar Yangchen"
    assert index.best("ab") == (None, 0.0)
