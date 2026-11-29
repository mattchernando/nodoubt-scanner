"""Write the two session CSVs into a folder the user picks."""

from __future__ import annotations

import csv
import os
from datetime import datetime
from pathlib import Path

from nodoubt_scanner.models import (
    ScanRow,
    flag_list,
    reference_usd,
    staged_condition,
    tcgplayer_rarity,
)
from nodoubt_scanner.session import Session
from nodoubt_scanner.sku_map import SkuMap

STAGED_COLUMNS: tuple[str, ...] = (
    "TCGplayer Id",
    "Product Line",
    "Set Name",
    "Product Name",
    "Title",
    "Number",
    "Rarity",
    "Condition",
    "TCG Market Price",
    "TCG Direct Low",
    "TCG Low Price With Shipping",
    "TCG Low Price",
    "Total Quantity",
    "Add to Quantity",
    "TCG Marketplace Price",
    "Photo URL",
)

SCAN_DETAIL_COLUMNS: tuple[str, ...] = (
    "Name",
    "Set code",
    "Set name",
    "Collector number",
    "Foil",
    "Rarity",
    "Quantity",
    "ManaBox ID",
    "Scryfall ID",
    "Purchase price",
    "Misprint",
    "Altered",
    "Signed",
    "Condition",
    "Language",
    "Proxy",
    "Purchase price currency",
    "Added",
    "TCGplayer Product Id",
    "TCGplayer SKU",
    "Bin",
    "Scryfall USD (ref)",
    "Flags",
)

# The shop fills these price columns in later. They stay blank in our staged file.
STAGED_BLANK_COLUMNS: tuple[str, ...] = (
    "Title",
    "TCG Market Price",
    "TCG Direct Low",
    "TCG Low Price With Shipping",
    "TCG Low Price",
    "TCG Marketplace Price",
    "Photo URL",
)


def staged_filename(when: datetime) -> str:
    return f"tcgplayer_staged_{when.strftime('%Y%m%d_%H%M')}.csv"


def scan_detail_filename(when: datetime) -> str:
    return f"scan_detail_{when.strftime('%Y%m%d_%H%M')}.csv"


def export_session(
    session: Session,
    sku_map: SkuMap,
    folder: Path,
    when: datetime | None = None,
) -> tuple[Path, Path]:
    """Write both CSVs. ``when`` is local time and controls the file names."""
    stamp = when or datetime.now()
    folder.mkdir(parents=True, exist_ok=True)
    staged_path = folder / staged_filename(stamp)
    detail_path = folder / scan_detail_filename(stamp)
    _atomic_write(staged_path, lambda path: _write_staged(path, session.rows, sku_map))
    _atomic_write(detail_path, lambda path: _write_detail(path, session.rows, sku_map))
    return staged_path, detail_path


def staged_row(row: ScanRow, sku: str | None) -> list[str]:
    """One staged record. Prices, title, and photo URL are blank. Total Quantity is 0."""
    product_id_column = sku or ""
    values = {
        "TCGplayer Id": product_id_column,
        "Product Line": "Magic",
        "Set Name": row.set_name,
        "Product Name": row.name,
        "Title": "",
        "Number": row.collector_number,
        "Rarity": tcgplayer_rarity(row.rarity, row.type_line),
        "Condition": staged_condition(row.condition, row.finish),
        "TCG Market Price": "",
        "TCG Direct Low": "",
        "TCG Low Price With Shipping": "",
        "TCG Low Price": "",
        "Total Quantity": "0",
        "Add to Quantity": str(row.quantity),
        "TCG Marketplace Price": "",
        "Photo URL": "",
    }
    return [values[column] for column in STAGED_COLUMNS]


def detail_product_id(row: ScanRow) -> str:
    """Product id for the detail file. Etched uses the etched id when we have it."""
    if row.finish == "etched" and row.tcgplayer_etched_id:
        return row.tcgplayer_etched_id
    return row.tcgplayer_product_id


def detail_row(row: ScanRow, sku: str | None) -> list[str]:
    flags = ", ".join(flag_list(row, sku))
    values = {
        "Name": row.name,
        "Set code": row.set_code,
        "Set name": row.set_name,
        "Collector number": row.collector_number,
        "Foil": row.finish,
        "Rarity": row.rarity,
        "Quantity": str(row.quantity),
        "ManaBox ID": "",
        "Scryfall ID": row.scryfall_id,
        "Purchase price": "",
        "Misprint": "false",
        "Altered": "false",
        "Signed": "false",
        "Condition": row.condition,
        "Language": row.language,
        "Proxy": "false",
        "Purchase price currency": "",
        "Added": row.added_at,
        "TCGplayer Product Id": detail_product_id(row),
        "TCGplayer SKU": sku or "",
        "Bin": row.bin,
        "Scryfall USD (ref)": reference_usd(row),
        "Flags": flags,
    }
    return [values[column] for column in SCAN_DETAIL_COLUMNS]


def _write_staged(path: Path, rows: list[ScanRow], sku_map: SkuMap) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
        writer.writerow(STAGED_COLUMNS)
        for row in rows:
            writer.writerow(staged_row(row, sku_map.lookup_row(row)))


def _write_detail(path: Path, rows: list[ScanRow], sku_map: SkuMap) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        writer.writerow(SCAN_DETAIL_COLUMNS)
        for row in rows:
            writer.writerow(detail_row(row, sku_map.lookup_row(row)))


def _atomic_write(path: Path, write_fn) -> None:
    temporary = path.with_name(path.name + ".tmp")
    try:
        write_fn(temporary)
        os.replace(temporary, path)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
