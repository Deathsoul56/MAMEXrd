import threading
import zipfile
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QObject, QRunnable, QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QImage, QImageReader


def find_media_image(directory: Path, rom_name: str) -> Optional[Path]:
    """Resuelve las convenciones de medios usadas por MAME."""
    candidates = (
        directory / rom_name / "0000.png",
        directory / f"{rom_name}.png",
        directory / f"{rom_name}.jpg",
        directory / f"{rom_name}.ico",
    )
    return next((path for path in candidates if path.is_file()), None)


def load_scaled_image(path: Path, target_size: QSize) -> Optional[QImage]:
    """Decodifica y escala fuera del hilo gráfico."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)

    if target_size.isValid() and not target_size.isEmpty():
        source_size = reader.size()
        if source_size.isValid():
            reader.setScaledSize(source_size.scaled(
                target_size,
                Qt.AspectRatioMode.KeepAspectRatio,
            ))

    image = reader.read()
    if image.isNull():
        return None

    if target_size.isValid() and not target_size.isEmpty() and image.size() != target_size:
        image = image.scaled(
            target_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return image


class ImageTaskSignals(QObject):
    finished = pyqtSignal(object)


class MediaImageTask(QRunnable):
    def __init__(
        self,
        directory: Path,
        rom_name: str,
        target_size: QSize,
        request_id: int,
        label_index: int,
    ):
        super().__init__()
        self.directory = directory
        self.rom_name = rom_name
        self.target_size = QSize(target_size)
        self.request_id = request_id
        self.label_index = label_index
        self.signals = ImageTaskSignals()

    @pyqtSlot()
    def run(self):
        path = find_media_image(self.directory, self.rom_name)
        image = load_scaled_image(path, self.target_size) if path else None
        self.signals.finished.emit({
            "task": self,
            "request_id": self.request_id,
            "label_index": self.label_index,
            "rom_name": self.rom_name,
            "image": image,
            "path": path,
        })


class IconSource:
    """Fuente de iconos compartida; el ZIP solo se abre e indexa en workers."""

    def __init__(self, icons_dir: Path, zip_path: Path, icon_size: int = 24):
        self.icons_dir = icons_dir
        self.zip_path = zip_path
        self.icon_size = icon_size
        self._zip_lock = threading.Lock()
        self._icon_zip: Optional[zipfile.ZipFile] = None
        self._icon_zip_names = {}
        self._icon_zip_loaded = False

    def load(self, rom_name: str, parent_rom: str = "") -> Optional[QImage]:
        image = self._load_one(rom_name)
        if image is None and parent_rom:
            image = self._load_one(parent_rom)
        return image

    def _load_one(self, rom_name: str) -> Optional[QImage]:
        for extension in (".ico", ".png"):
            path = self.icons_dir / f"{rom_name}{extension}"
            if path.is_file():
                image = QImage(str(path))
                if not image.isNull():
                    return self._scale(image)

        self._ensure_zip_index()
        data = None
        with self._zip_lock:
            if self._icon_zip:
                for extension in (".ico", ".png"):
                    entry = self._icon_zip_names.get(f"{rom_name}{extension}")
                    if entry:
                        try:
                            data = self._icon_zip.read(entry)
                            break
                        except (OSError, RuntimeError, zipfile.BadZipFile):
                            return None

        if data:
            image = QImage.fromData(data)
            if not image.isNull():
                return self._scale(image)
        return None

    def _ensure_zip_index(self):
        with self._zip_lock:
            if self._icon_zip_loaded:
                return
            self._icon_zip_loaded = True
            if not self.zip_path.is_file():
                return
            try:
                self._icon_zip = zipfile.ZipFile(self.zip_path, "r")
                self._icon_zip_names = {
                    Path(name).name.lower(): name
                    for name in self._icon_zip.namelist()
                }
            except (OSError, RuntimeError, zipfile.BadZipFile):
                self._icon_zip = None
                self._icon_zip_names = {}

    def _scale(self, image: QImage) -> QImage:
        return image.scaled(
            self.icon_size,
            self.icon_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )


class IconImageTask(QRunnable):
    def __init__(
        self,
        source: IconSource,
        rom_name: str,
        parent_rom: str,
        has_rom: bool,
        driver_status: str,
        generation: int,
    ):
        super().__init__()
        self.source = source
        self.rom_name = rom_name
        self.parent_rom = parent_rom
        self.has_rom = has_rom
        self.driver_status = driver_status
        self.generation = generation
        self.signals = ImageTaskSignals()

    @pyqtSlot()
    def run(self):
        image = self.source.load(self.rom_name, self.parent_rom)
        self.signals.finished.emit({
            "task": self,
            "rom_name": self.rom_name,
            "has_rom": self.has_rom,
            "driver_status": self.driver_status,
            "generation": self.generation,
            "image": image,
        })
