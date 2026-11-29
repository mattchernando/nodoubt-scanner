"""Scryfall bulk cache, rate-limited HTTP, and on-demand image files.

The live API is used only when a name search finds nothing in the local cache.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from nodoubt_scanner.db import Database
from nodoubt_scanner.models import Card, CardFace
from nodoubt_scanner.paths import is_frozen

USER_AGENT = "NoDoubtScanner/0.1 (local Windows desktop scanner for NoDoubtTCG)"
BULK_DATA_URL = "https://api.scryfall.com/bulk-data"
SEARCH_URL = "https://api.scryfall.com/cards/search"
MAX_REQUESTS_PER_SECOND = 10
CACHE_MAX_AGE = timedelta(hours=24)
SEARCH_PAGE_LIMIT = 3
BODY_SNIPPET_CHARS = 300

logger = logging.getLogger(__name__)

Clock = Callable[[], float]
Sleeper = Callable[[float], None]


class ScryfallError(RuntimeError):
    pass


class ScryfallNotFound(ScryfallError):
    pass


class RateLimiter:
    """Space calls so the average stays at or under ``max_per_second``."""

    def __init__(
        self,
        max_per_second: float = MAX_REQUESTS_PER_SECOND,
        clock: Clock | None = None,
        sleep: Sleeper | None = None,
    ):
        if max_per_second <= 0:
            raise ValueError("max_per_second must be positive")
        self.min_interval = 1.0 / max_per_second
        self.clock = clock or time.monotonic
        self.sleep = sleep or time.sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self.clock()
            if self._next > now:
                delay = self._next - now
                self.sleep(delay)
                now = self.clock()
                if now < self._next:
                    now = self._next
            self._next = now + self.min_interval


def ca_bundle_path() -> str | None:
    """Path to a CA file, when one is available. Does not open a connection.

    A frozen build looks in PyInstaller's bundle first (``certifi/cacert.pem``).
    A normal checkout uses certifi's own file.
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(meipass, "certifi", "cacert.pem")
            if os.path.isfile(bundled):
                return bundled
    try:
        import certifi
    except ImportError:
        return None
    path = certifi.where()
    if path and os.path.isfile(path):
        return path
    return None


def https_context() -> ssl.SSLContext:
    """TLS context for Scryfall downloads. Does not contact the network.

    The OS trust store is used when it has CA certificates. A frozen Windows
    build whose store is empty falls back to the bundled certifi CA file.
    """
    context = ssl.create_default_context()
    if context.get_ca_certs():
        return context
    bundle = ca_bundle_path()
    if not bundle:
        raise ssl.SSLError("No CA certificates available for HTTPS")
    context.load_verify_locations(cafile=bundle)
    if not context.get_ca_certs():
        raise ssl.SSLError(f"CA bundle {bundle} did not load any certificates")
    return context


class UrllibTransport:
    def request(self, url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=https_context()) as response:
                return int(response.status), response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return int(exc.code), body


class HttpClient:
    """Scryfall HTTP. Sends the app User-Agent and stays within the rate limit."""

    def __init__(
        self,
        transport: UrllibTransport | None = None,
        limiter: RateLimiter | None = None,
        user_agent: str = USER_AGENT,
    ):
        self.transport = transport or UrllibTransport()
        self.limiter = limiter or RateLimiter()
        self.user_agent = user_agent

    def get_json(self, url: str, timeout: float = 60) -> Any:
        status, body = self._send(url, accept="application/json", timeout=timeout)
        if status == 404:
            raise ScryfallNotFound(_http_failure(status, url, body))
        if status >= 400:
            raise ScryfallError(_http_failure(status, url, body))
        try:
            return load_json_bytes(body)
        except (json.JSONDecodeError, UnicodeDecodeError, gzip.BadGzipFile, OSError) as exc:
            raise ScryfallError(
                f"{type(exc).__name__} reading JSON from {url}: {exc}. "
                f"Body starts: {_snippet(body)}"
            ) from exc

    def get_bytes(self, url: str, accept: str = "*/*", timeout: float = 60) -> bytes:
        status, body = self._send(url, accept=accept, timeout=timeout)
        if status >= 400:
            raise ScryfallError(_http_failure(status, url, body))
        return body

    def _send(self, url: str, accept: str, timeout: float) -> tuple[int, bytes]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": accept,
        }
        self.limiter.wait()
        try:
            return self.transport.request(url, headers, timeout)
        except urllib.error.HTTPError as exc:
            raw = exc.read() if exc.fp is not None else b""
            return int(exc.code), raw
        except (urllib.error.URLError, ssl.SSLError, TimeoutError, OSError) as exc:
            raise ScryfallError(_network_failure(url, exc)) from exc


def load_json_bytes(data: bytes) -> Any:
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return json.loads(data.decode("utf-8"))


def _snippet(data: bytes, limit: int = BODY_SNIPPET_CHARS) -> str:
    text = data[:limit].decode("utf-8", errors="replace")
    if len(data) > limit:
        text += "…"
    return text


def _http_failure(status: int, url: str, body: bytes) -> str:
    return f"HTTP {status} for {url}: {_snippet(body)}"


def _network_failure(url: str, exc: BaseException) -> str:
    reason = getattr(exc, "reason", None)
    if reason is not None and reason is not exc:
        return (
            f"{type(exc).__name__} requesting {url}: "
            f"{type(reason).__name__}: {reason}"
        )
    return f"{type(exc).__name__} requesting {url}: {exc}"


def bulk_download_uri(entry: dict[str, Any]) -> str:
    """File URL for one bulk-data entry.

    The live ``/bulk-data`` list (captured 2026-11-28) no longer includes
    ``download_uri``. Each entry has ``jsonl_download_uri``, a ``.jsonl.gz``
    file. Older responses that still send ``download_uri`` keep working.
    """
    for key in ("download_uri", "jsonl_download_uri"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    keys = ", ".join(sorted(str(key) for key in entry))
    raise ScryfallError(
        "default_cards entry has no download_uri or jsonl_download_uri "
        f"(keys: {keys})"
    )


def parse_bulk_card_file(data: bytes) -> list[Any]:
    """Parse a bulk card file: JSON array, JSON object, or JSONL, gzip optional."""
    if data.startswith(b"\x1f\x8b"):
        try:
            data = gzip.decompress(data)
        except OSError as exc:
            raise ScryfallError(
                f"{type(exc).__name__} decompressing bulk file: {exc}. "
                f"Body starts: {_snippet(data)}"
            ) from exc
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    stripped = data.lstrip()
    if not stripped:
        raise ScryfallError("Bulk card file was empty")
    # A JSON array or one JSON object parses as a whole. Scryfall's current
    # bulk file is JSONL (one card per line), and json.loads rejects that
    # with "Extra data" once the second line starts.
    try:
        parsed = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ScryfallError(
            f"{type(exc).__name__} reading bulk card file: {exc}. "
            f"Body starts: {_snippet(data)}"
        ) from exc
    except json.JSONDecodeError:
        return _parse_jsonl(data)
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        rows = parsed.get("data")
        if isinstance(rows, list):
            return rows
        if parsed.get("object") == "card" or ("id" in parsed and "name" in parsed):
            return [parsed]
        raise ScryfallError(
            "Bulk card file JSON object had no data list. "
            f"Keys: {', '.join(sorted(str(key) for key in parsed))}"
        )
    raise ScryfallError(
        f"Bulk card file JSON was {type(parsed).__name__}, not a list of cards"
    )


def _parse_jsonl(data: bytes) -> list[Any]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ScryfallError(
            f"{type(exc).__name__} reading bulk card file: {exc}. "
            f"Body starts: {_snippet(data)}"
        ) from exc
    cards: list[Any] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ScryfallError(
                f"Bulk card file line {line_no} was not JSON ({exc}). "
                f"Line starts: {line[:BODY_SNIPPET_CHARS]}"
            ) from exc
        if isinstance(obj, dict):
            cards.append(obj)
    return cards


def _clean_uris(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key, value in raw.items():
        if isinstance(value, str) and value:
            cleaned[str(key)] = value
    return cleaned


def _clean_faces(raw: Any) -> tuple[CardFace, ...]:
    if not isinstance(raw, list):
        return ()
    faces: list[CardFace] = []
    for face in raw:
        if not isinstance(face, dict):
            continue
        faces.append(
            CardFace(
                name=str(face.get("name") or ""),
                image_uris=_clean_uris(face.get("image_uris")),
            )
        )
    return tuple(faces)


def _price(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def _id_str(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def card_from_scryfall(obj: Any) -> Card | None:
    """Build a Card from a Scryfall card object. Returns None if it is unusable."""
    if not isinstance(obj, dict):
        return None
    if obj.get("object") not in (None, "card"):
        return None
    scryfall_id = obj.get("id")
    name = obj.get("name")
    if not scryfall_id or not name:
        return None
    finishes_raw = obj.get("finishes") or []
    if isinstance(finishes_raw, str):
        finishes = (finishes_raw,)
    else:
        finishes = tuple(str(item) for item in finishes_raw)
    prices = obj.get("prices") or {}
    if not isinstance(prices, dict):
        prices = {}
    faces = _clean_faces(obj.get("card_faces"))
    image_uris = _clean_uris(obj.get("image_uris"))
    if not image_uris:
        for face in faces:
            if face.image_uris:
                image_uris = face.image_uris
                break
    return Card(
        scryfall_id=str(scryfall_id),
        name=str(name),
        set_code=str(obj.get("set") or ""),
        set_name=str(obj.get("set_name") or ""),
        collector_number=str(obj.get("collector_number") or ""),
        lang=str(obj.get("lang") or ""),
        finishes=finishes,
        rarity=str(obj.get("rarity") or ""),
        tcgplayer_id=_id_str(obj.get("tcgplayer_id")),
        tcgplayer_etched_id=_id_str(obj.get("tcgplayer_etched_id")),
        image_uris=image_uris,
        card_faces=faces,
        usd=_price(prices.get("usd")),
        usd_foil=_price(prices.get("usd_foil")),
        usd_etched=_price(prices.get("usd_etched")),
        type_line=str(obj.get("type_line") or ""),
    )


_CARD_INSERT = """
INSERT INTO cards (
    scryfall_id, name, set_code, set_name, collector_number, lang,
    finishes_json, rarity, tcgplayer_id, tcgplayer_etched_id,
    image_uris_json, card_faces_json, usd, usd_foil, usd_etched, type_line
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(scryfall_id) DO UPDATE SET
    name = excluded.name,
    set_code = excluded.set_code,
    set_name = excluded.set_name,
    collector_number = excluded.collector_number,
    lang = excluded.lang,
    finishes_json = excluded.finishes_json,
    rarity = excluded.rarity,
    tcgplayer_id = excluded.tcgplayer_id,
    tcgplayer_etched_id = excluded.tcgplayer_etched_id,
    image_uris_json = excluded.image_uris_json,
    card_faces_json = excluded.card_faces_json,
    usd = excluded.usd,
    usd_foil = excluded.usd_foil,
    usd_etched = excluded.usd_etched,
    type_line = excluded.type_line
"""


def _card_params(card: Card) -> tuple[Any, ...]:
    faces = [
        {"name": face.name, "image_uris": face.image_uris} for face in card.card_faces
    ]
    return (
        card.scryfall_id,
        card.name,
        card.set_code,
        card.set_name,
        card.collector_number,
        card.lang,
        json.dumps(list(card.finishes)),
        card.rarity,
        card.tcgplayer_id,
        card.tcgplayer_etched_id,
        json.dumps(card.image_uris),
        json.dumps(faces),
        card.usd,
        card.usd_foil,
        card.usd_etched,
        card.type_line,
    )


def _row_to_card(row: Any) -> Card:
    faces = _clean_faces(json.loads(row["card_faces_json"]))
    finishes = tuple(json.loads(row["finishes_json"]))
    return Card(
        scryfall_id=row["scryfall_id"],
        name=row["name"],
        set_code=row["set_code"],
        set_name=row["set_name"],
        collector_number=row["collector_number"],
        lang=row["lang"],
        finishes=finishes,
        rarity=row["rarity"],
        tcgplayer_id=row["tcgplayer_id"],
        tcgplayer_etched_id=row["tcgplayer_etched_id"],
        image_uris=_clean_uris(json.loads(row["image_uris_json"])),
        card_faces=faces,
        usd=row["usd"],
        usd_foil=row["usd_foil"],
        usd_etched=row["usd_etched"],
        type_line=row["type_line"],
    )


class ScryfallCache:
    def __init__(self, db: Database, client: HttpClient | None, image_dir: Path):
        self.db = db
        self.client = client
        self.image_dir = image_dir

    def downloaded_at(self) -> datetime | None:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT downloaded_at FROM scryfall_meta WHERE id = 1"
            ).fetchone()
        if row is None:
            return None
        return datetime.strptime(row[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

    def needs_refresh(self, now: datetime | None = None) -> bool:
        downloaded = self.downloaded_at()
        if downloaded is None:
            return True
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current - downloaded > CACHE_MAX_AGE

    def ensure_fresh(self, now: datetime | None = None) -> bool:
        """Download the bulk file when missing or older than 24 hours.

        Returns True when a download ran.
        """
        if not self.needs_refresh(now):
            return False
        self.refresh(now=now)
        return True

    def refresh(self, now: datetime | None = None) -> int:
        if self.client is None:
            raise ScryfallError("No Scryfall client configured")
        payload = self.client.get_json(BULK_DATA_URL, timeout=60)
        entry = _default_cards_entry(payload)
        uri = bulk_download_uri(entry)
        logger.info("Downloading Scryfall default_cards from %s", uri)
        raw = self.client.get_bytes(uri, accept="*/*", timeout=600)
        parsed = parse_bulk_card_file(raw)
        cards: list[Card] = []
        for obj in parsed:
            card = card_from_scryfall(obj)
            if card is not None:
                cards.append(card)
        when = now or datetime.now(timezone.utc)
        self.replace_cards(
            cards,
            downloaded_at=when,
            source_uri=str(uri),
            bulk_updated_at=str(entry.get("updated_at") or ""),
        )
        return len(cards)

    def replace_cards(
        self,
        cards: list[Card],
        *,
        downloaded_at: datetime,
        source_uri: str = "",
        bulk_updated_at: str = "",
    ) -> None:
        if downloaded_at.tzinfo is None:
            downloaded_at = downloaded_at.replace(tzinfo=timezone.utc)
        stamp = downloaded_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.db.lock:
            conn = self.db.conn
            try:
                conn.execute("BEGIN")
                conn.execute("DELETE FROM cards")
                conn.executemany(_CARD_INSERT, [_card_params(card) for card in cards])
                conn.execute(
                    """
                    INSERT INTO scryfall_meta (id, downloaded_at, bulk_updated_at, source_uri)
                    VALUES (1, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        downloaded_at = excluded.downloaded_at,
                        bulk_updated_at = excluded.bulk_updated_at,
                        source_uri = excluded.source_uri
                    """,
                    (stamp, bulk_updated_at, source_uri),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def upsert_cards(self, cards: list[Card]) -> None:
        if not cards:
            return
        with self.db.lock:
            conn = self.db.conn
            try:
                conn.execute("BEGIN")
                conn.executemany(_CARD_INSERT, [_card_params(card) for card in cards])
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def card_count(self) -> int:
        with self.db.lock:
            row = self.db.conn.execute("SELECT COUNT(*) FROM cards").fetchone()
        return int(row[0])

    def get_by_id(self, scryfall_id: str) -> Card | None:
        with self.db.lock:
            row = self.db.conn.execute(
                "SELECT * FROM cards WHERE scryfall_id = ?",
                (scryfall_id,),
            ).fetchone()
        if row is None:
            return None
        return _row_to_card(row)

    def get_by_set_code_and_number(self, set_code: str, collector_number: str) -> Card | None:
        with self.db.lock:
            row = self.db.conn.execute(
                """
                SELECT * FROM cards
                WHERE set_code = ? AND collector_number = ?
                """,
                (set_code.lower(), str(collector_number)),
            ).fetchone()
        if row is None:
            return None
        return _row_to_card(row)

    def find_by_set_name_and_number(self, set_name: str, collector_number: str) -> list[Card]:
        with self.db.lock:
            rows = self.db.conn.execute(
                """
                SELECT * FROM cards
                WHERE set_name = ? AND collector_number = ?
                ORDER BY name
                """,
                (set_name, str(collector_number)),
            ).fetchall()
        return [_row_to_card(row) for row in rows]

    def all_names(self) -> list[str]:
        """Every distinct card name in the cache. Used to match OCR'd titles."""
        with self.db.lock:
            rows = self.db.conn.execute("SELECT DISTINCT name FROM cards").fetchall()
        return [str(row[0]) for row in rows]

    def printings_by_name(self, name: str) -> list[Card]:
        """Every cached printing with exactly this name, English first."""
        with self.db.lock:
            rows = self.db.conn.execute(
                """
                SELECT * FROM cards
                WHERE name = ? COLLATE NOCASE
                ORDER BY CASE WHEN lang = 'en' THEN 0 ELSE 1 END, set_code, collector_number
                """,
                (name,),
            ).fetchall()
        return [_row_to_card(row) for row in rows]

    def search_name(self, query: str) -> list[Card]:
        """Local name search. The live API runs only when nothing matches."""
        text = query.strip()
        if not text:
            return []
        local = self._search_local(text)
        if local:
            return local
        return self._search_remote(text)

    def _search_local(self, query: str) -> list[Card]:
        pattern = f"%{_escape_like(query)}%"
        with self.db.lock:
            rows = self.db.conn.execute(
                """
                SELECT * FROM cards
                WHERE name LIKE ? ESCAPE '\\' COLLATE NOCASE
                ORDER BY
                    CASE WHEN lower(name) = lower(?) THEN 0 ELSE 1 END,
                    instr(lower(name), lower(?)),
                    name COLLATE NOCASE,
                    set_code,
                    collector_number
                LIMIT 100
                """,
                (pattern, query, query),
            ).fetchall()
        return [_row_to_card(row) for row in rows]

    def _search_remote(self, query: str) -> list[Card]:
        if self.client is None:
            return []
        params = urllib.parse.urlencode({"q": query, "unique": "prints"})
        url: str | None = f"{SEARCH_URL}?{params}"
        found: list[Card] = []
        pages = 0
        while url and pages < SEARCH_PAGE_LIMIT:
            pages += 1
            try:
                payload = self.client.get_json(url, timeout=30)
            except ScryfallNotFound:
                break
            if not isinstance(payload, dict):
                break
            for obj in payload.get("data") or []:
                card = card_from_scryfall(obj)
                if card is not None:
                    found.append(card)
            if not payload.get("has_more"):
                break
            next_page = payload.get("next_page")
            url = str(next_page) if next_page else None
        if found:
            self.upsert_cards(found)
        return found

    def cache_image(self, card: Card, size: str = "small") -> Path | None:
        """Download one image into the local image dir. Returns None if there is no URI."""
        uri = (
            card.image_uris.get(size)
            or card.image_uris.get("small")
            or card.image_uris.get("normal")
        )
        if not uri:
            return None
        self.image_dir.mkdir(parents=True, exist_ok=True)
        path = self.image_dir / f"{card.scryfall_id}_{size}.jpg"
        if path.exists() and path.stat().st_size > 0:
            return path
        if self.client is None:
            raise ScryfallError("No Scryfall client configured")
        data = self.client.get_bytes(uri, accept="*/*", timeout=60)
        temporary = path.with_suffix(".jpg.tmp")
        temporary.write_bytes(data)
        os.replace(temporary, path)
        return path


def _default_cards_entry(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ScryfallError(
            "Unexpected bulk-data response "
            f"({type(payload).__name__}); expected an object with a data list"
        )
    data = payload.get("data")
    if not isinstance(data, list):
        raise ScryfallError(
            "bulk-data response has no data list. "
            f"Keys: {', '.join(sorted(str(key) for key in payload)) or '(none)'}"
        )
    seen: list[str] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "")
        seen.append(kind or "(no type)")
        if kind == "default_cards":
            return item
    raise ScryfallError(
        "bulk-data response has no default_cards entry. "
        f"Types: {', '.join(seen) or '(none)'}"
    )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
