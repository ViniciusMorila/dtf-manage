"""Manual linking: the art-name suggestions must be fully visible while the user is typing."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from dtf_manager.ui.pages.manual_linking_page import (
    SUGGESTIONS_MAX_HEIGHT, SUGGESTIONS_MIN_HEIGHT, ManualLinkingPage)
from dtf_manager.ui.styles import APP_STYLE
from dtf_manager.state.order_import_state import OrderImportState


def make_image(path):
    image = QImage(40, 40, QImage.Format.Format_ARGB32)
    image.fill(QColor("red"))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(path))


class PageBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(APP_STYLE)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.page = ManualLinkingPage(OrderImportState(), Mock())
        self.page.resize(1600, 700)                                    # a modest window on purpose
        self.page.show()
        self.addCleanup(self._close_page)

    def _close_page(self):
        self.app.removeEventFilter(self.page)
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def type_name(self, text, count):
        for number in range(count):
            make_image(self.folder / f"{text} {number:02d}.png")
        self.page.set_artwork_folder(self.folder)
        self.page.art_search.setText(text)
        self.page._search_timer.stop()
        self.page._refresh_suggestions()
        self.app.processEvents()


class SuggestionsAreaTests(PageBase):
    def test_the_area_is_tall_enough_for_two_whole_rows_of_cards(self):
        self.type_name("doom", 12)
        scroll = self.page.suggestions_scroll
        self.assertTrue(scroll.isVisibleTo(self.page))
        self.assertGreaterEqual(scroll.height(), SUGGESTIONS_MIN_HEIGHT)
        self.assertLessEqual(scroll.height(), SUGGESTIONS_MAX_HEIGHT)
        self.assertGreaterEqual(SUGGESTIONS_MIN_HEIGHT, 2 * 116 + 8)

    def test_a_few_results_still_get_the_minimum_height(self):
        self.type_name("doom", 2)
        self.assertGreaterEqual(self.page.suggestions_scroll.height(), SUGGESTIONS_MIN_HEIGHT)

    def test_clearing_the_search_hides_the_area_again(self):
        self.type_name("doom", 4)
        self.page.art_search.clear()
        self.assertFalse(self.page.suggestions_scroll.isVisible())


class SuggestionMatchingTests(PageBase):
    def names(self):
        grid = self.page.suggestions_grid
        return [grid.itemAt(i).widget().text() for i in range(grid.count())]

    def test_every_art_with_the_word_is_listed_not_only_the_first_twelve(self):
        self.type_name("doom", 30)
        self.assertEqual(len(self.names()), 30)

    def test_accents_separators_and_word_order_do_not_hide_arts(self):
        for name in ("Dr_Doom-frente", "DOOM costas", "Doctor Doom desenho", "Batman"):
            make_image(self.folder / f"{name}.png")
        self.page.set_artwork_folder(self.folder)
        self.page.art_search.setText("doom")
        self.page._search_timer.stop()
        self.page._refresh_suggestions()
        self.assertEqual(sorted(self.names()), ["DOOM costas", "Doctor Doom desenho", "Dr_Doom-frente"])
        self.page.art_search.setText("frente doom")
        self.page._search_timer.stop()
        self.page._refresh_suggestions()
        self.assertEqual(self.names(), ["Dr_Doom-frente"])

    def test_names_that_start_with_the_text_come_first(self):
        for name in ("A doom", "Doom b"):
            make_image(self.folder / f"{name}.png")
        self.page.set_artwork_folder(self.folder)
        self.page.art_search.setText("doom")
        self.page._search_timer.stop()
        self.page._refresh_suggestions()
        self.assertEqual(self.names(), ["Doom b", "A doom"])


class EmptyArtBoxTests(PageBase):
    def cards(self):
        from dtf_manager.ui.widgets.manual_link_art_card import ManualLinkArtCard
        layout = self.page.arts_list                           # old cards are only deleteLater()'d
        return [layout.itemAt(i).widget() for i in range(layout.count())
                if isinstance(layout.itemAt(i).widget(), ManualLinkArtCard)]

    def test_after_choosing_an_art_a_new_empty_box_with_the_only_search_button_appears(self):
        make_image(self.folder / "doom.png")
        self.page._draft = [None]
        self.page._rebuild_arts()
        self.assertEqual(len(self.cards()), 1)
        self.page._select_art_path(0, self.folder / "doom.png")
        self.app.processEvents()
        cards = self.cards()
        self.assertEqual(len(cards), 2)
        self.assertFalse(hasattr(cards[0], "browse"))          # the filled card has no PROCURAR
        self.assertTrue(hasattr(cards[1], "browse"))
        self.assertEqual(cards[1].preview.text(), "Nenhum arquivo escolhido")

    def test_searching_in_the_trailing_box_adds_a_second_art(self):
        for name in ("a", "b"):
            make_image(self.folder / f"{name}.png")
        self.page._draft = [None]
        self.page._select_art_path(0, self.folder / "a.png")
        self.page._select_art_path(1, self.folder / "b.png")     # index of the trailing box
        self.assertEqual([art.file_name for art in self.page._draft], ["a.png", "b.png"])
        self.assertEqual(len(self.cards()), 3)                    # and again an empty one

    def test_the_trailing_box_is_not_an_unsaved_change(self):
        make_image(self.folder / "a.png")
        self.page._draft = [None]
        self.page._select_art_path(0, self.folder / "a.png")
        self.page._saved_draft = list(self.page._valid_draft())
        self.assertFalse(self.page.has_unsaved_changes())


class ThumbnailTests(PageBase):
    def test_icons_arrive_from_the_background_loader_and_are_cached(self):
        from PySide6.QtCore import QThreadPool
        from dtf_manager.ui import thumbnails
        self.type_name("doom", 6)
        for _ in range(100):
            self.app.processEvents()
            if all(not button.icon().isNull() for button, _ in self.page._icon_buttons.values()):
                break
            QThreadPool.globalInstance().waitForDone(20)
            self.page._thumbnails._pool.waitForDone(50)
        self.assertTrue(all(not b.icon().isNull() for b, _ in self.page._icon_buttons.values()))
        path = next(iter(self.page._icon_buttons.values()))[1]
        small = thumbnails.thumbnail_image(str(path), 30, 30)
        self.assertLessEqual(max(small.width(), small.height()), 30)

    def test_results_of_an_old_list_are_ignored(self):
        self.type_name("doom", 3)
        old = self.page._icon_generation
        self.page._clear_suggestions()
        self.page._icon_ready((old, 0))                        # late answer: no error, nothing to fill
        self.assertEqual(self.page._icon_buttons, {})


class PointerLeavingTests(PageBase):
    """The list also closes when the mouse, after being over it, goes away (no click needed)."""

    def enter_and_leave(self, pointer_still_over=False):
        scroll = self.page.suggestions_scroll
        self.page.eventFilter(scroll, QEvent(QEvent.Type.Enter))
        with patch.object(self.page, "_pointer_over_suggestions", return_value=pointer_still_over):
            self.page.eventFilter(scroll, QEvent(QEvent.Type.Leave))
            self.page._close_if_pointer_left_list()        # what the short timer runs

    def test_leaving_the_list_closes_it_and_clears_the_search(self):
        self.type_name("doom", 6)
        self.enter_and_leave()
        self.assertFalse(self.page.suggestions_scroll.isVisible())
        self.assertEqual(self.page.art_search.text(), "")

    def test_it_stays_open_while_the_mouse_never_went_over_it(self):
        self.type_name("doom", 6)
        with patch.object(self.page, "_pointer_over_suggestions", return_value=False):
            self.page._close_if_pointer_left_list()
        self.assertTrue(self.page.suggestions_scroll.isVisible())
        self.assertEqual(self.page.art_search.text(), "doom")

    def test_it_stays_open_while_the_mouse_is_still_over_it(self):
        self.type_name("doom", 6)
        self.enter_and_leave(pointer_still_over=True)
        self.assertTrue(self.page.suggestions_scroll.isVisible())

    def test_typing_again_forgets_that_the_mouse_was_over_the_old_list(self):
        self.type_name("doom", 6)
        self.page.eventFilter(self.page.suggestions_scroll, QEvent(QEvent.Type.Enter))
        self.page._refresh_suggestions()                   # new results after typing
        with patch.object(self.page, "_pointer_over_suggestions", return_value=False):
            self.page._close_if_pointer_left_list()
        self.assertTrue(self.page.suggestions_scroll.isVisible())


if __name__ == "__main__":
    unittest.main()
