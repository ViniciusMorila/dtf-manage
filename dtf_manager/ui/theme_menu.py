"""The "Temas" item of the Conta menu: a submenu with one entry per theme.

Each entry shows a small preview (3 dots: bg, accent, hi) and the theme name; the active one is
checked. It is a normal QMenu, so arrows / Enter / Esc and the focus highlight work out of the box."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu

from dtf_manager.ui import themes
from dtf_manager.ui.styles import THEME

PREVIEW_SIZE = (54, 20)


def preview_icon(theme: themes.Theme) -> QIcon:
    """Little board: the theme background with dots of bg, accent and hi."""
    width, height = PREVIEW_SIZE
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    colors = theme.colors
    painter.setPen(QPen(QColor(colors["line"]), 1))
    painter.setBrush(QColor(colors["panel"]))
    painter.drawRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 4, 4)
    for index, name in enumerate(("bg", "accent", "hi")):
        painter.setPen(QPen(QColor(colors["muted"]), 1))
        painter.setBrush(QColor(colors[name]))
        painter.drawEllipse(QPointF(11 + index * 16, height / 2), 5.5, 5.5)
    painter.end()
    return QIcon(pixmap)


def palette_icon() -> QIcon:
    """Simple artist palette in the current text color (redrawn when the theme changes)."""
    size = 18
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(THEME["TEXT"])
    painter.setPen(QPen(color, 1.4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QRectF(1.5, 2, 15, 14))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for x, y in ((5.5, 6.5), (9, 5), (12.5, 7), (5, 11)):
        painter.drawEllipse(QPointF(x, y), 1.3, 1.3)
    painter.end()
    return QIcon(pixmap)


class ThemesMenu:
    def __init__(self, account_menu: QMenu):
        self.menu = account_menu.addMenu(palette_icon(), "Temas")
        self.menu.setObjectName("themesMenu")
        self.menu_action = self.menu.menuAction()
        self.group = QActionGroup(self.menu)
        self.group.setExclusive(True)
        self.actions: dict[str, QAction] = {}
        for theme in themes.THEMES.values():
            action = self.menu.addAction(preview_icon(theme), theme.name)
            action.setCheckable(True)
            action.setData(theme.id)
            action.setToolTip(theme.name)
            self.group.addAction(action)
            self.actions[theme.id] = action
            action.triggered.connect(lambda _checked=False, theme_id=theme.id: themes.apply_theme(theme_id))
        themes.notifier.changed.connect(self.sync)
        self.sync(themes.current_id())

    def sync(self, theme_id: str) -> None:
        """Checks the active theme and redraws the palette icon in the new text color."""
        action = self.actions.get(theme_id)
        if action is not None:
            action.setChecked(True)
        self.menu_action.setIcon(palette_icon())
