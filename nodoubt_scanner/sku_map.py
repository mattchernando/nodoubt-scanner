"""SKU map keyed by (TCGplayer product id, condition, foil).

The value is the TCGplayer SKU. It is never Scryfall's ``tcgplayer_id``.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from nodoubt_scanner.db import Database
from nodoubt_scanner.models import Card, ScanRow, parse_tcg_condition, sku_identity
from nodoubt_scanner.scryfall import ScryfallCache


@dataclass
class SkuImportResult:
    upserted: int = 0
    skipped: int = 0
    bins_added: int = 0


class SkuMap:
    def __init__(self, db: Database):
        self.db = db

    def lookup(self, product_id: str, condition: str, foil: bool) -> str | None:
        with self.db.lock:
            row = self.db.conn.execute(
                """
                SELECT sku FROM sku_map
                WHERE product_id = ? AND condition = ? AND foil = ?
                """,
                (str(product_id), condition, 1 if foil else 0),
            ).fetchone()
        if row is None or not row[0]:
            return None
        return str(row[0])

    def lookup_row(self, row: ScanRow) -> str | None:
        identity = sku_identity(row)
        if identity is None:
            return None
        product_id, condition, foil = identity
        return self.lookup(product_id, condition, foil)

    def list_bins(self) -> list[str]:
        with self.db.lock:
            rows = self.db.conn.execute("SELECT name FROM bins").fetchall()
        names = [str(row[0]) for row in rows]

        def sort_key(name: str) -> tuple[int, object]:
            if name.isdigit():
                return (0, int(name))
            return (1, name.lower())

        return sorted(names, key=sort_key)

    def import_file(self, path: Path, catalog: ScryfallCache) -> SkuImportResult:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
        kind = detect_sku_format(fieldnames)
        with self.db.lock:
            try:
                self.db.conn.execute("BEGIN")
                if kind == "locations":
                    result = self._import_locations(rows)
                else:
                    result = self._import_staged(rows, catalog)
                self.db.conn.commit()
            except Exception:
                self.db.conn.rollback()
                raise
        return result

    def _import_locations(self, rows: list[dict[str, str | None]]) -> SkuImportResult:
        result = SkuImportResult()
        for raw in rows:
            sku = _cell(raw, "TCGplayer Id")
            product_id = _cell(raw, "TCGplayer product id")
            parsed = parse_tcg_condition(_cell(raw, "Condition"))
            foil = _parse_foil_cell(_cell(raw, "Foil"))
            if not sku or not product_id or parsed is None or foil is None:
                result.skipped += 1
                continue
            condition, foil_from_condition = parsed
            self._upsert(product_id, condition, foil or foil_from_condition, sku)
            result.upserted += 1
            bin_name = _cell(raw, "Bin")
            if bin_name and self._add_bin(bin_name):
                result.bins_added += 1
        return result

    def _import_staged(self, rows: list[dict[str, str | None]], catalog: ScryfallCache) -> SkuImportResult:
        result = SkuImportResult()
        for raw in rows:
            sku = _cell(raw, "TCGplayer Id")
            parsed = parse_tcg_condition(_cell(raw, "Condition"))
            if not sku or parsed is None:
                result.skipped += 1
                continue
            condition, foil = parsed
            card = _match_staged_card(
                catalog,
                set_name=_cell(raw, "Set Name"),
                number=_cell(raw, "Number"),
                product_name=_cell(raw, "Product Name"),
            )
            if card is None or not card.tcgplayer_id:
                result.skipped += 1
                continue
            # The SKU is the staged "TCGplayer Id". The map key is Scryfall's
            # product id plus condition and foil, never the SKU itself.
            self._upsert(card.tcgplayer_id, condition, foil, sku)
            result.upserted += 1
        return result

    def _upsert(self, product_id: str, condition: str, foil: bool, sku: str) -> None:
        self.db.conn.execute(
            """
            INSERT INTO sku_map (product_id, condition, foil, sku)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(product_id, condition, foil) DO UPDATE SET sku = excluded.sku
            """,
            (str(product_id), condition, 1 if foil else 0, str(sku)),
        )

    def _add_bin(self, name: str) -> bool:
        cursor = self.db.conn.execute(
            "INSERT OR IGNORE INTO bins (name) VALUES (?)",
            (name,),
        )
        return cursor.rowcount > 0


def detect_sku_format(fieldnames: list[str]) -> str:
    fields = set(fieldnames)
    if "TCGplayer product id" in fields:
        return "locations"
    if "Product Name" in fields and "TCGplayer Id" in fields:
        return "staged"
    raise ValueError(
        "Unrecognized SKU file. Expected locations.csv or a TCGplayer staged CSV."
    )


def _match_staged_card(
    catalog: ScryfallCache,
    *,
    set_name: str,
    number: str,
    product_name: str,
) -> Card | None:
    """Match a past staged row onto a cached printing.

    Older staged files, including the TLA sample, store a double-faced card's
    Product Name as the front face only. Match either that or the full name.
    """
    matches = catalog.find_by_set_name_and_number(set_name, number)
    if not matches:
        return None

    def same_name(card: Card) -> bool:
        if card.name == product_name:
            return True
        return card.name.split(" // ")[0] == product_name

    named = [card for card in matches if same_name(card)]
    if len(named) == 1:
        return named[0]
    if len(matches) == 1:
        return matches[0]
    if named:
        return named[0]
    return None


def _cell(row: dict[str, str | None], key: str) -> str:
    value = row.get(key)
    if value is None:
        return ""
    return str(value).strip()


def _parse_foil_cell(value: str) -> bool | None:
    text = value.strip().lower()
    if text in {"foil", "yes", "true", "1"}:
        return True
    if text in {"normal", "nonfoil", "non-foil", "no", "false", "0", ""}:
        return False
    # Etched is its own product id, not the regular foil SKU.
    if text == "etched":
        return False
    return None
