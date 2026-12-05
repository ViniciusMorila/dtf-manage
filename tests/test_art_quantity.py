"""Quantity per product: totals, warnings, "apply to all variations" and the review report.

Everything runs against temporary databases/folders, never the real dtf_manager.db."""
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from dtf_manager.models.imported_order import ImportedOrder, LinkedArt
from dtf_manager.services.art_quantity_review import (
    ORDER_QUANTITY_WARNING, equals_order_quantity, arts_count_text, inconsistent_variations,
    looks_like_kit, review_memories,
)
from dtf_manager.services.link_memory_repository import SqliteProductLinkMemoryRepository
from dtf_manager.services.link_memory_service import ArtLinkMemoryService, identity_from_item
from dtf_manager.services.print_plan_service import (
    build_dtf_print_plan, count_art_copies, prepare_print_plan_for_roll,
)
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.state.order_import_state import OrderImportState
from dtf_manager.ui.pages.link_memory_page import LinkMemoryPage, QuantityReviewDialog
from dtf_manager.ui.pages.manual_linking_page import ManualLinkingPage
from dtf_manager.ui.styles import APP_STYLE
from dtf_manager.ui.widgets.artwork_item import ArtworkItem
from dtf_manager.ui.widgets.order_items_table import OrderItemsTable
from dtf_manager.ui.widgets.roll_view import RollView
from tests.art_fakes import make_art, make_art_service, make_folder
from tests.stock_fakes import make_item, make_order


def arts_for(item, paths_and_copies):
    return [LinkedArt(f"{item.id}-{i}", Path(p).name, str(Path(p).resolve()), copies, "manual", 10.0, 10.0)
            for i, (p, copies) in enumerate(paths_and_copies)]


def linked(order, paths_and_copies, quantity=1, sku="SKU-1", variation="Preta,G",
           listing="L1", variant="V1", name="Camiseta"):
    item = make_item(order, variation, quantity, sku, listing, variant, name)
    return replace(item, linked_arts=arts_for(item, paths_and_copies), link_status="linked")


class QtCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(APP_STYLE)

    def setUp(self):
        self.folder = make_folder()
        self.front = make_art(self.folder, "frente.png")
        self.back = make_art(self.folder, "costas.png")
        self.solo = make_art(self.folder, "mr doom mascara.png")
        self.db_path = Path(tempfile.mkdtemp()) / "dtf_manager.db"      # temporary, never the real one
        self.repository = SqliteProductLinkMemoryRepository(DTFDatabase(self.db_path))
        self.service = ArtLinkMemoryService(self.repository)

    def remember(self, item):
        return self.service.remember_item(item)

    def quantities(self):
        return {(m.identity.sku, m.identity.variation_raw, Path(a.file_reference).name): a.copies_per_product
                for m in self.repository.list_all() for a in m.arts}


def roll_item_count(plan) -> int:
    view = RollView()
    for entry in prepare_print_plan_for_roll(plan, lambda path: (10.0, 10.0)):
        view.add_artwork(str(entry.file_path), entry.width_cm * 10, entry.height_cm * 10, entry.quantity)
    return sum(isinstance(item, ArtworkItem) for item in view.scene().items())


class BusinessRuleTests(QtCase):
    def check(self, order_quantity, arts, expected):
        """expected: {file name: total}, in the print plan, on the roll and in the art stock."""
        item = linked("1", arts, order_quantity)
        orders = [make_order("1", item)]
        plan = build_dtf_print_plan(orders, validate_files=False)
        self.assertEqual(expected, {a.file_name: a.total_copies for a in plan.arts})
        self.assertEqual(sum(expected.values()), roll_item_count(plan))
        count = count_art_copies(orders)
        self.assertEqual(expected, {a.file_name: a.copies for a in count.arts.values()})
        arts_service, _stock, _path = make_art_service()
        arts_service.replace_future(count)
        for name, total in expected.items():
            self.assertEqual(total, next(r.future for r in arts_service.snapshot().rows if r.name == name))
        return item

    def test_solo_with_one_art(self):
        for quantity in (1, 2, 3):
            with self.subTest(quantity=quantity):
                self.check(quantity, [(self.solo, 1)], {"mr doom mascara.png": quantity})

    def test_couple_kit_front_2_back_2(self):
        for quantity in (1, 2, 3):
            with self.subTest(quantity=quantity):
                self.check(quantity, [(self.front, 2), (self.back, 2)],
                           {"frente.png": 2 * quantity, "costas.png": 2 * quantity})

    def test_front_1_back_1_order_3(self):
        self.check(3, [(self.front, 1), (self.back, 1)], {"frente.png": 3, "costas.png": 3})

    def test_reimporting_the_sku_with_other_order_quantities_does_not_change_memory(self):
        first = linked("1", [(self.front, 2), (self.back, 2)], 1)
        self.remember(first)
        before = self.quantities()
        for order_quantity in (1, 5, 12):
            again = replace(first, id=f"again-{order_quantity}", product_quantity=order_quantity,
                            linked_arts=[], link_status="unlinked")
            match = self.service.find_and_resolve(again)
            self.assertEqual([2, 2], [a.copies_per_product for a in match.arts])
            self.assertEqual(before, self.quantities())
        self.assertEqual({("SKU-1", "Preta,G", "frente.png"): 2, ("SKU-1", "Preta,G", "costas.png"): 2}, before)

    def test_same_order_two_variations_of_one_listing_are_kept_apart(self):
        m = linked("1", [(self.solo, 1)], 1, variation="Preta,M", variant="VM")
        g = linked("1", [(self.solo, 1)], 3, variation="Preta,G", variant="VG")
        order = make_order("1", m, g)
        self.assertEqual(4, build_dtf_print_plan([order], validate_files=False).arts[0].total_copies)
        self.remember(m)
        self.remember(g)
        self.assertEqual(2, len(self.repository.list_all()))


class ArtsColumnTests(QtCase):
    def test_count_text(self):
        one = linked("1", [(self.solo, 3)], 2)
        two = linked("1", [(self.front, 2), (self.back, 2)], 2)
        self.assertEqual("1 arte", arts_count_text(one))
        self.assertEqual("2 artes", arts_count_text(two))
        self.assertEqual("—", arts_count_text(replace(one, linked_arts=[], link_status="unlinked")))

    def test_column_shows_only_the_art_count_and_status_does_not_repeat_it(self):
        base = linked("1", [(self.front, 2), (self.back, 2)], 3)
        memory_item = replace(base, linked_arts=[replace(a, link_method="memory") for a in base.linked_arts])
        single = replace(linked("2", [(self.solo, 1)], 3), linked_arts=[replace(
            linked("2", [(self.solo, 1)], 3).linked_arts[0], link_method="manual")])
        unlinked = replace(linked("3", [(self.solo, 1)], 1), linked_arts=[], link_status="unlinked")
        table = OrderItemsTable()
        table.set_items((memory_item, single, unlinked))
        self.assertEqual("ESTAMPAS", table.horizontalHeaderItem(6).text())
        self.assertEqual(["2 artes", "1 arte", "—"], [table.item(r, 6).text() for r in range(3)])
        self.assertEqual(["VINCULADO · MEMÓRIA", "VINCULADO · MANUAL", "NÃO VINCULADO"],
                         [table.item(r, 7).text() for r in range(3)])
        for row in range(3):
            self.assertNotIn("arte", table.item(row, 7).text().replace("NÃO VINCULADO", ""))

    def test_business_totals_are_unchanged_behind_the_column(self):
        base = linked("1", [(self.front, 2), (self.back, 2)], 3)
        plan = build_dtf_print_plan([make_order("1", base)], validate_files=False)
        self.assertEqual({"frente.png": 6, "costas.png": 6}, {a.file_name: a.total_copies for a in plan.arts})


class WarningRuleTests(unittest.TestCase):
    def test_3a_equal_to_order_and_above_4(self):
        self.assertTrue(equals_order_quantity(12, 12))
        self.assertTrue(equals_order_quantity(5, 5))
        self.assertFalse(equals_order_quantity(4, 4))
        self.assertFalse(equals_order_quantity(12, 3))

    def test_kit_words_are_whole_words_and_case_insensitive(self):
        self.assertTrue(looks_like_kit("camisa-kit-2", ""))
        self.assertTrue(looks_like_kit("X", "Camiseta Casal Doom"))
        self.assertTrue(looks_like_kit("x", "Par de canecas"))
        self.assertFalse(looks_like_kit("PARQUE", "Kitchen"))
        self.assertTrue(looks_like_kit("SKU_DUPLA", ""))


class PageCase(QtCase):
    def open_page(self, *items, current=0):
        self.state = OrderImportState()
        self.state.replace_orders([make_order("1", *items)])
        page = ManualLinkingPage(self.state, self.service)
        page.show()
        self.addCleanup(lambda: (self.app.removeEventFilter(page), page.close(), page.deleteLater()))
        page.start_single(items[current].id)
        return page


class PageWarningTests(PageCase):
    def test_label_is_kept_and_the_removed_extras_are_gone(self):
        from PySide6.QtWidgets import QLabel, QPushButton
        page = self.open_page(linked("1", [(self.front, 1), (self.back, 1)], 12))
        card = page._cards[0]
        self.assertIn("Estampas por 1 produto", self._label_texts(card))
        texts = [w.text() for w in page.findChildren(QLabel)] + [w.text() for w in page.findChildren(QPushButton)]
        self.assertFalse([t for t in texts if "TOTAL POR ESTAMPA" in t.upper() or "por produto =" in t
                          or "Aplicar esta quantidade" in t])
        for name in ("totals_summary",):
            self.assertFalse(hasattr(page, name))
        for name in ("formula_label", "apply_all_button"):
            self.assertFalse(hasattr(card, name))

    def test_3a_appears_only_when_equal_to_the_order_and_above_4(self):
        page = self.open_page(linked("1", [(self.front, 1), (self.back, 1)], 12))
        card = page._cards[0]
        self.assertTrue(card.warning_label.isHidden())
        card.quantity.setValue(12)
        self.assertFalse(card.warning_label.isHidden())
        self.assertIn(ORDER_QUANTITY_WARNING, card.warning_label.text())
        card.quantity.setValue(2)
        self.assertTrue(card.warning_label.isHidden())

    @staticmethod
    def _label_texts(card):
        from PySide6.QtWidgets import QLabel
        return [w.text() for w in card.findChildren(QLabel) if w.text() in ("Largura", "Altura", "Estampas por 1 produto")]

    def test_3b_kit_with_one_asks_confirmation_and_does_not_persist_the_state(self):
        item = linked("1", [(self.solo, 1)], 1, sku="CAMISA-CASAL")
        page = self.open_page(item)
        with patch.object(page, "_confirm_kit_quantity", return_value=False) as ask:
            page._save()
        ask.assert_called_once()
        self.assertEqual((), self.repository.list_all())            # "Mudar quantidade": nothing saved
        with patch.object(page, "_confirm_kit_quantity", return_value=True) as ask:
            page._save()
        self.assertEqual(1, len(self.repository.list_all()))
        self.assertEqual({("CAMISA-CASAL", "Preta,G", "mr doom mascara.png"): 1}, self.quantities())

    def test_3b_does_not_ask_for_a_kit_with_more_than_one_or_a_plain_product(self):
        kit = linked("1", [(self.solo, 2)], 1, sku="KIT-1")
        plain = linked("1", [(self.solo, 1)], 1, sku="SKU-9", variation="Preta,M", variant="V2")
        for item in (kit, plain):
            page = self.open_page(item)
            with patch.object(page, "_confirm_kit_quantity") as ask:
                page._save()
            ask.assert_not_called()

    def test_3c_same_art_different_quantities_between_variations(self):
        self.remember(linked("0", [(self.solo, 2)], 1, sku="SOLO - DOUTOR DOOM-Preta-M",
                             variation="Preta-M", variant="VM"))
        current = linked("1", [(self.solo, 1)], 1, sku="SOLO - DOUTOR DOOM-Preta-G",
                         variation="Preta-G", variant="VG")
        page = self.open_page(current)
        text = page._cards[0].warning_label.text()
        self.assertFalse(page._cards[0].warning_label.isHidden())
        self.assertIn("Preta-M = 2", text)
        self.assertIn("Preta-G = 1", text)
        page._cards[0].quantity.setValue(2)                          # equal now: no warning
        self.assertTrue(page._cards[0].warning_label.isHidden())

    def test_3c_other_listing_or_other_art_does_not_warn(self):
        self.remember(linked("0", [(self.solo, 2)], 1, variation="Preta-M", variant="VM", listing="OTHER"))
        self.remember(linked("0", [(self.front, 3)], 1, variation="Preta-P", variant="VP"))
        page = self.open_page(linked("1", [(self.solo, 1)], 1))
        self.assertTrue(page._cards[0].warning_label.isHidden())


class ApplyToAllVariationsTests(PageCase):
    def seed(self):
        for variation, front, back, listing in (("M", 2, 2, "L1"), ("G", 1, 1, "L1"), ("P", 1, 4, "L1"),
                                                ("M", 1, 1, "L2")):
            self.remember(linked("0", [(self.front, front), (self.back, back)], 1, sku=f"SKU-{variation}",
                                 variation=variation, variant=f"V{variation}{listing}", listing=listing))

    def test_changes_only_same_listing_and_same_art_after_backup(self):
        self.seed()
        before = self.quantities()
        service = self.service
        changes = service.plan_quantity_for_art("L1", str(self.front), 2)
        self.assertEqual({("SKU-G", 1, 2), ("SKU-P", 1, 2)}, {(c.sku, c.old_quantity, c.new_quantity) for c in changes})
        self.assertEqual(before, self.quantities())                  # planning writes nothing
        backup = service.apply_quantity_changes(changes)
        self.assertTrue(backup.exists())
        self.assertRegex(backup.name, r"^dtf_manager-\d{8}-\d{6}\.db$")
        self.assertEqual(self.db_path.parent, backup.parent)
        after = self.quantities()
        expected = dict(before)
        expected[("SKU-G", "G", "frente.png")] = 2
        expected[("SKU-P", "P", "frente.png")] = 2
        self.assertEqual(expected, after)                            # backs/costas and L2 untouched


class SameArtTwiceInOneMemoryTests(QtCase):
    def test_update_touches_only_the_given_position(self):
        self.remember(linked("0", [(self.solo, 1), (self.solo, 3)], 1, sku="TWICE"))
        memory = self.repository.list_all()[0]
        self.assertEqual([1, 3], [a.copies_per_product for a in memory.arts])
        changes = [c for c in self.service.plan_quantity_for_art("L1", str(self.solo), 5)]
        self.assertEqual([0, 1], sorted(c.position for c in changes))
        self.service.apply_quantity_changes([c for c in changes if c.position == 1])
        self.assertEqual([1, 5], [a.copies_per_product for a in self.repository.list_all()[0].arts])

    def test_json_repository_also_uses_the_position(self):
        from dtf_manager.services.link_memory_repository import ProductLinkMemoryRepository
        repo = ProductLinkMemoryRepository(Path(tempfile.mkdtemp()) / "memory.json")
        service = ArtLinkMemoryService(repo)
        service.remember_item(linked("0", [(self.solo, 1), (self.solo, 3)], 1, sku="TWICE"))
        change = [c for c in service.plan_quantity_for_art("L1", str(self.solo), 5) if c.position == 0]
        repo.update_quantities(change)
        self.assertEqual([5, 3], [a.copies_per_product for a in repo.list_all()[0].arts])


class ReviewReportTests(QtCase):
    def seed(self):
        self.remember(linked("0", [(self.solo, 2)], 1, sku="A-M", variation="M", variant="1"))
        self.remember(linked("0", [(self.solo, 1)], 1, sku="A-G", variation="G", variant="2"))
        self.remember(linked("0", [(self.front, 1)], 1, sku="KIT-CASAL", variation="U", variant="3", listing="L2"))
        self.remember(linked("0", [(self.back, 12)], 1, sku="B-1", variation="U", variant="4", listing="L3"))

    def test_lists(self):
        self.seed()
        report = review_memories(self.repository.list_all())
        self.assertEqual([("A-G", 1), ("A-M", 2)], [(r.sku, r.copies_per_product) for r in report.inconsistent])
        self.assertEqual({("KIT-CASAL", 1), ("B-1", 12)}, {(r.sku, r.copies_per_product) for r in report.suspicious})
        self.assertEqual(2, len(inconsistent_variations(self.repository.list_all())))

    def test_report_is_read_only_and_reachable_from_the_memory_page(self):
        self.seed()
        before = self.quantities()
        mtime = self.db_path.stat().st_mtime_ns
        page = LinkMemoryPage(self.repository)
        self.addCleanup(page.deleteLater)
        with patch.object(QuantityReviewDialog, "exec") as run:
            page.review_button.click()
        run.assert_called_once()
        dialog = QuantityReviewDialog(self.repository.list_all())
        self.addCleanup(dialog.deleteLater)
        self.assertEqual((2, 2), tuple(t.rowCount() for t in dialog.tables))
        self.assertEqual(["A-G", "G", "mr doom mascara.png", "1"],
                         [dialog.tables[0].item(0, c).text() for c in range(4)])
        self.assertEqual(before, self.quantities())
        self.assertEqual(mtime, self.db_path.stat().st_mtime_ns)


if __name__ == "__main__":
    unittest.main()
