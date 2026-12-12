"""Aba Filtro: the search over the imported orders (pure logic, no database)."""
import unittest

from dtf_manager.models.imported_order import ImportedOrder, ImportedOrderItem
from dtf_manager.services.order_search import MAX_ORDERS, search_orders

_n = [0]


def item(sku, number, name="Camiseta", variation="Preta,M", quantity=1):
    _n[0] += 1
    return ImportedOrderItem(f"i{_n[0]}", "o", number, name, "L", sku, variation, variation.lower(),
                             None, None, None, quantity)


def order(number, items, customer=None, upseller=None):
    return ImportedOrder(f"o{number}", number, upseller, "Shopee", "Loja", list(items),
                         customer_name=customer)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.orders = [
            order("2612AAA", [item("DOOM-PRETO-M", "2612AAA")], customer="João da Silva", upseller="UP111"),
            order("2612BBB", [item("IRON-BRANCO-G", "2612BBB"), item("DOOM-PRETO-M", "2612BBB")],
                  customer="Maria Souza", upseller="UP222"),
            order("2612CCC", [item("THOR-PRETO-GG", "2612CCC")], customer="JOAO SILVEIRA", upseller="UP333"),
            order("2612DDD", [item("THOR-PRETO-P", "2612DDD")], customer="João da Silva", upseller="UP444"),
        ]

    def numbers(self, query):
        return [m.order.platform_order_number for m in search_orders(self.orders, query).matches]

    def test_partial_name_ignores_case_and_accents(self):
        self.assertEqual(["2612AAA", "2612CCC", "2612DDD"], self.numbers("joao sil"))
        self.assertEqual(["2612AAA", "2612DDD"], self.numbers("JOÃO DA SILVA"))
        self.assertEqual(["2612BBB"], self.numbers("  souza  "))

    def test_words_can_come_in_any_order(self):
        self.assertEqual(["2612AAA", "2612DDD"], self.numbers("silva joao"))

    def test_by_sku_whole_or_part(self):
        self.assertEqual(["2612AAA", "2612BBB"], self.numbers("doom-preto-m"))
        self.assertEqual(["2612CCC", "2612DDD"], self.numbers("thor"))

    def test_exact_sku_shows_only_the_items_of_that_sku(self):
        match = search_orders(self.orders, "DOOM-PRETO-M").matches[1]      # the order with two items
        self.assertEqual("2612BBB", match.order.platform_order_number)
        self.assertEqual(["DOOM-PRETO-M"], [i.sku for i in match.items])
        whole = search_orders(self.orders, "iron").matches[0]               # not exact: whole order
        self.assertEqual(2, len(whole.items))

    def test_order_number_platform_or_upseller(self):
        self.assertEqual(["2612CCC"], self.numbers("2612ccc"))
        self.assertEqual(["2612BBB"], self.numbers("up222"))

    def test_exact_number_or_sku_comes_first(self):
        self.orders.append(order("2612", [item("X", "2612")]))               # a number that is a prefix of the others
        self.assertEqual("2612", self.numbers("2612")[0])
        self.assertEqual(5, len(self.numbers("2612")))

    def test_no_result_and_empty_query(self):
        self.assertEqual(0, search_orders(self.orders, "naoexiste").total)
        self.assertEqual((), search_orders(self.orders, "naoexiste").matches)
        for empty in ("", "   ", None):
            self.assertEqual(0, search_orders(self.orders, empty).total)

    def test_several_orders_of_the_same_customer(self):
        result = search_orders(self.orders, "joao da silva")
        self.assertEqual(2, result.total)
        self.assertFalse(result.truncated)

    def test_limit_of_fifty_with_the_real_total(self):
        many = [order(f"N{i:04d}", [item("SKU-X", f"N{i:04d}")]) for i in range(120)]
        result = search_orders(many, "sku-x")
        self.assertEqual(MAX_ORDERS, len(result.matches))
        self.assertEqual(120, result.total)
        self.assertTrue(result.truncated)

    def test_strange_or_empty_fields_do_not_break_the_search(self):
        weird = ImportedOrder("o", None, None, None, None, [item("", "x"), item(None, "y")], customer_name=None)
        self.assertEqual(0, search_orders([weird], "abc").total)
        empty = ImportedOrder("o2", "", None, None, None, [])
        self.assertEqual(0, search_orders([empty], "abc").total)
        self.assertEqual(0, search_orders(None, "abc").total)
        self.assertEqual(1, search_orders([order("1", [item("A", "1")], customer=12345)], "123").total)

    def test_customer_name_is_optional_and_order_without_it_is_still_found_by_sku(self):
        self.assertEqual(["2612DDD"], self.numbers("thor-preto-p"))


class OptionalColumnsTests(unittest.TestCase):
    """Customer name / date are read ONLY when the export has them (the current UpSeller one does not)."""

    @staticmethod
    def grouped(rows):
        from dtf_manager.mappers.upseller_import_mapper import map_upseller_row
        from dtf_manager.services.order_import_service import group_order_items
        items = [map_upseller_row(value, index + 2) for index, value in enumerate(rows)]
        return group_order_items(items, rows)

    @staticmethod
    def row(order="A", **extra):
        from dtf_manager.core.upseller_columns import UPSELLER_COLUMNS as C
        data = {C["platform_order_number"]: order, C["product_name"]: "P", C["listing_id"]: "1",
                C["sku"]: "S", C["variation"]: "Preta,M", C["product_quantity"]: 1}
        data.update(extra)
        return data

    def test_current_export_without_those_columns_still_imports(self):
        orders = self.grouped([self.row()])
        self.assertIsNone(orders[0].customer_name)
        self.assertIsNone(orders[0].order_date)

    def test_customer_and_date_are_read_when_present_ignoring_case_accents_and_spaces(self):
        from datetime import datetime
        orders = self.grouped([self.row(**{"nome  do COMPRADOR": "  João  da Silva ", "Data do Pedido": datetime(2026, 12, 7, 9, 30)})])
        self.assertEqual("João da Silva", orders[0].customer_name)
        self.assertEqual("07/12/2026 09:30", orders[0].order_date)
        self.assertEqual("07/12/2026", self.grouped([self.row(Data=datetime(2026, 12, 7))])[0].order_date)

    def test_empty_values_become_none(self):
        self.assertIsNone(self.grouped([self.row(Cliente="  ")])[0].customer_name)

    def test_saved_operation_without_the_new_fields_still_loads_and_new_ones_survive(self):
        from dataclasses import asdict
        from dtf_manager.services.active_operation_repository import _decode_order
        old = asdict(self.grouped([self.row()])[0])
        old.pop("customer_name"); old.pop("order_date")
        self.assertIsNone(_decode_order(old).customer_name)
        new = asdict(self.grouped([self.row(Cliente="Ana")])[0])
        self.assertEqual("Ana", _decode_order(new).customer_name)


if __name__ == "__main__":
    unittest.main()
