"""Art list: a whole card fits next to the vertical scrollbar, so it never scrolls sideways."""
import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")        # real glyph widths, not boxes

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from dtf_manager.ui.panels.artwork_panel import ARTWORK_PANEL_WIDTH, ArtworkPanel
from dtf_manager.ui.styles import APP_STYLE


class ArtworkPanelScrollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setFont(QFont("Segoe UI", 9))
        cls.app.setStyleSheet(APP_STYLE)

    def make_panel(self, cards):
        panel = ArtworkPanel()
        self.addCleanup(panel.deleteLater)
        panel.setFixedWidth(ARTWORK_PANEL_WIDTH)
        panel.resize(ARTWORK_PANEL_WIDTH, 420)
        for index in range(cards):
            panel.add_configured_artwork(Path(f"arte-{index}-com-um-nome-bem-comprido.png"), 28, 39.46, 18)
        panel.show()
        self.app.processEvents()
        return panel

    def test_the_sideways_scrollbar_is_off(self):
        panel = self.make_panel(1)
        self.assertEqual(panel._scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def test_with_many_arts_only_the_vertical_bar_shows_and_a_whole_card_fits(self):
        panel = self.make_panel(8)
        scroll = panel._scroll
        self.assertTrue(scroll.verticalScrollBar().isVisible())             # scrolls up and down
        card = panel._artwork_cards[0]
        self.assertLessEqual(card.minimumSizeHint().width(), scroll.viewport().width() - 4,
                             "the whole card (with its X button) must fit next to the vertical bar")
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)         # nothing to scroll sideways


if __name__ == "__main__":
    unittest.main()
