"""Turn a ManaBox scan CSV into session rows. Used by the round-trip test."""

from __future__ import annotations

import csv
from pathlib import Path

from nodoubt_scanner.models import ScanRow, normalize_condition, normalize_finish, row_from_card
from nodoubt_scanner.scryfall import ScryfallCache
from nodoubt_scanner.session import Session


def import_manabox(
    path: Path,
    catalog: ScryfallCache,
    session: Session,
    *,
    default_bin: str = "",
) -> int:
    """Append ManaBox rows onto ``session``. Returns the number of records read."""
    count = 0
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for record in csv.DictReader(handle):
            session.add(_row_from_manabox(record, catalog, default_bin))
            count += 1
    return count


def _row_from_manabox(
    record: dict[str, str | None],
    catalog: ScryfallCache,
    default_bin: str,
) -> ScanRow:
    def cell(key: str) -> str:
        value = record.get(key)
        return "" if value is None else str(value).strip()

    finish = normalize_finish(cell("Foil"))
    condition = normalize_condition(cell("Condition"))
    quantity = int(cell("Quantity") or "1")
    language = cell("Language") or "en"
    added = cell("Added")
    card = catalog.get_by_id(cell("Scryfall ID"))
    if card is None:
        card = catalog.get_by_set_code_and_number(cell("Set code"), cell("Collector number"))
    if card is None:
        return ScanRow(
            scryfall_id=cell("Scryfall ID"),
            name=cell("Name"),
            set_code=cell("Set code"),
            set_name=cell("Set name"),
            collector_number=cell("Collector number"),
            finish=finish,
            rarity=cell("Rarity").lower(),
            type_line="",
            quantity=quantity,
            condition=condition,
            language=language,
            bin=default_bin,
            tcgplayer_product_id="",
            tcgplayer_etched_id="",
            usd="",
            usd_foil="",
            usd_etched="",
            low_confidence=False,
            added_at=added,
            has_card_faces=False,
        )
    row = row_from_card(
        card,
        condition=condition,
        finish=finish,
        quantity=quantity,
        language=language,
        bin=default_bin,
        added_at=added,
    )
    return row
