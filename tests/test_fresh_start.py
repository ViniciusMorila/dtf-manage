"""'Limpar e recomeçar do zero': every memory of old orders goes away, stock/arts/config stay.
Only temporary databases and folders are used, never the real data."""
import json
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

from dtf_manager.models.imported_order import ImportedOrder, ImportedOrderItem, LinkedArt
from dtf_manager.models.production_history import BatchRollSettingsSnapshot
from dtf_manager.models.production_validation import ProductionValidationResult
from dtf_manager.services.active_operation_service import (
    build_import_operation_fingerprint, create_active_operation,
)
from dtf_manager.services.art_folder_listing import list_art_files
from dtf_manager.services.art_stock_repository import ArtStockRepository
from dtf_manager.services.art_stock_service import ArtStockService
from dtf_manager.services.export_history_repository import ExportHistoryRepository, ExportRecord
from dtf_manager.services.fresh_start_service import FreshStartError, FreshStartService
from dtf_manager.services.import_history_analyzer import analyze_imported_orders_against_history
from dtf_manager.services.link_memory_repository import SqliteProductLinkMemoryRepository
from dtf_manager.services.link_memory_service import ArtLinkMemoryService
from dtf_manager.services.print_plan_service import build_dtf_print_plan
from dtf_manager.services.processed_order_repository import ProcessedOrderRepository
from dtf_manager.services.production_history_repository import ProductionHistoryRepository
from dtf_manager.services.production_history_service import create_production_batch_snapshot
from dtf_manager.services.sqlite_active_operation_repository import SqliteActiveOperationRepository
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.services.stock_repository import StockRepository
from dtf_manager.services.stock_service import StockService
from dtf_manager.ui.pages.link_memory_page import LinkMemoryPage
from dtf_manager.utils.spreadsheet_values import normalize_variation
from tests.art_fakes import make_art
from tests.stock_fakes import do_import, ids, make_order

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_app = QApplication.instance() or QApplication([])

NUMBERS = ("N-1", "N-2", "N-3")


def upseller_orders(art_path=None):
    """What a spreadsheet import gives: the same three orders every time, never linked."""
    orders = []
    for number in NUMBERS:
        item = ImportedOrderItem(
            f"item-{number}", f"o-{number}", number, "Camiseta Fé", "L1", f"SKU-{number}",
            "Preta,G", normalize_variation("Preta,G"), "V1", None, None, 1, [], "unlinked")
        orders.append(ImportedOrder(f"o-{number}", number, None, None, None, [item]))
    return orders


class FreshStartBase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.arts_folder = self.root / "arts"
        self.art = make_art(self.arts_folder, "Fe.png")
        self.open_app()

    def open_app(self):
        """(Re)opens everything from disk, like starting the app again."""
        self.database = DTFDatabase(self.data / "dtf_manager.db")
        self.history = ProductionHistoryRepository(self.data / "production_batch_history.json")
        self.link_repo = SqliteProductLinkMemoryRepository(
            self.database, self.data / "art_link_memory.json")
        self.memory = ArtLinkMemoryService(self.link_repo)
        self.processed = ProcessedOrderRepository(self.database)
        self.processed.migrate_history(self.history.list_all())     # what the window does on start
        self.operations = SqliteActiveOperationRepository(self.database)
        self.stock_repo = StockRepository(self.database)
        self.stock = StockService(self.stock_repo)
        self.art_stock = ArtStockService(ArtStockRepository(self.database), self.stock_repo)
        self.exports = ExportHistoryRepository(self.data / "export_history.json")
        self.fresh = FreshStartService(
            self.database, self.history, self.link_repo, self.stock, self.art_stock)

    def count(self, table):
        with self.database.transaction() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def link_by_hand(self, orders):
        linked = []
        for order in orders:
            items = []
            for item in order.items:
                arts = [LinkedArt(f"a-{item.id}", self.art.name, str(self.art), 1, "manual")]
                item = replace(item, linked_arts=arts, link_status="linked")
                self.memory.remember_item(item, str(self.arts_folder))
                items.append(item)
            linked.append(replace(order, items=items))
        return linked

    def mount_and_finalize(self, orders):
        """What mounting a roll and FINALIZAR PEDIDO write: history, processed orders, stock."""
        plan = build_dtf_print_plan(orders, validate_files=False)
        batch = create_production_batch_snapshot(
            orders, plan, ProductionValidationResult(),
            BatchRollSettingsSnapshot(57, 0.5, 300, True, 100),
            batch_number="DTF-20261212-001", operation_id=f"op-{len(self.history.list_all())}")
        saved = self.history.save(batch)
        self.processed.record(orders, saved.created_at)
        colors, sizes = ids(self.stock)
        self.stock.set_stock(colors["Preta"], sizes["G"], "50")
        stock_orders = [make_order(n, ("Preta,G", 1, f"SKU-{n}")) for n in NUMBERS]
        do_import(self.stock, stock_orders, "plan.xlsx", "hash-1")
        self.stock.finalize()


class FullCycleTests(FreshStartBase):
    def seed_everything(self):
        linked = self.link_by_hand(upseller_orders())
        self.mount_and_finalize(linked)
        # a second spreadsheet is still open: operation, futuro and import record
        do_import(self.stock, [make_order("N-9", ("Preta,M", 3, "SKU-N-9"))], "open.xlsx", "hash-2")
        self.operations.save_active(create_active_operation(
            linked, build_import_operation_fingerprint(linked), "open.xlsx"))
        self.art_stock.sync_folder(self.arts_folder, list_art_files(self.arts_folder))
        first = self.art_stock.repository.files()[0]
        self.art_stock.repository.set_level(first.id, 7)
        self.exports.add(ExportRecord.new("Rolo", 3.0, 10.0))

    def keepers(self):
        with self.database.transaction() as db:
            tables = ("stock_levels", "stock_colors", "stock_sizes", "stock_aliases", "stock_sku_colors",
                      "stock_art_files", "stock_art_levels")
            data = {t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY 1,2")] for t in tables}
        data["export_json"] = (self.data / "export_history.json").read_bytes()
        return data

    def test_1_clear_zeroes_every_source_and_keeps_stock_arts_and_config(self):
        self.seed_everything()
        keep_before = self.keepers()
        movements_before = self.count("stock_movements")
        self.assertTrue(self.count("product_link_memory") and self.count("processed_orders"))
        self.assertTrue(self.history.list_all() and self.count("stock_finalized_orders"))
        self.assertTrue(self.count("stock_imports") and self.count("active_operation"))
        plan = self.fresh.plan()
        self.assertEqual((3, 1, 3), (plan.memories, plan.batches, plan.history_orders))
        result = self.fresh.execute()
        for table in ("product_link_memory", "product_link_arts", "active_operation", "processed_orders",
                      "stock_finalized_orders", "stock_imports", "stock_future", "stock_art_future",
                      "stock_pending"):
            self.assertEqual(0, self.count(table), table)
        self.assertEqual((), self.history.list_all())
        self.assertEqual(json.loads((self.data / "production_batch_history.json").read_text("utf-8"))["batches"], [])
        self.assertEqual(keep_before, self.keepers())            # stock, arts, colors, sizes, aliases, exports
        self.assertGreaterEqual(self.count("stock_movements"), movements_before)   # never deleted
        self.assertEqual("[]", self.stock_repo.get_state("counted_orders"))
        self.assertEqual("", self.stock_repo.get_state("current_import_id"))
        self.assertTrue(result.backup_path.is_dir())
        self.assertTrue(self.fresh.plan().is_empty)

    def test_2_old_orders_come_back_as_new_and_unlinked_and_without_notices(self):
        self.seed_everything()
        # even before clearing, the history never hands arts back
        before = analyze_imported_orders_against_history(upseller_orders(), self.history.list_all())
        self.assertEqual({"already_processed"}, {o.classification for o in before.orders})
        self.assertTrue(all(i.link_status == "unlinked" and not i.linked_arts
                            for o in before.orders for i in o.order.items))
        self.fresh.execute()
        analysis = analyze_imported_orders_against_history(upseller_orders(), self.history.list_all())
        self.assertEqual({"new"}, {o.classification for o in analysis.orders})
        self.assertTrue(all(i.link_status == "unlinked" and not i.linked_arts
                            for o in analysis.orders for i in o.order.items))
        self.assertEqual(set(), self.processed.known_orders(NUMBERS))
        self.assertEqual({}, self.stock.finalized_info(NUMBERS))
        self.assertIsNone(self.stock.check_duplicate("hash-1", NUMBERS))
        self.assertIsNone(self.operations.load_active())

    def test_3_link_finalize_again_and_the_same_spreadsheet_is_flagged(self):
        self.seed_everything()
        self.fresh.execute()
        linked = self.link_by_hand(upseller_orders())            # manual link feeds the memory
        again = ArtLinkMemoryService(self.link_repo).find_and_resolve(linked[0].items[0], str(self.arts_folder))
        self.assertEqual("matched", again.status)
        self.mount_and_finalize(linked)
        self.assertEqual(set(NUMBERS), self.processed.known_orders(NUMBERS))
        self.assertEqual(set(NUMBERS), set(self.stock.finalized_info(NUMBERS)))
        self.assertIsNotNone(self.stock.check_duplicate("hash-1", NUMBERS))
        analysis = analyze_imported_orders_against_history(upseller_orders(), self.history.list_all())
        self.assertEqual({"already_processed"}, {o.classification for o in analysis.orders})

    def test_4_reopening_from_disk_keeps_everything_clean_then_protected(self):
        self.seed_everything()
        self.fresh.execute()
        self.open_app()                                          # the start migrates history into processed_orders
        self.assertEqual(0, self.count("processed_orders"))
        self.assertEqual((), self.history.list_all())
        self.assertEqual(0, self.count("product_link_memory"))
        self.mount_and_finalize(self.link_by_hand(upseller_orders()))
        self.open_app()
        self.assertEqual(set(NUMBERS), self.processed.known_orders(NUMBERS))
        self.assertEqual(3, len(self.link_repo.list_all()))
        self.assertEqual(1, len(self.history.list_all()))

    def test_5_backup_is_made_before_erasing(self):
        self.seed_everything()
        before = self.fresh.plan()
        result = self.fresh.execute()
        folder = result.backup_path
        self.assertTrue(folder.name.startswith("backup-recomeco-"))
        self.assertEqual(self.data, folder.parent)
        self.assertTrue((folder / "production_batch_history.json").is_file())
        copy = sqlite3.connect(folder / "dtf_manager.db")
        try:
            self.assertEqual(before.memories, copy.execute("SELECT COUNT(*) FROM product_link_memory").fetchone()[0])
            self.assertEqual(before.processed_orders, copy.execute("SELECT COUNT(*) FROM processed_orders").fetchone()[0])
        finally:
            copy.close()
        saved = json.loads((folder / "production_batch_history.json").read_text("utf-8"))
        self.assertEqual(before.batches, len(saved["batches"]))

    def test_5b_failure_leaves_no_partial_state(self):
        self.seed_everything()
        counts = {t: self.count(t) for t in ("product_link_memory", "processed_orders", "stock_imports",
                                              "stock_finalized_orders", "active_operation", "stock_future")}
        batches = len(self.history.list_all())
        keep = self.keepers()
        with patch.object(ProductionHistoryRepository, "clear", side_effect=OSError("disk full")):
            with self.assertRaises(FreshStartError) as caught:
                self.fresh.execute()
        self.assertIn("nada foi apagado", str(caught.exception).lower())
        self.assertEqual(counts, {t: self.count(t) for t in counts})
        self.assertEqual(batches, len(self.history.list_all()))
        self.assertEqual(keep, self.keepers())

    def test_5c_history_file_is_put_back_when_the_commit_fails(self):
        self.seed_everything()
        backup = self.fresh.backup()
        self.history.clear()                                     # as if the file had been rewritten
        self.assertEqual((), self.history.list_all())
        self.fresh._restore_history(backup)
        self.assertEqual(1, len(self.history.list_all()))

    def test_5d_backup_failure_erases_nothing(self):
        self.seed_everything()
        with patch("dtf_manager.services.fresh_start_service.sqlite3.connect", side_effect=sqlite3.Error("x")):
            with self.assertRaises(FreshStartError):
                self.fresh.execute()
        self.assertEqual(3, self.count("product_link_memory"))
        self.assertEqual(1, len(self.history.list_all()))

    def test_6_art_and_shirt_stock_levels_do_not_change(self):
        """Re-importing old orders as new does not touch the stock; only FINALIZAR deducts."""
        self.seed_everything()
        colors, sizes = ids(self.stock)
        level = self.stock.snapshot().stock[(colors["Preta"], sizes["G"])]
        self.fresh.execute()
        self.assertEqual(level, self.stock.snapshot().stock[(colors["Preta"], sizes["G"])])
        do_import(self.stock, [make_order(n, ("Preta,G", 1, f"SKU-{n}")) for n in NUMBERS], "plan.xlsx", "hash-1")
        self.assertEqual(level, self.stock.snapshot().stock[(colors["Preta"], sizes["G"])])
        self.assertEqual(3, self.stock.snapshot().future[(colors["Preta"], sizes["G"])])


class MemoryPageTests(FreshStartBase):
    def make_page(self, busy=False):
        page = LinkMemoryPage(self.link_repo, fresh_start=self.fresh, is_busy=lambda: busy)
        self.addCleanup(page.deleteLater)
        return page

    def test_two_confirmations_are_required_and_the_first_lists_the_counts(self):
        linked = self.link_by_hand(upseller_orders())
        self.mount_and_finalize(linked)
        page = self.make_page()
        asked = []
        done = []
        page.fresh_start_done.connect(done.append)
        with patch.object(LinkMemoryPage, "_ask", lambda s, t, x, ok: asked.append((x, ok)) or len(asked) < 2), \
                patch.object(QMessageBox, "information"):
            page._clear_all()                                    # says yes only to the first
        self.assertEqual(2, len(asked))
        self.assertIn("3 vínculo(s) na memória", asked[0][0])
        self.assertIn("1 lote(s)", asked[0][0])
        self.assertIn("irreversível", asked[1][0])
        self.assertEqual([], done)
        self.assertEqual(3, self.count("product_link_memory"))   # second click never given
        with patch.object(LinkMemoryPage, "_ask", lambda s, t, x, ok: True), \
                patch.object(QMessageBox, "information") as info:
            page._clear_all()
        self.assertEqual(1, len(done))
        self.assertEqual(0, self.count("product_link_memory"))
        self.assertIn(str(done[0].backup_path), info.call_args.args[2])

    def test_busy_app_is_refused_and_nothing_is_erased(self):
        self.link_by_hand(upseller_orders())
        page = self.make_page(busy=True)
        with patch.object(LinkMemoryPage, "_ask", side_effect=AssertionError("must not ask")), \
                patch.object(QMessageBox, "information") as info:
            page._clear_all()
        info.assert_called_once()
        self.assertEqual(3, self.count("product_link_memory"))

    def test_active_operation_is_announced_in_the_confirmation(self):
        linked = self.link_by_hand(upseller_orders())
        self.operations.save_active(create_active_operation(
            linked, build_import_operation_fingerprint(linked), "x.xlsx"))
        page = self.make_page()
        texts = []
        with patch.object(LinkMemoryPage, "_ask", lambda s, t, x, ok: texts.append(x) or False):
            page._clear_all()
        self.assertIn("operação em andamento", texts[0])
        self.assertIn("CANCELADA", texts[0])


if __name__ == "__main__":
    unittest.main()
