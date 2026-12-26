from PyQt6.QtGui import QColor, QPalette


def apply_dark_theme(app):
    """Fija el tema independientemente del modo claro/oscuro de Windows."""
    app.setStyle("Fusion")
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#12141c",
        QPalette.ColorRole.WindowText: "#e1e4ed",
        QPalette.ColorRole.Base: "#161925",
        QPalette.ColorRole.AlternateBase: "#1a1d2d",
        QPalette.ColorRole.Text: "#e1e4ed",
        QPalette.ColorRole.Button: "#1a1d29",
        QPalette.ColorRole.ButtonText: "#e1e4ed",
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Highlight: "#3b82f6",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#1a1d29",
        QPalette.ColorRole.ToolTipText: "#e1e4ed",
        QPalette.ColorRole.PlaceholderText: "#94a3b8",
        QPalette.ColorRole.Link: "#818cf8",
        QPalette.ColorRole.LinkVisited: "#a5b4fc",
        QPalette.ColorRole.Light: "#333852",
        QPalette.ColorRole.Mid: "#282c3f",
        QPalette.ColorRole.Dark: "#0b0d13",
        QPalette.ColorRole.Shadow: "#08090e",
    }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))

    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.PlaceholderText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6b7280"))

    app.setPalette(palette)
    app.setStyleSheet(DARK_THEME_QSS)


DARK_THEME_QSS = """
/* Estilo Base MAMEXrd Modern Dark Theme */

QMainWindow {
    background-color: #12141c;
    color: #e1e4ed;
}

QWidget {
    font-family: 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif;
    font-size: 10pt;
    color: #e1e4ed;
}

/* Panel Lateral y Contenedores */
QFrame#sidebarFrame, QFrame#mediaFrame {
    background-color: #1a1d29;
    border-radius: 8px;
    border: 1px solid #282c3f;
}

/* Barra de Búsqueda */
QLineEdit#searchBar {
    background-color: #202436;
    border: 1px solid #333852;
    border-radius: 6px;
    padding: 8px 14px;
    color: #ffffff;
    font-size: 10.5pt;
}

QLineEdit#searchBar:focus {
    border: 1px solid #6366f1;
    background-color: #252a3f;
}

/* Botones Principales */
QPushButton {
    background-color: #6366f1;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: bold;
}

QPushButton:hover {
    background-color: #4f46e5;
}

QPushButton:pressed {
    background-color: #4338ca;
}

QPushButton#launchBtn {
    background-color: #10b981;
    font-size: 11pt;
    padding: 10px 24px;
}

QPushButton#launchBtn:hover {
    background-color: #059669;
}

/* Tabla y árboles: selectores explícitos, sin depender del estilo Windows */
QTableView, QTreeView, QTreeWidget, QListWidget {
    background-color: #161925;
    color: #e1e4ed;
    gridline-color: #24283b;
    border: 1px solid #282c3f;
    border-radius: 8px;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
    alternate-background-color: #1a1d2d;
}

QTextEdit, QPlainTextEdit {
    background-color: #161925;
    color: #e1e4ed;
    border: 1px solid #282c3f;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #202436;
    color: #e1e4ed;
    border: 1px solid #333852;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
}

QComboBox QAbstractItemView {
    background-color: #202436;
    color: #e1e4ed;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
}

QMenuBar, QMenu {
    background-color: #1a1d29;
    color: #e1e4ed;
}

QMenuBar::item:selected, QMenu::item:selected {
    background-color: #333852;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background: #333852;
    margin: 5px 8px;
}

QStatusBar, QToolBar {
    background-color: #12141c;
    color: #e1e4ed;
}

QHeaderView::section {
    background-color: #1f2334;
    color: #94a3b8;
    padding: 8px;
    border: none;
    border-bottom: 2px solid #2d3248;
    border-right: 1px dotted #2d3248;
    font-weight: bold;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #282c3f;
    background-color: #1a1d29;
    border-radius: 6px;
}

QTabBar::tab {
    background-color: #161823;
    color: #94a3b8;
    padding: 8px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
}

QTabBar::tab:selected {
    background-color: #1a1d29;
    color: #6366f1;
    border-bottom: 2px solid #6366f1;
    font-weight: bold;
}

/* Scroll Areas (ej. pestaña Advanced) deben heredar el fondo del tab, no el blanco por defecto */
QScrollArea {
    background: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #161925;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #333852;
    min-height: 20px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #4f46e5;
}
"""
