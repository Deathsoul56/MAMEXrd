import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

DEFAULT_THEME_ID = "dark_blue"


@dataclass(frozen=True)
class ThemeColors:
    bg_window: str
    bg_panel: str
    bg_alt: str
    bg_elevated: str
    border: str
    border_light: str
    text: str
    text_bright: str
    text_muted: str
    text_disabled: str
    accent: str
    accent_light: str
    accent_lighter: str
    accent_dark: str

    @property
    def is_dark(self) -> bool:
        return QColor(self.text_bright).lightness() > QColor(self.bg_window).lightness()


_DARK_TEXT = ("#e2e2e2", "#f5f5f5", "#9a9dab", "#555555")
_LIGHT_TEXT = ("#202124", "#101012", "#5f6368", "#9aa0a6")
_DARK_BORDER_LIGHT = "#474b58"


def _dark(bgs: Tuple[str, ...], accents: Tuple[str, ...], border_light: str = _DARK_BORDER_LIGHT) -> ThemeColors:
    window, panel, alt, elevated, border = bgs
    return ThemeColors(window, panel, alt, elevated, border, border_light, *_DARK_TEXT, *accents)


def _light(bgs: Tuple[str, ...], border_light: str, accents: Tuple[str, ...]) -> ThemeColors:
    window, panel, alt, elevated, border = bgs
    return ThemeColors(window, panel, alt, elevated, border, border_light, *_LIGHT_TEXT, *accents)


_AMOLED_BGS = ("#000000", "#000000", "#060606", "#121212", "#202020")

# Paletas idénticas a las de snes9xrd (qt/src/EmuTheme.cpp).
_PALETTES: Dict[str, ThemeColors] = {
    "light": _light(
        ("#f3f3f4", "#e8e8ea", "#ececee", "#dedee1", "#cfcfd3"), "#b7b7bd",
        ("#2f6fed", "#4a84f0", "#7aa5f5", "#1a56c4")),
    "dark_blue": _dark(
        ("#1e1f25", "#16171c", "#1a1b21", "#23252c", "#2a2c33"),
        ("#4a90ff", "#4a9cff", "#6aa6ff", "#3a4d6e")),
    "dark_purple": _dark(
        ("#211a2e", "#170f22", "#1c1528", "#2c2140", "#3d2c56"),
        ("#b06bff", "#c085ff", "#d4aaff", "#4a2e70")),
    "dark_green": _dark(
        ("#14231c", "#0d1a14", "#112018", "#1c3327", "#24503a"),
        ("#35d98f", "#5ce8a6", "#8cf0c0", "#1f5c3f")),
    "dark_red": _dark(
        ("#2c141d", "#200e15", "#271219", "#3d1b26", "#5c2536"),
        ("#ff4f6b", "#ff7086", "#ff9aab", "#6e1f30")),
    "dark_teal": _dark(
        ("#10262a", "#0a1c1f", "#0f2226", "#1a3a3e", "#235055"),
        ("#2fd0d1", "#57dede", "#8ceaea", "#1c565a")),
    "dark_orange": _dark(
        ("#2a1d10", "#1f150a", "#26190d", "#3d2a15", "#5c4020"),
        ("#ff9a3c", "#ffb066", "#ffc98f", "#6e4420")),
    "dark_fusion_gray": _dark(
        ("#202124", "#18191b", "#1c1d20", "#2a2b2e", "#34353a"),
        ("#6a90c9", "#82a3d6", "#a3bfe6", "#35506e"), "#4a4b52"),
    "grey_matter": _dark(
        ("#232323", "#1a1a1a", "#1f1f1f", "#2e2e2e", "#3a3a3a"),
        ("#9a9a9a", "#b5b5b5", "#cfcfcf", "#3a3a3a"), "#505050"),
    "untouched_lagoon": _light(
        ("#eef2f0", "#e2e9e6", "#e7ece9", "#d7e0dc", "#c3d0cb"), "#a9bab3",
        ("#3f8f8a", "#5aa8a2", "#82c4bd", "#1f5350")),
    "baby_pastel": _light(
        ("#fdf1f5", "#fbe4ec", "#fce8ef", "#f8d7e3", "#f0c2d4"), "#e3a8c1",
        ("#e0609a", "#ea7fae", "#f2a3c7", "#a6396d")),
    "pizza_time": _light(
        ("#fbf3e6", "#f3e6cf", "#f7ecdb", "#ecdcbd", "#ddc79c"), "#c9ac7c",
        ("#c2703a", "#d3894f", "#e3aa78", "#8a4b21")),
    "pcsx2_light": _light(
        ("#f5f7fb", "#e9eef7", "#eef2f9", "#dde5f2", "#c7d3e6"), "#aebdd6",
        ("#2f6fed", "#4a84f0", "#7aa5f5", "#1a56c4")),
    "scarlet_devil": _dark(
        ("#24141f", "#190d16", "#1f111b", "#33202c", "#4d2c40"),
        ("#d6386f", "#e35a8a", "#ef85ac", "#7a1f45"), "#64384f"),
    "violet_angel": _dark(
        ("#1a1830", "#121022", "#171528", "#262143", "#383060"),
        ("#7c6bff", "#9585ff", "#b6acff", "#3d3480"), "#4c4380"),
    "cobalt_sky": _dark(
        ("#0f1c2e", "#0a1420", "#0d1826", "#16283f", "#1f3a56"),
        ("#2f8fe0", "#4fa3ea", "#7fc0f2", "#1a5085"), "#2c4d6e"),
    "amoled": _dark(
        _AMOLED_BGS, ("#3d8bff", "#5c9fff", "#8ebeff", "#1c4a86"), "#333333"),
    "amoled_purple": _dark(
        _AMOLED_BGS, ("#b06bff", "#c085ff", "#d4aaff", "#4a2e70"), "#333333"),
    "ruby": _dark(
        ("#120608", "#0a0203", "#0f0507", "#1e0b0e", "#331216"),
        ("#e8384f", "#ee5c70", "#f38b98", "#7a1a26"), "#4a1a20"),
    "sapphire": _dark(
        ("#050a12", "#02060b", "#04080f", "#0c1a29", "#142943"),
        ("#2f7fe0", "#4f97ea", "#7fb8f2", "#163f70"), "#1d3a5c"),
    "emerald": _dark(
        ("#051209", "#020a05", "#040e08", "#0c2013", "#143a22"),
        ("#2fd177", "#52dc8f", "#82e8ae", "#17603a"), "#1c4e2e"),
}

# (id guardado en mamexrd.ini, nombre mostrado). Mismo orden que snes9xrd.
THEMES: List[Tuple[str, str]] = [
    ("system", "Follow System"),
    ("light", "Light"),
    ("dark_blue", "Dark Fusion (Blue)"),
    ("dark_purple", "Dark (Purple)"),
    ("dark_green", "Dark (Green)"),
    ("dark_red", "Dark (Red)"),
    ("dark_teal", "Dark (Teal)"),
    ("dark_orange", "Dark (Orange)"),
    ("dark_fusion_gray", "Dark Fusion (Gray)"),
    ("grey_matter", "Grey Matter (Gray)"),
    ("untouched_lagoon", "Untouched Lagoon (Grayish Green/Blue)"),
    ("baby_pastel", "Baby Pastel (Pink)"),
    ("pizza_time", "Pizza Time! (Brown-ish/Creamy White)"),
    ("pcsx2_light", "Blue Cloud (White/Blue)"),
    ("scarlet_devil", "Scarlet Devil (Red/Purple)"),
    ("violet_angel", "Violet Angel (Blue/Purple)"),
    ("cobalt_sky", "Cobalt Sky (Blue)"),
    ("amoled", "AMOLED (Black)"),
    ("amoled_purple", "AMOLED (Black/Purple)"),
    ("ruby", "Ruby (Black/Red)"),
    ("sapphire", "Sapphire (Black/Blue)"),
    ("emerald", "Emerald (Black/Green)"),
]

_current_colors: ThemeColors = _PALETTES[DEFAULT_THEME_ID]


def is_valid_theme_id(theme_id: str) -> bool:
    return any(theme_id == known_id for known_id, _ in THEMES)


def _resolve_theme_id(app: QApplication, theme_id: str) -> str:
    """'system' solo elige entre nuestro tema Light y Dark (Blue) según el SO."""
    if theme_id != "system":
        return theme_id
    try:
        prefers_light = app.styleHints().colorScheme() != Qt.ColorScheme.Dark
    except AttributeError:
        prefers_light = False
    return "light" if prefers_light else DEFAULT_THEME_ID


def current_colors() -> ThemeColors:
    """Colores del tema aplicado actualmente (para widgets con estilo propio)."""
    return _current_colors


def _build_palette(c: ThemeColors) -> QPalette:
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: c.bg_window,
        QPalette.ColorRole.WindowText: c.text_bright,
        QPalette.ColorRole.Base: c.bg_panel,
        QPalette.ColorRole.AlternateBase: c.bg_alt,
        QPalette.ColorRole.Text: c.text,
        QPalette.ColorRole.Button: c.bg_elevated,
        QPalette.ColorRole.ButtonText: c.text_bright,
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Highlight: c.accent_dark,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: c.bg_panel,
        QPalette.ColorRole.ToolTipText: c.text,
        QPalette.ColorRole.PlaceholderText: c.text_muted,
        QPalette.ColorRole.Link: c.accent_light,
        QPalette.ColorRole.LinkVisited: c.accent_lighter,
        QPalette.ColorRole.Light: c.border_light,
        QPalette.ColorRole.Mid: c.border,
        QPalette.ColorRole.Dark: QColor(c.bg_window).darker(130).name(),
        QPalette.ColorRole.Shadow: QColor(c.bg_window).darker(160).name(),
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))

    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.PlaceholderText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c.text_disabled))
    return palette


def _render_qss(c: ThemeColors) -> str:
    tokens = {name.upper(): value for name, value in c.__dict__.items()}
    return re.sub(r"@([A-Z_]+)@", lambda m: tokens.get(m.group(1), m.group(0)), THEME_QSS)


def apply_theme(app: QApplication, theme_id: str) -> None:
    """Aplica paleta y hoja de estilos del tema; se puede llamar en caliente."""
    global _current_colors
    resolved = _resolve_theme_id(app, theme_id)
    colors = _PALETTES.get(resolved, _PALETTES[DEFAULT_THEME_ID])

    app.setStyle("Fusion")
    app.setPalette(_build_palette(colors))
    app.setStyleSheet(_render_qss(colors))
    _current_colors = colors


THEME_QSS = """
/* Plantilla base MAMEXrd. Los @TOKENS@ se sustituyen por tema en apply_theme(). */

QMainWindow, QDialog {
    background-color: @BG_WINDOW@;
    color: @TEXT@;
}

QWidget {
    font-family: 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif;
    font-size: 10pt;
    color: @TEXT@;
}

QToolTip {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    border: 1px solid @BORDER@;
    padding: 4px 8px;
}

/* Panel Lateral y Contenedores */
QFrame#sidebarFrame, QFrame#mediaFrame {
    background-color: @BG_PANEL@;
    border-radius: 8px;
    border: 1px solid @BORDER@;
}

/* Barra de Búsqueda */
QLineEdit#searchBar {
    background-color: @BG_PANEL@;
    border: 1px solid @BORDER@;
    border-radius: 6px;
    padding: 8px 14px;
    color: @TEXT_BRIGHT@;
    font-size: 10.5pt;
}

QLineEdit#searchBar:focus {
    border: 1px solid @ACCENT@;
    background-color: @BG_ELEVATED@;
}

/* Botones */
QPushButton {
    background-color: @BG_ELEVATED@;
    color: @TEXT@;
    border: 1px solid @BORDER@;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: bold;
}

QPushButton:hover {
    background-color: @BORDER@;
    color: @TEXT_BRIGHT@;
    border-color: @ACCENT@;
}

QPushButton:pressed {
    background-color: @BG_ALT@;
}

QPushButton:disabled {
    color: @TEXT_DISABLED@;
    background-color: @BG_ALT@;
    border-color: @BG_ELEVATED@;
}

QPushButton#launchBtn {
    background-color: #10b981;
    border: none;
    color: #ffffff;
    font-size: 11pt;
    padding: 10px 24px;
}

QPushButton#launchBtn:hover {
    background-color: #059669;
}

/* Tabla y árboles: selectores explícitos, sin depender del estilo Windows */
QTableView, QTreeView, QTreeWidget, QListWidget {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    gridline-color: @BORDER@;
    border: 1px solid @BORDER@;
    border-radius: 8px;
    selection-background-color: @ACCENT_DARK@;
    selection-color: #ffffff;
    alternate-background-color: @BG_ALT@;
}

QTextEdit, QPlainTextEdit {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    border: 1px solid @BORDER@;
    selection-background-color: @ACCENT_DARK@;
    selection-color: #ffffff;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: @BG_ELEVATED@;
    color: @TEXT@;
    border: 1px solid @BORDER_LIGHT@;
    border-radius: 4px;
    selection-background-color: @ACCENT_DARK@;
    selection-color: #ffffff;
}

QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: @ACCENT@;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color: @TEXT_DISABLED@;
    background-color: @BG_ALT@;
    border-color: @BG_ELEVATED@;
}

QComboBox QAbstractItemView {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    border: 1px solid @BORDER@;
    selection-background-color: @ACCENT_DARK@;
    selection-color: #ffffff;
}

QGroupBox {
    border: 1px solid @BORDER@;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 10px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 8px;
    padding: 0 4px;
    color: @TEXT_BRIGHT@;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid @BORDER_LIGHT@;
    border-radius: 3px;
    background-color: @BG_PANEL@;
}

QCheckBox::indicator:hover {
    border-color: @ACCENT@;
}

QCheckBox::indicator:checked {
    background-color: @ACCENT@;
    border-color: @ACCENT@;
}

QCheckBox::indicator:disabled {
    border-color: @BORDER@;
    background-color: @BG_ALT@;
}

QCheckBox:disabled {
    color: @TEXT_DISABLED@;
}

/* Menús */
QMenuBar {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    border-bottom: 1px solid @BORDER@;
}

QMenuBar::item {
    padding: 6px 12px;
    background: transparent;
}

QMenuBar::item:selected {
    background-color: @BORDER@;
    color: @TEXT_BRIGHT@;
}

QMenu {
    background-color: @BG_PANEL@;
    color: @TEXT@;
    border: 1px solid @BORDER@;
    padding: 4px;
}

QMenu::item {
    padding: 6px 22px 6px 26px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: @BORDER@;
    color: @TEXT_BRIGHT@;
}

QMenu::item:disabled {
    color: @TEXT_DISABLED@;
}

QMenu::indicator {
    width: 14px;
    height: 14px;
    left: 6px;
    border: 1px solid @BORDER_LIGHT@;
    border-radius: 7px;
    background-color: @BG_ALT@;
}

QMenu::indicator:non-exclusive {
    border-radius: 3px;
}

QMenu::indicator:checked {
    background-color: @ACCENT@;
    border-color: @ACCENT@;
}

QMenu::separator {
    height: 1px;
    background: @BORDER_LIGHT@;
    margin: 5px 8px;
}

QStatusBar, QToolBar {
    background-color: @BG_WINDOW@;
    color: @TEXT@;
}

QStatusBar {
    background-color: @BG_PANEL@;
    color: @TEXT_MUTED@;
    border-top: 1px solid @BORDER@;
}

QToolBar {
    border: none;
    spacing: 4px;
}

QHeaderView::section {
    background-color: @BG_PANEL@;
    color: @TEXT_MUTED@;
    padding: 8px;
    border: none;
    border-bottom: 2px solid @BORDER@;
    border-right: 1px dotted @BORDER@;
    font-weight: bold;
}

QTableCornerButton::section {
    background-color: @BG_PANEL@;
    border: none;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid @BORDER@;
    background-color: @BG_PANEL@;
    border-radius: 6px;
}

QTabBar::tab {
    background-color: @BG_ALT@;
    color: @TEXT_MUTED@;
    padding: 8px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
}

QTabBar::tab:hover {
    color: @TEXT_BRIGHT@;
}

QTabBar::tab:selected {
    background-color: @BG_PANEL@;
    color: @ACCENT@;
    border-bottom: 2px solid @ACCENT@;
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
    background: @BG_ALT@;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: @BORDER_LIGHT@;
    min-height: 20px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: @ACCENT@;
}

QScrollBar:horizontal {
    background: @BG_ALT@;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: @BORDER_LIGHT@;
    min-width: 20px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background: @ACCENT@;
}

QScrollBar::add-line, QScrollBar::sub-line {
    background: none;
    border: none;
    width: 0;
    height: 0;
}

QSlider::groove:horizontal {
    background-color: @BG_ALT@;
    height: 4px;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    background-color: @ACCENT@;
    width: 14px;
    height: 14px;
    margin: -6px 0;
    border-radius: 7px;
}

QSlider::handle:horizontal:hover {
    background-color: @ACCENT_LIGHTER@;
}

QSlider::sub-page:horizontal {
    background-color: @ACCENT_DARK@;
    border-radius: 2px;
}
"""
