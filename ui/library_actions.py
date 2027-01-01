from PyQt6.QtCore import QElapsedTimer, QTimer
from PyQt6.QtWidgets import QMessageBox

from core.rom_scanner import ROMScannerThread
from core.rom_verifier import RomVerifyThread
from core.romset_importer import CATALOG_FINGERPRINT_KEY, RomsetImportThread, get_mame_fingerprint
from ui.first_boot_dialog import FirstBootDialog
from ui.loading_dialog import LoadingDialog
from utils.logger import get_logger
from utils.path_helper import PathHelper

log = get_logger(__name__)


class LibraryActionsMixin:
    """Escaneo (F5), verificación con MAME (F6) e importación del catálogo de MainWindow.

    Comparte el estado de la ventana (statusbar, table_model, scan_thread, verify_thread, import_thread,
    loading_dialog...); se separa solo para que main_window.py sea más manejable.
    """

    AUDIT_MIN_DIALOG_MS = 700

    def _stop_verification(self):
        """Cancela la verificación en curso: destruir un QThread en ejecución aborta el proceso."""
        thread = self.verify_thread
        if thread is not None and thread.isRunning():
            thread.cancel()
            thread.wait(5000)

    def _catalog_needs_import(self) -> bool:
        mame_exe = PathHelper.get_mame_executable()
        if not mame_exe:
            return False
        try:
            fingerprint = get_mame_fingerprint(mame_exe)
        except OSError as exc:
            log.error(f"Could not check the MAME fingerprint: {exc}")
            return False
        return (
            not self.db_manager.has_games()
            or self.db_manager.get_metadata(CATALOG_FINGERPRINT_KEY) != fingerprint
        )

    def _on_configure_mame_path(self):
        """Permite reconfigurar mame.exe e importa solamente si cambió su huella."""
        dialog = FirstBootDialog(self)
        if dialog.exec() and self._catalog_needs_import():
            self._on_import_full_romset()

    def _on_verify_roms(self):
        """F6: MAME confirma en segundo plano qué juegos y clones son jugables; F6 de nuevo cancela."""
        verifying = self.verify_thread
        if verifying and verifying.isRunning():
            verifying.cancel()
            self.statusbar.showMessage("Cancelling ROM verification...", 3000)
            return
        scanning = self.scan_thread
        if scanning and scanning.isRunning():
            self.statusbar.showMessage("A ROM scan is running. Verify when it finishes.", 3000)
            return
        self._start_verification()

    def _start_verification(self):
        self.verify_thread = RomVerifyThread(self.db_manager)
        self.verify_thread.progress.connect(
            lambda done, total: self.statusbar.showMessage(
                f"Verifying ROMs with MAME... {done}/{total} (F6 to cancel)"
            )
        )
        self.verify_thread.verify_finished.connect(self._on_verify_finished)
        self.verify_thread.verify_error.connect(self._on_verify_failed)
        self.statusbar.showMessage("Verifying ROMs with MAME... (F6 to cancel)")
        self.verify_thread.start()

    def _on_verify_finished(self, counts: dict):
        self.table_model.clear_icon_cache()
        self.grid_model.reset_thumbnails()
        if not any(counts.values()):
            self.statusbar.showMessage("Nothing to verify. Scan your ROMs first (F5).", 8000)
        else:
            self.statusbar.showMessage(
                f"Verification complete: {counts.get('good', 0)} good, "
                f"{counts.get('bestavailable', 0)} best available, {counts.get('bad', 0)} bad.",
                10000,
            )
        self._load_games()

    def _on_verify_failed(self, message: str):
        # Un fallo de la verificación no merece un diálogo modal: basta la barra de estado.
        self._load_games()  # se conservan los resultados parciales
        if self.verify_thread is not None and self.verify_thread.was_cancelled:
            self.statusbar.showMessage("ROM verification cancelled. Partial results were kept.", 5000)
            return
        log.warning("ROM verification stopped: %s", message.replace("\n", " "))
        self.statusbar.showMessage(f"ROM verification stopped: {message.splitlines()[0]}", 10000)

    def _on_audit_roms(self):
        """F5: actualiza qué juegos tienen archivo en roms/ (instantáneo, no verifica)."""
        verifying = self.verify_thread
        if verifying and verifying.isRunning():
            self.statusbar.showMessage("ROM verification in progress. Press F6 to cancel it first.", 3000)
            return
        running_scan = self.scan_thread
        if running_scan and running_scan.isRunning():
            self.statusbar.showMessage("A ROM scan is already running.", 3000)
            return
        self.statusbar.showMessage("Scanning roms/ folder...")
        self.audit_btn.setEnabled(False)
        self._audit_dialog_elapsed = None
        if self.loading_dialog is None:
            self.loading_dialog = LoadingDialog(self, "Scanning ROMs...\nChecking the roms/ folder.")
            self.loading_dialog.show()
            self._audit_dialog_elapsed = QElapsedTimer()
            self._audit_dialog_elapsed.start()
        self.scan_thread = ROMScannerThread(self.db_manager)
        self.scan_thread.scan_finished.connect(self._on_audit_finished)
        self.scan_thread.scan_error.connect(self._on_audit_failed)
        self.scan_thread.start()

    def _on_audit_finished(self, count: int):
        try:
            self.statusbar.showMessage(f"Scan completed. Found {count} ROMs. Press F6 to verify them with MAME.", 8000)
            self.table_model.clear_icon_cache()
            self.grid_model.reset_thumbnails()
            self.media_dock.refresh_media()
            self._load_games()
        finally:
            self._finish_audit_ui(respect_min_time=True)

    def _on_audit_failed(self, message: str):
        self._finish_audit_ui(respect_min_time=False)
        self.statusbar.showMessage("ROM scan failed.", 5000)
        QMessageBox.warning(self, "Scan Error", message)

    def _finish_audit_ui(self, respect_min_time: bool):
        """Reactiva el botón y cierra el spinner; nunca debe quedar colgado."""
        self.audit_btn.setEnabled(True)
        elapsed = self._audit_dialog_elapsed
        self._audit_dialog_elapsed = None
        remaining = (
            self.AUDIT_MIN_DIALOG_MS - elapsed.elapsed() if elapsed and respect_min_time else 0
        )
        if remaining > 0:
            dialog = self.loading_dialog
            QTimer.singleShot(
                remaining,
                lambda: self._close_loading_dialog() if self.loading_dialog is dialog else None,
            )
        else:
            self._close_loading_dialog()

    def _on_import_full_romset(self):
        running_import = self.import_thread
        if running_import and running_import.isRunning():
            self.statusbar.showMessage("The catalog import is already running.", 3000)
            return
        self.statusbar.showMessage("Importing full core catalog...")
        self.loading_dialog = LoadingDialog(self, "Importing MAME catalog (-listxml)...\nThis may take a few seconds.")
        self.loading_dialog.show()
        self.import_thread = RomsetImportThread(self.db_manager)
        self.import_thread.progress.connect(self._on_import_progress)
        self.import_thread.import_finished.connect(self._on_import_full_romset_finished)
        self.import_thread.import_error.connect(self._on_import_full_romset_error)
        self.import_thread.start()

    def _on_import_progress(self, msg: str):
        self.statusbar.showMessage(msg)
        if self.loading_dialog:
            self.loading_dialog.set_message(msg)

    def _on_import_full_romset_finished(self, count: int):
        self.statusbar.showMessage(f"Full romset imported: {count} games.", 5000)
        self.table_model.clear_icon_cache()
        self._sync_favorites()
        self._load_games()
        self.folder_dock.reload_tree()
        if self.loading_dialog:
            self.loading_dialog.set_message("Verifying local ROMs in roms/...")
        # Mark which ROMs are already present in roms/
        self._on_audit_roms()

    def _on_import_full_romset_error(self, err_msg: str):
        self.statusbar.clearMessage()
        self._close_loading_dialog()
        QMessageBox.warning(self, "Import Error", err_msg)

    def _close_loading_dialog(self):
        if self.loading_dialog:
            self.loading_dialog.close()
            self.loading_dialog = None
