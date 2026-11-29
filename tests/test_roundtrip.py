"""ManaBox fixture -> locations SKU map -> staged CSV, compared to the sample file.

The staged sample shortened one double-faced card to the front face. Both of
our exports keep the full Scryfall name. That row is listed below and is the
only Product Name difference.
"""

from datetime import datetime

from nodoubt_scanner.export_csv import export_session
from nodoubt_scanner.manabox import import_manabox
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap
from tests.conftest import (
    FIXTURES,
    LOCATIONS_FIXTURE,
    MANABOX_FIXTURE,
    STAGED_FIXTURE,
    TLA_SCRYFALL,
    assert_crlf_no_bom,
    read_csv,
    split_quoted_line,
)

COMPARE_COLUMNS = (
    "TCGplayer Id",
    "Product Line",
    "Set Name",
    "Product Name",
    "Number",
    "Rarity",
    "Condition",
    "Add to Quantity",
)

BLANK_COLUMNS = (
    "Title",
    "TCG Market Price",
    "TCG Direct Low",
    "TCG Low Price With Shipping",
    "TCG Low Price",
    "TCG Marketplace Price",
    "Photo URL",
)

# Known difference vs staged_import_20261026_tla.csv. The fixture stores only
# the front face. The Scryfall extract has no card_faces object for this card;
# its `name` is already "Front // Back", and that is what we export.
YANGCHEN_SCRYFALL_ID = "a60e8f23-90b2-4bc6-bd54-a95055556389"
YANGCHEN_FULL_NAME = "The Legend of Yangchen // Avatar Yangchen"
YANGCHEN_FIXTURE_NAME = "The Legend of Yangchen"


def test_manabox_round_trip_matches_staged_fixture(tmp_path, db, catalog):
    import json

    sku_map = SkuMap(db)
    imported = sku_map.import_file(LOCATIONS_FIXTURE, catalog)
    assert imported.upserted >= 8

    session = Session()
    assert import_manabox(MANABOX_FIXTURE, catalog, session) == 8
    assert len(session.rows) == 8

    when = datetime(2026, 10, 26, 15, 4)
    staged_path, detail_path = export_session(session, sku_map, tmp_path, when=when)
    assert staged_path.name == "tcgplayer_staged_20261026_1504.csv"
    assert detail_path.name == "scan_detail_20261026_1504.csv"

    staged_bytes = staged_path.read_bytes()
    fixture_bytes = STAGED_FIXTURE.read_bytes()
    assert staged_bytes.split(b"\r\n", 1)[0] == fixture_bytes.split(b"\r\n", 1)[0]
    assert_crlf_no_bom(staged_bytes)
    for line in staged_bytes.decode("utf-8").split("\r\n")[:-1]:
        assert len(split_quoted_line(line)) == 16

    exported = read_csv(staged_path)
    expected = read_csv(STAGED_FIXTURE)
    manabox = read_csv(MANABOX_FIXTURE)
    detail = read_csv(detail_path)
    scryfall = json.loads((FIXTURES / TLA_SCRYFALL.name).read_text(encoding="utf-8"))
    assert len(exported) == len(expected) == len(manabox) == len(detail) == 8

    name_differences = []
    foil_rows = 0
    for index, (mana, exp, got, side) in enumerate(zip(manabox, expected, exported, detail)):
        card = catalog.get_by_id(mana["Scryfall ID"])
        assert card is not None
        for column in COMPARE_COLUMNS:
            if column == "Product Name" and got[column] != exp[column]:
                name_differences.append(
                    {
                        "scryfall_id": mana["Scryfall ID"],
                        "number": got["Number"],
                        "set_name": got["Set Name"],
                        "exported_product_name": got["Product Name"],
                        "fixture_product_name": exp["Product Name"],
                    }
                )
                continue
            assert got[column] == exp[column], (
                f"row {index} {mana['Name']!r} {column}: {got[column]!r} != {exp[column]!r}"
            )
        for column in BLANK_COLUMNS:
            assert got[column] == "", f"row {index} {column} should be blank, got {got[column]!r}"
        assert got["Total Quantity"] == "0"
        assert got["TCGplayer Id"] != card.tcgplayer_id
        assert got["TCGplayer Id"] != ""
        assert side["Name"] == got["Product Name"]
        assert side["TCGplayer SKU"] == got["TCGplayer Id"]
        assert side["TCGplayer Product Id"] == card.tcgplayer_id
        assert side["TCGplayer Product Id"] != side["TCGplayer SKU"]
        assert side["Flags"] == ""
        assert side["Foil"] == mana["Foil"]
        assert side["Condition"] == "near_mint"
        assert side["Purchase price"] == ""
        prices = scryfall[f"{mana['Set code']}|{mana['Collector number']}"]["prices"]
        if mana["Foil"] == "foil":
            foil_rows += 1
            assert got["Condition"].endswith(" Foil")
            assert side["Scryfall USD (ref)"] == prices["usd_foil"]
        else:
            assert not got["Condition"].endswith(" Foil")
            assert side["Scryfall USD (ref)"] == prices["usd"]
        if mana["Scryfall ID"] == YANGCHEN_SCRYFALL_ID:
            assert got["Product Name"] == YANGCHEN_FULL_NAME
            assert side["Name"] == YANGCHEN_FULL_NAME
            assert exp["Product Name"] == YANGCHEN_FIXTURE_NAME

    assert foil_rows == 2
    assert name_differences == [
        {
            "scryfall_id": YANGCHEN_SCRYFALL_ID,
            "number": "27",
            "set_name": "Avatar: The Last Airbender",
            "exported_product_name": YANGCHEN_FULL_NAME,
            "fixture_product_name": YANGCHEN_FIXTURE_NAME,
        }
    ]
