"""Color themes: the four palettes, default, persistence, instant switch, menu and untouched logo."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMenu

from dtf_manager.core.constants import ICON_FILE
from dtf_manager.ui import styles, themes
from dtf_manager.ui.theme_menu import ThemesMenu

EXPECTED = {
    "vinho": dict(bg="#0A0307", panel="#1A0610", card="#280714", field="#0A0307", line="#3F091B",
                  accent="#7B0F2E", ontext="#FFFFFF", hi="#E0627F", text="#F6E8EC", muted="#9A8990",
                  bar="#7B0F2E", bartext="#FFFFFF", head="#15040B", headtext="#F5F5F5", headbtn="#291A20"),
    "sangue": dict(bg="#070304", panel="#130709", card="#29060C", field="#070304", line="#500410",
                   accent="#B3001B", ontext="#FFFFFF", hi="#FF5A6B", text="#F6E7E9", muted="#97898B",
                   bar="#B3001B", bartext="#FFFFFF", head="#180306", headtext="#F5F5F5", headbtn="#2C191C"),
    "rosa": dict(bg="#2A0A1B", panel="#3E1228", card="#571F3A", field="#2A0A1B", line="#823559",
                 accent="#F06EAA", ontext="#111111", hi="#FFC4DD", text="#FFEAF3", muted="#AE8F9E",
                 bar="#B3125F", bartext="#FFFFFF", head="#F9C6DC", headtext="#1A1A1A", headbtn="#E5B7CB"),
    "indigo": dict(bg="#0B0A1F", panel="#15133A", card="#1D1A52", field="#0B0A1F", line="#2B267B",
                   accent="#4F46E5", ontext="#FFFFFF", hi="#FBBF24", text="#ECEBFF", muted="#9290AC",
                   bar="#4F46E5", bartext="#FFFFFF", head="#121033", headtext="#F5F5F5", headbtn="#262544"),
}


class ThemeTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.settings = QSettings(str(Path(self.temp.name) / "s.ini"), QSettings.Format.IniFormat)
        patcher = patch.object(themes, "_settings", lambda: self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: themes.apply_theme("vinho", persist=False))


class PaletteTests(ThemeTestCase):
    def test_four_themes_in_menu_order_with_the_exact_colors(self):
        self.assertEqual(["vinho", "sangue", "rosa", "indigo"], list(themes.THEMES))
        for theme_id, colors in EXPECTED.items():
            self.assertEqual(colors, themes.THEMES[theme_id].colors, theme_id)
        self.assertEqual(
            ["Vinho forte e preto (padrão)", "Vermelho sangue e preto", "Rosa escuro e rosa claro",
             "Índigo e âmbar"], [theme.name for theme in themes.THEMES.values()])

    def test_every_theme_has_all_fifteen_variables(self):
        for theme in themes.THEMES.values():
            self.assertEqual(set(themes.VARIABLES), set(theme.colors))

    def test_stylesheet_has_no_loose_colors_and_resolves_every_token(self):
        template = styles._APP_STYLE_TEMPLATE
        self.assertEqual([], re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", template))
        for theme_id in themes.THEMES:
            themes.apply_theme(theme_id, persist=False)
            self.assertNotIn("@", styles.build_style().replace("@media", ""))

    def test_text_is_readable_in_every_theme(self):
        pairs = (("TEXT", "BG"), ("TEXT", "PANEL"), ("TEXT", "CARD"), ("MUTED", "PANEL"), ("MUTED", "BG"),
                 ("ON_WINE", "WINE"), ("HI", "BG"), ("HI", "CARD"), ("HEADTEXT", "HEAD"),
                 ("HEADTEXT", "HEADBTN"), ("PLAN", "HEADBTN"), ("BARTEXT", "BAR"),
                 ("AMBER_HEAD", "HEADBTN"), ("ERROR_HEAD", "HEADBTN"))
        for theme_id in themes.THEMES:
            tokens = styles.build_theme(theme_id)
            for foreground, background in pairs:
                self.assertGreaterEqual(styles.contrast(tokens[foreground], tokens[background]), 4.5,
                                        f"{theme_id}: {foreground} on {background}")

    def test_rosa_has_a_light_strip_with_dark_text_and_dark_text_on_buttons(self):
        tokens = styles.build_theme("rosa")
        self.assertGreater(styles.luminance(tokens["HEAD"]), 0.5)
        self.assertLess(styles.luminance(tokens["HEADTEXT"]), 0.1)
        self.assertEqual("#111111", tokens["ON_WINE"])


class ApplyAndPersistTests(ThemeTestCase):
    def test_first_run_is_vinho(self):
        self.assertEqual("vinho", themes.saved_theme_id())

    def test_invalid_saved_value_falls_back_to_vinho(self):
        for bad in ("", "azul", "VINHO", "../x"):
            self.settings.setValue("theme", bad)
            self.assertEqual("vinho", themes.saved_theme_id(), bad)
        self.assertEqual("vinho", themes.theme_or_default(None))
        self.assertEqual("vinho", themes.theme_or_default(3))

    def test_choice_is_saved_and_loaded_at_start(self):
        themes.apply_theme("rosa")
        self.assertEqual("rosa", self.settings.value("theme"))
        themes.apply_theme("vinho", persist=False)
        self.assertEqual("rosa", themes.apply_saved_theme())         # what bootstrap does
        self.assertEqual("rosa", themes.current_id())

    def test_an_existing_user_with_another_theme_keeps_it_and_a_new_one_gets_vinho(self):
        self.settings.setValue("theme", "indigo")
        self.assertEqual("indigo", themes.apply_saved_theme())
        self.settings.remove("theme")
        self.assertEqual("vinho", themes.apply_saved_theme())

    def test_switch_is_immediate_and_updates_the_shared_theme_dict(self):
        shared = styles.THEME
        themes.apply_theme("sangue", persist=False)
        self.assertIs(shared, styles.THEME)
        self.assertEqual("#B3001B", shared["WINE"].upper())
        self.assertIn("#B3001B", self.app.styleSheet().upper())
        self.assertNotIn("#7B0F2E", self.app.styleSheet().upper())

    def test_notifier_announces_the_change(self):
        seen = []
        themes.notifier.changed.connect(seen.append)
        self.addCleanup(lambda: themes.notifier.changed.disconnect(seen.append))
        themes.apply_theme("indigo", persist=False)
        self.assertEqual(["indigo"], seen)

    def test_hand_painted_stock_colors_follow_the_theme(self):
        from dtf_manager.ui.pages import art_stock_tab, stock_tab
        themes.apply_theme("indigo", persist=False)
        self.assertEqual("#15133a", stock_tab.ROW_DARK.name())
        self.assertIs(stock_tab.ROW_DARK, art_stock_tab.ROW_DARK)     # same object: updated in place


class ThemesMenuTests(ThemeTestCase):
    def test_submenu_lists_the_four_themes_and_applies_on_click(self):
        account = QMenu()
        account.addAction("Assinar...")
        menu = ThemesMenu(account)
        self.assertEqual("Temas", account.actions()[-1].text())          # added at the end
        self.assertEqual("Assinar...", account.actions()[0].text())
        names = [action.text() for action in menu.menu.actions()]
        self.assertEqual([theme.name for theme in themes.THEMES.values()], names)
        self.assertTrue(menu.actions["vinho"].isChecked())
        menu.actions["rosa"].trigger()
        self.assertEqual("rosa", themes.current_id())
        self.assertEqual("rosa", self.settings.value("theme"))
        self.assertTrue(menu.actions["rosa"].isChecked())
        self.assertFalse(menu.actions["vinho"].isChecked())
        for action in menu.menu.actions():
            self.assertFalse(action.icon().isNull())                    # the 3-dot preview


class LogoIsNeverThemedTests(ThemeTestCase):
    ICON_SHA256 = hashlib.sha256(Path(ICON_FILE).read_bytes()).hexdigest()

    def test_icon_files_do_not_depend_on_the_theme(self):
        before = {p.name: p.read_bytes() for p in ICON_FILE.parent.iterdir()}
        for theme_id in themes.THEMES:
            themes.apply_theme(theme_id, persist=False)
            after = {p.name: p.read_bytes() for p in ICON_FILE.parent.iterdir()}
            self.assertEqual(before, after)

    def test_no_theme_code_touches_the_icon(self):
        root = Path(__file__).resolve().parents[1] / "dtf_manager" / "ui"
        for name in ("themes.py", "theme_menu.py", "styles.py"):
            text = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("ICON_FILE", text, name)
            self.assertNotIn("setWindowIcon", text, name)


if __name__ == "__main__":
    unittest.main()
