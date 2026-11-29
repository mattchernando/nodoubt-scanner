"""Scryfall client rules and the local bulk cache. No live HTTP."""

import gzip
import json
import os
import ssl
import sys
from datetime import timedelta

import pytest

from nodoubt_scanner.models import row_from_card
from nodoubt_scanner.scryfall import (
    BULK_DATA_URL,
    USER_AGENT,
    HttpClient,
    RateLimiter,
    ScryfallCache,
    ScryfallError,
    ScryfallNotFound,
    bulk_download_uri,
    ca_bundle_path,
    card_from_scryfall,
    https_context,
    load_json_bytes,
)
from tests.conftest import FIXTURE_DOWNLOADED_AT, FIXTURES, TLA_SCRYFALL
from tests.fakes import FakeClient, FakeTransport


def test_tla_extract_omits_lang_image_uris_card_faces_and_type_line():
    raw = json.loads(TLA_SCRYFALL.read_text(encoding="utf-8"))
    assert len(raw) == 8
    required = (
        "id",
        "name",
        "set",
        "set_name",
        "collector_number",
        "tcgplayer_id",
        "tcgplayer_etched_id",
        "finishes",
        "prices",
        "rarity",
    )
    for obj in raw.values():
        for key in required:
            assert key in obj
        assert "lang" not in obj
        assert "image_uris" not in obj
        assert "card_faces" not in obj
        assert "type_line" not in obj
        assert "usd" in obj["prices"]
        assert "usd_foil" in obj["prices"]
    assert raw["tla|27"]["name"] == "The Legend of Yangchen // Avatar Yangchen"


def test_user_agent_accept_and_rate_limit():
    clock = {"t": 0.0}
    sleeps: list[float] = []

    def sleep(delay: float) -> None:
        sleeps.append(delay)
        clock["t"] += delay

    transport = FakeTransport()
    body = b'{"data": []}'
    transport.routes["https://api.scryfall.com/bulk-data"] = (200, body)
    transport.routes["https://example.test/small.jpg"] = (200, b"\xff\xd8")
    client = HttpClient(
        transport=transport,
        limiter=RateLimiter(max_per_second=10, clock=lambda: clock["t"], sleep=sleep),
    )
    client.get_json("https://api.scryfall.com/bulk-data")
    for _ in range(10):
        client.get_json("https://api.scryfall.com/bulk-data")
    # 11 calls at 10/s: the first is immediate, the next 10 each wait ~0.1s.
    assert len(sleeps) == 10
    assert sum(sleeps) == pytest.approx(1.0)
    assert sleeps == pytest.approx([0.1] * 10)
    headers = transport.calls[0]["headers"]
    assert headers["User-Agent"] == USER_AGENT
    assert "NoDoubtScanner/0.1" in headers["User-Agent"]
    assert headers["Accept"] == "application/json"

    client.get_bytes("https://example.test/small.jpg", accept="*/*")
    image_headers = transport.calls[-1]["headers"]
    assert image_headers["User-Agent"] == USER_AGENT
    assert image_headers["Accept"] == "*/*"


def test_gzip_json_body_is_decoded():
    payload = gzip.compress(b'{"ok": true}')
    assert load_json_bytes(payload) == {"ok": True}
    transport = FakeTransport()
    transport.routes["https://example.test/bulk"] = (200, payload)
    client = HttpClient(transport=transport, limiter=RateLimiter(sleep=lambda _delay: None))
    assert client.get_json("https://example.test/bulk") == {"ok": True}


def test_not_found_is_a_scryfall_error():
    transport = FakeTransport()
    transport.routes["https://example.test/missing"] = (404, b'{"object":"error"}')
    client = HttpClient(transport=transport, limiter=RateLimiter(sleep=lambda _delay: None))
    try:
        client.get_json("https://example.test/missing")
    except ScryfallNotFound:
        pass
    else:
        raise AssertionError("expected ScryfallNotFound")


def test_refresh_indexes_bulk_cards_and_respects_24h(db, tmp_path, tla_objects):
    client = FakeClient()
    download = "https://example.test/default-cards.json"
    client.json_routes[BULK_DATA_URL] = {
        "data": [
            {"type": "oracle_cards", "download_uri": "https://example.test/oracle.json"},
            {
                "type": "default_cards",
                "download_uri": download,
                "updated_at": "2026-10-26T00:00:00.000Z",
            },
        ]
    }
    client.byte_routes[download] = json.dumps(tla_objects).encode("utf-8")
    cache = ScryfallCache(db, client, tmp_path / "images")
    count = cache.refresh(now=FIXTURE_DOWNLOADED_AT)
    assert count == 8
    assert client.byte_calls == [(download, "*/*")]

    card = cache.get_by_id("4692610e-d64c-438e-b5ad-0cf67fd57f1f")
    assert card is not None
    assert card.name == "Corrupt Court Official"
    assert card.set_code == "tla"
    assert card.set_name == "Avatar: The Last Airbender"
    assert card.collector_number == "92"
    assert card.lang == ""
    assert card.finishes == ("nonfoil", "foil")
    assert card.rarity == "common"
    assert card.tcgplayer_id == "9900003"
    assert card.tcgplayer_etched_id is None
    assert card.image_uris == {}
    assert card.usd == "1.00"
    assert card.usd_foil == "2.00"
    assert card.has_card_faces is False

    calls_before = len(client.json_calls)
    assert cache.ensure_fresh(now=FIXTURE_DOWNLOADED_AT + timedelta(hours=24)) is False
    assert len(client.json_calls) == calls_before
    assert cache.needs_refresh(FIXTURE_DOWNLOADED_AT + timedelta(hours=23)) is False
    assert cache.ensure_fresh(now=FIXTURE_DOWNLOADED_AT + timedelta(hours=24, seconds=1)) is True
    assert len(client.json_calls) > calls_before


def test_failed_refresh_keeps_the_existing_cache(db, tmp_path, catalog):
    client = FakeClient()
    client.json_routes[BULK_DATA_URL] = ScryfallError("down")
    catalog.client = client
    try:
        catalog.refresh()
    except ScryfallError:
        pass
    else:
        raise AssertionError("expected ScryfallError")
    assert catalog.get_by_id("4692610e-d64c-438e-b5ad-0cf67fd57f1f") is not None
    assert catalog.downloaded_at() == FIXTURE_DOWNLOADED_AT


def test_local_name_search_does_not_call_the_live_api(catalog):
    found = catalog.search_name("corrupt court")
    assert [card.name for card in found] == ["Corrupt Court Official"]
    yangchen = catalog.search_name("yangchen")
    assert yangchen[0].name == "The Legend of Yangchen // Avatar Yangchen"
    assert yangchen[0].has_card_faces is False
    # Blank lang on the extract defaults to English when a row is created.
    assert yangchen[0].lang == ""
    assert row_from_card(yangchen[0]).language == "en"


def test_fuzzy_search_is_only_the_fallback_and_then_cached(db, tmp_path):
    client = FakeClient()
    cache = ScryfallCache(db, client, tmp_path / "images")
    lotus = {
        "object": "card",
        "id": "lotus",
        "name": "Black Lotus",
        "set": "lea",
        "set_name": "Limited Edition Alpha",
        "collector_number": "232",
        "lang": "en",
        "finishes": ["nonfoil"],
        "rarity": "rare",
        "tcgplayer_id": 1,
        "prices": {"usd": "100.00", "usd_foil": None},
    }
    client.json_routes["https://api.scryfall.com/cards/search?q=black+lotus&unique=prints"] = {
        "data": [lotus],
        "has_more": False,
    }
    found = cache.search_name("black lotus")
    assert [card.name for card in found] == ["Black Lotus"]
    assert client.json_calls == [
        "https://api.scryfall.com/cards/search?q=black+lotus&unique=prints"
    ]
    client.json_calls.clear()
    again = cache.search_name("black lotus")
    assert again[0].scryfall_id == "lotus"
    assert again[0].tcgplayer_id == "1"
    assert client.json_calls == []


def test_fuzzy_search_stops_after_three_pages(db, tmp_path):
    client = FakeClient()
    cache = ScryfallCache(db, client, tmp_path / "images")

    def page(name: str, next_url: str | None) -> dict:
        return {
            "data": [
                {
                    "id": name,
                    "name": name,
                    "set": "lea",
                    "set_name": "Limited Edition Alpha",
                    "collector_number": "1",
                    "lang": "en",
                    "rarity": "rare",
                }
            ],
            "has_more": next_url is not None,
            "next_page": next_url,
        }

    first = "https://api.scryfall.com/cards/search?q=lotus&unique=prints"
    client.json_routes[first] = page("Lotus One", "https://example.test/p2")
    client.json_routes["https://example.test/p2"] = page("Lotus Two", "https://example.test/p3")
    client.json_routes["https://example.test/p3"] = page("Lotus Three", "https://example.test/p4")
    client.json_routes["https://example.test/p4"] = page("Lotus Four", None)
    found = cache.search_name("lotus")
    assert [card.name for card in found] == ["Lotus One", "Lotus Two", "Lotus Three"]
    assert "https://example.test/p4" not in client.json_calls


def test_images_are_cached_locally_and_not_redownloaded(db, tmp_path):
    client = FakeClient()
    cache = ScryfallCache(db, client, tmp_path / "images")
    card = card_from_scryfall(
        {
            "id": "img-1",
            "name": "Image Card",
            "set": "tla",
            "collector_number": "1",
            "image_uris": {
                "small": "https://example.test/small.jpg",
                "normal": "https://example.test/normal.jpg",
            },
            "prices": {"usd": "0.10"},
        }
    )
    assert card is not None
    client.byte_routes["https://example.test/small.jpg"] = b"\xff\xd8fake-jpeg"
    path = cache.cache_image(card, size="small")
    assert path is not None
    assert path.read_bytes() == b"\xff\xd8fake-jpeg"
    assert path.parent == tmp_path / "images"
    assert client.byte_calls == [("https://example.test/small.jpg", "*/*")]
    assert cache.cache_image(card, size="small") == path
    assert client.byte_calls == [("https://example.test/small.jpg", "*/*")]

    missing = card_from_scryfall(
        {"id": "no-art", "name": "No Art", "set": "tla", "collector_number": "2"}
    )
    assert missing is not None
    assert cache.cache_image(missing) is None
    assert len(client.byte_calls) == 1


def test_real_bulk_data_shape_resolves_default_cards_download(db, tmp_path, tla_objects):
    """The live /bulk-data list has jsonl_download_uri, not download_uri."""
    payload = json.loads((FIXTURES / "scryfall_bulk_data.json").read_text(encoding="utf-8"))
    assert payload["object"] == "list"
    assert payload["has_more"] is False
    types = [item["type"] for item in payload["data"]]
    assert types == [
        "oracle_cards",
        "unique_artwork",
        "default_cards",
        "all_cards",
        "rulings",
        "art_tags",
        "oracle_tags",
    ]
    entry = next(item for item in payload["data"] if item["type"] == "default_cards")
    assert "download_uri" not in entry
    assert entry["jsonl_download_uri"].endswith(".jsonl.gz")
    assert bulk_download_uri(entry) == entry["jsonl_download_uri"]
    # A legacy payload that still sends download_uri keeps using that URL.
    assert bulk_download_uri(
        {"type": "default_cards", "download_uri": "https://example.test/old.json", "jsonl_download_uri": "https://example.test/new.jsonl.gz"}
    ) == "https://example.test/old.json"

    lines = "".join(json.dumps(card) + "\n" for card in tla_objects[:2])
    blob = gzip.compress(lines.encode("utf-8"))
    client = FakeClient()
    client.json_routes[BULK_DATA_URL] = payload
    client.byte_routes[entry["jsonl_download_uri"]] = blob
    cache = ScryfallCache(db, client, tmp_path / "images")
    assert cache.refresh(now=FIXTURE_DOWNLOADED_AT) == 2
    assert client.byte_calls == [(entry["jsonl_download_uri"], "*/*")]
    stored = cache.get_by_id(tla_objects[0]["id"])
    assert stored is not None
    assert stored.name == tla_objects[0]["name"]
    assert stored.tcgplayer_id == str(tla_objects[0]["tcgplayer_id"])


def test_http_error_includes_url_status_and_body_snippet():
    url = "https://api.scryfall.com/bulk-data"
    body = b"upstream died " + b"Z" * 400
    transport = FakeTransport()
    transport.routes[url] = (502, body)
    client = HttpClient(transport=transport, limiter=RateLimiter(sleep=lambda _delay: None))
    with pytest.raises(ScryfallError) as caught:
        client.get_json(url)
    text = str(caught.value)
    assert text.startswith("HTTP 502 for https://api.scryfall.com/bulk-data:")
    assert "upstream died" in text
    assert "Z" * 50 in text
    assert "Z" * 400 not in text
    assert "download_uri missing" not in text


def test_ssl_error_names_the_exception_and_url():
    url = "https://api.scryfall.com/bulk-data"

    class _Broken:
        def request(self, url: str, headers: dict[str, str], timeout: float):
            raise ssl.SSLError("certificate verify failed")

    client = HttpClient(transport=_Broken(), limiter=RateLimiter(sleep=lambda _delay: None))
    with pytest.raises(ScryfallError) as caught:
        client.get_json(url)
    text = str(caught.value)
    assert "SSLError" in text
    assert "certificate verify failed" in text
    assert url in text
    assert "download_uri missing" not in text


def test_missing_download_fields_list_the_keys_present():
    with pytest.raises(ScryfallError) as caught:
        bulk_download_uri({"type": "default_cards", "uri": "https://api.scryfall.com/bulk-data/x"})
    text = str(caught.value)
    assert "jsonl_download_uri" in text
    assert "download_uri" in text
    assert "uri" in text
    assert text != "default_cards download_uri missing"


def test_https_context_loads_cas_without_a_network_call():
    context = https_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.get_ca_certs()


def test_https_context_falls_back_to_certifi_when_the_store_is_empty(monkeypatch):
    import certifi

    real = ssl.SSLContext.get_ca_certs
    seen = {"n": 0}

    def get_ca_certs(self, binary_form=False):
        seen["n"] += 1
        if seen["n"] == 1:
            return []
        return real(self, binary_form)

    monkeypatch.setattr(ssl.SSLContext, "get_ca_certs", get_ca_certs)
    context = https_context()
    assert seen["n"] >= 2
    assert context.get_ca_certs()
    assert os.path.isfile(certifi.where())


def test_frozen_ca_bundle_path_uses_the_packaged_file(monkeypatch, tmp_path):
    pem = tmp_path / "certifi" / "cacert.pem"
    pem.parent.mkdir()
    pem.write_text("bundle", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert ca_bundle_path() == str(pem)
