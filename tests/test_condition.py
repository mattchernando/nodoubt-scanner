"""TCGplayer condition strings, including the foil suffix."""

import pytest

from nodoubt_scanner.export_csv import staged_row
from nodoubt_scanner.models import ScanRow, staged_condition, tcgplayer_rarity

CONDITION_CASES = [
    ("near_mint", "normal", "Near Mint"),
    ("lightly_played", "normal", "Lightly Played"),
    ("moderately_played", "normal", "Moderately Played"),
    ("heavily_played", "normal", "Heavily Played"),
    ("damaged", "normal", "Damaged"),
    ("near_mint", "foil", "Near Mint Foil"),
    ("lightly_played", "foil", "Lightly Played Foil"),
    ("moderately_played", "foil", "Moderately Played Foil"),
    ("heavily_played", "foil", "Heavily Played Foil"),
    ("damaged", "foil", "Damaged Foil"),
    # Etched is flagged on the detail file. It does not take the " Foil" suffix.
    ("near_mint", "etched", "Near Mint"),
]


@pytest.mark.parametrize(("condition", "finish", "expected"), CONDITION_CASES)
def test_condition_strings(condition, finish, expected):
    assert staged_condition(condition, finish) == expected
    row = _row(condition=condition, finish=finish)
    exported = staged_row(row, sku="111")
    # Condition is the 8th staged column.
    assert exported[7] == expected


def test_foil_suffix_is_exactly_space_foil():
    assert staged_condition("near_mint", "foil") == "Near Mint Foil"
    assert staged_condition("near_mint", "foil").endswith(" Foil")
    assert "Foil" not in staged_condition("near_mint", "normal")


def test_basic_land_rarity_is_land():
    assert tcgplayer_rarity("common", "Basic Land — Island") == "Land"
    assert tcgplayer_rarity("common", "Basic Snow Land — Forest") == "Land"
    assert tcgplayer_rarity("common", "Creature — Elf") == "Common"
    assert tcgplayer_rarity("mythic", "") == "Mythic"


def _row(**overrides) -> ScanRow:
    values = dict(
        scryfall_id="card",
        name="Example",
        set_code="tla",
        set_name="Avatar: The Last Airbender",
        collector_number="1",
        finish="normal",
        rarity="common",
        type_line="",
        quantity=1,
        condition="near_mint",
        language="en",
        bin="",
        tcgplayer_product_id="9900003",
        tcgplayer_etched_id="",
        usd="0.11",
        usd_foil="0.13",
        usd_etched="",
    )
    values.update(overrides)
    return ScanRow(**values)
