"""Aba "Separação": what to separate per art, per color and per size, from the imported spreadsheet.

Only shows a SeparationReport (services/separation_service.py); every rule lives there. Top: one row
per art (already grouped), biggest first. Bottom: a selector with the art names; choosing one opens
ONLY that art's panel. Colors come from the application theme through the stylesheet (no color here).
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem,
    QScrollArea, QSplitter, QStackedLayout, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from dtf_manager.services.separation_service import ArtGroup, SeparationReport
from dtf_manager.ui.thumbnails import thumbnail_pixmap

THUMB = 48
PHOTO = 280
IMAGE_COLUMN, NAME_COLUMN, TOTAL_COLUMN = 0, 1, 2
EMPTY_TEXT = "Importe a planilha da UpSeller (aba DTF) para ver o que separar por estampa."


def _number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


class SeparationTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("separationTab")
        self._report: SeparationReport | None = None
        self._groups: list[ArtGroup] = []
        self._thumbs = None
        self._paths: dict[str, list[int]] = {}
        self._selected_key: str | None = None
        self._syncing = False
        self.stack = QStackedLayout(self)
        self.empty_label = QLabel(EMPTY_TEXT)
        self.empty_label.setObjectName("emptyState")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.stack.addWidget(self.empty_label)
        self.content = QWidget()
        self.stack.addWidget(self.content)
        self._build_content()
        self.stack.setCurrentWidget(self.empty_label)

    # ---- layout ----------------------------------------------------------------------------------
    def _build_content(self) -> None:
        outer = QVBoxLayout(self.content)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("Separação por estampa")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()
        self.total_label = QLabel()
        self.total_label.setObjectName("stockHint")
        header.addWidget(self.total_label)
        outer.addLayout(header)
        self.report_warning = QLabel()
        self.report_warning.setObjectName("pendingWarning")
        self.report_warning.setWordWrap(True)
        self.report_warning.hide()
        outer.addWidget(self.report_warning)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        self.summary = QTableWidget(0, 3)
        self.summary.setObjectName("separationSummary")
        self.summary.setHorizontalHeaderLabels(("", "ESTAMPA", "TOTAL NECESSÁRIO"))
        self.summary.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.summary.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.summary.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.summary.setAlternatingRowColors(True)
        self.summary.setIconSize(QSize(THUMB, THUMB))
        self.summary.verticalHeader().hide()
        self.summary.verticalHeader().setDefaultSectionSize(THUMB + 8)
        header_view = self.summary.horizontalHeader()
        header_view.setSectionResizeMode(IMAGE_COLUMN, QHeaderView.ResizeMode.Fixed)
        header_view.setSectionResizeMode(NAME_COLUMN, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(TOTAL_COLUMN, QHeaderView.ResizeMode.Fixed)
        self.summary.setColumnWidth(IMAGE_COLUMN, THUMB + 16)
        self.summary.setColumnWidth(TOTAL_COLUMN, 180)
        self.summary.itemSelectionChanged.connect(self._summary_selected)
        split.addWidget(self.summary)

        bottom = QWidget()
        bottom_layout = QHBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 6, 0, 0)
        bottom_layout.setSpacing(14)
        selector_column = QVBoxLayout()
        caption = QLabel("ESTAMPAS")
        caption.setObjectName("summaryTitle")
        selector_column.addWidget(caption)
        self.selector = QListWidget()
        self.selector.setObjectName("separationSelector")
        self.selector.setFixedWidth(300)
        self.selector.setUniformItemSizes(True)
        self.selector.currentRowChanged.connect(self._selector_changed)
        selector_column.addWidget(self.selector, 1)
        bottom_layout.addLayout(selector_column)
        self.panel_scroll = QScrollArea()
        self.panel_scroll.setWidgetResizable(True)
        self.panel_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.panel_holder = QWidget()
        self.panel_layout = QVBoxLayout(self.panel_holder)
        self.panel_layout.setContentsMargins(0, 0, 8, 0)
        self.panel_layout.setSpacing(10)
        self.panel_scroll.setWidget(self.panel_holder)
        bottom_layout.addWidget(self.panel_scroll, 1)
        split.addWidget(bottom)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        outer.addWidget(split, 1)

    # ---- data ------------------------------------------------------------------------------------
    def set_thumbnails(self, thumbs) -> None:
        self._thumbs = thumbs
        thumbs.ready.connect(self._thumbnail_ready)

    def render(self, report: SeparationReport) -> None:
        self._report = report
        groups = list(report.groups)
        if report.unlinked is not None:
            groups.append(report.unlinked)
        self._groups = groups
        if report.is_empty:
            self.stack.setCurrentWidget(self.empty_label)
            self._clear_panel()
            return
        self.stack.setCurrentWidget(self.content)
        arts = len(report.groups)
        text = f"{arts} estampa(s) · {_number(report.art_total)} no total"
        if report.unlinked is not None:
            text += f" · + {_number(report.unlinked.total)} camiseta(s) sem estampa"
        self.total_label.setText(text)
        self.report_warning.setText("\n".join(report.warnings))
        self.report_warning.setVisible(bool(report.warnings))
        self._fill_lists()
        keys = [group.key for group in groups]
        wanted = self._selected_key if self._selected_key in keys else keys[0]
        self._select(wanted)

    def _fill_lists(self) -> None:
        self._syncing = True
        try:
            self.summary.setRowCount(0)
            self.selector.clear()
            self._paths = {}
            self.summary.setRowCount(len(self._groups))
            for row, group in enumerate(self._groups):
                image = QTableWidgetItem()
                image.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                name = QTableWidgetItem(group.name)
                name.setToolTip(group.file_reference or group.name)
                if group.warnings:
                    name.setText(f"⚠ {group.name}")
                total = QTableWidgetItem(_number(group.total))
                total.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                font = total.font()
                font.setBold(True)
                total.setFont(font)
                for column, cell in enumerate((image, name, total)):
                    self.summary.setItem(row, column, cell)
                entry = QListWidgetItem(f"{group.name}  ·  {_number(group.total)}")
                entry.setToolTip(group.name)
                self.selector.addItem(entry)
                if group.file_reference:
                    self._paths.setdefault(group.file_reference, []).append(row)
                    self._apply_thumbnail(row, group.file_reference)
        finally:
            self._syncing = False

    # ---- thumbnails --------------------------------------------------------------------------------
    def _apply_thumbnail(self, row: int, path: str) -> None:
        item = self.summary.item(row, IMAGE_COLUMN)
        if item is None or self._thumbs is None:
            return
        pixmap = self._thumbs.pixmap(path)
        if pixmap is not None:
            item.setIcon(QIcon(pixmap))
            item.setText("")
        elif self._thumbs.has_failed(path):
            item.setText("sem arte")
        else:
            self._thumbs.request(path)

    def _thumbnail_ready(self, path: str) -> None:
        for row in self._paths.get(path, ()):
            self._apply_thumbnail(row, path)

    # ---- selection (only one panel is ever open) ---------------------------------------------------
    def _select(self, key: str) -> None:
        row = next((i for i, g in enumerate(self._groups) if g.key == key), 0)
        self._syncing = True
        try:
            self.summary.selectRow(row)
            self.selector.setCurrentRow(row)
        finally:
            self._syncing = False
        self._open_panel(row)

    def _summary_selected(self) -> None:
        if self._syncing:
            return
        rows = self.summary.selectionModel().selectedRows()
        if rows:
            self._select(self._groups[rows[0].row()].key)

    def _selector_changed(self, row: int) -> None:
        if self._syncing or not 0 <= row < len(self._groups):
            return
        self._select(self._groups[row].key)

    def current_key(self) -> str | None:
        return self._selected_key

    # ---- the panel of one art ----------------------------------------------------------------------
    def _clear_panel(self) -> None:
        while self.panel_layout.count():
            item = self.panel_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _open_panel(self, row: int) -> None:
        self._clear_panel()
        if not 0 <= row < len(self._groups):
            self._selected_key = None
            return
        group = self._groups[row]
        self._selected_key = group.key
        self.panel_layout.addWidget(self._panel_top(group))
        if group.warnings:
            warning = QLabel("\n".join(group.warnings))
            warning.setObjectName("pendingWarning")
            warning.setWordWrap(True)
            self.panel_layout.addWidget(warning)
        for block in group.colors:
            self.panel_layout.addWidget(self._color_block(block))
        self.panel_layout.addStretch()

    def _panel_top(self, group: ArtGroup) -> QWidget:
        box = QFrame()
        box.setObjectName("sepPanelTop")
        layout = QHBoxLayout(box)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(16)
        photo = QLabel()
        photo.setObjectName("sepPhoto")
        photo.setFixedSize(PHOTO, PHOTO)
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = thumbnail_pixmap(group.file_reference, PHOTO - 12, PHOTO - 12) if group.file_reference else None
        if pixmap is not None and not pixmap.isNull():
            photo.setPixmap(pixmap)
        else:
            photo.setText("Sem imagem" if group.file_reference else "Sem estampa")
        layout.addWidget(photo)
        info = QVBoxLayout()
        name = QLabel(group.name)
        name.setObjectName("sectionTitle")
        name.setWordWrap(True)
        info.addWidget(name)
        caption = QLabel("TOTAL DA ESTAMPA" if group.file_reference else "CAMISETAS SEM ESTAMPA")
        caption.setObjectName("summaryTitle")
        info.addWidget(caption)
        total = QLabel(_number(group.total))
        total.setObjectName("summaryValue")
        info.addWidget(total)
        info.addStretch()
        layout.addLayout(info, 1)
        return box

    @staticmethod
    def _color_block(block) -> QWidget:
        frame = QFrame()
        frame.setObjectName("sepColorBlock")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel(block.color)
        title.setObjectName("panelTitle")
        head.addWidget(title)
        head.addStretch()
        subtotal = QLabel(f"Subtotal  {_number(block.subtotal)}")
        subtotal.setObjectName("stockHint")
        head.addWidget(subtotal)
        layout.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(8)
        for size, quantity in block.sizes:
            cell = QFrame()
            cell.setObjectName("sepSizeCell")
            cell.setProperty("dim", "true" if quantity == 0 else "false")
            cell.setMinimumWidth(78)
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(10, 6, 10, 8)
            cell_layout.setSpacing(0)
            name = QLabel(size)
            name.setObjectName("sepSizeName")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value = QLabel(_number(quantity))
            value.setObjectName("sepSizeValue")
            value.setProperty("dim", "true" if quantity == 0 else "false")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell_layout.addWidget(name)
            cell_layout.addWidget(value)
            row.addWidget(cell)
        row.addStretch()
        layout.addLayout(row)
        return frame
