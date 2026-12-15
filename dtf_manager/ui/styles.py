"""Application stylesheet. Every color comes from THEME, which is derived from the active theme's
15 variables (see themes.py). No color is written anywhere else in the stylesheet."""
from dtf_manager.ui.themes import DEFAULT_THEME, THEMES


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def mix(first: str, second: str, amount: float) -> str:
    """`amount` of `second` over `first`, as #rrggbb."""
    a, b = _rgb(first), _rgb(second)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def luminance(color: str) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = (channel(v) for v in _rgb(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def readable_on(background: str, *candidates: str, minimum: float = 4.5) -> str:
    """First candidate that is readable on the background (otherwise the most readable one)."""
    for candidate in candidates:
        if contrast(candidate, background) >= minimum:
            return candidate
    return max(candidates, key=lambda candidate: contrast(candidate, background))


# Semantic colors: the same in every theme (they mean the same thing: error, warning, ok).
SEMANTIC = {
    "ERROR": "#ff5a75", "ERROR_STRONG": "#e73a59", "ERROR_BUTTON": "#d72d4e",
    "AMBER": "#e69b45", "GREEN": "#54c98a", "GREEN_LIGHT": "#7fd6a4",
    "GREEN_BG": "#12301f", "GREEN_BG2": "#1b4a2e",
    "OK_BG": "#07110c", "OK_BORDER": "#245d40",
    "WARN_BG": "#130e07", "WARN_BORDER": "#7b5222",
    "ERR_BG": "#16080c", "ERR_BORDER": "#7b2032",
    "OK_ON_LIGHT": "#1d7a45", "ERR_ON_LIGHT": "#b3202e",
}


def build_theme(theme_id: str) -> dict:
    """Stylesheet tokens (@BG@, @WINE@ ...) of a theme. WINE is the accent, WINE_LIGHT is hi."""
    c = THEMES[theme_id].colors
    bg, panel, card, line, accent, hi = c["bg"], c["panel"], c["card"], c["line"], c["accent"], c["hi"]
    head, headtext = c["head"], c["headtext"]
    tokens = {
        "BG": bg, "PANEL": panel, "CARD": card, "ELEV": card, "FIELD": c["field"], "BORDER": line,
        "TEXT": c["text"], "MUTED": c["muted"], "DISABLED": mix(c["muted"], bg, 0.5),
        "WINE": accent, "ON_WINE": c["ontext"], "WINE_LIGHT": hi,
        "WINE_HOVER": mix(accent, "#ffffff", 0.14), "WINE_PRESSED": mix(accent, "#000000", 0.25),
        "WINE_SOFT": mix(card, accent, 0.22), "HI": hi,
        "ALT_ROW": mix(panel, bg, 0.5), "ZERO": mix(c["muted"], bg, 0.55),
        "NEG_SOFT": mix(bg, SEMANTIC["ERROR"], 0.2),
        "BAR": c["bar"], "BARTEXT": c["bartext"],
        "HEAD": head, "HEADTEXT": headtext, "HEADBTN": c["headbtn"],
        # the plan name in the greeting: the most readable accent over the top strip
        "PLAN": readable_on(head, hi, accent, c["bar"], headtext),
        # warning / offline tones of the license label, readable over its own background
        "AMBER_HEAD": readable_on(c["headbtn"], SEMANTIC["AMBER"], "#8a4b00", "#5c3200"),
        "ERROR_HEAD": readable_on(c["headbtn"], SEMANTIC["ERROR_STRONG"], SEMANTIC["ERROR"], "#a3122c", "#6e0c1e"),
    }
    tokens.update(SEMANTIC)
    return tokens


# The one shared dict: updated IN PLACE on a theme change, so `from styles import THEME` stays valid.
THEME: dict = build_theme(DEFAULT_THEME)

# Fixed on purpose (not themed): the guide line of the roll, which is also drawn into the exported PNG.
ROLL_OUTLINE_COLOR = "#33232b"


_APP_STYLE_TEMPLATE = """
QWidget { color: @TEXT@; font-family: "Segoe UI"; font-size: 13px; }
QMainWindow, #appRoot, #ordersDashboard, #manualLinkingPage, #linkMemoryPage, #productionReviewPage, #productionHistoryPage, #importAnalysisPage { background: @BG@; }
QFrame#sidebar, QFrame#rightPanel { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 10px; }
QLabel#eyebrow { color: @MUTED@; font-size: 10px; font-weight: 700; letter-spacing: 1px; }
QLabel#sectionTitle { color: @TEXT@; font-size: 18px; font-weight: 700; }
QLabel#panelTitle { color: @TEXT@; font-size: 12px; font-weight: 700; }
QLabel#muted { color: @MUTED@; font-size: 11px; }
QLabel#metricValue { color: @HI@; font-size: 16px; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: @BG@; border: 1px solid @BORDER@; border-radius: 6px;
    padding: 7px 10px; color: @TEXT@; min-height: 22px;
    selection-background-color: @WINE@; selection-color: @ON_WINE@;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover { border-color: @WINE@; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { background: @BG@; border: 1px solid @WINE@; }
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox QAbstractItemView { color: @TEXT@; background: @PANEL@; border: 1px solid @BORDER@; selection-background-color: @WINE@; selection-color: @ON_WINE@; outline: 0; }
QPushButton {
    background: @FIELD@;
    border: 1px solid @BORDER@; border-radius: 6px; padding: 8px 12px; min-height: 20px; color: @TEXT@; font-weight: 600;
}
QPushButton:hover { background: @FIELD@; border-color: @WINE@; color: @TEXT@; }
QPushButton:pressed { background: @WINE_SOFT@; border-color: @WINE@; }
QPushButton:disabled { color: @DISABLED@; border-color: @BORDER@; }
QPushButton#primaryButton, QPushButton#addButton { background: @WINE@; border: 1px solid @WINE@; color: @ON_WINE@; }
QPushButton#primaryButton:hover, QPushButton#addButton:hover { background: @WINE_HOVER@; border-color: @WINE_HOVER@; }
QPushButton#primaryButton:pressed, QPushButton#addButton:pressed { background: @WINE_PRESSED@; border-color: @WINE_PRESSED@; }
QPushButton#primaryButton:disabled, QPushButton#addButton:disabled { background: @WINE_SOFT@; border-color: @BORDER@; color: @DISABLED@; }
QPushButton#trashButton { background: transparent; border: none; padding: 0; min-height: 0; font-size: 15px; }
QPushButton#trashButton:hover { background: @NEG_SOFT@; border-radius: 6px; }
QPushButton#exportButton { background: @WINE@; border: 1px solid @WINE@; color: @ON_WINE@; min-height: 22px; }
QPushButton#exportButton:hover { background: @WINE_HOVER@; border-color: @WINE_HOVER@; }
QPushButton#exportButton:pressed { background: @WINE_PRESSED@; border-color: @WINE_PRESSED@; }
QPushButton#exportButton:disabled { background: @WINE_SOFT@; border-color: @BORDER@; color: @DISABLED@; }
QPushButton#regroupButton { background: @FIELD@; border: 1px solid @BORDER@; color: @TEXT@; padding: 8px 12px; }
QPushButton#regroupButton:hover { background: @FIELD@; border-color: @WINE@; color: @TEXT@; }
QPushButton#iconButton { padding: 6px; min-width: 20px; min-height: 20px; font-size: 14px; }
QPushButton[pill="true"] { border-radius: 15px; padding: 6px 14px; min-height: 22px; }
QPushButton#removeButton { padding: 6px; min-height: 20px; font-size: 14px; color: @ERROR_BUTTON@; }
QPushButton#removeButton:hover { color: @ERROR@; border-color: @WINE@; }
QPushButton#previewColorButton { background: @FIELD@; border: 1px solid @WINE@; border-radius: 17px; padding: 0; min-width: 32px; min-height: 32px; font-size: 18px; }
QPushButton#previewColorButton:hover { background: @WINE_SOFT@; border-color: @WINE_LIGHT@; }
QFrame#selectedArtworkActions { background: @PANEL@; border: 1px solid @WINE@; border-radius: 10px; }
QPushButton#artworkActionButton { background: @FIELD@; border: 1px solid @BORDER@; border-radius: 7px; padding: 0; color: @TEXT@; font-size: 16px; font-weight: 600; }
QPushButton#artworkActionButton:hover { background: @WINE_SOFT@; border-color: @WINE@; color: @TEXT@; }
QCheckBox { color: @TEXT@; spacing: 7px; }
QCheckBox::indicator { width: 15px; height: 15px; background: @BG@; border: 1px solid @BORDER@; border-radius: 4px; }
QCheckBox::indicator:hover { border-color: @WINE@; }
QCheckBox::indicator:checked { background: @WINE@; border-color: @WINE@; }
QScrollArea { border: 0; background: transparent; }
QScrollArea QWidget#qt_scrollarea_viewport, QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical, QScrollBar:horizontal { background: @PANEL@; margin: 2px; }
QScrollBar:vertical { width: 14px; }
QScrollBar:horizontal { height: 14px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: @BORDER@; min-height: 40px; min-width: 40px; border-radius: 5px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: @WINE@; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QFrame#artCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 8px; }
QFrame#artCard:hover { background: @PANEL@; border-color: @WINE@; }
QFrame#artCard[selected="true"] { background: @WINE_SOFT@; border: 1px solid @WINE@; }
QFrame#artCard QSpinBox, QFrame#artCard QDoubleSpinBox { padding: 4px 5px; min-height: 20px; }
QFrame#artCard QSpinBox QLineEdit, QFrame#artCard QDoubleSpinBox QLineEdit { background: transparent; border: none; padding: 0 4px; min-height: 0; }
QFrame#artCard QSpinBox::up-button, QFrame#artCard QSpinBox::down-button, QFrame#artCard QDoubleSpinBox::up-button, QFrame#artCard QDoubleSpinBox::down-button { width: 0px; height: 0px; border: none; padding: 0; margin: 0; }
QPushButton#qtyUpButton, QPushButton#qtyDownButton { background: transparent; border: 1px solid @BORDER@; border-radius: 4px; padding: 0; min-height: 0; font-size: 7px; }
QPushButton#qtyUpButton { color: @GREEN_LIGHT@; }
QPushButton#qtyUpButton:hover { background: @GREEN_BG@; border-color: @GREEN_LIGHT@; }
QPushButton#qtyUpButton:pressed { background: @GREEN_BG2@; }
QPushButton#qtyDownButton { color: @WINE_LIGHT@; }
QPushButton#qtyDownButton:hover { background: @WINE_SOFT@; border-color: @WINE@; }
QPushButton#qtyDownButton:pressed { background: @WINE@; color: @ON_WINE@; }
QLabel#artworkThumb { background: @ELEV@; color: @WINE_LIGHT@; border: 1px solid @BORDER@; border-radius: 6px; font-weight: 700; }
QLabel#artworkName { color: @TEXT@; font-weight: 700; }
QFrame#summary { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 @CARD@, stop:1 @CARD@); border: 1px solid @WINE@; border-top: 1px solid @HI@; border-radius: 8px; }
QFrame#activeOperationCard { background: @CARD@; border: 1px solid @WINE@; border-radius: 8px; }
QFrame#orderMetricCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 8px; }
QFrame#productionStatusCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 8px; }
QFrame#productionStatusCard[status="ready"] { border-color: @OK_BORDER@; background: @OK_BG@; }
QFrame#productionStatusCard[status="warning"] { border-color: @WARN_BORDER@; background: @WARN_BG@; }
QFrame#productionStatusCard[status="error"] { border-color: @ERR_BORDER@; background: @ERR_BG@; }
QLabel#productionStatus { font-size: 15px; font-weight: 700; }
QTreeWidget#productionIssues, QTreeWidget#productionContent { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTableWidget#historyTable { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTreeWidget#productionIssues::item, QTreeWidget#productionContent::item { padding: 7px; border-bottom: 1px solid @BORDER@; }
QTreeWidget::item:selected, QTableWidget::item:selected { background: @WINE_SOFT@; color: @WINE_LIGHT@; }
QTableWidget { gridline-color: @BORDER@; }
QPushButton[selected="true"] { background: @WINE@; border-color: @WINE@; color: @ON_WINE@; }
QLabel#linkedMetricValue { color: @GREEN@; font-size: 16px; font-weight: 700; }
QLabel#unlinkedMetricValue { color: @AMBER@; font-size: 16px; font-weight: 700; }
QLabel#emptyState { color: @MUTED@; font-size: 14px; qproperty-alignment: AlignCenter; }
QLabel#productImagePlaceholder { background: @ELEV@; color: @MUTED@; border: 1px solid @BORDER@; border-radius: 6px; font-size: 10px; }
QTableWidget#orderItemsTable { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTableWidget#linkMemoryTable { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTableWidget#orderItemsTable::item { padding: 8px; border-bottom: 1px solid @BORDER@; }
QHeaderView::section { background: @ELEV@; color: @MUTED@; border: 0; border-bottom: 1px solid @BORDER@; padding: 8px; font-size: 10px; font-weight: 700; }
QFrame#widthCard { background: @CARD@; border: 1px solid @WINE@; border-radius: 8px; }
QFrame#rollCanvas { background: @BG@; border: 1px solid @WINE@; border-radius: 8px; }
QGraphicsView#rollView { background: @BG@; border: 0; }
QDialog { background: @PANEL@; }
QMessageBox { background: @PANEL@; }
QMessageBox QPushButton:default { background: @WINE@; border-color: @WINE@; color: @ON_WINE@; }
QDialog#artworkSetupDialog { background: @BG@; }
QDialog#orderImportSummaryDialog { background: @BG@; }
QDialog#automaticLinkSummaryDialog { background: @BG@; }
QDialog#printPlanConfirmationDialog { background: @BG@; }
QListWidget#printPlanList { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 7px; padding: 5px; }
QFrame#manualColumn { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 10px; }
QFrame#manualArtCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 8px; }
QLabel#manualProductImage { background: @ELEV@; color: @MUTED@; border: 1px solid @BORDER@; border-radius: 8px; }
QLabel#manualArtPreview { background: @ELEV@; color: @MUTED@; border: 1px solid @BORDER@; border-radius: 6px; font-size: 10px; }
QToolButton#artSuggestion { background: @FIELD@; border: 1px solid @BORDER@; border-radius: 8px; color: @TEXT@; padding: 4px; }
QToolButton#artSuggestion:hover { background: @WINE_SOFT@; border-color: @WINE@; }
QLabel#dialogTitle { color: @TEXT@; font-size: 18px; font-weight: 700; }
QFrame#previewCard, QFrame#setupFormCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 9px; }
QLabel#artworkPreview { background: @BG@; border: 1px solid @BORDER@; border-radius: 7px; }
QLabel#dialogFileName { color: @TEXT@; font-size: 11px; font-weight: 600; }
QLabel#fieldLabel { color: @MUTED@; font-size: 11px; font-weight: 600; }
QLabel#unitLabel { color: @MUTED@; font-size: 11px; }
QLabel#warningNote { color: @AMBER@; }
QLabel#infoIcon { color: @WINE_LIGHT@; background: @WINE_SOFT@; border: 1px solid @WINE@; border-radius: 9px; font-size: 11px; font-weight: 700; }
QLabel#infoIcon:hover { color: @ON_WINE@; background: @WINE@; border-color: @WINE_LIGHT@; }
QMenuBar { background: @HEAD@; color: @HEADTEXT@; border-bottom: 1px solid @BORDER@; }
QMenuBar::item { color: @HEADTEXT@; background: transparent; }
QPushButton#headButton { background: @HEADBTN@; border: 1px solid @HEADBTN@; color: @HEADTEXT@; }
QPushButton#headButton:hover { background: @HEADBTN@; border-color: @WINE@; color: @HEADTEXT@; }
QPushButton#headButton:pressed { background: @HEADBTN@; border-color: @WINE_LIGHT@; }
QPushButton#headButton:focus { border-color: @WINE_LIGHT@; }
QPushButton#headButton::menu-indicator { subcontrol-position: right center; right: 6px; }
QLabel#greetingLabel { color: @HEADTEXT@; font-size: 12px; font-weight: 700; }
QLabel#licenseLabel { color: @PLAN@; background: @HEADBTN@; border: 1px solid @BORDER@; font-size: 11px; }
QLabel#licenseLabel[tone="trial"], QLabel#licenseLabel[tone="warning"] { color: @AMBER_HEAD@; font-weight: 700; }
QLabel#licenseLabel[tone="offline"] { color: @ERROR_HEAD@; font-weight: 700; }
QMenu { background: @PANEL@; color: @TEXT@; border: 1px solid @BORDER@; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 4px; }
QMenu::item:selected { background: @WINE@; color: @ON_WINE@; }
QMenu::item:disabled { color: @DISABLED@; }
QMenu::icon { margin-left: 6px; }
QMenu::indicator { width: 14px; height: 14px; margin-left: 4px; border: 1px solid @BORDER@; border-radius: 3px; background: @FIELD@; }
QMenu::indicator:non-exclusive:checked, QMenu::indicator:exclusive:checked { background: @WINE@; border-color: @WINE_LIGHT@; }
QMenu::indicator:exclusive:unchecked, QMenu::indicator:non-exclusive:unchecked { background: transparent; border: 1px solid transparent; }
QToolTip { color: @TEXT@; background: @PANEL@; border: 1px solid @BORDER@; border-radius: 6px; padding: 6px 9px; font-size: 11px; }
QDialog#artworkSetupDialog QSpinBox, QDialog#artworkSetupDialog QDoubleSpinBox { background: @BG@; padding: 5px 8px; min-height: 18px; }
QDialogButtonBox QPushButton { min-width: 96px; padding: 8px 13px; }
QDialogButtonBox QPushButton#primaryButton { min-width: 132px; }
QProgressBar { color: @TEXT@; background: @BG@; border: 1px solid @BORDER@; border-radius: 5px; text-align: center; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 @WINE@, stop:1 @WINE_LIGHT@); border-radius: 4px; }
QTabWidget#mainTabs::tab-bar { alignment: center; }
QTabWidget#mainTabs::pane { border: 0; background: @BG@; }
QTabWidget#mainTabs > QTabBar { background: @HEAD@; }
QTabWidget#mainTabs > QTabBar::tab { background: @HEAD@; color: @HEADTEXT@; padding: 9px 22px; border: 0; border-bottom: 2px solid @BORDER@; font-weight: 700; }
QTabWidget#mainTabs > QTabBar::tab:selected { background: @WINE@; color: @ON_WINE@; border-bottom: 2px solid @WINE@; }
QTabWidget#mainTabs > QTabBar::tab:hover:!selected { color: @HEADTEXT@; border-bottom: 2px solid @WINE@; }
QWidget#stockTab { background: @BG@; }
QPushButton#stockViewButton { padding: 6px 16px; }
QPushButton#stockViewButton:checked { background: @WINE@; border-color: @WINE@; color: @ON_WINE@; }
QPushButton#finalizeButton { background: @CARD@; border: 1px solid @WINE@; color: @WINE_LIGHT@; min-height: 22px; }
QPushButton#finalizeButton:hover { background: @WINE_SOFT@; border-color: @WINE@; color: @WINE_LIGHT@; }
QPushButton#finalizeButton:disabled { color: @DISABLED@; border-color: @BORDER@; background: @CARD@; }
QTableWidget#stockTable, QTableWidget#futureTable, QTableWidget#balanceTable, QTableWidget#separationTable, QTableWidget#pendingTable, QTableWidget#validationTable, QTableWidget#finalizeTable, QTableWidget#movementsTable, QTableWidget#importsTable, QTableWidget#aliasesTable { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTableWidget#stockTable::item, QTableWidget#futureTable::item, QTableWidget#balanceTable::item { font-size: 15px; font-weight: 700; }
QLabel#pendingWarning, QLabel#importWarning { color: @AMBER@; font-weight: 700; }
QTabBar::tab { background: @ELEV@; color: @TEXT@; padding: 7px 16px; border: 1px solid @BORDER@; }
QTabBar::tab:selected { color: @ON_WINE@; background: @WINE@; }
QTabBar::tab:hover:!selected { border-color: @WINE@; }
QTableWidget#stockTable { background: @BG@; border: 0; }
QTableWidget#separationSummary, QTableWidget#artStockTable, QTableWidget#artSeparationTable, QTableWidget#finalizeArtTable, QTableWidget#artMatchesTable { background: @PANEL@; alternate-background-color: @ALT_ROW@; border: 1px solid @BORDER@; border-radius: 8px; outline: 0; }
QTableWidget#artStockTable::item, QTableWidget#artSeparationTable::item { font-size: 14px; }
QTableWidget#artStockTable QLineEdit { background: @ELEV@; color: @TEXT@; border: 2px solid @WINE_LIGHT@; font-size: 15px; font-weight: 700; padding: 0 4px; }
QFrame#summaryCard { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 10px; }
QLabel#summaryTitle { color: @MUTED@; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel#summaryValue { color: @HI@; font-size: 26px; font-weight: 700; }
QLabel#summaryValue[tone="alert"] { color: @ERROR@; }
QLabel#stockHint { color: @TEXT@; font-size: 13px; font-weight: 600; }
QLabel#quickBanner { color: @WINE_LIGHT@; background: @WINE_SOFT@; border: 1px solid @WINE@; border-radius: 6px; padding: 8px 12px; font-size: 13px; font-weight: 700; }
QPushButton#quickCountButton { border-color: @WINE@; }
QPushButton#quickCountButton:checked { background: @WINE@; border-color: @WINE_LIGHT@; color: @ON_WINE@; }
QWidget#separationTab { background: @BG@; }
QFrame#sepPanelTop { background: @CARD@; border: 1px solid @WINE@; border-radius: 10px; }
QLabel#sepPhoto { background: @BG@; border: 1px solid @BORDER@; border-radius: 8px; color: @MUTED@; }
QFrame#sepColorBlock { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 10px; }
QFrame#sepColorBlock[kind="kit"] { border-left: 4px solid @WINE@; }
QFrame#sepColorBlock[kind="solo"] { border-left: 4px solid @BORDER@; }
QLabel#sepSplit { color: @MUTED@; font-size: 12px; font-weight: 600; }
QFrame#sepSizeCell { background: @FIELD@; border: 1px solid @BORDER@; border-radius: 8px; }
QFrame#sepSizeCell[dim="true"] { border-color: @BORDER@; }
QLabel#sepSizeName { color: @MUTED@; font-size: 11px; font-weight: 700; }
QLabel#sepSizeValue { color: @HI@; font-size: 22px; font-weight: 700; }
QLabel#sepSizeValue[dim="true"] { color: @DISABLED@; font-weight: 400; }
QWidget#filterTab { background: @BG@; }
QLineEdit#filterSearch { font-size: 15px; padding: 10px 12px; }
QFrame#filterCard { background: transparent; border: 0; }
QDialog#imagePreviewDialog { background: @BG@; }
QTableWidget#stockTable QLineEdit { background: @ELEV@; color: @TEXT@; border: 2px solid @WINE_LIGHT@; font-size: 15px; font-weight: 700; padding: 0 4px; }
"""


def _themed(template: str, tokens: dict) -> str:
    # Longest names first, so @WINE_LIGHT@ is never cut short by @WINE@.
    for name in sorted(tokens, key=len, reverse=True):
        template = template.replace(f"@{name}@", tokens[name])
    assert "@" not in template.replace("@media", ""), "unresolved theme token"
    return template


def set_theme(theme_id: str) -> None:
    THEME.clear()
    THEME.update(build_theme(theme_id))


def build_style() -> str:
    """Stylesheet of the theme currently in THEME."""
    return _themed(_APP_STYLE_TEMPLATE, THEME)


APP_STYLE = build_style()          # default theme; the real one is applied by themes.apply_theme()
