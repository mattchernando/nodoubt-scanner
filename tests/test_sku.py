"""TCGplayer Id is the SKU from the map, never Scryfall's product id."""

from datetime import datetime

from nodoubt_scanner.export_csv import export_session
from nodoubt_scanner.models import row_from_card
from nodoubt_scanner.scryfall import card_from_scryfall
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap
from tests.conftest import LOCATIONS_FIXTURE, MANABOX_FIXTURE, STAGED_FIXTURE, read_csv


def test_locations_csv_seeds_sku_not_product_id(db, catalog):
    sku_map = SkuMap(db)
    result = sku_map.import_file(LOCATIONS_FIXTURE, catalog)
    assert result.upserted >= 8
    assert result.skipped == 0
    _assert_batch_skus(sku_map, catalog)
    # Bins from the locations file are offered to the picker.
    assert "A1" in sku_map.list_bins()


def test_past_staged_file_seeds_the_same_skus(db, catalog):
    sku_map = SkuMap(db)
    result = sku_map.import_file(STAGED_FIXTURE, catalog)
    assert result.skipped == 0
    assert result.upserted == 8
    _assert_batch_skus(sku_map, catalog)
    # The staged sample's Product Name for Yangchen is only the front face.
    # Import still keys the SKU by the Scryfall product id.
    assert sku_map.lookup("9900001", "Near Mint", False) == "9910001"
    assert sku_map.lookup("9900001", "Near Mint", False) != "9900001"


def test_unknown_sku_is_blank_and_flagged(tmp_path, db, catalog):
    sku_map = SkuMap(db)
    sku_map.import_file(LOCATIONS_FIXTURE, catalog)
    card = card_from_scryfall(
        {
            "id": "not-in-the-map",
            "name": "Not In Locations",
            "set": "zzz",
            "set_name": "Test Set",
            "collector_number": "1",
            "lang": "en",
            "finishes": ["nonfoil"],
            "rarity": "rare",
            "tcgplayer_id": 424242,
            "prices": {"usd": "1.00"},
        }
    )
    assert card is not None
    assert card.tcgplayer_id == "424242"
    session = Session()
    session.add(row_from_card(card, condition="near_mint", finish="normal", quantity=1))
    staged_path, detail_path = export_session(
        session, sku_map, tmp_path, when=datetime(2026, 11, 1, 8, 30)
    )
    staged = read_csv(staged_path)[0]
    detail = read_csv(detail_path)[0]
    assert staged["TCGplayer Id"] == ""
    assert staged["TCGplayer Id"] != "424242"
    assert detail["TCGplayer Product Id"] == "424242"
    assert detail["TCGplayer SKU"] == ""
    assert detail["Flags"] == "SKU unknown"
    # A card that is in the map still resolves, and not to its product id.
    known = catalog.get_by_set_code_and_number("tla", "92")
    assert known is not None
    assert sku_map.lookup(known.tcgplayer_id, "Near Mint", False) == "9910003"
    assert sku_map.lookup(known.tcgplayer_id, "Near Mint", False) != known.tcgplayer_id


def _assert_batch_skus(sku_map, catalog) -> None:
    manabox = read_csv(MANABOX_FIXTURE)
    staged = read_csv(STAGED_FIXTURE)
    for mana, expected in zip(manabox, staged):
        card = catalog.get_by_id(mana["Scryfall ID"])
        assert card is not None and card.tcgplayer_id
        foil = mana["Foil"] == "foil"
        sku = sku_map.lookup(card.tcgplayer_id, "Near Mint", foil)
        assert sku == expected["TCGplayer Id"], mana["Name"]
        assert sku != card.tcgplayer_id
