from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QGuiApplication
from PyQt6.QtWidgets import QMessageBox, QWidget

from utils.logger import get_log_path, get_logger, set_crash_callback

log = get_logger(__name__)


class CrashReporter(QObject):
    """Muestra un aviso con acceso al log cuando ocurre un error no capturado.

    El callback puede llamarse desde cualquier hilo; la señal en cola lo lleva
    al hilo de la interfaz.
    """

    _report = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._parent_widget = parent
        self._showing = False
        self._report.connect(self._show, Qt.ConnectionType.QueuedConnection)

    def install(self) -> None:
        set_crash_callback(self._report.emit)

    def _show(self, details: str) -> None:
        if self._showing:
            return  # evita una cascada de avisos si el error se repite
        self._showing = True
        try:
            log_path = get_log_path()
            box = QMessageBox(self._parent_widget)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Unexpected Error")
            box.setText("MAMEXrd hit an unexpected error.")
            box.setInformativeText(
                "The details were saved to the log file. If the problem repeats, "
                "attach the log when reporting it."
                + (f"\n\n{log_path}" if log_path else "")
            )
            box.setDetailedText(details)
            open_btn = box.addButton("Open Log Folder", QMessageBox.ButtonRole.ActionRole)
            copy_btn = box.addButton("Copy Details", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            clicked = box.clickedButton()
            if clicked is open_btn and log_path:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_path.parent)))
            elif clicked is copy_btn:
                QGuiApplication.clipboard().setText(details)
        finally:
            self._showing = False
