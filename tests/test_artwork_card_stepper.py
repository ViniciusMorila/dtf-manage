"""Quantity stepper on the art card: green arrow +1, wine arrow -1."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from dtf_manager.ui.styles import APP_STYLE
from dtf_manager.ui.widgets.artwork_card import ArtworkCard


class StepperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(APP_STYLE)

    def setUp(self):
        self.card = ArtworkCard("Jesus.png", "SEM SKU", 28, 39.46, 18)
        self.addCleanup(self.card.deleteLater)
        self.changes = []
        self.card.quantity_changed.connect(self.changes.append)

    def test_up_adds_one_and_down_removes_one(self):
        self.card.quantity_up.click()
        self.assertEqual(self.card.quantity_input.value(), 19)
        self.card.quantity_down.click()
        self.card.quantity_down.click()
        self.assertEqual(self.card.quantity_input.value(), 17)
        self.assertEqual(self.changes, [19, 18, 17])                 # the panel/roll hear every step

    def test_down_never_goes_below_one(self):
        self.card.quantity_input.setValue(1)
        self.changes.clear()
        self.card.quantity_down.click()
        self.assertEqual(self.card.quantity_input.value(), 1)
        self.assertEqual(self.changes, [])

    def test_the_arrows_are_green_up_and_wine_down(self):
        self.assertEqual(self.card.quantity_up.objectName(), "qtyUpButton")
        self.assertEqual(self.card.quantity_down.objectName(), "qtyDownButton")
        self.assertIn("QPushButton#qtyUpButton { color: #7fd6a4; }", APP_STYLE)

    def test_the_number_editors_keep_their_room_so_the_values_show(self):
        """Regression: under the stylesheet the inner editor collapsed to 1px and the numbers vanished."""
        self.card.show()
        self.card.resize(self.card.sizeHint())
        self.app.processEvents()
        for field in (self.card.width_input, self.card.height_input, self.card.quantity_input):
            self.assertGreaterEqual(field.lineEdit().width(), field.width() - 4, field.objectName())
            self.assertEqual(field.lineEdit().styleSheet(), "")
        self.assertEqual(self.card.quantity_input.text(), "18")

    def test_the_inputs_row_is_not_wider_than_it_was_so_the_x_button_is_not_cut(self):
        """The row used to be 58 + 58 + 62 px of fields; wider fields pushed the X out of the panel."""
        row = (self.card.width_input.width() + self.card.height_input.width()
               + self.card.quantity_input.width() + self.card.quantity_up.width() + 3)
        self.assertLessEqual(row, 58 + 58 + 62)

    def test_typing_still_works(self):
        self.card.quantity_input.setValue(40)
        self.assertEqual(self.changes[-1], 40)


if __name__ == "__main__":
    unittest.main()
