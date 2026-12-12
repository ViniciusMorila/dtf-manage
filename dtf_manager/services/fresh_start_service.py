""""Recomeço do zero": forgets every old order so a spreadsheet already imported in the past is
treated as NEW (no art, no "already imported" notice) until it is finalized again.

What is erased (all in ONE database transaction; the history file is rewritten inside it and put
back from the backup if the commit fails):
  product_link_memory (+ product_link_arts by cascade), active_operation, processed_orders,
  stock_finalized_orders, stock_imports, the stock "import state" keys, the unfinalized futuro
  (shirts and arts, with a movement logged for each) and production_batch_history.json.

What is NEVER touched: stock levels and movements, the art files record (stock_art_files and
levels), colors, sizes, aliases, SKU colors, settings, licence, export_history.json (only a cost
summary per export, it holds no order number) and the original art images."""
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import shutil
import sqlite3

from dtf_manager.models.stock import MOVEMENT_IMPORT
from dtf_manager.services.sqlite_database import DTFDatabase

NOTE = "Recomeço do zero"
BACKUP_PREFIX = "backup-recomeco-"
HISTORY_FILE = "production_batch_history.json"
STATE_TEXT_KEYS = ("current_import_id", "signature", "import_note")


class FreshStartError(OSError):
    pass


@dataclass(frozen=True, slots=True)
class FreshStartPlan:
    memories: int = 0
    memory_arts: int = 0
    batches: int = 0
    history_orders: int = 0
    processed_orders: int = 0
    finalized_orders: int = 0
    imports: int = 0
    active_operations: int = 0
    active_orders: int = 0
    active_linked_items: int = 0
    shirt_future: int = 0
    art_future: int = 0

    @property
    def is_empty(self) -> bool:
        return not any((self.memories, self.batches, self.processed_orders, self.finalized_orders,
                        self.imports, self.active_operations, self.shirt_future, self.art_future))

    def lines(self) -> list[str]:
        """What the confirmation window lists (only what exists)."""
        rows = [
            (self.memories, "vínculo(s) na memória"),
            (self.batches, "lote(s) do histórico de produção"),
            (self.history_orders, "pedido(s) dentro desses lotes"),
            (self.processed_orders, "pedido(s) processado(s) (proteção contra repetição)"),
            (self.finalized_orders, "pedido(s) finalizado(s) no estoque"),
            (self.imports, "planilha(s) importada(s) registrada(s)"),
            (self.active_operations, "operação ativa"),
            (self.shirt_future, "camiseta(s) no futuro (a separar)"),
            (self.art_future, "estampa(s) no futuro (a separar)"),
        ]
        return [f"{count} {label}" for count, label in rows if count]


@dataclass(frozen=True, slots=True)
class FreshStartResult:
    backup_path: Path
    plan: FreshStartPlan


class FreshStartService:
    def __init__(self, database: DTFDatabase, history_repository, link_memory_repository=None,
                 stock_service=None, art_service=None, now=datetime.now):
        self.database = database
        self.history = history_repository
        self.link_memory = link_memory_repository
        self.stock = stock_service
        self.arts = art_service
        self._now = now

    # ---- what would be erased -----------------------------------------------------------
    def plan(self) -> FreshStartPlan:
        try:
            with self.database.transaction() as db:
                def count(sql):
                    return db.execute(sql).fetchone()[0]
                active_orders = active_linked = 0
                row = db.execute("SELECT payload_json FROM active_operation").fetchone()
                if row is not None:
                    try:
                        metadata = json.loads(row[0]).get("metadata", {})
                        active_orders = int(metadata.get("order_count", 0))
                        active_linked = int(metadata.get("linked_count", 0))
                    except (ValueError, TypeError, AttributeError):
                        pass
                batches = self.history.list_all()
                return FreshStartPlan(
                    memories=count("SELECT COUNT(*) FROM product_link_memory"),
                    memory_arts=count("SELECT COUNT(*) FROM product_link_arts"),
                    batches=len(batches),
                    history_orders=sum(len(batch.orders) for batch in batches),
                    processed_orders=count("SELECT COUNT(*) FROM processed_orders"),
                    finalized_orders=count("SELECT COUNT(*) FROM stock_finalized_orders"),
                    imports=count("SELECT COUNT(*) FROM stock_imports"),
                    active_operations=count("SELECT COUNT(*) FROM active_operation"),
                    active_orders=active_orders,
                    active_linked_items=active_linked,
                    shirt_future=count("SELECT COALESCE(SUM(quantity),0) FROM stock_future"),
                    art_future=count("SELECT COALESCE(SUM(quantity),0) FROM stock_art_future"),
                )
        except sqlite3.Error as error:
            raise FreshStartError("Não foi possível ler os dados para o recomeço.") from error

    # ---- backup -----------------------------------------------------------------------------
    def backup(self) -> Path:
        """Copies the database (consistent copy) and every JSON of the data folder into a NEW
        folder named with the date and time. Raises before anything is erased if it cannot."""
        folder = self.database.path.parent
        stamp = self._now().strftime("%Y%m%d-%H%M%S")
        target = folder / f"{BACKUP_PREFIX}{stamp}"
        counter = 1
        while target.exists():
            target = folder / f"{BACKUP_PREFIX}{stamp}-{counter}"
            counter += 1
        try:
            target.mkdir(parents=True)
            source = sqlite3.connect(self.database.path, timeout=10)
            destination = sqlite3.connect(target / self.database.path.name)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            files = {path for path in folder.glob("*.json") if path.is_file()}
            history_file = Path(self.history.storage_path)
            if history_file.is_file():
                files.add(history_file)
            for path in files:
                shutil.copy2(path, target / path.name)
            check = sqlite3.connect(target / self.database.path.name)
            try:
                if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise FreshStartError("A cópia de segurança do banco não passou na verificação.")
            finally:
                check.close()
        except FreshStartError:
            raise
        except (OSError, sqlite3.Error) as error:
            raise FreshStartError(
                "Não foi possível criar a cópia de segurança. Nada foi apagado.") from error
        return target

    # ---- the clean start ------------------------------------------------------------------------
    def execute(self) -> FreshStartResult:
        plan = self.plan()
        backup = self.backup()
        history_cleared = False
        try:
            with self.database.transaction() as db:
                self._zero_future(db)
                db.execute("DELETE FROM product_link_arts")
                db.execute("DELETE FROM product_link_memory")
                db.execute("DELETE FROM active_operation")
                db.execute("DELETE FROM processed_orders")
                db.execute("DELETE FROM stock_finalized_orders")
                db.execute("DELETE FROM stock_imports")
                if self.stock is not None:
                    repo = self.stock.repository
                    for key in STATE_TEXT_KEYS:
                        repo.set_state(key, "", db=db)
                    repo.set_state("counted_orders", "[]", db=db)
                self.history.clear()                 # last step: a failure above leaves the file alone
                history_cleared = True
        except Exception as error:
            if history_cleared:
                self._restore_history(backup)
            raise FreshStartError(
                "O recomeço falhou e nada foi apagado. Seus dados continuam como estavam. "
                f"Cópia de segurança: {backup}") from error
        if self.link_memory is not None:
            try:
                self.link_memory.clear()             # only retires an old JSON memory, if any
            except OSError:
                pass
        return FreshStartResult(backup, plan)

    def _zero_future(self, db) -> None:
        """Same as cancelling the operation: the futuro of the loaded orders goes away (each
        movement is logged), the stock itself is untouched."""
        if self.stock is not None:
            repo = self.stock.repository
            names = self.stock._names(db)
            for (cid, sid), (quantity, _) in sorted(repo.future(db).items()):
                repo.add_movement(MOVEMENT_IMPORT, "futuro", names[0][cid], names[1][sid],
                                  quantity, 0, note=NOTE, db=db)
            repo.replace_future({}, db=db)
            repo.replace_pending([], db=db)
        if self.arts is not None:
            self.arts.cancel_future(db)

    def _restore_history(self, backup: Path) -> None:
        saved = backup / Path(self.history.storage_path).name
        try:
            if saved.is_file():
                shutil.copy2(saved, self.history.storage_path)
        except OSError:
            pass
        self.history.reload()
