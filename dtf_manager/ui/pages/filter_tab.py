"""Aba "Filtro": which art does an order carry? Search by customer name, SKU or order number.

Only shows what services/order_search.py finds in the orders already imported. The card follows the
manual-linking one: PRODUTO (the listing image from UpSeller) on the left, INFORMAÇÕES on the right.
Colors come from the application theme through the stylesheet (nothing is painted here).
"""
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget,
)

from dtf_manager.services.order_search import MAX_ORDERS, search_orders
from dtf_manager.ui.thumbnails import thumbnail_pixmap
from dtf_manager.ui.widgets.stock_dialogs import _NetworkFetcher

SEARCH_DELAY_MS = 220
IMAGE_SIZE = (230, 280)
ART_THUMB = 64
NO_ORDERS_TEXT = "Importe a planilha da UpSeller (aba DTF) primeiro para poder buscar."
EMPTY_QUERY_TEXT = "Digite o nome do cliente, o SKU ou o número do pedido."
NO_RESULT_TEXT = "Nenhum pedido encontrado"
NO_CUSTOMER_HINT = "Esta planilha não traz o nome do cliente: busque pelo SKU ou pelo número do pedido."
NO_IMAGE_TEXT = "Imagem do produto indisponível"


class ClickableImage(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.pixmap() is not None \
                and not self.pixmap().isNull():
            self.clicked.emit()
        super().mousePressEvent(event)


class ImagePreviewDialog(QDialog):
    """The product image enlarged. Click anywhere or press Esc to close."""

    def __init__(self, pixmap: QPixmap, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("imagePreviewDialog")
        self.setWindowTitle(title or "Imagem do produto")
        layout = QVBoxLayout(self)
        label = QLabel()
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        screen = self.screen().availableGeometry() if self.screen() else None
        limit_w = int(screen.width() * 0.7) if screen else 900
        limit_h = int(screen.height() * 0.75) if screen else 800
        label.setPixmap(pixmap.scaled(limit_w, limit_h, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
                        if pixmap.width() > limit_w or pixmap.height() > limit_h else pixmap)
        layout.addWidget(label)
        self.label = label

    def mousePressEvent(self, event) -> None:
        self.accept()


def _column_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("panelTitle")
    return label


class OrderCard(QFrame):
    """One product of a found order."""
    image_clicked = Signal(object, str)          # pixmap, title

    def __init__(self, order, item, parent=None):
        super().__init__(parent)
        self.setObjectName("filterCard")
        self.order, self.item = order, item
        self._pixmap: QPixmap | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        product = QFrame()
        product.setObjectName("manualColumn")
        product_layout = QVBoxLayout(product)
        product_layout.addWidget(_column_title("PRODUTO"))
        self.image = ClickableImage(NO_IMAGE_TEXT if not item.product_image_url else "Carregando imagem...")
        self.image.setObjectName("manualProductImage")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        self.image.setFixedSize(*IMAGE_SIZE)
        self.image.clicked.connect(lambda: self.image_clicked.emit(self._pixmap, item.product_name))
        product_layout.addWidget(self.image, 0, Qt.AlignmentFlag.AlignHCenter)
        product_layout.addStretch()
        layout.addWidget(product, 0)

        info = QFrame()
        info.setObjectName("manualColumn")
        info_layout = QVBoxLayout(info)
        info_layout.addWidget(_column_title("INFORMAÇÕES"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        self.values: dict[str, QLabel] = {}
        for index, (name, value) in enumerate(self._fields(order, item)):
            label = QLabel(name.upper())
            label.setObjectName("eyebrow")
            text = QLabel(value)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(label, (index // 2) * 2, index % 2)
            grid.addWidget(text, (index // 2) * 2 + 1, index % 2)
            self.values[name] = text
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        info_layout.addLayout(grid)
        arts = [art for art in (item.linked_arts or ()) if art.file_reference]
        self.art_labels: list[QLabel] = []
        if arts:
            info_layout.addSpacing(6)
            caption = QLabel("ESTAMPA VINCULADA")
            caption.setObjectName("eyebrow")
            info_layout.addWidget(caption)
            for art in arts:
                info_layout.addLayout(self._art_row(art))
        info_layout.addStretch()
        layout.addWidget(info, 1)

    @staticmethod
    def _fields(order, item) -> list[tuple[str, str]]:
        rows = []
        if order.customer_name:
            rows.append(("Cliente", order.customer_name))
        rows.append(("Número do pedido", order.platform_order_number or "—"))
        if order.order_date:
            rows.append(("Data", order.order_date))
        rows += [
            ("Nome do produto", item.product_name or "—"),
            ("SKU", item.sku or "—"),
            ("Variação (cor e tamanho)", item.variation_raw or "—"),
            ("Quantidade do produto", str(item.product_quantity)),
        ]
        origin = " · ".join(part for part in (order.store_name, order.platform) if part)
        if origin:
            rows.append(("Loja", origin))
        return rows

    def _art_row(self, art) -> QHBoxLayout:
        row = QHBoxLayout()
        thumb = QLabel()
        thumb.setObjectName("manualArtPreview")
        thumb.setFixedSize(ART_THUMB + 8, ART_THUMB + 8)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = thumbnail_pixmap(art.file_reference, ART_THUMB, ART_THUMB) if Path(art.file_reference).exists() else None
        if pixmap is not None and not pixmap.isNull():
            thumb.setPixmap(pixmap)
        else:
            thumb.setText("sem arte")
        name = QLabel(Path(art.file_name or art.file_reference).stem)
        name.setObjectName("artworkName")
        name.setWordWrap(True)
        name.setToolTip(art.file_reference)
        row.addWidget(thumb)
        row.addWidget(name, 1)
        self.art_labels.append(name)
        return row

    def show_image(self, pixmap: QPixmap | None) -> None:
        """None (or an unreadable picture) keeps a placeholder: the card never breaks."""
        if pixmap is None or pixmap.isNull():
            self._pixmap = None
            self.image.setPixmap(QPixmap())
            self.image.setText(NO_IMAGE_TEXT)
            return
        self._pixmap = pixmap
        self.image.setText("")
        self.image.setPixmap(pixmap.scaled(IMAGE_SIZE[0] - 4, IMAGE_SIZE[1] - 4,
                                           Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
        self.image.setCursor(Qt.CursorShape.PointingHandCursor)


class FilterTab(QWidget):
    def __init__(self, parent=None, image_fetcher=None):
        super().__init__(parent)
        self.setObjectName("filterTab")
        self._orders: tuple = ()
        self._fetch = image_fetcher or _NetworkFetcher(self).fetch
        self._images: dict[str, QPixmap | None] = {}
        self._waiting: dict[str, list[OrderCard]] = {}
        self.cards: list[OrderCard] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        title = QLabel("Filtro de pedidos")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)
        self.search = QLineEdit()
        self.search.setObjectName("filterSearch")
        self.search.setPlaceholderText("Nome do cliente, SKU ou número do pedido...")
        self.search.setClearButtonEnabled(True)
        outer.addWidget(self.search)
        self.hint = QLabel(NO_CUSTOMER_HINT)
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.hint.hide()
        outer.addWidget(self.hint)
        self.count_label = QLabel()
        self.count_label.setObjectName("stockHint")
        self.count_label.hide()
        outer.addWidget(self.count_label)
        self.notice = QLabel()
        self.notice.setObjectName("pendingWarning")
        self.notice.setWordWrap(True)
        self.notice.hide()
        outer.addWidget(self.notice)
        self.message = QLabel()
        self.message.setObjectName("emptyState")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        outer.addWidget(self.message, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.results = QVBoxLayout(holder)
        self.results.setContentsMargins(0, 0, 8, 0)
        self.results.setSpacing(12)
        self.scroll.setWidget(holder)
        outer.addWidget(self.scroll, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SEARCH_DELAY_MS)
        self._timer.timeout.connect(self.run_search)
        self.search.textChanged.connect(lambda _text: self._timer.start())
        self.run_search()

    # ---- data ----------------------------------------------------------------------------------
    def set_orders(self, orders) -> None:
        """The orders loaded now (the same ones the rest of the app uses)."""
        self._orders = tuple(orders or ())
        self.hint.setVisible(bool(self._orders) and not any(o.customer_name for o in self._orders))
        self.run_search()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self.search.setFocus)           # ready to type as soon as the tab opens

    # ---- search ---------------------------------------------------------------------------------
    def run_search(self) -> None:
        self._timer.stop()
        self._clear_cards()
        self.notice.hide()
        self.count_label.hide()
        query = self.search.text()
        if not self._orders:
            return self._show_message(NO_ORDERS_TEXT)
        if not query.strip():
            return self._show_message(EMPTY_QUERY_TEXT)
        try:
            result = search_orders(self._orders, query)
        except Exception:                          # odd data must never break the tab
            return self._show_message(NO_RESULT_TEXT)
        if not result.matches:
            return self._show_message(NO_RESULT_TEXT)
        self.message.hide()
        self.scroll.show()
        self.count_label.setText(
            "1 pedido encontrado" if result.total == 1 else f"{result.total} pedidos encontrados")
        self.count_label.show()
        if result.truncated:
            self.notice.setText(f"Mostrando só os {MAX_ORDERS} primeiros de {result.total} pedidos. "
                                "Refine a busca para ver os outros.")
            self.notice.show()
        for match in result.matches:
            for item in match.items:
                self._add_card(match.order, item)
        self.results.addStretch()

    def _show_message(self, text: str) -> None:
        self.scroll.hide()
        self.message.setText(text)
        self.message.show()

    def _clear_cards(self) -> None:
        self.cards = []
        self._waiting = {}
        while self.results.count():
            child = self.results.takeAt(0)
            if child.widget() is not None:
                child.widget().setParent(None)
                child.widget().deleteLater()

    # ---- cards and images -----------------------------------------------------------------------
    def _add_card(self, order, item) -> None:
        card = OrderCard(order, item)
        card.image_clicked.connect(self._enlarge)
        self.results.addWidget(card)
        self.cards.append(card)
        url = item.product_image_url
        if not url or not str(url).lower().startswith(("http://", "https://")):
            card.show_image(None)
        elif url in self._images:
            card.show_image(self._images[url])
        elif url in self._waiting:
            self._waiting[url].append(card)
        else:
            self._waiting[url] = [card]
            try:
                self._fetch(url, lambda data, u=url: self._image_ready(u, data))
            except Exception:
                self._image_ready(url, None)

    def _image_ready(self, url: str, data) -> None:
        pixmap = QPixmap()
        ok = bool(data) and pixmap.loadFromData(data)
        self._images[url] = pixmap if ok else None
        for card in self._waiting.pop(url, []):
            try:
                card.show_image(self._images[url])
            except RuntimeError:                    # the card was replaced by a newer search
                pass

    def _enlarge(self, pixmap, title: str) -> None:
        if pixmap is None or pixmap.isNull():
            return
        dialog = ImagePreviewDialog(pixmap, title, self)
        dialog.exec()
