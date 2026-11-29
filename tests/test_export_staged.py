"""Staged CSV header, quoting, CRLF, and filename."""

from datetime import datetime

from nodoubt_scanner.export_csv import STAGED_COLUMNS, export_session
from nodoubt_scanner.models import ScanRow
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap
from tests.conftest import STAGED_FIXTURE, assert_crlf_no_bom, split_quoted_line


def test_staged_header_is_byte_identical_and_every_field_is_quoted(tmp_path, db):
    session = Session()
    session.add(
        _row(
            name='June, "Bounty" Hunter',
            collector_number="106",
        )
    )
    when = datetime(2026, 10, 26, 15, 4)
    staged_path, _detail = export_session(session, SkuMap(db), tmp_path, when=when)

    assert staged_path.name == "tcgplayer_staged_20261026_1504.csv"
    data = staged_path.read_bytes()
    fixture_header = STAGED_FIXTURE.read_bytes().split(b"\r\n", 1)[0]
    assert data.split(b"\r\n", 1)[0] == fixture_header
    assert_crlf_no_bom(data)

    text = data.decode("utf-8")
    lines = text.split("\r\n")
    assert lines[-1] == ""
    header = split_quoted_line(lines[0])
    body = split_quoted_line(lines[1])
    assert header == list(STAGED_COLUMNS)
    assert len(body) == 16
    assert body[3] == 'June, "Bounty" Hunter'
    # The raw line keeps the comma inside quotes and doubles the inner quote.
    assert '"June, ""Bounty"" Hunter"' in lines[1]


def test_price_columns_title_and_photo_are_blank_and_total_quantity_is_zero(tmp_path, db):
    session = Session()
    session.add(_row(usd="9.99", usd_foil="12.00", quantity=4))
    staged_path, _detail = export_session(
        session, SkuMap(db), tmp_path, when=datetime(2026, 1, 2, 3, 4)
    )
    from tests.conftest import read_csv

    row = read_csv(staged_path)[0]
    for column in (
        "Title",
        "TCG Market Price",
        "TCG Direct Low",
        "TCG Low Price With Shipping",
        "TCG Low Price",
        "TCG Marketplace Price",
        "Photo URL",
    ):
        assert row[column] == "", column
    assert row["Total Quantity"] == "0"
    assert row["Add to Quantity"] == "4"
    assert row["Product Line"] == "Magic"
    # The reference price must not leak into the staged file.
    assert "9.99" not in staged_path.read_text(encoding="utf-8")
    assert staged_path.name == "tcgplayer_staged_20260102_0304.csv"


def _row(**overrides) -> ScanRow:
    values = dict(
        scryfall_id="abc",
        name="Example Card",
        set_code="tla",
        set_name="Avatar: The Last Airbender",
        collector_number="1",
        finish="normal",
        rarity="common",
        type_line="Creature — Human",
        quantity=1,
        condition="near_mint",
        language="en",
        bin="2",
        tcgplayer_product_id="9900003",
        tcgplayer_etched_id="",
        usd="0.11",
        usd_foil="0.13",
        usd_etched="",
    )
    values.update(overrides)
    return ScanRow(**values)
