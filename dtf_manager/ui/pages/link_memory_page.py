from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from dtf_manager.models.link_memory import ArtLinkMemory
from dtf_manager.services.art_quantity_review import HIGH_QUANTITY, review_memories
from dtf_manager.services.fresh_start_service import FreshStartError, FreshStartService
from dtf_manager.services.link_memory_repository import (
    LinkMemoryStorageError, ProductLinkMemoryRepository,
)


class LinkMemoryPage(QWidget):
    back_requested = Signal()
    fresh_start_done = Signal(object)         # FreshStartResult: the window forgets what it had loaded

    def __init__(self, repository: ProductLinkMemoryRepository, parent=None,
                 fresh_start: FreshStartService | None = None, is_busy=None):
        super().__init__(parent)
        self.setObjectName("linkMemoryPage")
        self._repository = repository
        self._fresh_start = fresh_start
        self._is_busy = is_busy or (lambda: False)
        self._visible_memories: tuple[ArtLinkMemory, ...] = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        header = QHBoxLayout()
        back = QPushButton("← VOLTAR")
        back.clicked.connect(self.back_requested)
        header.addWidget(back)
        title = QLabel("MEMÓRIA DE VÍNCULOS")
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch()
        review = QPushButton("REVISAR QUANTIDADES")
        review.setToolTip("Relatório somente leitura de quantidades por produto suspeitas")
        review.clicked.connect(self.show_quantity_review)
        self.review_button = review
        header.addWidget(review)
        clear = QPushButton("LIMPAR MEMÓRIA DE VÍNCULOS" if fresh_start is None else "LIMPAR E RECOMEÇAR DO ZERO")
        clear.setToolTip("Apaga os vínculos e tudo o que faz o app lembrar de pedidos antigos"
                         if fresh_start is not None else "Apaga todos os vínculos aprendidos")
        clear.setObjectName("removeButton")
        clear.clicked.connect(self._clear_all)
        header.addWidget(clear)
        layout.addLayout(header)
        subtitle = QLabel("Associações confirmadas localmente para futuras importações.")
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar SKU, produto ou arte...")
        self.search.setAccessibleName("Buscar memória de vínculos")
        self.search.textChanged.connect(self.refresh)
        layout.addWidget(self.search)
        self.table = QTableWidget()
        self.table.setObjectName("linkMemoryTable")
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ("PRODUTO", "SKU", "VARIAÇÃO", "ARTES", "ORIGEM", "")
        )
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.empty = QLabel("Nenhuma memória de vínculo registrada.")
        self.empty.setObjectName("emptyState")
        layout.addWidget(self.empty)
        self.refresh()

    def refresh(self) -> None:
        query = self.search.text().casefold().strip()
        memories = self._repository.list_all()
        self._visible_memories = tuple(
            memory for memory in memories
            if not query or query in " ".join((
                memory.product_name,
                memory.identity.sku,
                memory.identity.variation_raw,
                *(art.file_name for art in memory.arts),
            )).casefold()
        )
        self.table.setRowCount(0)
        for row, memory in enumerate(self._visible_memories):
            self.table.insertRow(row)
            arts = ", ".join(
                f"{art.file_name} ×{art.copies_per_product}" for art in memory.arts
            )
            values = (
                memory.product_name or memory.identity.listing_id,
                memory.identity.sku,
                memory.identity.variation_raw,
                arts,
                "Manual" if memory.source == "manual" else "Automático confirmado",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(row, column, cell)
            delete = QPushButton("EXCLUIR")
            delete.setObjectName("removeButton")
            delete.clicked.connect(lambda _checked=False, memory_id=memory.id: self._delete(memory_id))
            self.table.setCellWidget(row, 5, delete)
        self.table.setVisible(bool(self._visible_memories))
        self.empty.setVisible(not self._visible_memories)

    def _delete(self, memory_id: str) -> None:
        answer = QMessageBox.question(
            self,
            "Excluir memória",
            "Deseja excluir esta associação? Os arquivos das artes não serão alterados.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._repository.delete(memory_id)
        except LinkMemoryStorageError as error:
            QMessageBox.warning(self, "Memória de vínculos", str(error))
        self.refresh()

    # ---- "recomeço do zero" -----------------------------------------------------------
    def _ask(self, title: str, text: str, ok_text: str) -> bool:
        """One confirmation window (Cancel is the default). Tests replace this method."""
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        ok = box.addButton(ok_text, QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("CANCELAR", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is ok

    def _fresh_start_flow(self) -> None:
        if self._is_busy():
            QMessageBox.information(
                self, "Recomeçar do zero",
                "Há uma operação em curso (importação, vinculação, montagem ou exportação). "
                "Aguarde terminar e tente de novo.")
            return
        try:
            plan = self._fresh_start.plan()
        except FreshStartError as error:
            QMessageBox.warning(self, "Recomeçar do zero", str(error))
            return
        if plan.is_empty:
            QMessageBox.information(self, "Recomeçar do zero", "Não há nada para limpar.")
            return
        listing = "\n".join(f"  • {line}" for line in plan.lines())
        warning = ""
        if plan.active_operations:
            warning = (f"\nATENÇÃO: há uma operação em andamento ({plan.active_orders} pedidos, "
                       f"{plan.active_linked_items} itens vinculados). Ela será CANCELADA.\n")
        first = (f"Será apagado:\n{listing}\n{warning}\n"
                 "Pedidos antigos passarão a ser tratados como NOVOS, sem nenhuma arte.\n"
                 "O estoque (níveis e movimentações), as artes, as cores, os tamanhos e as "
                 "configurações NÃO são apagados.\n\n"
                 "Antes de apagar, o app faz uma cópia de segurança dos dados. Sem ela, esta "
                 "ação não tem volta.")
        if not self._ask("Limpar e recomeçar do zero", first, "CONTINUAR"):
            return
        if not self._ask("Confirmação final",
                         "Tem certeza? Esta ação é irreversível sem a cópia de segurança.",
                         "SIM, APAGAR TUDO"):
            return
        try:
            result = self._fresh_start.execute()
        except FreshStartError as error:
            QMessageBox.warning(self, "Recomeçar do zero", str(error))
            self.refresh()
            return
        self.refresh()
        self.fresh_start_done.emit(result)
        QMessageBox.information(
            self, "Recomeço concluído",
            f"Tudo limpo. Cópia de segurança em:\n{result.backup_path}")

    def _clear_all(self) -> None:
        if self._fresh_start is not None:
            self._fresh_start_flow()
            return
        if not self._repository.list_all():
            return
        answer = QMessageBox.warning(
            self,
            "Limpar memória de vínculos",
            "Isso removerá todos os vínculos aprendidos pelo sistema. Os arquivos das artes não serão excluídos.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._repository.clear()
        except LinkMemoryStorageError as error:
            QMessageBox.warning(self, "Memória de vínculos", str(error))
        self.refresh()

    def show_quantity_review(self) -> None:
        dialog = QuantityReviewDialog(self._repository.list_all(), self)
        dialog.exec()


class QuantityReviewDialog(QDialog):
    """Read-only report: it never writes to the memory."""
    HEADERS = ("SKU", "VARIAÇÃO", "ARQUIVO DA ESTAMPA", "QTD. SALVA")

    def __init__(self, memories, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Revisão de quantidades por produto")
        self.resize(900, 640)
        report = review_memories(memories)
        layout = QVBoxLayout(self)
        note = QLabel("Somente leitura. Nada é alterado aqui; corrija pela tela de vínculo.")
        note.setObjectName("muted")
        layout.addWidget(note)
        self.tables = (
            self._section(layout, "Mesma estampa com quantidades diferentes entre variações do mesmo anúncio",
                          report.inconsistent),
            self._section(layout, f"SKU com cara de kit e quantidade 1, ou quantidade ≥ {HIGH_QUANTITY}",
                          report.suspicious),
        )
        close = QPushButton("FECHAR")
        close.clicked.connect(self.accept)
        layout.addWidget(close)

    def _section(self, layout, title: str, rows) -> QTableWidget:
        label = QLabel(f"{title} ({len(rows)})")
        label.setObjectName("panelTitle")
        layout.addWidget(label)
        table = QTableWidget(len(rows), len(self.HEADERS))
        table.setHorizontalHeaderLabels(self.HEADERS)
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for row, value in enumerate(rows):
            for column, text in enumerate((value.sku, value.variation, value.file_name,
                                           str(value.copies_per_product))):
                cell = QTableWidgetItem(text)
                cell.setToolTip(value.file_reference if column == 2 else text)
                table.setItem(row, column, cell)
        layout.addWidget(table, 1)
        return table
