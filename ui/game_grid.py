from collections import OrderedDict
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QAbstractListModel, QModelIndex, QSize, Qt, QThreadPool, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QListView, QMenu

from core.image_loader import MediaImageTask
from utils.path_helper import PathHelper

THUMB_SIZE = QSize(176, 132)
CACHE_LIMIT = 800


class GameGridModel(QAbstractListModel):
    """Lista plana de juegos con miniaturas de la carpeta snap/ cargadas en segundo plano."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._games: List[Dict[str, Any]] = []
        self._thumbs: "OrderedDict[str, QPixmap]" = OrderedDict()
        self._missing: set[str] = set()
        self._pending: set[str] = set()
        self._generation = 0
        self._tasks: set = set()
        self._placeholder = self._make_placeholder()

    @staticmethod
    def _make_placeholder() -> QPixmap:
        pixmap = QPixmap(THUMB_SIZE)
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        painter.setPen(QColor(128, 128, 128, 90))
        painter.drawRoundedRect(pixmap.rect().adjusted(1, 1, -2, -2), 6, 6)
        painter.end()
        return pixmap

    def set_games(self, games: List[Dict[str, Any]]) -> None:
        self.beginResetModel()
        self._games = list(games)
        self.endResetModel()

    def reset_thumbnails(self) -> None:
        """Descarta miniaturas tras cambiar la carpeta de medios o tras un escaneo."""
        self._generation += 1
        self._thumbs.clear()
        self._missing.clear()
        self._pending.clear()
        if self._games:
            self.dataChanged.emit(self.index(0), self.index(len(self._games) - 1),
                                  [Qt.ItemDataRole.DecorationRole])

    def get_game(self, index: QModelIndex) -> Optional[Dict[str, Any]]:
        if index.isValid() and 0 <= index.row() < len(self._games):
            return self._games[index.row()]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._games)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        game = self.get_game(index)
        if game is None:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return game.get("title", "")
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{game.get('title', '')}\n{game.get('rom_name', '')} · {game.get('year', '')} · {game.get('manufacturer', '')}"
        if role == Qt.ItemDataRole.DecorationRole:
            return QIcon(self._thumbnail_for(game.get("rom_name", "")))
        if role == Qt.ItemDataRole.ForegroundRole and not game.get("has_rom"):
            return QColor(150, 150, 150)
        if role == Qt.ItemDataRole.UserRole:
            return game.get("rom_name", "")
        return None

    def _thumbnail_for(self, rom_name: str) -> QPixmap:
        cached = self._thumbs.get(rom_name)
        if cached is not None:
            self._thumbs.move_to_end(rom_name)
            return cached
        if rom_name and rom_name not in self._missing and rom_name not in self._pending:
            self._pending.add(rom_name)
            task = MediaImageTask(PathHelper.get_dir("snap"), rom_name, THUMB_SIZE, self._generation, 0)
            task.signals.finished.connect(self._on_thumbnail_loaded)
            self._tasks.add(task)
            QThreadPool.globalInstance().start(task)
        return self._placeholder

    def _on_thumbnail_loaded(self, result: Dict[str, Any]) -> None:
        self._tasks.discard(result.get("task"))
        if result.get("request_id") != self._generation:
            return
        rom_name = result["rom_name"]
        self._pending.discard(rom_name)
        image: Optional[QImage] = result.get("image")
        if image is None or image.isNull():
            self._missing.add(rom_name)
            return
        self._thumbs[rom_name] = QPixmap.fromImage(image)
        while len(self._thumbs) > CACHE_LIMIT:
            self._thumbs.popitem(last=False)
        for row, game in enumerate(self._games):
            if game.get("rom_name") == rom_name:
                index = self.index(row)
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])


class GameGridView(QListView):
    """Vista en cuadrícula con las capturas de pantalla de los juegos."""
    game_selected = pyqtSignal(str)
    play_requested = pyqtSignal(str)
    favorite_toggled = pyqtSignal(str, bool)
    properties_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setWordWrap(True)
        self.setSpacing(8)
        self.setIconSize(THUMB_SIZE)
        self.setGridSize(QSize(THUMB_SIZE.width() + 24, THUMB_SIZE.height() + 48))
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self.doubleClicked.connect(self._on_double_clicked)

    def setModel(self, model):
        super().setModel(model)
        self.selectionModel().currentChanged.connect(self._on_current_changed)

    def _rom_at(self, index: QModelIndex) -> str:
        game = self.model().get_game(index) if index.isValid() else None
        return game.get("rom_name", "") if game else ""

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        rom = self._rom_at(current)
        if rom:
            self.game_selected.emit(rom)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        rom = self._rom_at(index)
        if rom:
            self.play_requested.emit(rom)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            rom = self._rom_at(self.currentIndex())
            if rom:
                self.play_requested.emit(rom)
                return
        super().keyPressEvent(event)

    def select_rom(self, rom_name: str) -> None:
        model = self.model()
        if not model or not rom_name:
            return
        for row in range(model.rowCount()):
            index = model.index(row)
            if self._rom_at(index) == rom_name:
                self.setCurrentIndex(index)
                self.scrollTo(index, QListView.ScrollHint.PositionAtCenter)
                return

    def _show_context_menu(self, pos) -> None:
        index = self.indexAt(pos)
        game = self.model().get_game(index) if index.isValid() else None
        if not game:
            return
        rom = game.get("rom_name", "")
        menu = QMenu(self)
        play_act = QAction(f"Play {rom}", menu)
        play_act.triggered.connect(lambda: self.play_requested.emit(rom))
        menu.addAction(play_act)
        menu.addSeparator()
        is_fav = bool(game.get("is_favorite"))
        fav_act = QAction("Remove from Favorites" if is_fav else "Add to Favorites", menu)
        fav_act.triggered.connect(lambda: self.favorite_toggled.emit(rom, not is_fav))
        menu.addAction(fav_act)
        menu.addSeparator()
        prop_act = QAction("Properties", menu)
        prop_act.triggered.connect(lambda: self.properties_requested.emit(rom))
        menu.addAction(prop_act)
        menu.exec(self.viewport().mapToGlobal(pos))
