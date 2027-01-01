from collections import OrderedDict
from typing import Optional

from PyQt6.QtCore import QSize, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QDockWidget, QLabel, QSizePolicy, QTabWidget, QTextEdit, QVBoxLayout, QWidget
)

from core.dat_parser import DATIndexTask
from core.image_loader import MediaImageTask
from database.db_manager import DatabaseManager
from utils.path_helper import PathHelper
from utils.logger import get_logger
log = get_logger(__name__)


class ScalableImageLabel(QLabel):
    """Muestra miniaturas ya escaladas y solicita otra al terminar un resize."""

    refresh_requested = pyqtSignal(object)
    RESIZE_DEBOUNCE_MS = 120

    def __init__(self, folder_name: str, parent=None):
        super().__init__(parent)
        self.folder_name = folder_name
        self.current_rom = ""
        self.request_id = 0
        self.source_image: Optional[QImage] = None

        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(220, 160)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setText(f"No {folder_name}")

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(self.RESIZE_DEBOUNCE_MS)
        self._resize_timer.timeout.connect(self._request_refresh)

    def sizeHint(self) -> QSize:
        return QSize(220, 160)

    def minimumSizeHint(self) -> QSize:
        return QSize(1, 1)

    def set_rom(self, rom_name: str):
        self.current_rom = rom_name
        self.request_id += 1

    def show_loading(self):
        self.source_image = None
        self.setText("Loading…")

    def show_missing(self):
        self.source_image = None
        folder = self.folder_name[:-1] if self.folder_name.endswith("s") else self.folder_name
        self.setText(f"No {folder}")

    def set_image(self, image: QImage):
        self.source_image = image
        self._update_scaled_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Escalado barato durante el arrastre; el escalado suave se hará en un worker.
        self._update_scaled_pixmap()
        if self.current_rom and self.source_image:
            self._resize_timer.start()

    def _request_refresh(self):
        self.refresh_requested.emit(self)

    def _update_scaled_pixmap(self):
        if not self.source_image or self.source_image.isNull() or self.width() < 1 or self.height() < 1:
            return
        pixmap = QPixmap.fromImage(self.source_image)
        scaled = pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        self.setPixmap(scaled)


class MediaDockWidget(QDockWidget):
    """Panel de medios perezoso, asíncrono y con caché LRU acotada."""

    CACHE_LIMIT_BYTES = 64 * 1024 * 1024
    CACHE_MAX_ITEMS = 512

    def __init__(self, parent=None, config_manager=None):
        super().__init__("Title / Media", parent)
        self.setObjectName("MediaDockWidget")
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea)
        self.config_manager = config_manager
        self.current_rom = ""
        self._request_serial = 0
        self._tasks = set()
        self._cache = OrderedDict()
        self._cache_bytes = 0

        self._init_ui()

    def _init_ui(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(2, 2, 2, 2)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.East)

        self.title_label = ScalableImageLabel("titles")
        self.snap_label = ScalableImageLabel("snap")
        self.marquee_label = ScalableImageLabel("marquees")
        self.flyer_label = ScalableImageLabel("flyers")
        self.cabinet_label = ScalableImageLabel("cabinets")
        self.cpanel_label = ScalableImageLabel("cpanel")
        self.pcb_label = ScalableImageLabel("pcb")
        self.media_labels = [
            self.title_label,
            self.snap_label,
            self.marquee_label,
            self.flyer_label,
            self.cabinet_label,
            self.cpanel_label,
            self.pcb_label,
        ]

        for label, title in zip(self.media_labels, (
            "Title", "Snapshot", "Marquee", "Flyer", "Cabinet", "Control Panel", "PCB"
        )):
            self.tabs.addTab(label, title)
            label.refresh_requested.connect(self._on_label_refresh)

        if self.config_manager:
            self.tabs.setCurrentIndex(self.config_manager.get_last_media_tab())
        self.tabs.currentChanged.connect(self._on_tab_changed)

        layout.addWidget(self.tabs)
        self.setWidget(container)

    def _on_tab_changed(self, index: int):
        if self.config_manager:
            self.config_manager.set_last_media_tab(index)
        self._load_current_media()

    def _on_label_refresh(self, label: ScalableImageLabel):
        if label is self.tabs.currentWidget():
            self._load_label(label, show_loading=False)

    def update_media(self, rom_name: str):
        """Actualiza el estado y decodifica únicamente la pestaña visible."""
        self.current_rom = rom_name
        for label in self.media_labels:
            label.set_rom(rom_name)
        self._load_current_media()

    def showEvent(self, event):
        super().showEvent(event)
        self._load_current_media()

    def _load_current_media(self):
        if not self.isVisible():
            return
        label = self.tabs.currentWidget()
        if isinstance(label, ScalableImageLabel) and self.current_rom:
            self._load_label(label, show_loading=True)

    def _load_label(self, label: ScalableImageLabel, show_loading: bool):
        rom_name = self.current_rom
        target_size = label.size()
        if target_size.width() < 1 or target_size.height() < 1:
            target_size = label.sizeHint()

        cache_key = self._cache_key(label, rom_name, target_size)
        self._request_serial += 1
        request_id = self._request_serial
        label.request_id = request_id

        if cache_key in self._cache:
            image = self._cache.pop(cache_key)
            self._cache[cache_key] = image
            if image is None:
                label.show_missing()
            else:
                label.set_image(image)
            return

        if show_loading:
            label.show_loading()

        label_index = self.media_labels.index(label)
        task = MediaImageTask(
            PathHelper.get_dir(label.folder_name),
            rom_name,
            target_size,
            request_id,
            label_index,
        )
        task.signals.finished.connect(self._on_image_loaded)
        self._tasks.add(task)
        QThreadPool.globalInstance().start(task)

    def _on_image_loaded(self, result: dict):
        task = result["task"]
        self._tasks.discard(task)
        label = self.media_labels[result["label_index"]]
        image = result["image"]
        cache_key = self._cache_key(label, result["rom_name"], task.target_size)
        self._store_cache(cache_key, image)

        if label.request_id != result["request_id"] or label.current_rom != result["rom_name"]:
            return
        if image is None:
            label.show_missing()
        else:
            label.set_image(image)

    @staticmethod
    def _cache_key(label: ScalableImageLabel, rom_name: str, size: QSize) -> tuple:
        return (label.folder_name, rom_name.lower(), size.width(), size.height())

    def _store_cache(self, key: tuple, image: Optional[QImage]):
        image_bytes = image.sizeInBytes() if image is not None else 0
        if image_bytes > self.CACHE_LIMIT_BYTES:
            return

        previous = self._cache.pop(key, None)
        if previous is not None:
            self._cache_bytes -= previous.sizeInBytes()
        self._cache[key] = image
        self._cache_bytes += image_bytes

        while self._cache_bytes > self.CACHE_LIMIT_BYTES or len(self._cache) > self.CACHE_MAX_ITEMS:
            _, evicted = self._cache.popitem(last=False)
            if evicted is not None:
                self._cache_bytes -= evicted.sizeInBytes()

    def clear_cache(self):
        self._cache.clear()
        self._cache_bytes = 0

    def refresh_media(self):
        """Invalida miniaturas tras una auditoría y recarga solo la visible."""
        self.clear_cache()
        for label in self.media_labels:
            label.set_rom(self.current_rom)
        self._load_current_media()


class InfoDockWidget(QDockWidget):
    """Información DAT bajo demanda, indexada y persistida fuera del arranque."""

    def __init__(self, parent=None, db_manager: Optional[DatabaseManager] = None):
        super().__init__("History / Info", parent)
        self.setObjectName("InfoDockWidget")
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea)
        self.db_manager = db_manager or DatabaseManager()
        self.current_rom = ""
        self.driver_info = ""
        self._dat_ready = set()
        self._dat_errors = {}
        self._dat_tasks = set()

        self._init_ui()
        self._start_dat_indexers()

    def _init_ui(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(2, 2, 2, 2)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.East)
        self.history_text = QTextEdit()
        self.history_text.setReadOnly(True)
        self.mameinfo_text = QTextEdit()
        self.mameinfo_text.setReadOnly(True)
        self.driver_text = QTextEdit()
        self.driver_text.setReadOnly(True)

        self.tabs.addTab(self.history_text, "History")
        self.tabs.addTab(self.mameinfo_text, "MAMEInfo")
        self.tabs.addTab(self.driver_text, "DriverInfo")
        self.tabs.currentChanged.connect(self._update_active_info)

        layout.addWidget(self.tabs)
        self.setWidget(container)

    def _start_dat_indexers(self):
        for filename in ("history.dat", "mameinfo.dat"):
            task = DATIndexTask(
                self.db_manager,
                filename,
                PathHelper.get_base_dir() / filename,
            )
            task.signals.finished.connect(self._on_dat_ready)
            task.signals.failed.connect(self._on_dat_error)
            self._dat_tasks.add(task)
            QThreadPool.globalInstance().start(task)

    def _on_dat_ready(self, result: dict):
        self._dat_tasks.discard(result["task"])
        self._dat_ready.add(result["filename"])
        self._update_active_info()

    def _on_dat_error(self, result: dict):
        self._dat_tasks.discard(result["task"])
        self._dat_errors[result["filename"]] = result["error"]
        log.error(f"Error indexing {result['filename']}: {result['error']}")
        self._update_active_info()

    def update_info(self, rom_name: str, driver_info: str = ""):
        self.current_rom = rom_name
        self.driver_info = driver_info
        self._update_active_info()

    def _update_active_info(self, *args):
        if not self.current_rom:
            return

        current = self.tabs.currentIndex()
        if current == 0:
            self.history_text.setPlainText(self._get_dat_text(
                "history.dat",
                "No information available in history.dat.",
            ))
        elif current == 1:
            self.mameinfo_text.setPlainText(self._get_dat_text(
                "mameinfo.dat",
                "No information available in mameinfo.dat.",
            ))
        else:
            self.driver_text.setPlainText(
                f"MAME Driver: {self.driver_info}\nSystem Status: Emulation supported (Good)."
            )

    def _get_dat_text(self, filename: str, missing_message: str) -> str:
        if filename in self._dat_errors:
            return f"Error indexing {filename}:\n{self._dat_errors[filename]}"
        if filename not in self._dat_ready:
            return f"Loading {filename}…"
        try:
            info = self.db_manager.get_dat_info(filename, self.current_rom)
            return info if info else missing_message
        except Exception as exc:
            return f"Error reading {filename}:\n{exc}"
