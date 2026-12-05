"""Quantity-per-product helpers: totals text, warnings, kit detection and the batch review.

Business rule (see print_plan_service.art_copies): memory stores, per art, how many copies go in
ONE unit of the product. Total per art = order quantity x copies_per_product. Nothing here changes
that rule; the warnings only inform and never block or alter anything by themselves.
"""
from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

from dtf_manager.models.imported_order import ImportedOrderItem
from dtf_manager.models.link_memory import ArtLinkMemory

# The only place where the "looks like a kit" words are configured (whole words, case-insensitive).
KIT_WORDS: tuple[str, ...] = ("KIT", "CASAL", "PAR", "DUPLA")

# Warning 3a / review list: a per-product quantity this high is probably the order quantity typed by mistake.
HIGH_QUANTITY = 5

ORDER_QUANTITY_WARNING = (
    "Parece que você digitou a quantidade do pedido. "
    "Aqui é quantas cópias vão em 1 produto."
)
KIT_CONFIRM_TITLE = "Este produto parece um kit"
KIT_CONFIRM_TEXT = "Este produto parece um kit. Confirma 1 por produto?"


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def looks_like_kit(*texts: str, words: tuple[str, ...] | None = None) -> bool:
    """True when SKU/title contain a kit word as a whole word (case/accents ignored)."""
    wanted = {_fold(word).casefold() for word in (KIT_WORDS if words is None else words)}
    for text in texts:
        tokens = re.findall(r"[^\W_]+", _fold(text).casefold())
        if wanted.intersection(tokens):
            return True
    return False


def art_key(file_reference: str | None) -> str:
    """Identity of an art file for comparisons (same file = same key)."""
    return str(Path(file_reference or "").resolve()).casefold()


def equals_order_quantity(copies_per_product: int, order_quantity: int) -> bool:
    """Warning 3a: same as the order quantity and above 4."""
    return copies_per_product == order_quantity and copies_per_product > HIGH_QUANTITY - 1


def arts_count_text(item: ImportedOrderItem) -> str:
    """Column "Estampas" of the imported items list: how many arts are linked ("1 arte", "2 artes")."""
    count = sum(1 for art in item.linked_arts if art.file_reference)
    return "—" if not count else "1 arte" if count == 1 else f"{count} artes"


# ---- same art, different quantities between variations of one listing ------------------------

@dataclass(frozen=True, slots=True)
class VariationQuantity:
    memory_id: str
    sku: str
    variation: str
    listing_id: str
    file_name: str
    file_reference: str
    copies_per_product: int
    position: int = 0          # index of the art inside its memory


def _rows(memories) -> list[VariationQuantity]:
    return [
        VariationQuantity(memory.id, memory.identity.sku, memory.identity.variation_raw,
                          memory.identity.listing_id, art.file_name, art.file_reference,
                          art.copies_per_product, position)
        for memory in memories for position, art in enumerate(memory.arts)
    ]


def inconsistent_variations(memories, listing_id: str | None = None) -> list[VariationQuantity]:
    """Rows of arts that exist with different quantities among variations of the same listing."""
    groups: dict[tuple[str, str], list[VariationQuantity]] = {}
    for row in _rows(memories):
        if listing_id is not None and row.listing_id != listing_id:
            continue
        groups.setdefault((row.listing_id, art_key(row.file_reference)), []).append(row)
    result: list[VariationQuantity] = []
    for rows in groups.values():
        if len({row.copies_per_product for row in rows}) > 1:
            result.extend(sorted(rows, key=lambda r: (r.sku, r.variation)))
    return result


def variation_mismatch_warning(memories, listing_id: str, file_reference: str,
                               current_sku: str, current_variation: str,
                               current_quantity: int) -> str | None:
    """Warning 3c for the link screen. The current draft counts instead of its saved memory."""
    key = art_key(file_reference)
    rows = [row for row in _rows(memories)
            if row.listing_id == listing_id and art_key(row.file_reference) == key
            and not (row.sku == current_sku and row.variation == current_variation)]
    if not rows:
        return None
    rows.append(VariationQuantity("", current_sku, current_variation, listing_id,
                                  Path(file_reference).name, file_reference, current_quantity))
    if len({row.copies_per_product for row in rows}) < 2:
        return None
    parts = "; ".join(f"{row.variation or row.sku} = {row.copies_per_product}"
                      for row in sorted(rows, key=lambda r: (r.variation, r.sku)))
    return (f"Esta estampa tem quantidades diferentes entre variações do mesmo anúncio: {parts}. "
            "Pode estar certo (ex.: solo e casal), é só um aviso.")


# ---- batch review (read only) -----------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class QuantityReview:
    inconsistent: tuple[VariationQuantity, ...]
    suspicious: tuple[VariationQuantity, ...]     # kit-looking with 1, or quantity >= 5


def review_memories(memories) -> QuantityReview:
    """Read-only: nothing is written anywhere."""
    memories = tuple(memories)
    titles = {memory.id: memory.product_name for memory in memories}
    suspicious = [
        row for row in _rows(memories)
        if row.copies_per_product >= HIGH_QUANTITY
        or (row.copies_per_product == 1 and looks_like_kit(row.sku, titles.get(row.memory_id, "")))
    ]
    return QuantityReview(tuple(inconsistent_variations(memories)), tuple(suspicious))


# ---- "apply this quantity to every variation of this art" ------------------------------------

@dataclass(frozen=True, slots=True)
class QuantityChange:
    memory_id: str
    sku: str
    variation: str
    file_reference: str
    old_quantity: int
    new_quantity: int
    position: int = 0          # which art of the memory (the same file may appear twice)


def plan_quantity_change(memories, listing_id: str, file_reference: str,
                         new_quantity: int) -> list[QuantityChange]:
    """Exact list of what would change: same listing_id and same art file only."""
    key = art_key(file_reference)
    return [
        QuantityChange(row.memory_id, row.sku, row.variation, row.file_reference,
                       row.copies_per_product, new_quantity, row.position)
        for row in _rows(memories)
        if row.listing_id == listing_id and art_key(row.file_reference) == key
        and row.copies_per_product != new_quantity
    ]
