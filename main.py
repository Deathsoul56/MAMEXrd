import sys
from PyQt6.QtWidgets import QApplication, QMessageBox
from ui.main_window import MainWindow
from ui.crash_dialog import CrashReporter
from ui.styles import apply_theme, DEFAULT_THEME_ID, is_valid_theme_id
from utils.app_icon import get_app_icon
from utils.config_manager import ConfigManager
from utils.logger import get_log_path, get_logger, install_excepthooks, setup_logging
from utils.version import MAMEXRD_VERSION


def main():
    setup_logging()
    install_excepthooks()
    log = get_logger()
    log.info("Starting MAMEXrd %s (Python %s)", MAMEXRD_VERSION, sys.version.split()[0])

    app = QApplication(sys.argv)
    app.setApplicationName("MAMEXrd")
    app.setWindowIcon(get_app_icon())
    theme_id = ConfigManager().get_theme()
    apply_theme(app, theme_id if is_valid_theme_id(theme_id) else DEFAULT_THEME_ID)

    reporter = CrashReporter()
    reporter.install()

    try:
        window = MainWindow()
    except Exception:
        log.exception("MAMEXrd could not start")
        QMessageBox.critical(
            None, "MAMEXrd could not start",
            "An error prevented MAMEXrd from starting.\n\n"
            f"Details were saved to:\n{get_log_path()}",
        )
        sys.exit(1)
    reporter._parent_widget = window
    window.show()

    exit_code = app.exec()
    log.info("MAMEXrd closed (exit code %s)", exit_code)
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
