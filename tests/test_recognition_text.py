"""Reading the title and the bottom-left lines out of OCR text."""

from __future__ import annotations

import pytest

from nodoubt_scanner.recognition.textparse import (
    clean_title,
    parse_collector_lines,
    set_code_variants,
)


@pytest.mark.parametrize(
    ("lines", "set_codes", "number", "language"),
    [
        (["107/281 M", "DMU • EN CHRIS RAHN"], ("dmu",), "107", "en"),
        (["107/281", "M", "DMU-ENCHRIS RAHN"], ("dmu",), "107", "en"),
        (["C 0122", "MH3 EN ZolTAN BoROs"], ("mh3",), "122", "en"),
        (["C0122", "MHSENZoLtAN Boros"], ("mhs",), "122", "en"),
        (["C 0092", "TLA · EN"], ("tla",), "92", "en"),
        (["R 0001", "WOE • JP ARTIST"], ("woe",), "1", "ja"),
        (["041/274 U", "M21 • DE"], ("m21",), "41", "de"),
        (["107p", "PDMU • EN"], ("pdmu",), "107p", "en"),
    ],
)
def test_collector_lines(lines, set_codes, number, language):
    info = parse_collector_lines(lines)
    assert info.set_codes == set_codes
    assert info.number == number
    assert info.language == language


def test_garbage_gives_nothing():
    info = parse_collector_lines(["DO,", "dsoud uasaa unauo", ""])
    assert info.set_codes == ()
    assert info.number is None
    assert info.language is None


def test_an_artist_line_does_not_hide_the_real_set_code():
    info = parse_collector_lines(["C 0045", "STEVEN BELLEDIN", "BLB • EN"])
    assert "blb" in info.set_codes
    assert info.number == "45"


def test_a_number_is_not_taken_from_inside_a_word():
    assert parse_collector_lines(["DO3", "Prosp"]).number is None


def test_set_code_variants_cover_look_alikes():
    assert set_code_variants("MHS")[0] == "mhs"
    assert "mh3" in set_code_variants("MHS")
    assert "m21" in set_code_variants("M2I")
    assert "one" in set_code_variants("0NE")
    assert set_code_variants("dmu") == ["dmu"]


def test_title_fragments_are_joined_left_to_right():
    assert clean_title([(300.0, "Discharge"), (80.0, "Galvanic")]) == "Galvanic Discharge"


def test_mana_cost_is_dropped_from_the_title():
    assert clean_title([(60.0, "Sheoldred, the Apocalypse"), (700.0, "2"), (740.0, "18")]) == (
        "Sheoldred, the Apocalypse"
    )


def test_title_keeps_short_real_words():
    assert clean_title([(10.0, "A Killer Among Us")]) == "A Killer Among Us"
    assert clean_title([]) == ""
