"""Clearing the link memory must leave the next import fully unlinked; manual links feed the
automatic link of the following imports (memory only, never the art files' names)."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from dtf_manager.models.automatic_link import ArtCandidate
from dtf_manager.models.imported_order import ImportedOrder, ImportedOrderItem, LinkedArt
from dtf_manager.services.automatic_art_linker import auto_link_orders
from dtf_manager.services.link_memory_repository import (
    ProductLinkMemoryRepository, SqliteProductLinkMemoryRepository,
)
from dtf_manager.services.link_memory_service import ArtLinkMemoryService
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.utils.art_matching import matching_tokens, normalize_for_matching


def make_item(sku, quantity=1, variation="Preta,G", number="A1"):
    return ImportedOrderItem(
        f"item-{sku}-{number}", f"order-{number}", number, f"Produto {sku}", "111", sku, variation,
        normalize_for_matching(variation), "999", None, None, quantity, [], "unlinked")


def orders_for(*items):
    return [ImportedOrder("order", "ORDER", None, None, None, list(items))]


def candidate_named(path: Path):
    name = path.name
    return ArtCandidate(
        name, name, path.stem, normalize_for_matching(name, remove_extension=True), path.suffix,
        str(path), name, matching_tokens(name, remove_extension=True))


class LinkMemoryResetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.folder = Path(self.temporary.name)
        self.db_path = self.folder / "data" / "dtf_manager.db"      # temporary, never the real one
        self.arts = {}
        for sku in ("SKU-1", "SKU-2", "SKU-3"):
            path = self.folder / f"{sku}.png"
            Image.new("RGBA", (2, 2)).save(path)
            self.arts[sku] = path
        self.open_app()

    def tearDown(self):
        self.temporary.cleanup()

    def open_app(self):
        """(Re)opens the repository from disk, like starting the app again."""
        self.repository = SqliteProductLinkMemoryRepository(
            DTFDatabase(self.db_path), self.db_path.with_name("art_link_memory.json"))
        self.service = ArtLinkMemoryService(self.repository)

    def link_by_hand(self, sku, copies=1):
        item = replace(
            make_item(sku), link_status="linked",
            linked_arts=[LinkedArt(sku, f"{sku}.png", str(self.arts[sku].resolve()), copies, "manual")])
        self.service.remember_item(item, str(self.folder))

    def run_import(self, *items, quantity_files=True):
        candidates = tuple(candidate_named(p) for p in self.arts.values()) if quantity_files else ()
        return auto_link_orders(orders_for(*items), candidates, self.service, str(self.folder))

    @staticmethod
    def statuses(outcome):
        return {i.sku: i.link_status for o in outcome.orders for i in o.items}

    def test_1_memory_filled_links_automatically(self):
        self.link_by_hand("SKU-1")
        outcome = self.run_import(make_item("SKU-1"))
        self.assertEqual({"SKU-1": "linked"}, self.statuses(outcome))
        self.assertEqual("memory", outcome.orders[0].items[0].linked_arts[0].link_method)

    def test_2_clear_all_then_import_brings_nothing_linked(self):
        for sku in self.arts:
            self.link_by_hand(sku)
        self.repository.clear()
        # the art files are still in the folder (and named after the SKUs): they must not link
        outcome = self.run_import(*(make_item(s) for s in self.arts))
        self.assertEqual({"SKU-1": "unlinked", "SKU-2": "unlinked", "SKU-3": "unlinked"},
                         self.statuses(outcome))
        self.assertEqual(0, outcome.memory_linked_count)

    def test_3_manual_links_serve_only_those_skus_next_time(self):
        self.repository.clear()
        self.link_by_hand("SKU-1")
        self.link_by_hand("SKU-2")
        outcome = self.run_import(
            *(make_item(s, number="B2") for s in ("SKU-1", "SKU-2", "SKU-3")))
        self.assertEqual({"SKU-1": "linked", "SKU-2": "linked", "SKU-3": "unlinked"},
                         self.statuses(outcome))

    def test_4_behavior_survives_restart(self):
        self.link_by_hand("SKU-1")
        self.link_by_hand("SKU-2")
        self.open_app()
        outcome = self.run_import(*(make_item(s) for s in self.arts))
        self.assertEqual({"SKU-1": "linked", "SKU-2": "linked", "SKU-3": "unlinked"},
                         self.statuses(outcome))
        self.repository.clear()
        self.open_app()
        self.assertEqual(0, len(self.repository.list_all()))
        outcome = self.run_import(*(make_item(s) for s in self.arts))
        self.assertEqual(0, outcome.memory_linked_count)
        self.assertTrue(all(v == "unlinked" for v in self.statuses(outcome).values()))

    def test_5_final_quantity_is_saved_quantity_times_order_quantity(self):
        self.link_by_hand("SKU-1", copies=3)
        self.open_app()
        outcome = self.run_import(make_item("SKU-1", quantity=4))
        item = outcome.orders[0].items[0]
        self.assertEqual(3, item.linked_arts[0].copies_per_product)
        self.assertEqual(12, item.product_quantity * item.linked_arts[0].copies_per_product)

    def test_file_names_alone_never_link_unless_explicitly_asked(self):
        item = make_item("SKU-1")
        names_only = auto_link_orders(
            orders_for(item), (candidate_named(self.arts["SKU-1"]),), self.service, str(self.folder))
        self.assertEqual("unlinked", names_only.orders[0].items[0].link_status)
        opt_in = auto_link_orders(
            orders_for(item), (candidate_named(self.arts["SKU-1"]),), self.service,
            str(self.folder), match_by_filename=True)
        self.assertEqual("linked", opt_in.orders[0].items[0].link_status)

    def test_clear_does_not_resurrect_memory_from_the_old_json_file(self):
        legacy_path = self.db_path.with_name("art_link_memory.json")
        legacy = ProductLinkMemoryRepository(legacy_path)
        ArtLinkMemoryService(legacy).remember_item(
            replace(make_item("SKU-1"), link_status="linked", linked_arts=[
                LinkedArt("a", "SKU-1.png", str(self.arts["SKU-1"].resolve()), 1, "manual")]),
            str(self.folder))
        self.assertTrue(legacy_path.exists())
        self.open_app()                      # first start with the old file: it is migrated once
        self.assertEqual(1, len(self.repository.list_all()))
        self.assertFalse(legacy_path.exists())
        self.repository.clear()
        self.open_app()                      # restart after clearing
        self.assertEqual(0, len(self.repository.list_all()))

    def test_clear_retires_a_leftover_old_json_file(self):
        legacy_path = self.db_path.with_name("art_link_memory.json")
        legacy_path.write_text("{}", encoding="utf-8")
        self.repository.clear()
        self.assertFalse(legacy_path.exists())
        self.assertTrue(any(p.name.startswith("art_link_memory.json.migrated")
                            for p in legacy_path.parent.iterdir()))

    def test_clear_leaves_other_data_alone(self):
        stock_marker = self.db_path.parent / "export_history.json"
        stock_marker.write_text("keep", encoding="utf-8")
        self.link_by_hand("SKU-1")
        self.repository.clear()
        self.assertEqual("keep", stock_marker.read_text(encoding="utf-8"))
        self.assertTrue(self.db_path.exists())


if __name__ == "__main__":
    unittest.main()
