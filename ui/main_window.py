from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLineEdit,
    QPushButton, QLabel, QHeaderView, QMessageBox, QToolBar, QMenu, QStatusBar,
    QInputDialog, QStackedWidget
)
from PyQt6.QtCore import QEventLoop, QThread, QThreadPool, Qt, QItemSelection, QTimer, QElapsedTimer, QProcess
from PyQt6.QtGui import QAction, QActionGroup, QIcon, QPixmap, QPainter, QPen, QColor
from typing import Optional

from database.db_manager import DatabaseManager
from core.mame_runner import MAMERunner
from core.rom_scanner import ROMScannerThread
from core.rom_verifier import RomVerifyThread
from core.favorites_sync import FavoritesSyncManager
from core import library
from core.game_loader import GameLoadTask
from core.search_query import parse_query, SYNTAX_HELP
from core.romset_importer import RomsetImportThread
from ui.library_actions import LibraryActionsMixin
from ui.game_table import GameTableModel, GameTableView
from ui.game_grid import GameGridModel, GameGridView
from ui.shortcuts_dialog import ShortcutsDialog
from ui.search_bar import SearchLineEdit
from ui.folder_dock import FolderListDock
from ui.media_dock import MediaDockWidget, InfoDockWidget
from ui.first_boot_dialog import FirstBootDialog
from ui.favorites_conflict_dialog import FavoritesConflictDialog
from ui.settings_dialog import MAMESettingsDialog
from ui.game_settings_dialog import GameSettingsDialog
from ui.loading_dialog import LoadingDialog
from ui.about_dialog import AboutDialog
from ui.styles import THEMES, DEFAULT_THEME_ID, apply_theme, is_valid_theme_id, current_colors
from utils.path_helper import PathHelper
from utils.config_manager import ConfigManager
from utils.version import MAMEXRD_VERSION
from utils.logger import get_logger
log = get_logger(__name__)

class MainWindow(LibraryActionsMixin, QMainWindow):
    """
    Ventana Principal MAMEXrd 100% Funcional (Réplica M+GUI / MAMEPGUI 1.8.2).
    Integra menú contextual de clic derecho, árbol de carpetas dinámico, tabla central,
    docks laterales de artes e historia, e invocación de MAME con registro de partidas.
    """
    SEARCH_DEBOUNCE_MS = 120
    SELECTION_DEBOUNCE_MS = 80
    DEFAULT_COLUMN_WIDTHS = (280, 95, 60, 135, 105, 150, 60, 105, 90, 60, 130, 80)
    MAME_VERSION_ARGS = ("-version",)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"MAMEXrd {MAMEXRD_VERSION}")
        self.resize(1280, 760)

        self.db_manager = DatabaseManager()
        self.favorites_sync = FavoritesSyncManager(self.db_manager)
        self.mame_runner = MAMERunner(self)
        self.selected_rom: str = ""
        self.all_games: list = []
        self._games_by_rom: dict = {}
        self._load_generation = 0
        self._games_loading = False
        self._load_task: Optional[GameLoadTask] = None
        self.current_filter_type = "all"
        self.current_filter_value = ""
        self.config_manager = ConfigManager()
        self.loading_dialog: Optional[LoadingDialog] = None
        self._pending_media_rom = ""
        self._pending_media_driver = ""
        self._sort_before_usage = None
        self._play_timer: Optional[QElapsedTimer] = None
        self._playing_rom = ""
        self._pre_launch_maximized = False
        self._pre_launch_geometry: Optional[bytes] = None
        self._audit_dialog_elapsed: Optional[QElapsedTimer] = None
        self.verify_thread: Optional[RomVerifyThread] = None
        self.scan_thread: Optional[ROMScannerThread] = None
        self.import_thread: Optional[RomsetImportThread] = None

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self._apply_search)

        self._selection_timer = QTimer(self)
        self._selection_timer.setSingleShot(True)
        self._selection_timer.setInterval(self.SELECTION_DEBOUNCE_MS)
        self._selection_timer.timeout.connect(self._update_selected_media)

        # Comprobar Primer Inicio si mame.exe no está configurado
        self._check_first_boot()

        self._init_menu_bar()
        self._init_toolbar()
        self._init_docks()
        self._init_central_table()
        self._init_statusbar()
        self._connect_signals()

        self._restore_window_state()
        self._sync_favorites()
        self._load_games()
        self._restore_last_category()
        self._detect_mame_version()

        # Importar una vez por instalación/cambio del core, no en cada arranque.
        if self._catalog_needs_import():
            self._on_import_full_romset()

    def _detect_mame_version(self):
        """Consulta `mame -version` sin bloquear la UI y lo muestra en el título."""
        mame_exe = PathHelper.get_mame_executable()
        if not mame_exe or not mame_exe.exists():
            return
        process = QProcess(self)
        self._version_process = process

        def on_finished(exit_code, _status):
            text = bytes(process.readAllStandardOutput()).decode("utf-8", "replace").strip()
            first_line = text.splitlines()[0].strip() if text else ""
            if exit_code == 0 and first_line:
                self.setWindowTitle(f"MAMEXrd {MAMEXRD_VERSION} - MAME {first_line}")
            process.deleteLater()

        process.finished.connect(on_finished)
        process.errorOccurred.connect(lambda _error: process.deleteLater())
        process.start(str(mame_exe), list(self.MAME_VERSION_ARGS))

    def _restore_window_state(self):
        """Restaura posición, tamaño y layout de docks guardados del último cierre."""
        geometry = self.config_manager.get_window_geometry()
        if geometry:
            self.restoreGeometry(geometry)

        state = self.config_manager.get_window_state()
        if state:
            self.restoreState(state)

    def _sync_favorites(self):
        result = self.favorites_sync.sync(self._resolve_favorites_conflict)
        self.folder_dock.reload_tree()
        messages = {
            "imported": "Favorites imported from Favorites.ini.",
            "exported": "Favorites.ini created from the current MAMEXrd list.",
            "merged": "Favorites from both sources were combined.",
            "invalid_discarded": "Invalid Favorites.ini changes were discarded.",
            "deferred": "Favorites conflict deferred; neither file was overwritten.",
        }
        if result in messages:
            self.statusbar.showMessage(messages[result], 5000)
        if result == "invalid_discarded":
            QMessageBox.warning(
                self,
                "Invalid Favorites.ini",
                "The invalid changes were discarded and the last valid MAMEXrd "
                "list was restored.\n\n"
                f"{self.favorites_sync.last_error}\n\n"
                "The defective file was preserved as folders/Favorites.invalid.ini.",
            )

    def _resolve_favorites_conflict(self, app_roms: set, file_roms: set) -> str:
        dialog = FavoritesConflictDialog(
            app_roms,
            file_roms,
            self.favorites_sync.favorites_path,
            self,
        )
        dialog.exec()
        return dialog.choice

    def _restore_last_category(self):
        """Reabre la app en la misma categoría del Folder List (ej. Favoritos) donde se cerró."""
        filter_type, filter_value = self.config_manager.get_last_category()
        if filter_type and filter_type != "all":
            self.folder_dock.select_category(filter_type, filter_value)

    def closeEvent(self, event):
        """Guarda posición, tamaño y layout de docks antes de cerrar la ventana."""
        self.config_manager.set_window_geometry(bytes(self.saveGeometry()))
        self.config_manager.set_window_state(bytes(self.saveState()))
        self.config_manager.set_expanded_roms(self.table_view.expanded_roms)
        self._save_column_layout()
        self._stop_verification()
        self._load_generation += 1  # descarta el resultado de una carga que siga en curso
        super().closeEvent(event)

    def _save_column_layout(self):
        self.config_manager.set_table_column_widths(self.table_view.column_widths())
        self.config_manager.set_hidden_columns(self.table_view.hidden_columns)

    def _check_first_boot(self):
        mame_exe = PathHelper.get_mame_executable()
        if not mame_exe or not mame_exe.exists():
            dialog = FirstBootDialog(self)
            if not dialog.exec():
                QMessageBox.warning(
                    self, "MAME Not Configured",
                    "No MAME executable was configured, so the game list will be empty.\n"
                    "You can set it later from Options > Configure MAME Executable..."
                )

    def _init_menu_bar(self):
        menubar = self.menuBar()

        # Menú File
        file_menu = menubar.addMenu("File")
        play_act = QAction("▶ Play Game", self)
        play_act.triggered.connect(self._on_launch_game)
        file_menu.addAction(play_act)
        file_menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.setShortcut("Ctrl+Q")
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        # Menú View
        view_menu = menubar.addMenu("View")
        toggle_folder_act = QAction("📁 Show / Hide Folders", self)
        toggle_folder_act.setShortcut("Ctrl+1")
        toggle_folder_act.triggered.connect(self._toggle_folder_dock)
        view_menu.addAction(toggle_folder_act)

        toggle_media_act = QAction("🖼 Show / Hide Media", self)
        toggle_media_act.setShortcut("Ctrl+2")
        toggle_media_act.triggered.connect(self._toggle_media_docks)
        view_menu.addAction(toggle_media_act)

        view_menu.addSeparator()
        self.hide_clones_act = QAction("Hide Clones", self)
        self.hide_clones_act.setCheckable(True)
        self.hide_clones_act.setShortcut("Ctrl+H")
        self.hide_clones_act.setChecked(self.config_manager.get_hide_clones())
        self.hide_clones_act.toggled.connect(self._on_hide_clones_toggled)
        view_menu.addAction(self.hide_clones_act)

        self.grid_view_act = QAction("Grid View (Snapshots)", self)
        self.grid_view_act.setCheckable(True)
        self.grid_view_act.setShortcut("Ctrl+G")
        self.grid_view_act.setChecked(self.config_manager.get_grid_view())
        self.grid_view_act.toggled.connect(self._on_grid_view_toggled)
        view_menu.addAction(self.grid_view_act)

        view_menu.addSeparator()
        focus_search_act = QAction("Search...", self)
        focus_search_act.setShortcut("Ctrl+F")
        focus_search_act.triggered.connect(self._focus_search)
        view_menu.addAction(focus_search_act)

        # Menú Options
        options_menu = menubar.addMenu("Options")
        audit_act = QAction("🔍 Scan ROMs", self)
        audit_act.setShortcut("F5")
        audit_act.triggered.connect(self._on_audit_roms)
        options_menu.addAction(audit_act)

        verify_act = QAction("✅ Verify ROMs with MAME", self)
        verify_act.setShortcut("F6")
        verify_act.triggered.connect(self._on_verify_roms)
        options_menu.addAction(verify_act)

        import_act = QAction("📀 Import Full Romset (-listxml)", self)
        import_act.triggered.connect(self._on_import_full_romset)
        options_menu.addAction(import_act)

        options_menu.addSeparator()
        mame_path_act = QAction("📂 Configure MAME Executable...", self)
        mame_path_act.triggered.connect(self._on_configure_mame_path)
        options_menu.addAction(mame_path_act)

        options_menu.addSeparator()
        core_settings_act = QAction("⚙ MAME Options (Core)", self)
        core_settings_act.triggered.connect(self._on_open_core_settings)
        options_menu.addAction(core_settings_act)

        options_menu.addSeparator()
        self._init_theme_menu(options_menu)
        # Menú Help
        help_menu = menubar.addMenu("Help")
        shortcuts_act = QAction("Keyboard Shortcuts && Search Syntax", self)
        shortcuts_act.setShortcut("F1")
        shortcuts_act.triggered.connect(self._on_show_shortcuts)
        help_menu.addAction(shortcuts_act)
        help_menu.addSeparator()
        about_act = QAction("About MAMEXrd", self)
        about_act.triggered.connect(self._on_about)
        help_menu.addAction(about_act)

    def _init_theme_menu(self, options_menu: QMenu):
        """Submenú Options > Theme: se despliega al pasar el mouse y marca el tema activo."""
        saved_theme = self.config_manager.get_theme()
        current_theme = saved_theme if is_valid_theme_id(saved_theme) else DEFAULT_THEME_ID

        theme_menu = options_menu.addMenu("🎨 Theme")
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        for theme_id, theme_name in THEMES:
            action = QAction(theme_name, self)
            action.setCheckable(True)
            action.setChecked(theme_id == current_theme)
            action.triggered.connect(lambda _checked=False, tid=theme_id: self._on_theme_selected(tid))
            self.theme_action_group.addAction(action)
            theme_menu.addAction(action)

    def _on_theme_selected(self, theme_id: str):
        apply_theme(QApplication.instance(), theme_id)
        self.config_manager.set_theme(theme_id)
        self._search_clear_action.setIcon(self._build_clear_icon())

    def _init_toolbar(self):
        toolbar = QToolBar("Main Toolbar")
        toolbar.setObjectName("MainToolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        self.play_btn = QPushButton("▶ PLAY")
        self.play_btn.setObjectName("launchBtn")
        self.play_btn.clicked.connect(self._on_launch_game)

        self.audit_btn = QPushButton("🔍 SCAN ROMS")
        self.audit_btn.setToolTip("Scan the roms/ folder (F5)")
        self.audit_btn.clicked.connect(self._on_audit_roms)

        self.verify_btn = QPushButton("✅ VERIFY ROMS")
        self.verify_btn.setToolTip("Verify your ROMs with MAME (F6). Press again to cancel.")
        self.verify_btn.clicked.connect(self._on_verify_roms)

        self.toggle_folder_btn = QPushButton("📁 FOLDERS")
        self.toggle_folder_btn.clicked.connect(self._toggle_folder_dock)

        self.toggle_media_btn = QPushButton("🖼 MEDIA")
        self.toggle_media_btn.clicked.connect(self._toggle_media_docks)

        self.settings_btn = QPushButton("⚙ OPTIONS")
        self.settings_btn.clicked.connect(self._on_open_core_settings)

        toolbar.addWidget(self.play_btn)
        toolbar.addWidget(self.audit_btn)
        toolbar.addWidget(self.verify_btn)
        toolbar.addWidget(self.toggle_folder_btn)
        toolbar.addWidget(self.toggle_media_btn)
        toolbar.addWidget(self.settings_btn)

        spacer = QWidget()
        spacer.setMinimumWidth(20)
        toolbar.addWidget(spacer)

        self.search_bar = SearchLineEdit()
        self.search_bar.setObjectName("searchBar")
        self.search_bar.setPlaceholderText("🔍 Search game by title or ROM...")
        self.search_bar.setMaximumWidth(300)
        self.search_bar.setToolTip(SYNTAX_HELP + "\n\nDouble-click the bar for a list of filters.")
        self._search_clear_action = self.search_bar.addAction(
            self._build_clear_icon(), QLineEdit.ActionPosition.TrailingPosition
        )
        self._search_clear_action.setToolTip("Clear search")
        self._search_clear_action.setVisible(False)
        self._search_clear_action.triggered.connect(self._clear_search)
        self.search_bar.textChanged.connect(
            lambda text: self._search_clear_action.setVisible(bool(text))
        )
        toolbar.addWidget(self.search_bar)

    @staticmethod
    def _build_clear_icon() -> QIcon:
        """Botón circular con una X, coloreado según el tema activo."""
        colors = current_colors()
        size = 32
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.text_muted))
        painter.drawEllipse(3, 3, size - 6, size - 6)
        pen = QPen(QColor(colors.bg_window))
        pen.setWidthF(3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        margin = 11
        painter.drawLine(margin, margin, size - margin, size - margin)
        painter.drawLine(size - margin, margin, margin, size - margin)
        painter.end()
        return QIcon(pixmap)

    def _clear_search(self):
        self.search_bar.clear()
        self._flush_search()
        self.search_bar.setFocus()

    def _init_docks(self):
        self.folder_dock = FolderListDock(self.db_manager, self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.folder_dock)

        self.media_dock = MediaDockWidget(self, config_manager=self.config_manager)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.media_dock)

        self.info_dock = InfoDockWidget(self, db_manager=self.db_manager)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.info_dock)

    def _init_central_table(self):
        self.table_view = GameTableView(self)
        self.table_model = GameTableModel()
        self.table_view.setModel(self.table_model)
        self.table_view.setSelectionBehavior(GameTableView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(GameTableView.SelectionMode.SingleSelection)
        header = self.table_view.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(45)
        header.setSectionsMovable(False)
        header.setStretchLastSection(True)
        widths = self.config_manager.get_table_column_widths()
        hidden = set(self.config_manager.get_hidden_columns())
        verified = GameTableModel.VERIFIED_COLUMN
        if len(widths) == len(self.table_model.COLUMNS) - 1:
            # Disposición guardada antes de la columna Verified: se inserta y se desplazan las posteriores.
            widths = widths[:verified] + [GameTableModel.VERIFIED_DEFAULT_WIDTH] + widths[verified:]
            hidden = {column + 1 if column >= verified else column for column in hidden}
            self.config_manager.set_table_column_widths(widths)
            self.config_manager.set_hidden_columns(sorted(hidden))
        layout_is_new = len(widths) != len(self.table_model.COLUMNS)
        if layout_is_new:
            widths = self.DEFAULT_COLUMN_WIDTHS
        for column, width in enumerate(widths):
            self.table_view.setColumnWidth(column, width)
        if layout_is_new:
            # Primera vez con las columnas de estadísticas: quedan ocultas hasta que se activen.
            hidden |= set(GameTableModel.DEFAULT_HIDDEN_COLUMNS)
        hidden |= set(GameTableModel.DISABLED_COLUMNS)
        self.table_view.set_hidden_columns(sorted(hidden))
        self.table_view.columns_changed.connect(self._save_column_layout)
        self.table_view._expanded_roms = set(self.config_manager.get_expanded_roms())
        self.table_view.custom_folders_provider = self.db_manager.get_custom_folders
        self.table_model.set_hide_clones(self.config_manager.get_hide_clones())

        self.grid_view = GameGridView(self)
        self.grid_model = GameGridModel(self)
        self.grid_view.setModel(self.grid_model)
        self._grid_refresh_timer = QTimer(self)
        self._grid_refresh_timer.setSingleShot(True)
        self._grid_refresh_timer.setInterval(0)
        self._grid_refresh_timer.timeout.connect(self._refresh_grid)
        self.table_model.modelReset.connect(self._schedule_grid_refresh)
        self.table_model.layoutChanged.connect(self._schedule_grid_refresh)

        self.central_stack = QStackedWidget(self)
        self.central_stack.addWidget(self.table_view)
        self.central_stack.addWidget(self.grid_view)
        self.setCentralWidget(self.central_stack)
        if self.config_manager.get_grid_view():
            self.central_stack.setCurrentWidget(self.grid_view)

    def _init_statusbar(self):
        self.statusbar = QStatusBar(self)
        self.setStatusBar(self.statusbar)

        self.status_game_lbl = QLabel("Select a game to view details")
        self.status_count_lbl = QLabel("0 games loaded")

        self.statusbar.addWidget(self.status_game_lbl, stretch=3)
        self.statusbar.addPermanentWidget(self.status_count_lbl)

    def _connect_signals(self):
        self.table_view.selectionModel().selectionChanged.connect(self._on_game_selected)
        self.table_view.doubleClicked.connect(self._on_launch_game)
        self.search_bar.textChanged.connect(self._on_search_changed)
        self.search_bar.returnPressed.connect(self._flush_search)
        self.folder_dock.category_selected.connect(self._on_category_filtered)

        # Señales del Menú Contextual de Clic Derecho
        self.table_view.play_requested.connect(self._on_launch_specific_rom)
        self.table_view.record_requested.connect(self._on_record_game)
        self.table_view.favorite_toggled.connect(self._on_toggle_favorite)
        self.table_view.properties_requested.connect(self._on_show_properties)
        self.table_view.add_to_folder_requested.connect(self._on_add_to_folder)
        self.table_view.new_folder_requested.connect(self._on_new_folder_requested)
        self.table_view.video_settings_requested.connect(self._on_open_game_video_settings)

        self.grid_view.game_selected.connect(self._on_grid_game_selected)
        self.grid_view.play_requested.connect(self._on_launch_specific_rom)
        self.grid_view.favorite_toggled.connect(self._on_toggle_favorite)
        self.grid_view.properties_requested.connect(self._on_show_properties)

        self.mame_runner.started.connect(self._on_mame_started)
        self.mame_runner.finished.connect(self._on_mame_finished)
        self.mame_runner.error.connect(self._on_mame_error)

    def _load_games(self):
        """Recarga el catálogo en segundo plano; la tabla se actualiza al llegar el resultado.

        Una carga nueva anula a la anterior: solo se aplica la más reciente.
        """
        self._load_generation += 1
        self._games_loading = True
        if not self.all_games:
            self.status_count_lbl.setText("Loading games...")
        task = GameLoadTask(self.db_manager, self._load_generation)
        task.signals.loaded.connect(self._on_games_loaded)
        task.signals.failed.connect(self._on_games_load_failed)
        self._load_task = task  # la ventana conserva la referencia hasta que llegue el resultado
        QThreadPool.globalInstance().start(task)

    def _on_games_loaded(self, generation: int, games: list):
        if generation != self._load_generation:
            return
        self._games_loading = False
        self._load_task = None
        self.all_games = games
        self._games_by_rom = {game["rom_name"]: game for game in games}
        # Los iconos se descartan aquí y no al terminar el escaneo: mientras la carga estaba en curso la tabla
        # seguía pintando datos viejos y habría cacheado el icono gris de una ROM que ya existe.
        self.table_model.clear_icon_cache()
        self.grid_model.reset_thumbnails()
        if self.search_bar.text().strip():
            self._apply_search()
        else:
            self._apply_filter(self.current_filter_type, self.current_filter_value)

    def _on_games_load_failed(self, generation: int, message: str):
        if generation != self._load_generation:
            return
        self._games_loading = False
        self._load_task = None
        self.status_count_lbl.setText("Could not load games")
        self.statusbar.showMessage(f"Could not load the game list: {message}", 10000)

    def wait_for_games(self, timeout_ms: int = 15000) -> bool:
        """Espera a que termine la carga en curso sin congelar los eventos (pruebas y scripts)."""
        timer = QElapsedTimer()
        timer.start()
        while self._games_loading and timer.elapsed() < timeout_ms:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
            QThread.msleep(5)
        return not self._games_loading

    def _on_game_selected(self, selected: QItemSelection, deselected: QItemSelection):
        indexes = selected.indexes()
        if indexes:
            game = self.table_model.get_game(indexes[0])
            if game:
                self._select_game(game)

    def _select_game(self, game: dict):
        self.selected_rom = game.get("rom_name", "")
        title = game.get("title", "")
        self._pending_media_rom = self.selected_rom
        self._pending_media_driver = game.get("driver", "neogeo.cpp")

        # La selección responde al instante; el trabajo pesado de medios
        # se espera a que el usuario deje de recorrer la lista.
        self.status_game_lbl.setText(f"{title} ({self.selected_rom})")
        self._selection_timer.start()

    # --- Vista en cuadrícula, clones y ayuda ---
    def _schedule_grid_refresh(self):
        if self.central_stack.currentWidget() is self.grid_view:
            self._grid_refresh_timer.start()

    def _refresh_grid(self):
        self.grid_model.set_games(self.table_model.flat_games())
        if self.selected_rom:
            self.grid_view.select_rom(self.selected_rom)

    def _on_grid_view_toggled(self, enabled: bool):
        self.config_manager.set_grid_view(enabled)
        if enabled:
            self._refresh_grid()
            self.central_stack.setCurrentWidget(self.grid_view)
            self.grid_view.setFocus()
        else:
            self.central_stack.setCurrentWidget(self.table_view)
            self.table_view.setFocus()

    def _on_grid_game_selected(self, rom_name: str):
        game = self._games_by_rom.get(rom_name)
        if game:
            self._select_game(game)

    def _on_hide_clones_toggled(self, hide: bool):
        self.config_manager.set_hide_clones(hide)
        self.table_model.set_hide_clones(hide)
        self._apply_search()

    def _focus_search(self):
        self.search_bar.setFocus()
        self.search_bar.selectAll()

    def _on_show_shortcuts(self):
        ShortcutsDialog(self).exec()

    def _update_selected_media(self):
        if not self._pending_media_rom:
            return
        self.media_dock.update_media(self._pending_media_rom)
        self.info_dock.update_info(self._pending_media_rom, self._pending_media_driver)

    def _on_search_changed(self, text: str):
        self._search_timer.start()

    def _flush_search(self):
        """Aplica inmediatamente la búsqueda al pulsar Enter."""
        self._search_timer.stop()
        self._apply_search()

    def _apply_search(self):
        if self._games_loading and not self.all_games:
            return  # la primera carga aplicará la búsqueda al terminar
        text = self.search_bar.text()
        base_games = self._get_category_games(self.current_filter_type, self.current_filter_value)
        if not text.strip():
            self.table_model.set_games(base_games)
            label = library.category_label(self.current_filter_type, self.current_filter_value)
            self.status_count_lbl.setText(f"{self.table_model.game_count()} games in '{label}'")
            return

        query = parse_query(text)
        filtered = query.filter(base_games)
        self.table_model.set_games(filtered)
        self.status_count_lbl.setText(f"{self.table_model.game_count()} games found")

    def _on_category_filtered(self, filter_type: str, filter_value: str):
        self.current_filter_type = filter_type
        self.current_filter_value = filter_value
        self._apply_usage_sort(filter_type, filter_value)
        self._apply_filter(filter_type, filter_value)
        self.config_manager.set_last_category(filter_type, filter_value)

    # Orden automático de las carpetas de uso: columna de estadística, de mayor a menor.
    USAGE_SORT = {"recent": 10, "most_played": 9}

    def _apply_usage_sort(self, filter_type: str, filter_value: str):
        """Recently/Most Played se ordenan por su estadística y al salir se restaura el orden previo."""
        header = self.table_view.header()
        column = self.USAGE_SORT.get(filter_value) if filter_type == "usage" else None
        if column is not None:
            if self._sort_before_usage is None:
                self._sort_before_usage = (header.sortIndicatorSection(), header.sortIndicatorOrder())
            self.table_view.set_column_hidden(column, False)
            self.table_view.sortByColumn(column, Qt.SortOrder.DescendingOrder)
        elif self._sort_before_usage is not None:
            section, order = self._sort_before_usage
            self._sort_before_usage = None
            self.table_view.sortByColumn(section, order)

    def _get_category_games(self, filter_type: str, filter_value: str) -> list:
        """Juegos de una categoría del Folder List, sin tocar la tabla ni el estado persistido."""
        return library.category_games(
            self.all_games, filter_type, filter_value, lambda name: self.db_manager.get_roms_in_folder(name)
        )

    def _apply_filter(self, filter_type: str, filter_value: str):
        """Filtra la tabla sin tocar la última categoría persistida (usado por _load_games para no pisar el estado guardado)."""
        if self._games_loading and not self.all_games:
            return  # la primera carga aplicará la categoría al terminar
        filtered = self._get_category_games(filter_type, filter_value)
        search_bar = getattr(self, "search_bar", None)
        text = search_bar.text() if search_bar else ""
        if text.strip():
            # El texto de la barra sigue visible: la búsqueda se aplica sobre la nueva categoría.
            self.table_model.set_games(parse_query(text).filter(filtered))
            self.status_count_lbl.setText(f"{self.table_model.game_count()} games found")
            return
        self.table_model.set_games(filtered)
        label = library.category_label(filter_type, filter_value)
        self.status_count_lbl.setText(f"{self.table_model.game_count()} games in '{label}'")

    def _on_toggle_favorite(self, rom_name: str, new_favorite_state: bool):
        self.db_manager.set_favorite(rom_name, new_favorite_state)
        game = self._games_by_rom.get(rom_name)
        if self._games_loading:
            self._load_games()  # la carga en curso pudo leer antes del cambio
        elif game is not None:
            game["is_favorite"] = 1 if new_favorite_state else 0
            # Solo cambia la lista visible si se está viendo Favorites o hay un filtro de texto activo.
            if self.current_filter_type == "favorite" or self.search_bar.text().strip():
                self._apply_search()
            else:
                self.table_model.refresh_game(rom_name)
        msg = f"'{rom_name}' added to Favorites" if new_favorite_state else f"'{rom_name}' removed from Favorites"
        self.statusbar.showMessage(msg, 3000)

    def _on_add_to_folder(self, rom_name: str, folder_name: str):
        self.db_manager.add_rom_to_folder(folder_name, rom_name)
        self.folder_dock.reload_tree()
        self.statusbar.showMessage(f"'{rom_name}' added to '{folder_name}'", 3000)

    def _on_new_folder_requested(self, rom_name: str):
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if not ok or not name.strip():
            return
        folder_name = name.strip()
        if not self.db_manager.create_custom_folder(folder_name):
            QMessageBox.warning(self, "New Folder", "Invalid folder name.")
            return
        self._on_add_to_folder(rom_name, folder_name)

    def _on_record_game(self, rom_name: str):
        self.selected_rom = rom_name
        self.statusbar.showMessage(f"Starting MAME with replay recording (.inp) for: {rom_name}...", 4000)
        self.mame_runner.launch_game(rom_name, extra_args=["-record", f"{rom_name}.inp"])

    def _on_show_properties(self, rom_name: str):
        game = self._games_by_rom.get(rom_name)
        if game:
            info = f"<b>Title:</b> {game.get('title')}<br>" \
                   f"<b>ROM:</b> {game.get('rom_name')}<br>" \
                   f"<b>Year:</b> {game.get('year')}<br>" \
                   f"<b>Manufacturer:</b> {game.get('manufacturer')}<br>" \
                   f"<b>Driver:</b> {game.get('driver', 'neogeo.cpp')}<br>" \
                   f"<b>Play Count:</b> {game.get('play_count', 0)}"
            QMessageBox.information(self, f"Properties - {rom_name}", info)

    def _toggle_folder_dock(self):
        self.folder_dock.setVisible(not self.folder_dock.isVisible())

    def _toggle_media_docks(self):
        visible = not self.media_dock.isVisible()
        self.media_dock.setVisible(visible)
        self.info_dock.setVisible(visible)

    def _on_launch_specific_rom(self, rom_name: str):
        self.selected_rom = rom_name
        self._on_launch_game()

    def _on_launch_game(self):
        if not self.selected_rom:
            QMessageBox.information(self, "Select Game", "Please select a game from the list.")
            return

        self.mame_runner.launch_game(self.selected_rom)

    def _on_mame_started(self):
        if self.mame_runner.last_rom:
            self.db_manager.increment_play_count(self.mame_runner.last_rom)
        # Se guarda el estado antes de minimizar porque showNormal() no lo restaura solo
        # (perdería el estado maximizado y volvería siempre a tamaño "normal").
        self._pre_launch_maximized = self.isMaximized()
        self._pre_launch_geometry = bytes(self.saveGeometry())
        self._play_timer = QElapsedTimer()
        self._play_timer.start()
        self._playing_rom = self.mame_runner.last_rom
        self.showMinimized()

    def _on_mame_finished(self, exit_code: int):
        self._record_play_session()
        if self._pre_launch_maximized:
            self.showMaximized()
        else:
            self.showNormal()
            if self._pre_launch_geometry:
                self.restoreGeometry(self._pre_launch_geometry)

    def _record_play_session(self):
        """Suma el tiempo jugado y refresca las estadísticas del juego en memoria."""
        timer = self._play_timer
        rom = self._playing_rom
        self._play_timer = None
        self._playing_rom = ""
        if not timer or not rom:
            return
        self.db_manager.add_play_time(rom, timer.elapsed() // 1000)
        self._refresh_played_stats(rom)

    def _refresh_played_stats(self, rom_name: str):
        fresh = self.db_manager.get_game(rom_name)
        if not fresh:
            return
        game = self._games_by_rom.get(rom_name)
        if self._games_loading:
            self._load_games()
            return
        if game is not None:
            for key in ("play_count", "last_played", "play_time_seconds"):
                game[key] = fresh.get(key)
        self.table_model.refresh_game(rom_name)
        if self.current_filter_type == "usage":
            self._apply_search()

    def _on_mame_error(self, err_msg: str):
        QMessageBox.warning(self, "MAME Error", err_msg)

    def _on_about(self):
        AboutDialog(self).exec()

    def _on_open_core_settings(self):
        dialog = MAMESettingsDialog(self)
        dialog.exec()

    def _on_open_game_video_settings(self, rom_name: str):
        dialog = GameSettingsDialog(rom_name, self)
        dialog.exec()
