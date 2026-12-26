import sys
import traceback
import tempfile
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow
from ui.styles import apply_theme, DEFAULT_THEME_ID, is_valid_theme_id
from utils.app_icon import get_app_icon
from utils.config_manager import ConfigManager

def _log_crash(exc_type, exc_value, exc_tb):
    log_path = Path(tempfile.gettempdir()) / "mamexrd_crash.log"
    with open(log_path, "w", encoding="utf-8") as f:
        traceback.print_exception(exc_type, exc_value, exc_tb, file=f)

sys.excepthook = _log_crash

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MAMEXrd")
    app.setWindowIcon(get_app_icon())
    theme_id = ConfigManager().get_theme()
    apply_theme(app, theme_id if is_valid_theme_id(theme_id) else DEFAULT_THEME_ID)

    window = MainWindow()
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
