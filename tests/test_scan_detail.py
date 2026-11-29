"""scan_detail columns, ManaBox vocabulary, and flags."""

from datetime import datetime

from nodoubt_scanner.export_csv import SCAN_DETAIL_COLUMNS, export_session
from nodoubt_scanner.models import ScanRow
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap
from tests.conftest import MANABOX_FIXTURE, read_csv


def test_scan_detail_columns_foil_vocabulary_and_flags(tmp_path, db):
    import csv

    # read_text() would turn CRLF into LF, so take the header from the raw bytes.
    manabox_header = MANABOX_FIXTURE.read_bytes().split(b"\r\n", 1)[0].decode("utf-8")
    assert next(csv.reader([manabox_header])) == list(SCAN_DETAIL_COLUMNS[:18])
    assert SCAN_DETAIL_COLUMNS[18:] == (
        "TCGplayer Product Id",
        "TCGplayer SKU",
        "Bin",
        "Scryfall USD (ref)",
        "Flags",
    )

    sku_map = SkuMap(db)
    # One known SKU so the normal row is not flagged.
    _seed(sku_map, "9900003", "Near Mint", False, "9910003")

    session = Session()
    session.add(
        _row(
            name="Corrupt Court Official",
            finish="normal",
            condition="near_mint",
            language="en",
            quantity=2,
            bin="2",
            tcgplayer_product_id="9900003",
            usd="1.00",
            usd_foil="2.00",
            added_at="2026-10-26T00:00:00Z",
        )
    )
    session.add(
        _row(
            scryfall_id="foil-card",
            name="Dai Li Indoctrination",
            collector_number="93",
            finish="foil",
            rarity="common",
            tcgplayer_product_id="649999",
            usd="0.10",
            usd_foil="2.00",
            added_at="2026-10-26T00:00:00Z",
        )
    )
    session.add(
        _row(
            scryfall_id="etched-card",
            name="Etched Example",
            collector_number="1",
            finish="etched",
            condition="lightly_played",
            language="ja",
            rarity="rare",
            tcgplayer_product_id="111",
            tcgplayer_etched_id="222",
            usd="1.00",
            usd_foil="1.50",
            usd_etched="3.00",
            low_confidence=True,
            added_at="2026-10-26T01:02:03Z",
        )
    )
    _detail_path = export_session(
        session, sku_map, tmp_path, when=datetime(2026, 10, 26, 9, 5)
    )[1]
    assert _detail_path.name == "scan_detail_20261026_0905.csv"
    rows = read_csv(_detail_path)
    assert list(rows[0].keys()) == list(SCAN_DETAIL_COLUMNS)

    normal, foil, etched = rows
    assert normal["Foil"] == "normal"
    assert normal["Condition"] == "near_mint"
    assert normal["Rarity"] == "common"
    assert normal["Quantity"] == "2"
    assert normal["Language"] == "en"
    assert normal["ManaBox ID"] == ""
    assert normal["Purchase price"] == ""
    assert normal["Misprint"] == "false"
    assert normal["Altered"] == "false"
    assert normal["Signed"] == "false"
    assert normal["Proxy"] == "false"
    assert normal["Purchase price currency"] == ""
    assert normal["Added"] == "2026-10-26T00:00:00Z"
    assert normal["TCGplayer Product Id"] == "9900003"
    assert normal["TCGplayer SKU"] == "9910003"
    assert normal["Bin"] == "2"
    assert normal["Scryfall USD (ref)"] == "1.00"
    assert normal["Flags"] == ""

    assert foil["Foil"] == "foil"
    assert foil["Condition"] == "near_mint"
    assert foil["Scryfall USD (ref)"] == "2.00"
    assert foil["Flags"] == "SKU unknown"
    assert foil["TCGplayer SKU"] == ""

    assert etched["Foil"] == "etched"
    assert etched["Condition"] == "lightly_played"
    assert etched["Language"] == "ja"
    assert etched["TCGplayer Product Id"] == "222"
    assert etched["TCGplayer SKU"] == ""
    assert etched["Scryfall USD (ref)"] == "3.00"
    assert etched["Flags"] == "non-English, etched, SKU unknown, low confidence"


def _seed(sku_map: SkuMap, product_id: str, condition: str, foil: bool, sku: str) -> None:
    with sku_map.db.lock:
        sku_map.db.conn.execute("BEGIN")
        sku_map._upsert(product_id, condition, foil, sku)
        sku_map.db.conn.commit()


def _row(**overrides) -> ScanRow:
    values = dict(
        scryfall_id="4692610e-d64c-438e-b5ad-0cf67fd57f1f",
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
        bin="2",
        tcgplayer_product_id="",
        tcgplayer_etched_id="",
        usd="",
        usd_foil="",
        usd_etched="",
        low_confidence=False,
        added_at="",
        has_card_faces=False,
    )
    values.update(overrides)
    return ScanRow(**values)
