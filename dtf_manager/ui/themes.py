"""Color themes. Only COLORS change between themes: layout, sizes, fonts and behavior are the same.

How it works (the desktop equivalent of CSS variables + data-tema):
  * every theme is one dict of 15 variables (bg, panel, card, field, line, accent, ontext, hi, text,
    muted, bar, bartext, head, headtext, headbtn);
  * styles.build_theme() turns the variables into the tokens the stylesheet uses (@BG@, @WINE@ ...);
  * apply_theme() rewrites the shared THEME dict in place, rebuilds the application stylesheet and
    emits `notifier.changed`: the switch is immediate, nothing is reloaded;
  * the choice is stored in QSettings (the mechanism the app already uses) and read BEFORE the first
    window is built, so nothing flashes with the wrong colors.

To add a theme: add one entry to THEMES below (all 15 variables) and nothing else. See docs/temas.md.
"""
from dataclasses import dataclass
import sys

from PySide6.QtCore import QEvent, QObject, QSettings, Signal
from PySide6.QtWidgets import QApplication, QWidget

DEFAULT_THEME = "vinho"
SETTINGS_KEY = "theme"
VARIABLES = ("bg", "panel", "card", "field", "line", "accent", "ontext", "hi", "text", "muted",
             "bar", "bartext", "head", "headtext", "headbtn")


@dataclass(frozen=True, slots=True)
class Theme:
    id: str
    name: str
    colors: dict


def _theme(id_: str, name: str, **colors: str) -> Theme:
    missing = set(VARIABLES) - set(colors)
    extra = set(colors) - set(VARIABLES)
    assert not missing and not extra, f"theme {id_}: missing {missing}, unknown {extra}"
    return Theme(id_, name, colors)


# The order here is the order of the menu.
THEMES: dict[str, Theme] = {theme.id: theme for theme in (
    _theme("vinho", "Vinho forte e preto (padrão)",
           bg="#0A0307", panel="#1A0610", card="#280714", field="#0A0307", line="#3F091B",
           accent="#7B0F2E", ontext="#FFFFFF", hi="#E0627F", text="#F6E8EC", muted="#9A8990",
           bar="#7B0F2E", bartext="#FFFFFF", head="#15040B", headtext="#F5F5F5", headbtn="#291A20"),
    _theme("sangue", "Vermelho sangue e preto",
           bg="#070304", panel="#130709", card="#29060C", field="#070304", line="#500410",
           accent="#B3001B", ontext="#FFFFFF", hi="#FF5A6B", text="#F6E7E9", muted="#97898B",
           bar="#B3001B", bartext="#FFFFFF", head="#180306", headtext="#F5F5F5", headbtn="#2C191C"),
    _theme("rosa", "Rosa escuro e rosa claro",
           bg="#2A0A1B", panel="#3E1228", card="#571F3A", field="#2A0A1B", line="#823559",
           accent="#F06EAA", ontext="#111111", hi="#FFC4DD", text="#FFEAF3", muted="#AE8F9E",
           bar="#B3125F", bartext="#FFFFFF", head="#F9C6DC", headtext="#1A1A1A", headbtn="#E5B7CB"),
    _theme("indigo", "Índigo e âmbar",
           bg="#0B0A1F", panel="#15133A", card="#1D1A52", field="#0B0A1F", line="#2B267B",
           accent="#4F46E5", ontext="#FFFFFF", hi="#FBBF24", text="#ECEBFF", muted="#9290AC",
           bar="#4F46E5", bartext="#FFFFFF", head="#121033", headtext="#F5F5F5", headbtn="#262544"),
)}


def theme_or_default(theme_id) -> str:
    return theme_id if isinstance(theme_id, str) and theme_id in THEMES else DEFAULT_THEME


class _Notifier(QObject):
    changed = Signal(str)


notifier = _Notifier()
_current = DEFAULT_THEME


def current_id() -> str:
    return _current


def _settings() -> QSettings:
    return QSettings("DTF Manager", "DTF Manager")


def saved_theme_id() -> str:
    """The stored choice; anything missing or invalid means the default theme."""
    try:
        return theme_or_default(_settings().value(SETTINGS_KEY, DEFAULT_THEME, type=str))
    except Exception:
        return DEFAULT_THEME


def apply_theme(theme_id, *, persist: bool = True) -> str:
    """Switches the whole application to a theme right now. Returns the id actually applied."""
    global _current
    from dtf_manager.ui import styles           # late: styles imports this module
    theme_id = theme_or_default(theme_id)
    styles.set_theme(theme_id)
    from dtf_manager.ui.pages import stock_tab          # hand-painted tables share QColor objects
    stock_tab.refresh_palette()
    _current = theme_id
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(styles.build_style())
        for widget in app.topLevelWidgets():
            paint_title_bar(widget)
    if persist:
        try:
            _settings().setValue(SETTINGS_KEY, theme_id)
        except Exception:
            pass
    notifier.changed.emit(theme_id)
    return theme_id


def apply_saved_theme() -> str:
    """Called once at start, before any window exists."""
    return apply_theme(saved_theme_id(), persist=False)


# ---- native title bar (Windows 11): bar / bartext ---------------------------------------------

def _colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    red, green, blue = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    return red | (green << 8) | (blue << 16)


def paint_title_bar(widget: QWidget) -> None:
    """Colors the native title bar with the theme's bar/bartext. Silently does nothing where the
    system does not support it (older Windows, other platforms). The window icon is never touched."""
    if sys.platform != "win32" or not widget.isWindow():
        return
    try:
        import ctypes
        colors = THEMES[_current].colors
        handle = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        for attribute, value in ((35, colors["bar"]), (36, colors["bartext"]), (34, colors["line"])):
            data = ctypes.c_int(_colorref(value))
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(handle), ctypes.c_uint(attribute),
                                      ctypes.byref(data), ctypes.sizeof(data))
    except Exception:
        pass


class _TitleBarPainter(QObject):
    """Paints the title bar of every window (login, dialogs, ...) when it is shown."""

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            paint_title_bar(watched)
        return False


_painter: _TitleBarPainter | None = None


def install_title_bar_painter(app: QApplication) -> None:
    global _painter
    if _painter is None:
        _painter = _TitleBarPainter(app)
        app.installEventFilter(_painter)
