from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from PyQt6.QtCore import (
    QAbstractItemModel, Qt, QModelIndex, QThreadPool, pyqtSignal, QPoint, QSize
)
from PyQt6.QtWidgets import QTreeView, QMenu
from PyQt6.QtGui import QIcon, QImage, QPixmap, QPainter, QColor, QAction, QPen
from core.image_loader import IconImageTask, IconSource
from utils.game_regions import format_regions, get_regions_for_title
from utils.path_helper import PathHelper


class GameNode:
    """Nodo del árbol de juegos: representa un juego padre o un clon anidado bajo su padre."""
    __slots__ = ("game", "parent", "children")

    def __init__(self, game: Dict[str, Any], parent: Optional["GameNode"] = None):
        self.game = game
        self.parent = parent
        self.children: List["GameNode"] = []


class GameTableModel(QAbstractItemModel):
    """
    Modelo de árbol de juegos (Réplica del agrupamiento Padre/Clon de MAMEP/MAMEUI).
    Los juegos originales aparecen como nodos raíz y sus clones se anidan como hijos
    expandibles, en lugar de listarse todos en un único nivel plano.
    Columns: Description | Name | Year | Manufacturer | Region | Driver | ROM | Clone of
             | Plays | Last Played | Play Time
    """
    COLUMNS = [
        "Description", "Name", "Year", "Manufacturer", "Region", "Driver", "ROM", "Clone of",
        "Plays", "Last Played", "Play Time",
    ]
    CENTER_COLUMNS = {2, 6, 8, 10}  # Year, ROM, Plays y Play Time
    # Columnas de estadísticas: ocultas por defecto para no recargar la tabla.
    DEFAULT_HIDDEN_COLUMNS = (8, 9, 10)
    # Columnas desactivadas: el código se conserva, pero siempre ocultas y fuera del menú.
    DISABLED_COLUMNS = (8,)  # Plays

    def __init__(self, games: Optional[List[Dict[str, Any]]] = None):
        super().__init__()
        self._icon_cache: Dict[str, Optional[QIcon]] = {}
        self._icon_pending: set[str] = set()
        self._icon_generation = 0
        self._icon_tasks = set()
        self._icon_source: Optional[IconSource] = None
        self._nodes_by_rom: Dict[str, GameNode] = {}
        self._root_nodes: List[GameNode] = []
        self._sort_column = 0
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._hide_clones = False
        self._games: List[Dict[str, Any]] = []
        self.set_games(games or [])

    def _sort_key(self, game: Dict[str, Any], column: int):
        if column == 0:
            return (game.get("title") or "").lower()
        elif column == 1:
            return (game.get("rom_name") or "").lower()
        elif column == 2:
            return self._year_sort_value(game.get("year"))
        elif column == 3:
            return (game.get("manufacturer") or "").lower()
        elif column == 4:
            return self._region_display(game).casefold()
        elif column == 5:
            return (game.get("driver") or "").lower()
        elif column == 6:
            return 1 if game.get("has_rom") else 0
        elif column == 7:
            return (game.get("parent_rom") or ("1" if game.get("is_clone") else "")).lower()
        elif column == 8:
            return int(game.get("play_count") or 0)
        elif column == 9:
            return str(game.get("last_played") or "")
        elif column == 10:
            return int(game.get("play_time_seconds") or 0)
        return ""

    _VERIFY_LABELS = {"good": "Good", "bestavailable": "Best available", "bad": "Bad"}

    @classmethod
    def _rom_display(cls, game: Dict[str, Any]) -> str:
        if not game.get("has_rom"):
            return "No"
        return cls._VERIFY_LABELS.get(str(game.get("verify_status") or ""), "Yes")

    @staticmethod
    def _last_played_display(game: Dict[str, Any]) -> str:
        raw = str(game.get("last_played") or "")
        if not raw:
            return ""
        try:
            utc = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            return utc.astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return raw

    @staticmethod
    def format_play_time(seconds: int) -> str:
        seconds = int(seconds or 0)
        if seconds <= 0:
            return ""
        hours, rest = divmod(seconds, 3600)
        minutes = rest // 60
        if hours:
            return f"{hours}h {minutes:02d}m"
        if minutes:
            return f"{minutes}m"
        return f"{seconds}s"

    @staticmethod
    def _region_display(game: Dict[str, Any]) -> str:
        regions = game.get("_regions") or get_regions_for_title(game.get("title", ""))
        return format_regions(regions)

    @classmethod
    def _text_alignment(cls, column: int):
        if column in cls.CENTER_COLUMNS:
            return Qt.AlignmentFlag.AlignCenter
        return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

    def _year_sort_value(self, year: Optional[str]):
        year_str = str(year or "")
        digits = "".join(ch for ch in year_str if ch.isdigit())
        if digits:
            return (0, int(digits[:4]))
        return (1, year_str.lower())

    def _sort_nodes_recursive(self, nodes: List[GameNode]):
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        nodes.sort(key=lambda n: self._sort_key(n.game, self._sort_column), reverse=reverse)
        for n in nodes:
            self._sort_nodes_recursive(n.children)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder):
        self._sort_column = column
        self._sort_order = order

        self.layoutAboutToBeChanged.emit()

        old_persistent = self.persistentIndexList()
        old_nodes = [idx.internalPointer() for idx in old_persistent]

        self._sort_nodes_recursive(self._root_nodes)

        new_persistent = []
        for idx, node in zip(old_persistent, old_nodes):
            siblings = node.parent.children if node.parent else self._root_nodes
            row = siblings.index(node)
            new_persistent.append(self.createIndex(row, idx.column(), node))
        self.changePersistentIndexList(old_persistent, new_persistent)

        self.layoutChanged.emit()
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.COLUMNS) - 1)

    def _build_tree(self, games: List[Dict[str, Any]]):
        nodes_by_rom: Dict[str, GameNode] = {
            g.get("rom_name", ""): GameNode(g) for g in games
        }

        roots: List[GameNode] = []
        hidden_roms: List[str] = []
        for g in games:
            node = nodes_by_rom[g.get("rom_name", "")]
            parent_rom = g.get("parent_rom") or ""
            parent_node = nodes_by_rom.get(parent_rom) if g.get("is_clone") else None

            if parent_node:
                if self._hide_clones:
                    # Solo se ocultan clones cuya versión original está en la lista;
                    # un clon sin padre visible sigue apareciendo como raíz.
                    hidden_roms.append(g.get("rom_name", ""))
                    continue
                node.parent = parent_node
                parent_node.children.append(node)
            else:
                roots.append(node)

        for rom_name in hidden_roms:
            nodes_by_rom.pop(rom_name, None)
        self._nodes_by_rom = nodes_by_rom
        self._root_nodes = roots
        self._sort_nodes_recursive(self._root_nodes)

    def set_games(self, games: List[Dict[str, Any]]):
        self.beginResetModel()
        self._games = games
        self._build_tree(games)
        self.endResetModel()

    @property
    def hide_clones(self) -> bool:
        return self._hide_clones

    def set_hide_clones(self, hide: bool) -> None:
        if hide != self._hide_clones:
            self._hide_clones = hide
            self.set_games(self._games)

    def refresh_game(self, rom_name: str) -> None:
        """Repinta la fila de un juego cuyos datos cambiaron en memoria."""
        node = self._nodes_by_rom.get(rom_name)
        if node is None:
            return
        siblings = node.parent.children if node.parent else self._root_nodes
        row = siblings.index(node)
        self.dataChanged.emit(
            self.createIndex(row, 0, node),
            self.createIndex(row, len(self.COLUMNS) - 1, node),
        )

    def game_count(self) -> int:
        """Juegos visibles en el modelo (raíces + clones anidados)."""
        return len(self._nodes_by_rom)

    def clear_icon_cache(self):
        """Invalida los iconos cuando cambia la disponibilidad o estado de las ROMs."""
        self._icon_generation += 1
        self._icon_cache.clear()
        self._icon_pending.clear()

    def get_game(self, index: QModelIndex) -> Optional[Dict[str, Any]]:
        if index.isValid():
            return index.internalPointer().game
        return None

    # --- API de jerarquía QAbstractItemModel ---
    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()

        parent_node = parent.internalPointer() if parent.isValid() else None
        children = parent_node.children if parent_node else self._root_nodes
        if 0 <= row < len(children):
            return self.createIndex(row, column, children[row])
        return QModelIndex()

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()

        node: GameNode = index.internalPointer()
        parent_node = node.parent
        if parent_node is None:
            return QModelIndex()

        grandparent = parent_node.parent
        siblings = grandparent.children if grandparent else self._root_nodes
        row = siblings.index(parent_node)
        return self.createIndex(row, 0, parent_node)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        parent_node = parent.internalPointer() if parent.isValid() else None
        children = parent_node.children if parent_node else self._root_nodes
        return len(children)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self.COLUMNS)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None

        game: Dict[str, Any] = index.internalPointer().game
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return game.get("title", "")
            elif col == 1:
                return game.get("rom_name", "")
            elif col == 2:
                return game.get("year", "")
            elif col == 3:
                return game.get("manufacturer", "")
            elif col == 4:
                return self._region_display(game)
            elif col == 5:
                return game.get("driver", "neogeo/neogeo.cpp")
            elif col == 6:
                return self._rom_display(game)
            elif col == 7:
                return game.get("parent_rom", "") or ("Yes" if game.get("is_clone") else "")
            elif col == 8:
                plays = int(game.get("play_count") or 0)
                return str(plays) if plays else ""
            elif col == 9:
                return self._last_played_display(game)
            elif col == 10:
                return self.format_play_time(game.get("play_time_seconds") or 0)

        elif role == Qt.ItemDataRole.DecorationRole and col == 0:
            rom_name = game.get("rom_name", "")
            parent_rom = game.get("parent_rom", "") if game.get("is_clone") else ""
            return self._get_game_icon(rom_name, parent_rom, bool(game.get("has_rom")), game.get("driver_status", "good"))

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return self._text_alignment(col)

        elif role == Qt.ItemDataRole.ForegroundRole:
            if col == 6:  # Columna ROM (Good/Best available/Bad/Yes/No)
                if not game.get("has_rom"):
                    return QColor("#ef4444")
                return QColor(self._VERIFY_COLORS.get(str(game.get("verify_status") or ""), "#10b981"))
            if col == 0 and game.get("has_rom") and game.get("driver_status") == "preliminary":
                return QColor("#ef4444")  # Driver preliminary/no jugable (misma convención de color que MAMEP)

        return None

    _VERIFY_COLORS = {"good": "#10b981", "bestavailable": "#f59e0b", "bad": "#f97316"}

    # Colores de estado de emulación (misma convención que MAMEP/MAMEUI, tomada del atributo status de -listxml)
    _STATUS_COLORS = {
        "good": "#10b981",         # Verde: funciona correctamente
        "imperfect": "#f59e0b",    # Amarillo/naranja: emulación imperfecta pero jugable
        "preliminary": "#ef4444",  # Rojo: preliminar / no jugable
    }

    # Dimensiones del ícono compuesto: [cuadro de color][ícono del rom o espacio en blanco]
    _SQUARE_WIDTH = 14
    _ICON_SIZE = 24
    _ICON_SPACING = 4
    _COMPOSITE_WIDTH = _SQUARE_WIDTH + _ICON_SPACING + _ICON_SIZE

    def _get_game_icon(self, rom_name: str, parent_rom: str = "", has_rom: bool = False, driver_status: str = "good") -> Optional[QIcon]:
        if rom_name in self._icon_cache:
            return self._icon_cache[rom_name]

        # data() nunca espera a disco: primero se devuelve el estado sin arte y
        # el icono real llega mediante dataChanged cuando el worker termina.
        placeholder = self._build_composite_icon(has_rom, driver_status, None)
        self._icon_cache[rom_name] = placeholder
        if rom_name and rom_name not in self._icon_pending:
            self._icon_pending.add(rom_name)
            if self._icon_source is None:
                mame_exe = PathHelper.get_mame_executable()
                root_dir = mame_exe.parent if mame_exe else PathHelper.get_base_dir()
                self._icon_source = IconSource(
                    PathHelper.get_dir("icons"),
                    root_dir / "icons.zip",
                    self._ICON_SIZE,
                )

            task = IconImageTask(
                self._icon_source,
                rom_name,
                parent_rom,
                has_rom,
                driver_status,
                self._icon_generation,
            )
            task.signals.finished.connect(self._on_icon_loaded)
            self._icon_tasks.add(task)
            QThreadPool.globalInstance().start(task)
        return placeholder

    def _on_icon_loaded(self, result: Dict[str, Any]):
        self._icon_tasks.discard(result["task"])
        if result["generation"] != self._icon_generation:
            return

        rom_name = result["rom_name"]
        self._icon_pending.discard(rom_name)
        image = result["image"]
        if image is None:
            # El placeholder cacheado actúa también como caché negativa.
            return

        node = self._nodes_by_rom.get(rom_name)
        if node:
            has_rom = bool(node.game.get("has_rom"))
            driver_status = node.game.get("driver_status", "good")
        else:
            has_rom = result["has_rom"]
            driver_status = result["driver_status"]
        self._icon_cache[rom_name] = self._build_composite_icon(
            has_rom,
            driver_status,
            image,
        )

        if node:
            siblings = node.parent.children if node.parent else self._root_nodes
            index = self.createIndex(siblings.index(node), 0, node)
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])

    def _build_composite_icon(self, has_rom: bool, driver_status: str, real_image: Optional[QImage]) -> QIcon:
        """Compone [cuadro de estado][ícono propio del rom] en el hilo gráfico."""
        color = QColor(self._STATUS_COLORS.get(driver_status, "#10b981")) if has_rom else QColor("#6b7280")

        canvas = QPixmap(self._COMPOSITE_WIDTH, self._ICON_SIZE)
        canvas.fill(Qt.GlobalColor.transparent)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(color)
        painter.setPen(QColor("#1f2937"))
        painter.drawRoundedRect(0, 2, self._SQUARE_WIDTH, self._ICON_SIZE - 4, 2, 2)

        if real_image and not real_image.isNull():
            real_pixmap = QPixmap.fromImage(real_image)
            x = self._SQUARE_WIDTH + self._ICON_SPACING + (self._ICON_SIZE - real_pixmap.width()) // 2
            y = (self._ICON_SIZE - real_pixmap.height()) // 2
            painter.drawPixmap(x, y, real_pixmap)

        painter.end()
        return QIcon(canvas)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            name = self.COLUMNS[section]
            if section == self._sort_column:
                arrow = "▲" if self._sort_order == Qt.SortOrder.AscendingOrder else "▼"
                return f"{name} {arrow}"
            return name
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._text_alignment(section)
        return None


class GameTableView(QTreeView):
    """
    Vista de árbol con fondo MAME y Menú de Clic Derecho (Réplica exactas de Legacy/Click Derecho Menu.png).
    Agrupa los clones bajo su juego padre, igual que MAMEP/MAMEUI.
    """
    play_requested = pyqtSignal(str)
    record_requested = pyqtSignal(str)
    favorite_toggled = pyqtSignal(str, bool)
    audit_requested = pyqtSignal(str)
    properties_requested = pyqtSignal(str)
    add_to_folder_requested = pyqtSignal(str, str)  # (rom_name, folder_name)
    new_folder_requested = pyqtSignal(str)  # (rom_name) -> main_window pide el nombre y crea la carpeta
    video_settings_requested = pyqtSignal(str)
    columns_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bg_pixmap: Optional[QPixmap] = None
        self.custom_folders_provider = None  # Callable[[], List[str]] inyectado por MainWindow
        self._load_bg_pixmap()
        self._expanded_roms: set[str] = set()
        self._hidden_widths: Dict[int, int] = {}

        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(GameTableModel._COMPOSITE_WIDTH, GameTableModel._ICON_SIZE))
        self.setItemsExpandable(True)
        self.setExpandsOnDoubleClick(False)  # el doble clic lanza el juego, no expande/contrae
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(True)
        self.header().setSortIndicatorShown(False)  # usamos flecha de texto propia en el título de columna
        self.header().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header().customContextMenuRequested.connect(self._show_header_menu)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)

        # Mantener solo las ramas expandidas por el usuario, sin recorrer y
        # expandir miles de clones cada vez que se reconstruye el modelo.
        self.expanded.connect(self._on_node_expanded)
        self.collapsed.connect(self._on_node_collapsed)

        # Menú contextual de Clic Derecho
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            index = self.currentIndex()
            game = self.model().get_game(index) if self.model() and index.isValid() else None
            if game:
                self.play_requested.emit(game.get("rom_name", ""))
                return
        super().keyPressEvent(event)

    def setModel(self, model):
        super().setModel(model)
        model.modelReset.connect(self._restore_expanded)

    @property
    def expanded_roms(self) -> List[str]:
        return sorted(self._expanded_roms)

    def set_expanded_roms(self, rom_names) -> None:
        self._expanded_roms = {name for name in rom_names if name}
        self._restore_expanded()

    def _on_node_expanded(self, index: QModelIndex):
        game = self.model().get_game(index) if self.model() else None
        if game:
            self._expanded_roms.add(game.get("rom_name", ""))

    def _on_node_collapsed(self, index: QModelIndex):
        game = self.model().get_game(index) if self.model() else None
        if game:
            self._expanded_roms.discard(game.get("rom_name", ""))

    def _restore_expanded(self):
        """Restaura por nombre de ROM las ramas abiertas antes de un filtro."""
        if not self._expanded_roms:
            return

        model: GameTableModel = self.model()

        def restore(nodes: List[GameNode], parent: QModelIndex = QModelIndex()):
            for row, node in enumerate(nodes):
                index = model.index(row, 0, parent)
                rom_name = node.game.get("rom_name", "")
                if node.children and rom_name in self._expanded_roms:
                    self.expand(index)
                if node.children:
                    restore(node.children, index)

        restore(model._root_nodes)

    def _load_bg_pixmap(self):
        bg_dir = PathHelper.get_dir("bkground")
        bg_path = bg_dir / "MAME.jpg"
        if not bg_path.exists():
            bg_path = bg_dir / "MAME.png"

        if bg_path.exists():
            self.bg_pixmap = QPixmap(str(bg_path))

    def paintEvent(self, event):
        if self.bg_pixmap and not self.bg_pixmap.isNull():
            painter = QPainter(self.viewport())
            painter.setOpacity(0.15)
            painter.drawPixmap(
                (self.viewport().width() - self.bg_pixmap.width()) // 2,
                (self.viewport().height() - self.bg_pixmap.height()) // 2,
                self.bg_pixmap
            )
            painter.end()
        super().paintEvent(event)
        self._paint_column_guides()

    @property
    def hidden_columns(self) -> List[int]:
        return [c for c in range(self.model().columnCount()) if self.isColumnHidden(c)]

    def column_widths(self) -> List[int]:
        """Anchuras reales; las columnas ocultas conservan la última anchura visible."""
        return [
            self._hidden_widths.get(c, self.columnWidth(c)) if self.isColumnHidden(c) else self.columnWidth(c)
            for c in range(self.model().columnCount())
        ]

    def set_column_hidden(self, column: int, hidden: bool) -> None:
        if column == 0 or column >= self.model().columnCount():
            return  # Description siempre visible
        if not hidden and column in getattr(self.model(), "DISABLED_COLUMNS", ()):
            return
        if hidden and not self.isColumnHidden(column):
            self._hidden_widths[column] = self.columnWidth(column)
            self.setColumnHidden(column, True)
        elif not hidden and self.isColumnHidden(column):
            self.setColumnHidden(column, False)
            width = self._hidden_widths.pop(column, 0)
            if width >= 45:
                self.setColumnWidth(column, width)
        self.viewport().update()

    def set_hidden_columns(self, columns) -> None:
        for column in columns:
            self.set_column_hidden(column, True)

    def _show_header_menu(self, pos: QPoint):
        model = self.model()
        if not model:
            return
        menu = QMenu(self)
        for column in range(1, model.columnCount()):
            if column in getattr(model, "DISABLED_COLUMNS", ()):
                continue
            action = QAction(model.COLUMNS[column], menu)
            action.setCheckable(True)
            action.setChecked(not self.isColumnHidden(column))
            action.toggled.connect(
                lambda checked, col=column: (
                    self.set_column_hidden(col, not checked),
                    self.columns_changed.emit(),
                )
            )
            menu.addAction(action)
        menu.exec(self.header().mapToGlobal(pos))

    def _paint_column_guides(self):
        """Dibuja separadores sutiles usando la geometría real del header."""
        model = self.model()
        if not model:
            return
        painter = QPainter(self.viewport())
        pen = QPen(QColor(45, 50, 72, 110))
        pen.setStyle(Qt.PenStyle.DotLine)
        pen.setWidth(1)
        painter.setPen(pen)
        header = self.header()
        for column in range(model.columnCount() - 1):
            if header.isSectionHidden(column):
                continue
            x = header.sectionViewportPosition(column) + self.columnWidth(column)
            if 0 < x < self.viewport().width():
                painter.drawLine(x, 0, x, self.viewport().height())
        painter.end()

    def _show_context_menu(self, pos: QPoint):
        index = self.indexAt(pos)
        if not index.isValid():
            return

        model: GameTableModel = self.model()
        game = model.get_game(index)
        if not game:
            return

        rom_name = game.get("rom_name", "")
        title = game.get("title", "")
        is_fav = bool(game.get("is_favorite", False))
        driver = game.get("driver", "neogeo/neogeo.cpp")

        menu = QMenu(self)

        # 1. Play <rom_name>
        game_icon = model._get_game_icon(
            rom_name,
            game.get("parent_rom", "") if game.get("is_clone") else "",
            bool(game.get("has_rom")),
            game.get("driver_status", "good"),
        )
        play_act = QAction(game_icon if game_icon else QIcon(), f"Play {rom_name}", menu)
        play_act.triggered.connect(lambda: self.play_requested.emit(rom_name))
        menu.addAction(play_act)

        # 2. Record Input...
        record_act = QAction("Record Input...", menu)
        record_act.triggered.connect(lambda: self.record_requested.emit(rom_name))
        menu.addAction(record_act)

        # 3. Clean Up >
        cleanup_menu = menu.addMenu("Clean Up")
        clean_nvram = QAction("Clean NVRAM", menu)
        clean_cfg = QAction("Clean Configuration", menu)
        clean_sta = QAction("Clean Savestate", menu)
        cleanup_menu.addAction(clean_nvram)
        cleanup_menu.addAction(clean_cfg)
        cleanup_menu.addAction(clean_sta)

        menu.addSeparator()

        # 4. Add to Custom Folder >
        custom_folder_menu = menu.addMenu("Add to Custom Folder")
        folder_names = self.custom_folders_provider() if self.custom_folders_provider else []
        for folder_name in folder_names:
            add_folder_act = QAction(folder_name, menu)
            add_folder_act.triggered.connect(
                lambda checked=False, fn=folder_name: self.add_to_folder_requested.emit(rom_name, fn)
            )
            custom_folder_menu.addAction(add_folder_act)
        if folder_names:
            custom_folder_menu.addSeparator()
        new_folder_act = QAction("New folder...", menu)
        new_folder_act.triggered.connect(lambda: self.new_folder_requested.emit(rom_name))
        custom_folder_menu.addAction(new_folder_act)

        # 5. Remove From "Favorites" / Add to "Favorites"
        fav_label = 'Remove From "Favorites"' if is_fav else 'Add to "Favorites"'
        fav_act = QAction(fav_label, menu)
        fav_act.triggered.connect(lambda: self.favorite_toggled.emit(rom_name, not is_fav))
        menu.addAction(fav_act)

        menu.addSeparator()

        # 6. Audit
        audit_act = QAction("Audit", menu)
        audit_act.triggered.connect(lambda: self.audit_requested.emit(rom_name))
        menu.addAction(audit_act)

        # 7. Memcard: [Empty slot] >
        memcard_menu = menu.addMenu("Memcard: [Empty slot]")
        memcard_menu.addAction(QAction("Insert Memory Card...", menu))

        menu.addSeparator()

        # 7b. Settings for <rom_name>...
        video_settings_act = QAction(f"Settings for {rom_name}...", menu)
        video_settings_act.triggered.connect(lambda: self.video_settings_requested.emit(rom_name))
        menu.addAction(video_settings_act)

        menu.addSeparator()

        # 8. Properties for <driver>
        driver_act = QAction(f"Properties for {driver}", menu)
        driver_act.triggered.connect(lambda: self.properties_requested.emit(rom_name))
        menu.addAction(driver_act)

        # 9. Properties
        prop_act = QAction("Properties", menu)
        prop_act.triggered.connect(lambda: self.properties_requested.emit(rom_name))
        menu.addAction(prop_act)

        menu.exec(self.viewport().mapToGlobal(pos))

