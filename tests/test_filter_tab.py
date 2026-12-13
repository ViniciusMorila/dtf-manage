"""Aba Filtro: the screen (offscreen, no network) and its link with the main window."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QLabel

from dtf_manager.models.imported_order import LinkedArt
from dtf_manager.services.production_history_repository import ProductionHistoryRepository
from dtf_manager.services.sqlite_database import DTFDatabase
from dtf_manager.ui import styles
from dtf_manager.ui.main_window import MainWindow
from dtf_manager.ui.pages import filter_tab as filter_module
from dtf_manager.ui.pages.filter_tab import FilterTab
from tests.test_order_search import item, order


def png_bytes() -> bytes:
    pixmap = QPixmap(40, 60)
    pixmap.fill(QColor("white"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(data)


class FilterTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(styles.APP_STYLE)

    def setUp(self):
        self.requests = []
        self.answers = {}
        self.tab = FilterTab(image_fetcher=self.fetch)
        self.addCleanup(self.tab.deleteLater)
        self.orders = [
            order("2612AAA", [self.with_image(item("DOOM-PRETO-M", "2612AAA", "Camiseta Doom", "Preto,P - M", 2))],
                  customer="João da Silva", upseller="UP1"),
            order("2612BBB", [item("IRON-BRANCO-G", "2612BBB")], customer="Maria Souza"),
            order("2612CCC", [item("DOOM-PRETO-M", "2612CCC")], customer="Joao Silveira"),
        ]

    def with_image(self, it, url="https://img.example/doom.png"):
        from dataclasses import replace
        return replace(it, product_image_url=url)

    def fetch(self, url, done):
        self.requests.append(url)
        self.answers[url] = done

    def type(self, text):
        self.tab.search.setText(text)
        self.tab.run_search()                      # the debounce timer has its own test

    def texts(self, root):
        return [label.text() for label in root.findChildren(QLabel)]

    def test_states_without_orders_empty_field_and_no_result(self):
        self.assertIn("Importe a planilha", self.tab.message.text())
        self.tab.set_orders(self.orders)
        self.assertIn("Digite o nome do cliente", self.tab.message.text())
        self.type("zzzz")
        self.assertEqual("Nenhum pedido encontrado", self.tab.message.text())
        self.assertEqual([], self.tab.cards)

    def test_results_count_and_one_card_per_product_stacked(self):
        self.tab.set_orders(self.orders)
        self.type("joao sil")
        self.assertEqual("2 pedidos encontrados", self.tab.count_label.text())
        self.assertEqual(2, len(self.tab.cards))
        self.type("2612bbb")
        self.assertEqual("1 pedido encontrado", self.tab.count_label.text())

    def test_card_shows_product_and_information_like_the_manual_linking_card(self):
        self.tab.set_orders(self.orders)
        self.type("up1")
        card = self.tab.cards[0]
        shown = self.texts(card)
        for expected in ("PRODUTO", "INFORMAÇÕES", "João da Silva", "2612AAA", "Camiseta Doom",
                         "DOOM-PRETO-M", "Preto,P - M", "2"):
            self.assertIn(expected, shown)
        self.assertNotIn("ESTAMPA VINCULADA", shown)           # no link: nothing about it, no error

    def test_linked_art_shows_name_and_label(self):
        from dataclasses import replace
        linked = replace(self.orders[0].items[0], linked_arts=[LinkedArt("a", "Doom Mascara.png", "C:/nao/existe.png", 1, "memory")])
        self.tab.set_orders([replace(self.orders[0], items=[linked])])
        self.type("doom")
        shown = self.texts(self.tab.cards[0])
        self.assertIn("ESTAMPA VINCULADA", shown)
        self.assertIn("Doom Mascara", shown)                   # a missing file gives a placeholder, no crash

    def test_image_loads_once_per_url_and_is_shown(self):
        from dataclasses import replace
        third = replace(self.orders[2], items=[self.with_image(self.orders[2].items[0])])
        self.tab.set_orders([self.orders[0], third])
        self.type("doom")
        self.assertEqual(["https://img.example/doom.png"], self.requests)        # two cards, one download
        self.answers["https://img.example/doom.png"](png_bytes())
        for card in self.tab.cards:
            self.assertFalse(card.image.pixmap().isNull())
            self.assertEqual("", card.image.text())

    def test_missing_or_broken_image_keeps_a_placeholder(self):
        self.tab.set_orders(self.orders)
        self.type("2612bbb")                                    # no URL
        self.assertIn("indisponível", self.tab.cards[0].image.text())
        self.type("up1")
        self.answers["https://img.example/doom.png"](b"not an image")
        self.assertIn("indisponível", self.tab.cards[0].image.text())
        self.assertIsNone(self.tab.cards[0]._pixmap)

    def test_a_late_image_for_a_replaced_search_does_not_break(self):
        self.tab.set_orders(self.orders)
        self.type("up1")
        late = self.answers["https://img.example/doom.png"]
        self.type("maria")
        late(png_bytes())                                       # the old card is gone

    def test_click_on_the_image_opens_it_enlarged(self):
        self.tab.set_orders(self.orders)
        self.type("up1")
        self.answers["https://img.example/doom.png"](png_bytes())
        opened = []
        with patch.object(filter_module.ImagePreviewDialog, "exec", lambda dialog: opened.append(dialog) or 0):
            self.tab.cards[0].image.clicked.emit()
        self.assertEqual(1, len(opened))
        self.assertFalse(opened[0].label.pixmap().isNull())

    def test_limit_of_fifty_cards_with_a_warning(self):
        many = [order(f"N{i:03d}", [item("SKU-X", f"N{i:03d}")], customer="Cliente") for i in range(80)]
        self.tab.set_orders(many)
        self.type("sku-x")
        self.assertEqual(50, len(self.tab.cards))
        self.assertEqual("80 pedidos encontrados", self.tab.count_label.text())
        self.assertFalse(self.tab.notice.isHidden())
        self.assertIn("Refine a busca", self.tab.notice.text())

    def test_hint_when_the_spreadsheet_has_no_customer_name(self):
        self.tab.set_orders([order("1", [item("A", "1")])])
        self.assertFalse(self.tab.hint.isHidden())
        self.tab.set_orders(self.orders)
        self.assertTrue(self.tab.hint.isHidden())

    def test_typing_is_debounced_and_the_search_box_gets_focus_when_shown(self):
        self.tab.set_orders(self.orders)
        self.tab.search.setText("up1")
        self.assertEqual(0, len(self.tab.cards))               # not yet: waiting for the pause
        self.assertTrue(self.tab._timer.isActive())
        self.tab._timer.timeout.emit()
        self.assertEqual(1, len(self.tab.cards))
        self.tab.show()
        for _ in range(3):
            self.app.processEvents()
        self.assertTrue(self.tab.search.hasFocus())
        self.tab.hide()

    def test_no_colors_in_the_tab_code(self):
        source = (Path(filter_module.__file__)).read_text(encoding="utf-8")
        self.assertEqual([], re.findall(r"#[0-9a-fA-F]{3,8}\b|QColor|setStyleSheet|rgba?\(", source))


class MainWindowFilterTests(unittest.TestCase):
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
        cls.window.close()
        cls.window.deleteLater()
        cls.app.processEvents()
        cls.temp.cleanup()

    def test_tab_is_last_and_the_others_keep_names_and_order(self):
        tabs = self.window.main_tabs
        self.assertEqual(["DTF", "Estoque de camisetas", "Estoque de estampas", "Separação", "Filtro"],
                         [tabs.tabText(i) for i in range(tabs.count())])

    def test_the_tab_searches_the_orders_loaded_in_the_window(self):
        tab = self.window.filter_tab
        self.window.order_import_state.replace_orders([order("9ABC", [item("SKU-Z", "9ABC")])])
        tab.search.setText("sku-z")
        tab.run_search()
        self.assertEqual(1, len(tab.cards))
        self.window.order_import_state.replace_orders([])
        self.assertIn("Importe a planilha", tab.message.text())


if __name__ == "__main__":
    unittest.main()
