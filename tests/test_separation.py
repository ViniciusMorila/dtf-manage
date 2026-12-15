"""Aba Separação: aggregation per art, color and size (temp databases only)."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dtf_manager.models.imported_order import ImportedOrder, ImportedOrderItem, LinkedArt
from dtf_manager.models.stock import LineDecision
from dtf_manager.services.separation_service import (
    KIT, NO_ART_NAME, SOLO, UNKNOWN_COLOR, UNKNOWN_SIZE, SeparationBuilder,
)
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.services.stock_repository import StockRepository
from dtf_manager.services.stock_service import StockService

_counter = [0]


def art(name, copies=1, folder="C:/artes"):
    _counter[0] += 1
    return LinkedArt(f"a{_counter[0]}", name, f"{folder}/{name}", copies, "manual")


def item(variation, quantity=1, arts=(), sku="SKU", order="1"):
    _counter[0] += 1
    return ImportedOrderItem(
        id=f"i{_counter[0]}", order_id="o", platform_order_number=order, product_name="Camiseta",
        listing_id="L", sku=sku, variation_raw=variation, variation_normalized=variation.lower(),
        variant_id=None, product_image_url=None, product_price=None, product_quantity=quantity,
        linked_arts=list(arts), link_status="linked" if arts else "unlinked")


def orders_of(*items):
    return [ImportedOrder(f"o{index}", it.platform_order_number, None, None, None, [it])
            for index, it in enumerate(items)]


class SeparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = StockService(StockRepository(DTFDatabase(Path(self.temp.name) / "t.db")))
        self.builder = SeparationBuilder(self.service)

    @staticmethod
    def cells(group):
        return {(b.color, size): q for b in group.colors for size, q in b.sizes if q}

    def test_same_art_on_different_lines_skus_colors_and_sizes_shows_once(self):
        ironman = art("IronMan 210.png")
        report = self.builder.build(orders_of(
            item("Preta,P", 50, [ironman], sku="A"),
            item("Preta,M", 100, [ironman], sku="B"),
            item("Branca,M", 30, [ironman], sku="C", order="2"),
            item("Preta,G", 60, [art("IronMan 210.png")], sku="D", order="3")))      # other SKU, same file
        self.assertEqual(1, len(report.groups))
        group = report.groups[0]
        self.assertEqual("IronMan 210", group.name)
        self.assertEqual(240, group.total)
        self.assertEqual({("Preta", "P"): 50, ("Preta", "M"): 100, ("Preta", "G"): 60,
                          ("Branca", "M"): 30}, self.cells(group))
        self.assertEqual([("Preta", 210), ("Branca", 30)], [(b.color, b.subtotal) for b in group.colors])
        self.assertEqual((), group.warnings)
        self.assertEqual(240, report.grand_total)

    def test_kit_couple_counts_one_shirt_per_size_times_the_order_quantity(self):
        pair = art("Casal.png", copies=2)
        report = self.builder.build(orders_of(item("Preto,G - GG", 2, [pair])))
        group = report.groups[0]
        self.assertEqual({("Preta", "G"): 2, ("Preta", "GG"): 2}, self.cells(group))
        self.assertEqual(4, group.total)                   # 2 copies per kit x quantity 2
        self.assertEqual(4, group.shirts)
        self.assertEqual((), group.warnings)

    def test_kit_with_equal_sizes_counts_two_in_that_size(self):
        report = self.builder.build(orders_of(item("Bege,P  -  P", 1, [art("X.png", copies=2)])))
        self.assertEqual({("Bege", "P"): 2}, self.cells(report.groups[0]))

    def test_unrecognized_color_goes_to_its_own_block_with_a_warning_and_nothing_is_lost(self):
        report = self.builder.build(orders_of(item("2,GG", 3, [art("Doom.png")]),
                                              item("Preta,M", 1, [art("Doom.png")], order="2")))
        group = report.groups[0]
        self.assertEqual({(UNKNOWN_COLOR, "GG"): 3, ("Preta", "M"): 1}, self.cells(group))
        self.assertEqual(UNKNOWN_COLOR, group.colors[-1].color)          # always last
        self.assertFalse(group.colors[-1].recognized)
        self.assertEqual(4, group.total)
        self.assertTrue(any("cor não identificada" in w.lower() for w in group.warnings))

    def test_color_chosen_in_the_stock_validation_is_used(self):
        doom = art("Doom.png")
        orders = orders_of(item("2,P", 2, [doom]), item("4,G", 1, [doom], order="2"))
        prep = self.service.prepare_import(orders)
        decisions = {key: LineDecision(color="preta") for key in prep.unresolved}
        report = self.builder.build(orders, (prep, decisions))
        self.assertEqual({("Preta", "P"): 2, ("Preta", "G"): 1}, self.cells(report.groups[0]))
        self.assertEqual((), report.groups[0].warnings)
        without = self.builder.build(orders, (prep, {}))
        self.assertIn((UNKNOWN_COLOR, "P"), self.cells(without.groups[0]))

    def test_unreadable_size_keeps_the_shirt_in_a_size_less_column(self):
        report = self.builder.build(orders_of(item("Preta,XG", 2, [art("A.png")])))
        group = report.groups[0]
        self.assertEqual(2, group.shirts)
        self.assertEqual(2, group.total)
        self.assertIn(UNKNOWN_SIZE, report.sizes)

    def test_line_without_linked_art_goes_to_its_own_group_without_breaking_the_rest(self):
        report = self.builder.build(orders_of(item("Preta,P", 2, [art("A.png")]),
                                              item("Preta,M", 3, [], order="2"),
                                              item("Branca,G - GG", 1, [], order="3")))
        self.assertEqual(1, len(report.groups))
        self.assertEqual(2, report.groups[0].total)
        self.assertEqual(NO_ART_NAME, report.unlinked.name)
        self.assertEqual(5, report.unlinked.total)           # 3 + 2 shirts of the kit
        self.assertTrue(report.unlinked.warnings)
        self.assertEqual(7, report.grand_total)
        self.assertEqual(report.grand_total, report.art_total + report.unlinked.total)

    def test_biggest_art_first_and_totals_match(self):
        report = self.builder.build(orders_of(
            item("Preta,P", 1, [art("Pequena.png")]),
            item("Preta,P", 5, [art("Grande.png")], order="2"),
            item("Preta,P", 3, [art("Media.png")], order="3")))
        self.assertEqual(["Grande", "Media", "Pequena"], [g.name for g in report.groups])
        self.assertEqual(9, report.art_total)
        self.assertEqual(report.grand_total, report.art_total)

    def test_total_that_does_not_match_the_shirts_is_flagged(self):
        report = self.builder.build(orders_of(item("Preto,P - M", 1, [art("Kit.png", copies=1)])))
        group = report.groups[0]
        self.assertEqual(1, group.total)                     # 1 copy per product x 1
        self.assertEqual(2, group.shirts)
        self.assertTrue(any("não bate" in w for w in group.warnings))

    def test_two_arts_on_one_item_each_get_the_shirts(self):
        report = self.builder.build(orders_of(item("Preta,M", 2, [art("Frente.png"), art("Costas.png")])))
        self.assertEqual({"Frente": 2, "Costas": 2}, {g.name: g.total for g in report.groups})
        for group in report.groups:
            self.assertEqual({("Preta", "M"): 2}, self.cells(group))

    def test_empty_and_invalid_input_do_not_break(self):
        self.assertTrue(self.builder.build([]).is_empty)
        self.assertTrue(self.builder.build(None).is_empty)
        broken = item("", 0, [art("A.png")])
        report = self.builder.build(orders_of(broken, item("Preta,P", 1, [art("A.png")], order="2")))
        self.assertEqual(1, report.groups[0].total)
        self.assertTrue(any("sem quantidade válida" in w for w in report.warnings))
        odd = item("???", 1, [art("B.png")], order="3")
        self.assertEqual(1, self.builder.build(orders_of(odd)).groups[0].total)

    def test_sizes_are_the_catalog_ones_with_zeros(self):
        report = self.builder.build(orders_of(item("Preta,M", 1, [art("A.png")])))
        self.assertEqual(("P", "M", "G", "GG"), report.sizes)
        self.assertEqual([("P", 0), ("M", 1), ("G", 0), ("GG", 0)], list(report.groups[0].colors[0].sizes))

    def test_uses_only_the_orders_given(self):
        first = self.builder.build(orders_of(item("Preta,P", 4, [art("A.png")])))
        second = self.builder.build(orders_of(item("Preta,P", 1, [art("A.png")])))
        self.assertEqual(4, first.grand_total)
        self.assertEqual(1, second.grand_total)


class SoloKitTests(unittest.TestCase):
    """Same art in solo and kit orders: one row, same totals, split by kind."""

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.builder = SeparationBuilder(StockService(StockRepository(DTFDatabase(Path(self.temp.name) / "t.db"))))

    @staticmethod
    def kinds(group):
        return [(b.kind, b.color) for b in group.colors]

    @staticmethod
    def cells(group, kind):
        return {(b.color, size): q for b in group.colors if b.kind == kind for size, q in b.sizes if q}

    def mixed_orders(self):
        doom = "Doom.png"
        return orders_of(
            item("Preta,P", 3, [art(doom)], order="1"),
            item("Preta,M", 2, [art(doom)], order="2"),
            item("Preta,G - GG", 4, [art(doom)], order="3"),             # kit of the couple
            item("Branca,M", 6, [art("Solo.png")], order="4"),
            item("Bege,P - M", 2, [art("Casal.png", copies=2)], order="5"),
            item("Preta,GG", 2, [], order="6"))

    def test_same_art_in_solo_and_kit_orders_is_one_row_with_the_summed_total_and_the_split(self):
        report = self.builder.build(self.mixed_orders())
        doom = next(g for g in report.groups if g.name == "Doom")
        self.assertEqual(1, sum(1 for g in report.groups if g.name == "Doom"))
        self.assertEqual((9, 5, 4), (doom.total, doom.solo_total, doom.kit_total))
        self.assertEqual({("Preta", "P"): 3, ("Preta", "M"): 2}, self.cells(doom, SOLO))
        self.assertEqual({("Preta", "G"): 4, ("Preta", "GG"): 4}, self.cells(doom, KIT))
        self.assertEqual([(SOLO, "Preta"), (KIT, "Preta")], self.kinds(doom))     # solo first, then kit

    def test_couple_kit_g_gg_is_one_shirt_in_each_size_marked_as_kit(self):
        report = self.builder.build(orders_of(item("Preta,G - GG", 1, [art("Casal.png")])))
        group = report.groups[0]
        self.assertEqual({("Preta", "G"): 1, ("Preta", "GG"): 1}, self.cells(group, KIT))
        self.assertEqual({}, self.cells(group, SOLO))
        self.assertEqual((1, 0, 1), (group.total, group.solo_total, group.kit_total))

    def test_kit_word_in_the_sku_or_title_marks_a_single_size_item_as_kit(self):
        report = self.builder.build(orders_of(
            item("Preta,G", 1, [art("A.png")], sku="KIT CASAL 12"),
            item("Preta,G", 1, [art("B.png")], sku="BASICA 12", order="2")))
        by_name = {g.name: g for g in report.groups}
        self.assertEqual((0, 1), (by_name["A"].solo_total, by_name["A"].kit_total))
        self.assertEqual((1, 0), (by_name["B"].solo_total, by_name["B"].kit_total))

    def test_art_with_one_kind_only_shows_only_that_kind(self):
        report = self.builder.build(self.mixed_orders())
        solo_only = next(g for g in report.groups if g.name == "Solo")
        kit_only = next(g for g in report.groups if g.name == "Casal")
        self.assertEqual({SOLO}, {b.kind for b in solo_only.colors})
        self.assertEqual({KIT}, {b.kind for b in kit_only.colors})
        self.assertEqual((6, 0), (solo_only.solo_total, solo_only.kit_total))
        self.assertEqual((0, 4), (kit_only.solo_total, kit_only.kit_total))

    def test_color_with_one_kind_has_one_block_and_with_both_has_two(self):
        report = self.builder.build(orders_of(
            item("Preta,P", 1, [art("X.png")], order="1"), item("Preta,G - GG", 1, [art("X.png")], order="2"),
            item("Branca,P", 1, [art("X.png")], order="3")))
        self.assertEqual([(SOLO, "Preta"), (SOLO, "Branca"), (KIT, "Preta")], self.kinds(report.groups[0]))

    def test_totals_are_the_same_as_before_the_split(self):
        report = self.builder.build(self.mixed_orders())
        # hand-computed, without any solo/kit idea: art copies = quantity x copies per product
        self.assertEqual({"Doom": 9, "Solo": 6, "Casal": 4}, {g.name: g.total for g in report.groups})
        self.assertEqual(19, report.art_total)
        self.assertEqual(2, report.unlinked.total)
        self.assertEqual(21, report.grand_total)
        for group in (*report.groups, report.unlinked):
            self.assertEqual(group.total, group.solo_total + group.kit_total)
        # per color/size: every cell of the old (kind-less) count is the sum of its solo and kit cells
        doom = next(g for g in report.groups if g.name == "Doom")
        merged = {}
        for block in doom.colors:
            for size, quantity in block.sizes:
                merged[(block.color, size)] = merged.get((block.color, size), 0) + quantity
        self.assertEqual({("Preta", "P"): 3, ("Preta", "M"): 2, ("Preta", "G"): 4, ("Preta", "GG"): 4},
                         {k: v for k, v in merged.items() if v})

    def test_items_without_art_keep_the_existing_notice(self):
        report = self.builder.build(self.mixed_orders())
        self.assertEqual(NO_ART_NAME, report.unlinked.name)
        self.assertTrue(report.unlinked.warnings)


if __name__ == "__main__":
    unittest.main()
