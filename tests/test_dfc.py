"""Double-faced cards keep the full Scryfall name in both exports."""

from datetime import datetime

from nodoubt_scanner.export_csv import export_session
from nodoubt_scanner.models import export_name, row_from_card
from nodoubt_scanner.scryfall import card_from_scryfall
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap
from tests.conftest import TLA_SCRYFALL, read_csv


def test_double_faced_card_exports_full_name_in_both_files(tmp_path, db):
    import json

    raw = json.loads(TLA_SCRYFALL.read_text(encoding="utf-8"))
    source = dict(raw["tla|27"])
    assert source["name"] == "The Legend of Yangchen // Avatar Yangchen"
    assert "card_faces" not in source
    source["lang"] = "en"
    source["card_faces"] = [
        {
            "name": "The Legend of Yangchen",
            "image_uris": {"small": "https://example.test/yangchen-front.jpg"},
        },
        {
            "name": "Avatar Yangchen",
            "image_uris": {"small": "https://example.test/yangchen-back.jpg"},
        },
    ]

    card = card_from_scryfall(source)
    assert card is not None
    assert card.has_card_faces
    assert card.name == "The Legend of Yangchen // Avatar Yangchen"
    assert export_name(card) == "The Legend of Yangchen // Avatar Yangchen"
    assert export_name(card) != "The Legend of Yangchen"
    # Images live on the faces in the real bulk file. Use the front face.
    assert card.image_uris["small"] == "https://example.test/yangchen-front.jpg"

    plain = card_from_scryfall(raw["tla|92"])
    assert plain is not None
    assert plain.has_card_faces is False
    assert export_name(plain) == "Corrupt Court Official"
    assert " // " not in export_name(plain)

    session = Session()
    session.add(
        row_from_card(
            card,
            condition="near_mint",
            finish="normal",
            quantity=1,
            language="en",
            bin="2",
        )
    )
    staged_path, detail_path = export_session(
        session,
        SkuMap(db),
        tmp_path,
        when=datetime(2026, 10, 26, 12, 0),
    )
    staged = read_csv(staged_path)[0]
    detail = read_csv(detail_path)[0]
    assert staged["Product Name"] == "The Legend of Yangchen // Avatar Yangchen"
    assert detail["Name"] == "The Legend of Yangchen // Avatar Yangchen"
    assert staged["Product Name"] != "The Legend of Yangchen"
    assert detail["Set code"] == "tla"
    assert detail["Collector number"] == "27"
