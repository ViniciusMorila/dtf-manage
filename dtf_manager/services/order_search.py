"""Aba "Filtro": find orders by customer name, SKU or order number in the orders already imported.

Pure logic, no Qt. Uses only the data of ImportedOrder (nothing is read from the spreadsheet again).
Case, accents and extra spaces are ignored; the search is partial ("joao sil" finds "João da Silva"):
every word typed has to appear somewhere in the order's customer / order numbers / SKUs.
"""
from dataclasses import dataclass

from dtf_manager.utils.stock_names import normalize_name

MAX_ORDERS = 50


@dataclass(frozen=True, slots=True)
class OrderMatch:
    order: object
    items: tuple            # the items to show: the ones whose SKU matched, or all of them
    exact: bool             # the query is exactly an order number or a SKU of this order


@dataclass(frozen=True, slots=True)
class SearchResult:
    matches: tuple[OrderMatch, ...]     # at most MAX_ORDERS
    total: int                          # orders found (before the limit)

    @property
    def truncated(self) -> bool:
        return self.total > len(self.matches)


def _text(value) -> str:
    try:
        return normalize_name(value)
    except Exception:
        return ""


def _fields(order) -> tuple[str, ...]:
    return tuple(_text(getattr(order, name, None)) for name in
                 ("platform_order_number", "upseller_order_number", "customer_name"))


def search_orders(orders, query, limit: int = MAX_ORDERS) -> SearchResult:
    """Orders matching `query`; exact order-number / SKU matches first, then the file order."""
    wanted = _text(query)
    if not wanted:
        return SearchResult((), 0)
    words = wanted.split()
    found: list[tuple[int, int, OrderMatch]] = []
    for position, order in enumerate(orders or ()):
        items = tuple(getattr(order, "items", None) or ())
        order_fields = _fields(order)
        skus = [_text(getattr(item, "sku", None)) for item in items]
        haystack = " ".join([*order_fields, *skus])
        if not all(word in haystack for word in words):
            continue
        exact_order = wanted in (order_fields[0], order_fields[1])
        exact_items = [item for item, sku in zip(items, skus) if sku and sku == wanted]
        exact = exact_order or bool(exact_items)
        # Only the items of the typed SKU when the search is an exact SKU; else the whole order.
        shown = tuple(exact_items) if exact_items and not exact_order else items
        rank = 0 if exact else 1
        found.append((rank, position, OrderMatch(order, shown, exact)))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    matches = tuple(entry[2] for entry in found)
    return SearchResult(matches[:max(0, limit)], len(matches))
