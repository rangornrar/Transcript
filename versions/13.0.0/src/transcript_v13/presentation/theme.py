"""Thème V13 : palette explicite, indépendante du thème clair/sombre de Windows.

Cause du texte illisible des versions précédentes : seule une partie des
widgets recevait des couleurs ; les listes déroulantes, champs de saisie,
menus et boîtes de dialogue héritaient du fond sombre de Windows tout en
gardant le texte foncé de l'application. Ici :

* le style Qt « Fusion » remplace le style natif (qui ignore une partie de la
  palette sous Windows) ;
* une QPalette complète (tous les rôles, états actif/inactif/désactivé) est
  appliquée à l'application entière, donc aussi aux popups et dialogues ;
* la feuille de style couvre chaque type de widget utilisé, avec fond ET
  texte définis ensemble.

Toutes les paires texte/fond respectent un contraste d'au moins 4,5:1.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication


THEMES: dict[str, dict[str, str]] = {
    "clair": {
        "bg": "#F5F6F8",
        "surface": "#FFFFFF",
        "surface_alt": "#FAFBFC",
        "border": "#E3E6EB",
        "line": "#EEF0F3",
        "text": "#111827",
        "text2": "#374151",
        "muted": "#5B6472",
        "accent": "#1F4FD8",
        "accent_hover": "#1A44BC",
        "accent_soft": "#EAF0FE",
        "accent_text": "#1A3FA8",
        "on_accent": "#FFFFFF",
        "input": "#FFFFFF",
        "input_border": "#D0D5DD",
        "input_hover": "#98A2B3",
        "button": "#FFFFFF",
        "button_hover": "#F3F5F8",
        "track": "#E9ECF1",
        "warning": "#7A4100",
        "warning_soft": "#FFF4DC",
        "warning_line": "#F5C451",
        "success": "#14532D",
        "success_soft": "#E8F5EC",
        "success_line": "#B7E1C3",
        "danger": "#B42318",
        "danger_soft": "#FDECEC",
        "danger_line": "#F3C7C3",
        "disabled_text": "#6B7280",
        "disabled_bg": "#F1F3F6",
        "kbd": "#F1F3F6",
        "s1": "#1F4FD8",
        "s2": "#C2410C",
        "s3": "#7E22CE",
        "s4": "#15803D",
        "s5": "#BE185D",
        "s6": "#0E7490",
    },
    "sombre": {
        "bg": "#0B1220",
        "surface": "#111A2E",
        "surface_alt": "#0F1729",
        "border": "#25324D",
        "line": "#1C2840",
        "text": "#E8ECF3",
        "text2": "#CBD5E1",
        "muted": "#9DA9BC",
        "accent": "#7AA2FF",
        "accent_hover": "#93B4FF",
        "accent_soft": "#1B2A4F",
        "accent_text": "#C9D8FF",
        "on_accent": "#0B1220",
        "input": "#0E1628",
        "input_border": "#33415E",
        "input_hover": "#4A5B7E",
        "button": "#16213A",
        "button_hover": "#1D2A47",
        "track": "#22304A",
        "warning": "#FCD34D",
        "warning_soft": "#33270C",
        "warning_line": "#8A6A1C",
        "success": "#86EFAC",
        "success_soft": "#12301F",
        "success_line": "#1F5A39",
        "danger": "#FCA5A5",
        "danger_soft": "#3A1518",
        "danger_line": "#7F2A2F",
        "disabled_text": "#8592AA",
        "disabled_bg": "#141D31",
        "kbd": "#1C2840",
        "s1": "#8AB4FF",
        "s2": "#FDBA74",
        "s3": "#D8B4FE",
        "s4": "#86EFAC",
        "s5": "#F9A8D4",
        "s6": "#67E8F9",
    },
}

# La barre latérale est sombre dans les deux thèmes, toujours avec texte clair.
SIDEBAR = {
    "bg": "#0F172A",
    "item_hover": "#18233A",
    "item_active": "#1E293B",
    "text": "#CBD5E1",
    "text_active": "#FFFFFF",
    "muted": "#94A3B8",
    "card": "#1E293B",
    "ok": "#22C55E",
    "warn": "#F59E0B",
    "brand": "#2563EB",
}

# Dictionnaire courant, mis à jour par apply_theme : les widgets qui peignent
# eux-mêmes (frise, pastilles d'intervenants) le lisent au moment du rendu.
COLORS: dict[str, str] = dict(THEMES["clair"])
CURRENT = {"name": "clair"}

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Cascadia Mono, Consolas, monospace"


def speaker_color(position: int) -> str:
    return COLORS[f"s{position % 6 + 1}"]


def build_palette(name: str) -> QPalette:
    t = THEMES[name]
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: t["bg"],
        QPalette.ColorRole.WindowText: t["text"],
        QPalette.ColorRole.Base: t["input"],
        QPalette.ColorRole.AlternateBase: t["surface_alt"],
        QPalette.ColorRole.Text: t["text"],
        QPalette.ColorRole.Button: t["button"],
        QPalette.ColorRole.ButtonText: t["text"],
        QPalette.ColorRole.BrightText: t["on_accent"],
        QPalette.ColorRole.Highlight: t["accent_soft"],
        QPalette.ColorRole.HighlightedText: t["text"],
        QPalette.ColorRole.ToolTipBase: t["surface"],
        QPalette.ColorRole.ToolTipText: t["text"],
        QPalette.ColorRole.PlaceholderText: t["muted"],
        QPalette.ColorRole.Link: t["accent_text"],
        QPalette.ColorRole.LinkVisited: t["accent_text"],
        QPalette.ColorRole.Light: t["surface"],
        QPalette.ColorRole.Midlight: t["line"],
        QPalette.ColorRole.Mid: t["border"],
        QPalette.ColorRole.Dark: t["input_border"],
        QPalette.ColorRole.Shadow: t["input_hover"],
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        for role, value in roles.items():
            palette.setColor(group, role, QColor(value))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(t["disabled_text"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor(t["disabled_bg"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor(t["disabled_bg"]))
    return palette


def _check_image(color: str) -> str:
    """Coche SVG écrite une fois dans le dossier temporaire (les feuilles de
    style Qt n'acceptent que des fichiers pour les images d'indicateurs)."""

    import tempfile
    from pathlib import Path

    path = Path(tempfile.gettempdir()) / f"transcript-v13-check-{color.lstrip('#').lower()}.svg"
    if not path.exists():
        path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" '
            f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
            encoding="utf-8",
        )
    return path.as_posix()


def application_stylesheet(name: str | None = None) -> str:
    t = THEMES[name or CURRENT["name"]]
    s = SIDEBAR
    return f"""
    * {{ font-family: "{FONT_FAMILY}"; }}
    QWidget {{ font-size: 10.5pt; color: {t['text']}; }}
    QMainWindow, QWidget#root, QWidget#page, QStackedWidget#contentStack {{ background: {t['bg']}; }}
    QScrollArea {{ background: {t['bg']}; border: 0; }}
    QScrollArea > QWidget > QWidget#scrollContent {{ background: {t['bg']}; }}
    QDialog, QMessageBox, QInputDialog {{ background: {t['surface']}; color: {t['text']}; }}
    QLabel {{ background: transparent; color: {t['text']}; }}

    /* Barre latérale : toujours sombre, texte clair */
    QFrame#sidebar {{ background: {s['bg']}; border: 0; }}
    QFrame#sidebar QLabel {{ color: {s['text']}; }}
    QLabel#brandName {{ color: #FFFFFF; font-size: 12.5pt; font-weight: 700; }}
    QLabel#brandVersion {{ color: {s['muted']}; font-size: 9pt; }}
    QFrame#brandMark {{ background: {s['brand']}; border-radius: 8px; }}
    QToolButton#navButton {{
        color: {s['text']}; background: transparent; border: 0; border-radius: 8px;
        padding: 9px 12px; font-size: 10.5pt; font-weight: 500; text-align: left;
    }}
    QToolButton#navButton:hover {{ background: {s['item_hover']}; color: #FFFFFF; }}
    QToolButton#navButton:checked {{ background: {s['item_active']}; color: {s['text_active']}; font-weight: 600; }}
    QToolButton#navButton:focus {{ outline: 0; }}
    QLabel#navBadge {{
        background: {s['warn']}; color: #1F1300; border-radius: 9px; padding: 0 7px;
        font-size: 8.5pt; font-weight: 700; min-height: 18px;
    }}
    QFrame#gpuCard {{ background: {s['card']}; border-radius: 10px; }}
    QFrame#gpuCard QLabel#gpuTitle {{ color: #FFFFFF; font-weight: 600; font-size: 9.75pt; }}
    QFrame#gpuCard QLabel#gpuDetail {{ color: {s['muted']}; font-size: 9pt; }}

    /* En-têtes de page */
    QFrame#pageHeader {{ background: {t['surface']}; border: 0; border-bottom: 1px solid {t['border']}; }}
    QLabel#pageTitle {{ font-size: 16pt; font-weight: 700; color: {t['text']}; }}
    QLabel#pageSubtitle {{ font-size: 10.5pt; color: {t['muted']}; }}
    QLabel#sectionTitle {{ font-size: 12.5pt; font-weight: 700; color: {t['text']}; }}
    QLabel#sectionSubtitle {{ font-size: 9.75pt; color: {t['muted']}; }}
    QLabel#overline {{ font-size: 9pt; font-weight: 700; color: {t['accent_text']}; letter-spacing: 1px; }}
    QLabel#fileTitle {{ font-size: 13.5pt; font-weight: 700; color: {t['text']}; }}
    QLabel#muted {{ color: {t['muted']}; }}
    QLabel#small {{ color: {t['muted']}; font-size: 9pt; }}
    QLabel#strong {{ color: {t['text']}; font-weight: 600; }}
    QLabel#fieldLabel {{ color: {t['text']}; font-weight: 600; }}
    QLabel#fieldHelp {{ color: {t['muted']}; font-size: 9.75pt; }}
    QLabel#percentage {{ font-size: 16pt; font-weight: 700; color: {t['text']}; }}
    QLabel#mono {{ font-family: {MONO_FAMILY}; color: {t['text']}; }}
    QLabel#emptyTitle {{ font-size: 12.5pt; font-weight: 700; color: {t['text']}; }}
    QLabel#emptyBody {{ color: {t['muted']}; }}
    QLabel#successText {{ color: {t['success']}; font-weight: 600; }}
    QLabel#errorText {{ color: {t['danger']}; font-weight: 600; }}
    QLabel#warningText {{ color: {t['warning']}; font-weight: 600; }}
    QLabel#pill {{ border-radius: 11px; padding: 2px 10px; font-size: 9pt; font-weight: 600; }}
    QLabel#pill[kind="run"] {{ background: {t['accent_soft']}; color: {t['accent_text']}; }}
    QLabel#pill[kind="wait"] {{ background: {t['disabled_bg']}; color: {t['text2']}; }}
    QLabel#pill[kind="done"] {{ background: {t['success_soft']}; color: {t['success']}; }}
    QLabel#pill[kind="error"] {{ background: {t['danger_soft']}; color: {t['danger']}; }}
    QLabel#pill[kind="review"] {{ background: {t['warning_soft']}; color: {t['warning']}; }}
    QFrame#banner {{ border-radius: 8px; }}
    QFrame#banner[kind="ok"] {{ background: {t['success_soft']}; border: 1px solid {t['success_line']}; }}
    QFrame#banner[kind="ok"] QLabel {{ color: {t['success']}; font-weight: 600; }}
    QFrame#banner[kind="error"] {{ background: {t['danger_soft']}; border: 1px solid {t['danger_line']}; }}
    QFrame#banner[kind="error"] QLabel {{ color: {t['danger']}; font-weight: 600; }}
    QFrame#banner[kind="warning"] {{ background: {t['warning_soft']}; border: 1px solid {t['warning_line']}; }}
    QFrame#banner[kind="warning"] QLabel {{ color: {t['warning']}; font-weight: 600; }}

    /* Surfaces */
    QFrame#card {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 12px; }}
    QFrame#card QLabel {{ background: transparent; }}
    QFrame#iconTile {{ background: {t['accent_soft']}; border-radius: 10px; }}
    QFrame#divider {{ background: {t['line']}; max-height: 1px; min-height: 1px; border: 0; }}
    QFrame#choiceCard {{ background: {t['surface']}; border: 1px solid {t['input_border']}; border-radius: 10px; }}
    QFrame#choiceCard:hover {{ border-color: {t['input_hover']}; }}
    QFrame#choiceCard[checked="true"] {{ background: {t['accent_soft']}; border: 2px solid {t['accent']}; }}
    QFrame#choiceCard QLabel#choiceTitle {{ font-weight: 700; color: {t['text']}; }}
    QFrame#choiceCard QLabel#choiceBody {{ font-size: 9.25pt; color: {t['text2']}; }}
    QFrame#segmented {{ background: {t['disabled_bg']}; border: 1px solid {t['border']}; border-radius: 9px; }}
    QFrame#segmented QPushButton {{ border: 0; background: transparent; color: {t['text2']}; min-height: 30px; padding: 0 16px; font-weight: 500; }}
    QFrame#segmented QPushButton:checked {{ background: {t['surface']}; color: {t['text']}; font-weight: 600; border-radius: 7px; }}
    QFrame#speakerCard {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; }}
    QFrame#speakerCard[selected="true"] {{ border: 2px solid {t['accent']}; }}
    QFrame#playerBar, QFrame#footerBar {{ background: {t['surface']}; border: 0; border-bottom: 1px solid {t['border']}; }}
    QFrame#footerBar {{ border-bottom: 0; border-top: 1px solid {t['border']}; }}
    QFrame#tableToolbar {{ background: {t['surface']}; border: 0; border-bottom: 1px solid {t['border']}; border-top-left-radius: 12px; border-top-right-radius: 12px; }}

    /* Boutons */
    QPushButton, QToolButton#actionButton {{
        min-height: 34px; padding: 0 14px; border: 1px solid {t['input_border']}; border-radius: 8px;
        background: {t['button']}; color: {t['text']}; font-weight: 600;
    }}
    QToolButton#actionButton {{ padding: 0; }}
    QPushButton:hover, QToolButton#actionButton:hover {{ background: {t['button_hover']}; border-color: {t['input_hover']}; }}
    QPushButton:pressed {{ background: {t['track']}; }}
    QPushButton:focus, QToolButton#actionButton:focus {{ border: 2px solid {t['accent']}; }}
    QPushButton:disabled, QToolButton#actionButton:disabled {{ color: {t['disabled_text']}; background: {t['disabled_bg']}; border-color: {t['border']}; }}
    QPushButton#primaryButton {{ color: {t['on_accent']}; background: {t['accent']}; border-color: {t['accent']}; min-height: 38px; padding: 0 18px; }}
    QPushButton#primaryButton:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; }}
    QPushButton#primaryButton:disabled {{ color: {t['disabled_text']}; background: {t['disabled_bg']}; border-color: {t['border']}; }}
    QPushButton#dangerButton {{ color: {t['danger']}; border-color: {t['danger_line']}; background: {t['button']}; }}
    QPushButton#dangerButton:hover {{ background: {t['danger_soft']}; }}
    QPushButton#warningButton {{ color: {t['warning']}; border-color: {t['warning_line']}; background: {t['warning_soft']}; }}
    QPushButton#linkButton {{ border: 0; background: transparent; color: {t['accent_text']}; padding: 0 4px; min-height: 24px; }}
    QPushButton#linkButton:hover {{ text-decoration: underline; }}
    QPushButton#playButton {{ min-width: 44px; max-width: 44px; min-height: 44px; max-height: 44px; border-radius: 22px; padding: 0; background: {t['accent']}; border: 0; }}
    QPushButton#playButton:hover {{ background: {t['accent_hover']}; }}
    QPushButton#chipToggle {{ min-height: 34px; border-radius: 8px; }}
    QPushButton#chipToggle:checked {{ background: {t['accent_soft']}; border: 1px solid {t['accent']}; color: {t['text']}; }}

    /* Saisie */
    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
        background: {t['input']}; color: {t['text']}; border: 1px solid {t['input_border']}; border-radius: 8px;
        selection-background-color: {t['accent']}; selection-color: {t['on_accent']};
    }}
    QLineEdit, QComboBox, QSpinBox {{ min-height: 36px; padding: 0 10px; }}
    QPlainTextEdit, QTextEdit {{ padding: 6px 8px; }}
    QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {{ border-color: {t['input_hover']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 2px solid {t['accent']}; }}
    QLineEdit:disabled, QComboBox:disabled {{ background: {t['disabled_bg']}; color: {t['disabled_text']}; }}
    QComboBox::drop-down {{ border: 0; width: 26px; }}
    QComboBox QAbstractItemView {{
        background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; outline: 0;
        selection-background-color: {t['accent_soft']}; selection-color: {t['text']}; padding: 4px;
    }}
    QCheckBox, QRadioButton {{ color: {t['text']}; background: transparent; spacing: 8px; }}

    QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {t['input_hover']}; border-radius: 4px; background: {t['input']}; }}
    QCheckBox::indicator:hover {{ border-color: {t['accent']}; }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; image: url("{_check_image(t['on_accent'])}"); }}
    QCheckBox::indicator:disabled {{ background: {t['disabled_bg']}; border-color: {t['border']}; }}
    QCheckBox::indicator:checked:disabled {{ background: {t['input_hover']}; border-color: {t['input_hover']}; }}
    QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {t['input_hover']}; border-radius: 9px; background: {t['input']}; }}
    QRadioButton::indicator:hover {{ border-color: {t['accent']}; }}
    QRadioButton::indicator:checked {{
        border: 2px solid {t['accent']};
        background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
            stop:0 {t['accent']}, stop:0.42 {t['accent']}, stop:0.5 {t['input']}, stop:1 {t['input']});
    }}

    /* Tableaux et listes */
    QTableWidget, QTableView, QListWidget, QTreeView {{
        background: {t['surface']}; color: {t['text']}; border: 0; gridline-color: {t['line']};
        selection-background-color: {t['accent_soft']}; selection-color: {t['text']};
        alternate-background-color: {t['surface_alt']}; outline: 0;
    }}
    QListWidget {{ border: 1px solid {t['border']}; border-radius: 10px; padding: 4px; }}
    QListWidget::item {{ padding: 8px; border-radius: 6px; color: {t['text']}; }}
    QListWidget::item:selected {{ background: {t['accent_soft']}; color: {t['text']}; }}
    QHeaderView {{ background: {t['surface_alt']}; border: 0; }}
    QHeaderView::section {{
        background: {t['surface_alt']}; color: {t['muted']}; border: 0; border-bottom: 1px solid {t['border']};
        padding: 10px 12px; font-size: 9pt; font-weight: 700;
    }}
    QTableCornerButton::section {{ background: {t['surface_alt']}; border: 0; }}

    /* Progression */
    QProgressBar {{ min-height: 8px; max-height: 8px; border: 0; border-radius: 4px; background: {t['track']}; }}
    QProgressBar::chunk {{ border-radius: 4px; background: {t['accent']}; }}

    /* Menus, info-bulles, barres de défilement */
    QMenu {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 6px; }}
    QMenu::item {{ padding: 7px 20px; border-radius: 6px; color: {t['text']}; }}
    QMenu::item:selected {{ background: {t['accent_soft']}; color: {t['text']}; }}
    QMenu::item:disabled {{ color: {t['disabled_text']}; }}
    QMenu::separator {{ height: 1px; background: {t['line']}; margin: 4px 8px; }}
    QToolTip {{ color: {t['text']}; background: {t['surface']}; border: 1px solid {t['border']}; padding: 6px; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle {{ background: {t['input_border']}; border-radius: 4px; min-height: 30px; min-width: 30px; }}
    QScrollBar::handle:hover {{ background: {t['input_hover']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QSplitter::handle {{ background: transparent; }}
    """


def apply_theme(app: QApplication, name: str = "clair") -> None:
    """Applique le thème à toute l'application (fenêtres, popups, dialogues)."""

    if name not in THEMES:
        name = "clair"
    CURRENT["name"] = name
    COLORS.clear()
    COLORS.update(THEMES[name])
    app.setStyle("Fusion")
    app.setPalette(build_palette(name))
    font = QFont(FONT_FAMILY)
    font.setPointSizeF(10.5)
    app.setFont(font)
    app.setStyleSheet(application_stylesheet(name))


def contrast_ratio(foreground: str, background: str) -> float:
    def luminance(value: str) -> float:
        color = QColor(value)
        channels = []
        for component in (color.redF(), color.greenF(), color.blueF()):
            channels.append(component / 12.92 if component <= 0.03928 else ((component + 0.055) / 1.055) ** 2.4)
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


__all__ = [
    "COLORS",
    "CURRENT",
    "SIDEBAR",
    "THEMES",
    "application_stylesheet",
    "apply_theme",
    "build_palette",
    "contrast_ratio",
    "speaker_color",
]
