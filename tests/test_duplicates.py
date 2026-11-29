"""A duplicate scan adds quantity instead of a new row."""

from nodoubt_scanner.models import ScanRow
from nodoubt_scanner.session import Session


def test_duplicate_scan_increments_qty_and_does_not_add_a_row():
    session = Session()
    session.add(_row(quantity=1))
    session.add(_row(quantity=1))
    assert len(session.rows) == 1
    assert session.rows[0].quantity == 2
    assert session.card_count == 2


def test_different_bin_condition_finish_or_language_does_not_merge():
    session = Session()
    session.add(_row(bin="1"))
    session.add(_row(bin="2"))
    session.add(_row(bin="1", condition="lightly_played"))
    session.add(_row(bin="1", finish="foil"))
    session.add(_row(bin="1", language="ja"))
    assert len(session.rows) == 5
    assert session.rows[0].quantity == 1


def _row(**overrides) -> ScanRow:
    values = dict(
        scryfall_id="same-printing",
        name="Corrupt Court Official",
        set_code="tla",
        set_name="Avatar: The Last Airbender",
        collector_number="92",
        finish="normal",
        rarity="common",
        type_line="",
        quantity=1,
        condition="near_mint",
        language="en",
        bin="1",
        tcgplayer_product_id="9900003",
        tcgplayer_etched_id="",
        usd="0.11",
        usd_foil="",
        usd_etched="",
    )
    values.update(overrides)
    return ScanRow(**values)
