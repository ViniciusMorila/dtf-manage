"""Aba Separação: screen behavior and the link with the real MainWindow (temp data only)."""
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QLabel

from dtf_manager.services.production_history_repository import ProductionHistoryRepository
from dtf_manager.services.separation_service import SeparationBuilder
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.services.stock_repository import StockRepository
from dtf_manager.services.stock_service import StockService
from dtf_manager.ui import styles, themes
from dtf_manager.ui.main_window import MainWindow
from dtf_manager.ui.pages.separation_tab import SeparationTab
from tests.test_separation import art, item, orders_of


def texts(widget):
    return [label.text() for label in widget.findChildren(QLabel)]


class SeparationTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(styles.APP_STYLE)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        service = StockService(StockRepository(DTFDatabase(Path(self.temp.name) / "t.db")))
        self.builder = SeparationBuilder(service)
        self.tab = SeparationTab()
        self.addCleanup(self.tab.deleteLater)

    def report(self):
        return self.builder.build(orders_of(
            item("Preta,P", 50, [art("Grande.png")]), item("Preta,M", 100, [art("Grande.png")], order="2"),
            item("Branca,M", 30, [art("Grande.png")], order="3"), item("Preta,G", 5, [art("Pequena.png")], order="4"),
            item("Preta,GG", 2, [], order="5")))

    def test_empty_state_asks_for_the_spreadsheet(self):
        self.tab.render(self.builder.build([]))
        self.assertIs(self.tab.stack.currentWidget(), self.tab.empty_label)
        self.assertIn("Importe a planilha", self.tab.empty_label.text())

    def test_summary_lists_each_art_once_biggest_first_with_the_general_total(self):
        self.tab.render(self.report())
        names = [self.tab.summary.item(r, 1).text() for r in range(self.tab.summary.rowCount())]
        self.assertEqual(["Grande", "Pequena", "Sem estampa vinculada"], [n.lstrip("⚠ ") for n in names])
        self.assertEqual("180", self.tab.summary.item(0, 2).text())
        self.assertIn("2 estampa(s)", self.tab.total_label.text())
        self.assertIn("185 no total", self.tab.total_label.text())
        self.assertIn("sem estampa", self.tab.total_label.text())

    def test_only_the_chosen_art_panel_is_open_and_the_previous_one_goes_away(self):
        self.tab.render(self.report())
        self.assertEqual(0, self.tab.summary.selectionModel().selectedRows()[0].row())
        first = " ".join(texts(self.tab.panel_holder))
        self.assertIn("Grande", first)
        self.assertNotIn("Pequena", first)
        self.tab.summary.selectRow(1)
        self.app.processEvents()
        second = " ".join(texts(self.tab.panel_holder))
        self.assertIn("Pequena", second)
        self.assertNotIn("Grande", second)
        self.tab.summary.selectRow(0)
        self.assertIn("Grande", " ".join(texts(self.tab.panel_holder)))

    def test_split_is_shown_next_to_the_total_and_blocks_are_labeled_solo_then_kit(self):
        report = self.builder.build(orders_of(
            item("Preta,P", 3, [art("Mix.png")], order="1"),
            item("Preta,G - GG", 4, [art("Mix.png")], order="2"),
            item("Branca,M", 2, [art("Soh.png")], order="3")))
        self.tab.render(report)
        rows = {self.tab.summary.item(r, 1).text().lstrip("⚠ "): r for r in range(self.tab.summary.rowCount())}
        self.assertEqual("solo 3 · kit 4", self.tab.summary.item(rows["Mix"], 3).text())
        self.assertEqual("solo 2", self.tab.summary.item(rows["Soh"], 3).text())
        self.tab.summary.selectRow(rows["Mix"])
        self.app.processEvents()
        panel = texts(self.tab.panel_holder)
        self.assertIn("solo 3 · kit 4", panel)
        self.assertLess(panel.index("Preta (solo)"), panel.index("Preta (kit)"))
        blocks = self.tab.panel_holder.findChildren(QFrame, "sepColorBlock")
        self.assertEqual(["solo", "kit"], [b.property("kind") for b in blocks])
        self.tab.summary.selectRow(rows["Soh"])
        self.app.processEvents()
        self.assertEqual(["Branca (solo)"], [t for t in texts(self.tab.panel_holder) if "(" in t])

    def test_panel_has_one_block_per_color_with_sizes_and_subtotal(self):
        self.tab.render(self.report())
        blocks = self.tab.panel_holder.findChildren(QFrame, "sepColorBlock")
        self.assertEqual(2, len(blocks))                           # Preta, Branca
        preta = texts(blocks[0])
        self.assertIn("Preta (solo)", preta)
        self.assertIn("Subtotal  150", preta)
        self.assertEqual(["P", "M", "G", "GG"], [t for t in preta if t in ("P", "M", "G", "GG")])
        self.assertEqual(["50", "100", "0", "0"], [t for t in preta if t.isdigit()])
        values = blocks[0].findChildren(QLabel, "sepSizeValue")
        self.assertEqual(["false", "false", "true", "true"], [v.property("dim") for v in values])   # zeros are dim

    def test_selection_is_kept_when_the_data_is_refreshed(self):
        self.tab.render(self.report())
        self.tab.summary.selectRow(1)
        pequena = self.tab.current_key()
        self.tab.render(self.report())
        self.assertEqual(pequena, self.tab.current_key())

    def test_warnings_are_visible_and_unlinked_group_is_clear(self):
        self.tab.render(self.report())
        self.tab.summary.selectRow(2)
        self.app.processEvents()
        panel = " ".join(texts(self.tab.panel_holder))
        self.assertIn("Sem estampa vinculada", panel)
        self.assertIn("sem arte vinculada", panel.lower())

    def test_no_colors_are_written_in_the_tab_code(self):
        source = (Path(__file__).resolve().parents[1] / "dtf_manager" / "ui" / "pages" / "separation_tab.py").read_text(encoding="utf-8")
        self.assertEqual([], re.findall(r"#[0-9a-fA-F]{3,8}\b|QColor|setStyleSheet|rgba?\(", source))

    def test_follows_the_theme_through_the_stylesheet(self):
        self.addCleanup(lambda: themes.apply_theme("vinho", persist=False))
        themes.apply_theme("rosa", persist=False)
        sheet = self.app.styleSheet()
        for name in ("separationTab", "sepColorBlock", "sepSizeValue", "separationSummary"):
            self.assertIn(name, sheet)
        self.assertIn(styles.THEME["WINE"], sheet)


class MainWindowSeparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(styles.APP_STYLE)
        cls.temp = TemporaryDirectory()
        folder = Path(cls.temp.name)
        database = DTFDatabase(folder / "test.db")
        history = ProductionHistoryRepository(folder / "history.json")
        with patch("dtf_manager.ui.main_window.DTFDatabase.default", return_value=database), \
             patch("dtf_manager.ui.main_window.ProductionHistoryRepository.default", return_value=history):
            cls.window = MainWindow()
        cls.window.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.window._export_timer.stop()
        cls.window._separation_timer.stop()
        cls.window.close()
        cls.window.deleteLater()
        cls.app.processEvents()
        cls.temp.cleanup()

    def settle(self):
        for _ in range(5):
            self.app.processEvents()
        QTimer.singleShot(0, lambda: None)
        self.window._refresh_separation()

    def test_the_tab_is_last_and_other_tabs_keep_their_names_and_order(self):
        tabs = self.window.main_tabs
        self.assertEqual(["DTF", "Estoque de camisetas", "Estoque de estampas", "Separação", "Filtro"],
                         [tabs.tabText(i) for i in range(tabs.count())])

    def test_loading_orders_fills_the_tab_and_clearing_them_shows_the_empty_state(self):
        self.window.order_import_state.replace_orders(orders_of(
            item("Preta,P", 2, [art("A.png")]), item("Preto,G - GG", 1, [art("A.png", copies=2)], order="2")))
        self.settle()
        tab = self.window.separation_tab
        self.assertIs(tab.stack.currentWidget(), tab.content)
        self.assertEqual("4", tab.summary.item(0, 2).text())
        self.window.order_import_state.replace_orders([])
        self.settle()
        self.assertIs(tab.stack.currentWidget(), tab.empty_label)


if __name__ == "__main__":
    unittest.main()
