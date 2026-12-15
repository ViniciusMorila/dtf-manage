"""Aba "Separação": how many shirts to separate, per art, per color and per size.

Only the orders loaded now are used (nothing accumulates from earlier rolls). No Qt, no database writes.

Rules are REUSED, not repeated:
  * color / size of a Variação and the kit rule (one shirt per size token, all x the order quantity)
    come from StockService.classify_item, the same code that feeds the shirt stock;
  * SOLO x KIT: an item is a KIT when its Variação has two or more sizes (the rule above) or its
    SKU / title / Variação has a kit word (art_quantity_review.looks_like_kit, the rule the linking
    warnings already use). Anything else is SOLO. It only labels the shirts: no total changes;
  * the art total of an item is print_plan_service.art_copies (order quantity x copies per product);
  * an art is identified by its file (art_key), never by the line or the SKU.

Nothing is dropped silently: a color the system cannot read goes to UNKNOWN_COLOR (unless the user
chose one when the stock import asked), a size it cannot read goes to UNKNOWN_SIZE, an item without
a linked art goes to the "sem estampa" group. Each of these shows a warning.
"""
from dataclasses import dataclass
from pathlib import Path

from dtf_manager.services.art_quantity_review import art_key, looks_like_kit
from dtf_manager.services.print_plan_service import art_copies
from dtf_manager.utils.stock_names import normalize_name

UNKNOWN_COLOR = "Cor não identificada"
UNKNOWN_SIZE = "Sem tamanho"
NO_ART_NAME = "Sem estampa vinculada"
SOLO, KIT = "solo", "kit"
KIND_ORDER = (SOLO, KIT)                  # solo blocks first, then kit blocks


@dataclass(frozen=True, slots=True)
class ColorBlock:
    color: str
    sizes: tuple[tuple[str, int], ...]      # (size, shirts), in the catalog order, zeros included
    subtotal: int
    recognized: bool                         # False for UNKNOWN_COLOR
    kind: str = SOLO                         # SOLO / KIT: one block per color and kind


@dataclass(frozen=True, slots=True)
class ArtGroup:
    key: str                                 # art_key of the file ("" for the group without art)
    name: str
    file_reference: str | None
    total: int                               # prints needed (art) / shirts (group without art)
    colors: tuple[ColorBlock, ...]
    warnings: tuple[str, ...]
    solo_total: int = 0                      # total split by kind: solo_total + kit_total == total
    kit_total: int = 0

    @property
    def shirts(self) -> int:
        return sum(block.subtotal for block in self.colors)


@dataclass(frozen=True, slots=True)
class SeparationReport:
    groups: tuple[ArtGroup, ...]             # arts, biggest total first
    unlinked: ArtGroup | None                # items without a linked art
    sizes: tuple[str, ...]
    grand_total: int                         # independent count, used to check the sum of the groups
    warnings: tuple[str, ...]

    @property
    def art_total(self) -> int:
        return sum(group.total for group in self.groups)

    @property
    def is_empty(self) -> bool:
        return not self.groups and self.unlinked is None


def _positive(value) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


class _Collector:
    def __init__(self, name: str, file_reference: str | None):
        self.name, self.file_reference = name, file_reference
        self.total = 0
        self.by_kind = {SOLO: 0, KIT: 0}
        self.cells: dict[tuple[str, str, str], int] = {}     # (kind, color, size) -> shirts

    def add_cells(self, cells, kind: str) -> None:
        for (color, size), quantity in cells:
            key = (kind, color, size)
            self.cells[key] = self.cells.get(key, 0) + quantity

    def add_total(self, amount: int, kind: str) -> None:
        self.total += amount
        self.by_kind[kind] += amount


class SeparationBuilder:
    """`stock_service` provides colors and sizes with the stock rules (read only)."""

    def __init__(self, stock_service):
        self.stock = stock_service

    # ---- public ---------------------------------------------------------------------------
    def build(self, orders, resolution=None) -> SeparationReport:
        """`resolution` = (Preparation, decisions) of the stock import: the colors/sizes the user chose
        when the system could not read a Variação. Without it those items stay unidentified."""
        context = self.stock.classification_context()
        colors, sizes = context[0], context[1]
        color_names = {c.id: c.name for c in colors}
        size_names = {s.id: s.name for s in sizes}
        canonical = {normalize_name(c.name): c.name for c in colors}
        chosen = self._chosen(resolution)
        arts: dict[str, _Collector] = {}
        no_art = _Collector(NO_ART_NAME, None)
        grand_total = 0
        warnings: list[str] = []
        skipped = 0
        for order in orders or ():
            for item in getattr(order, "items", ()) or ():
                quantity = _positive(getattr(item, "product_quantity", 0))
                if quantity == 0:
                    skipped += 1
                    continue
                cells = self._cells(item, quantity, context, color_names, size_names, canonical, chosen)
                kind = self._kind(item, cells)
                linked = [art for art in (item.linked_arts or ()) if art.file_reference]
                if not linked:
                    no_art.add_cells(cells, kind)
                    no_art.add_total(sum(q for _, q in cells), kind)
                    grand_total += sum(q for _, q in cells)
                    continue
                for art in linked:
                    copies = art_copies(item, art)
                    collector = arts.setdefault(art_key(art.file_reference),
                                                _Collector(Path(art.file_name or art.file_reference).stem,
                                                           art.file_reference))
                    collector.add_total(copies, kind)
                    collector.add_cells(cells, kind)
                    grand_total += copies
        if skipped:
            warnings.append(f"{skipped} linha(s) sem quantidade válida foram ignoradas.")
        order_of_sizes = self._size_order(sizes, arts, no_art)
        groups = [self._group(key, collector, color_names.values(), order_of_sizes)
                  for key, collector in arts.items()]
        groups.sort(key=lambda group: (-group.total, group.name.casefold()))
        unlinked = (self._group("", no_art, color_names.values(), order_of_sizes, unlinked=True)
                    if no_art.cells else None)
        report_total = sum(g.total for g in groups) + (unlinked.total if unlinked else 0)
        if report_total != grand_total:
            warnings.append(f"A soma das estampas ({report_total}) não bate com o total geral "
                            f"({grand_total}). Avise o suporte.")
        if unlinked is not None:
            warnings.append(f"{unlinked.total} camiseta(s) sem estampa vinculada: vincule as artes na aba DTF.")
        return SeparationReport(tuple(groups), unlinked, order_of_sizes, grand_total, tuple(warnings))

    # ---- shirts of one item ----------------------------------------------------------------------
    @staticmethod
    def _chosen(resolution) -> dict:
        """item id -> LineDecision for the items the user answered in the stock validation."""
        if not resolution:
            return {}
        prep, decisions = resolution
        result = {}
        for key, entries in getattr(prep, "unresolved", {}).items():
            decision = (decisions or {}).get(key)
            if decision is None:
                continue
            for entry in entries:
                result[entry.item.id] = decision
        return result

    @staticmethod
    def _kind(item, cells) -> str:
        """KIT: two or more sizes in the Variação (one cell per size), or a kit word in SKU/title/Variação."""
        if len(cells) > 1 or looks_like_kit(item.sku, item.product_name, item.variation_raw):
            return KIT
        return SOLO

    def _cells(self, item, quantity, context, color_names, size_names, canonical, chosen):
        """[((color, size), shirts)]: one shirt per size of the Variação, each x the order quantity."""
        try:
            entry = self.stock.classify_item(item, context)
        except Exception:                                    # an unreadable item must not break the tab
            entry = None
        decision = chosen.get(item.id)
        color = UNKNOWN_COLOR
        sizes: list[str] = []
        if entry is not None:
            if entry.color_issue is None and entry.color_id is not None:
                color = color_names.get(entry.color_id, UNKNOWN_COLOR)
            elif decision is not None and decision.color not in (None, ""):
                color = self._name(decision.color, color_names, canonical)
            if entry.size_issue is None:
                sizes = [size_names[s] for s in entry.size_ids if s in size_names]
            elif decision is not None and decision.sizes:
                sizes = [self._name(s, size_names, {}, UNKNOWN_SIZE) for s in decision.sizes]
        return [((color, size), quantity) for size in (sizes or [UNKNOWN_SIZE])]

    @staticmethod
    def _name(value, names: dict, canonical: dict, fallback: str = UNKNOWN_COLOR) -> str:
        if isinstance(value, int):
            return names.get(value, fallback)
        text = " ".join(str(value).split())
        return canonical.get(normalize_name(text), text) or fallback

    # ---- grouping --------------------------------------------------------------------------------
    @staticmethod
    def _size_order(sizes, arts, no_art) -> tuple[str, ...]:
        order = [s.name for s in sizes]
        seen = set(order)
        extra = {size for collector in [*arts.values(), no_art] for _, _, size in collector.cells
                 if size not in seen and size != UNKNOWN_SIZE}
        order += sorted(extra)
        if any(size == UNKNOWN_SIZE for collector in [*arts.values(), no_art] for _, _, size in collector.cells):
            order.append(UNKNOWN_SIZE)
        return tuple(order)

    @staticmethod
    def _group(key, collector, catalog_colors, size_order, unlinked=False) -> ArtGroup:
        catalog = list(catalog_colors)
        used = {color for _, color, _ in collector.cells}
        extra = sorted(c for c in used if c not in catalog and c != UNKNOWN_COLOR)
        ordered = [c for c in catalog if c in used] + extra
        if UNKNOWN_COLOR in used:
            ordered.append(UNKNOWN_COLOR)
        blocks = []
        for kind in KIND_ORDER:                  # every solo block first, then the kit blocks
            for color in ordered:
                if not any(k == kind and c == color for k, c, _ in collector.cells):
                    continue
                per_size = tuple((size, collector.cells.get((kind, color, size), 0)) for size in size_order)
                blocks.append(ColorBlock(color, per_size, sum(q for _, q in per_size),
                                         color != UNKNOWN_COLOR, kind))
        total_shirts = sum(block.subtotal for block in blocks)
        warnings = []
        if unlinked:
            warnings.append("Itens sem arte vinculada. Vincule-os na aba DTF para entrarem nas estampas.")
        elif total_shirts != collector.total:
            warnings.append(
                f"A soma por cor e tamanho ({total_shirts}) não bate com o total da estampa "
                f"({collector.total}). Confira \"Estampas por 1 produto\" na memória de vínculos.")
        if UNKNOWN_COLOR in used:
            warnings.append("Há camisetas de cor não identificada. Responda a cor na importação do estoque.")
        if UNKNOWN_SIZE in {size for _, _, size in collector.cells}:
            warnings.append("Há camisetas sem tamanho reconhecido.")
        if unlinked:
            total = total_shirts
            solo = sum(b.subtotal for b in blocks if b.kind == SOLO)
            kit = total - solo
        else:
            total, solo, kit = collector.total, collector.by_kind[SOLO], collector.by_kind[KIT]
        return ArtGroup(key, collector.name, collector.file_reference, total, tuple(blocks),
                        tuple(warnings), solo, kit)
