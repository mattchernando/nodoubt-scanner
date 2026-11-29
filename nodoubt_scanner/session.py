"""In-memory scan session. Rows are not saved until M3."""

from __future__ import annotations

from nodoubt_scanner.models import ScanRow


class Session:
    def __init__(self) -> None:
        self.rows: list[ScanRow] = []

    def add(self, row: ScanRow) -> ScanRow:
        """Add a row, or add its quantity onto the matching row.

        A match is the same printing, condition, finish, language, and bin.
        """
        for existing in self.rows:
            if existing.merge_key() == row.merge_key():
                existing.quantity += row.quantity
                return existing
        self.rows.append(row)
        return row

    def update(self, row: ScanRow, **changes: object) -> None:
        for key, value in changes.items():
            if not hasattr(row, key):
                raise AttributeError(key)
            setattr(row, key, value)
        self.collapse()

    def collapse(self) -> None:
        """Merge rows that now share a key after an edit. Earlier row keeps the qty sum."""
        kept: list[ScanRow] = []
        index: dict[tuple[str, str, str, str, str], ScanRow] = {}
        for row in self.rows:
            key = row.merge_key()
            prior = index.get(key)
            if prior is None:
                index[key] = row
                kept.append(row)
            else:
                prior.quantity += row.quantity
        self.rows = kept

    def remove_at(self, index: int) -> None:
        del self.rows[index]

    @property
    def card_count(self) -> int:
        return sum(row.quantity for row in self.rows)
