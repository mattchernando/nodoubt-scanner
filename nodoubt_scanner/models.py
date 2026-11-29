"""Card, scan-row, and camera-setting records, plus export vocabulary."""

from __future__ import annotations

from dataclasses import dataclass, field

# ManaBox condition words -> TCGplayer Seller Portal words.
MANA_TO_TCG: dict[str, str] = {
    "near_mint": "Near Mint",
    "lightly_played": "Lightly Played",
    "moderately_played": "Moderately Played",
    "heavily_played": "Heavily Played",
    "damaged": "Damaged",
}

TCG_TO_MANA: dict[str, str] = {value: key for key, value in MANA_TO_TCG.items()}

TCG_CONDITIONS: tuple[str, ...] = tuple(MANA_TO_TCG.values())

FINISHES: tuple[tuple[str, str], ...] = (
    ("normal", "Normal"),
    ("foil", "Foil"),
    ("etched", "Etched"),
)

LANGUAGES: tuple[str, ...] = (
    "en",
    "es",
    "fr",
    "de",
    "it",
    "pt",
    "ja",
    "ko",
    "ru",
    "zhs",
    "zht",
    "he",
    "la",
    "grc",
    "ar",
    "sa",
    "ph",
)

RESOLUTIONS: tuple[tuple[int, int], ...] = (
    (640, 480),
    (1280, 720),
    (1920, 1080),
    (2560, 1440),
)


@dataclass(frozen=True)
class CardFace:
    name: str
    image_uris: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Card:
    """One Scryfall printing, indexed from the bulk file or a live lookup."""

    scryfall_id: str
    name: str
    set_code: str
    set_name: str
    collector_number: str
    lang: str
    finishes: tuple[str, ...]
    rarity: str
    tcgplayer_id: str | None
    tcgplayer_etched_id: str | None
    image_uris: dict[str, str]
    card_faces: tuple[CardFace, ...]
    usd: str | None
    usd_foil: str | None
    usd_etched: str | None
    type_line: str

    @property
    def has_card_faces(self) -> bool:
        """True for transform, modal DFC, and any other multi-face Scryfall card."""
        return len(self.card_faces) > 0


def export_name(card: Card) -> str:
    """Name written to both exports.

    Double-faced cards (Scryfall ``card_faces``: transform, modal DFC, and
    the other multi-face layouts) use the full Scryfall name, ``Front // Back``.
    That string is already ``card.name``. This never shortens a name to the
    front face.
    """
    return card.name


def tcgplayer_rarity(rarity: str, type_line: str = "") -> str:
    """Map a Scryfall rarity to TCGplayer's Common/Uncommon/Rare/Mythic/Land."""
    front = (type_line or "").split(" // ")[0]
    if "Basic" in front and "Land" in front:
        return "Land"
    mapping = {
        "common": "Common",
        "uncommon": "Uncommon",
        "rare": "Rare",
        "mythic": "Mythic",
    }
    if rarity in mapping:
        return mapping[rarity]
    if not rarity:
        return ""
    return rarity[0].upper() + rarity[1:]


def staged_condition(condition: str, finish: str) -> str:
    """TCGplayer condition. Foil finish appends `` Foil``. Etched does not."""
    try:
        base = MANA_TO_TCG[condition]
    except KeyError as exc:
        raise ValueError(f"Unknown condition: {condition}") from exc
    if finish == "foil":
        return f"{base} Foil"
    return base


def parse_tcg_condition(value: str) -> tuple[str, bool] | None:
    """Parse a staged or locations condition into (base, foil-from-suffix)."""
    text = (value or "").strip()
    foil = False
    if text.endswith(" Foil"):
        foil = True
        text = text[: -len(" Foil")].strip()
    if text not in TCG_CONDITIONS:
        return None
    return text, foil


def normalize_condition(value: str) -> str:
    """Accept a ManaBox word or a TCGplayer word and return the ManaBox word."""
    text = (value or "").strip()
    lowered = text.lower().replace(" ", "_")
    if lowered in MANA_TO_TCG:
        return lowered
    parsed = parse_tcg_condition(text)
    if parsed is None:
        raise ValueError(f"Unknown condition: {value}")
    return TCG_TO_MANA[parsed[0]]


def normalize_finish(value: str) -> str:
    text = (value or "").strip().lower()
    if text in {"foil", "yes"}:
        return "foil"
    if text in {"etched"}:
        return "etched"
    if text in {"normal", "nonfoil", "non-foil", "no", ""}:
        return "normal"
    raise ValueError(f"Unknown finish: {value}")


def reference_usd(row: ScanRow) -> str:
    """Scryfall reference price for the row's finish. Blank when unknown."""
    if row.finish == "foil":
        return row.usd_foil or row.usd or ""
    if row.finish == "etched":
        return row.usd_etched or row.usd_foil or row.usd or ""
    return row.usd or ""


def flag_list(row: ScanRow, sku: str | None) -> list[str]:
    """Flags in spec order: non-English, etched, SKU unknown, low confidence."""
    flags: list[str] = []
    language = (row.language or "").strip().lower()
    if language and language not in {"en", "english"}:
        flags.append("non-English")
    if row.finish == "etched":
        flags.append("etched")
    if not sku:
        flags.append("SKU unknown")
    if row.low_confidence:
        flags.append("low confidence")
    return flags


@dataclass
class ScanRow:
    """One grid row: a printing plus condition, finish, language, and bin."""

    scryfall_id: str
    name: str
    set_code: str
    set_name: str
    collector_number: str
    finish: str
    rarity: str
    type_line: str
    quantity: int
    condition: str
    language: str
    bin: str
    tcgplayer_product_id: str
    tcgplayer_etched_id: str
    usd: str
    usd_foil: str
    usd_etched: str
    low_confidence: bool = False
    added_at: str = ""
    has_card_faces: bool = False

    def merge_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.scryfall_id,
            self.condition,
            self.finish,
            self.language,
            self.bin,
        )


def row_from_card(
    card: Card,
    *,
    condition: str = "near_mint",
    finish: str = "normal",
    quantity: int = 1,
    language: str | None = None,
    bin: str = "",
    low_confidence: bool = False,
    added_at: str = "",
) -> ScanRow:
    chosen_language = (language if language is not None else "") or card.lang or "en"
    return ScanRow(
        scryfall_id=card.scryfall_id,
        name=export_name(card),
        set_code=card.set_code,
        set_name=card.set_name,
        collector_number=card.collector_number,
        finish=finish,
        rarity=card.rarity,
        type_line=card.type_line,
        quantity=quantity,
        condition=condition,
        language=chosen_language,
        bin=bin,
        tcgplayer_product_id=card.tcgplayer_id or "",
        tcgplayer_etched_id=card.tcgplayer_etched_id or "",
        usd=card.usd or "",
        usd_foil=card.usd_foil or "",
        usd_etched=card.usd_etched or "",
        low_confidence=low_confidence,
        added_at=added_at,
        has_card_faces=card.has_card_faces,
    )


def sku_identity(row: ScanRow) -> tuple[str, str, bool] | None:
    """(TCGplayer product id, base condition, foil) for the SKU map.

    Etched printings key on ``tcgplayer_etched_id`` when Scryfall has one,
    with the foil flag false. Regular foils key on ``tcgplayer_id`` and foil
    true. The product id is never itself a SKU.
    """
    if row.finish == "etched":
        product_id = row.tcgplayer_etched_id or row.tcgplayer_product_id
        foil = False
    elif row.finish == "foil":
        product_id = row.tcgplayer_product_id
        foil = True
    else:
        product_id = row.tcgplayer_product_id
        foil = False
    if not product_id:
        return None
    if row.condition not in MANA_TO_TCG:
        return None
    return product_id, MANA_TO_TCG[row.condition], foil


@dataclass
class CameraSettings:
    camera_id: str
    width: int = 1280
    height: int = 720
    exposure: float = -6
    exposure_auto: bool = True
    focus: float = 0
    focus_auto: bool = True
