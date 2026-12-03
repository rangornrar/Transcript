"""Visual tokens and application stylesheet for the native V12 interface."""

from __future__ import annotations


COLORS = {
    "navy": "#102B46",
    "navy_soft": "#1E4B70",
    "blue": "#0878D1",
    "blue_soft": "#EAF4FE",
    "cyan": "#19B9C2",
    "canvas": "#F2F6F9",
    "surface": "#FFFFFF",
    "surface_muted": "#F7F9FB",
    "border": "#DCE4EB",
    "text": "#102A43",
    "muted": "#60748A",
    "danger": "#E3262E",
    "danger_soft": "#FFF0F1",
    "success": "#1BAA67",
    "success_soft": "#E9F8F1",
    "warning": "#B7791F",
}


def application_stylesheet() -> str:
    """Return the complete light desktop theme used by :class:`MainWindow`."""

    c = COLORS
    return f"""
    QMainWindow, QWidget#root {{ background: {c['canvas']}; color: {c['text']}; }}
    QWidget {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 13.5pt; color: {c['text']}; }}
    QFrame#topBar {{ background: {c['navy']}; border: 0; }}
    QLabel#brand {{ color: white; font-size: 22.5pt; font-weight: 700; }}
    QToolButton#navButton {{
        color: #EAF2F8; background: transparent; border: 0; border-radius: 6px;
        padding: 12px 16px; font-size: 15pt; font-weight: 600;
    }}
    QToolButton#navButton:hover {{ background: #173E61; }}
    QToolButton#navButton:checked {{
        background: {c['navy_soft']}; border-bottom: 3px solid #29A7F3; color: white;
    }}
    QFrame#card {{ background: {c['surface']}; border: 1px solid #E5ECF1; border-radius: 10px; }}
    QLabel#pageTitle {{ font-size: 21pt; font-weight: 700; color: {c['text']}; }}
    QLabel#sectionTitle {{ font-size: 18pt; font-weight: 700; color: {c['text']}; }}
    QLabel#fileTitle {{ font-size: 21pt; font-weight: 700; color: #071C34; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#percentage {{ font-size: 15pt; font-weight: 700; }}
    QLabel#emptyTitle {{ font-size: 14.25pt; font-weight: 700; color: {c['text']}; }}
    QLabel#emptyBody {{ color: {c['muted']}; font-size: 10.5pt; }}
    QLabel#successText {{ color: {c['success']}; font-weight: 700; }}
    QLabel#errorText {{ color: {c['danger']}; font-weight: 700; }}
    QPushButton, QToolButton#actionButton {{
        min-height: 34px; padding: 0 13px; border: 1px solid {c['border']};
        border-radius: 6px; background: white; color: {c['text']}; font-weight: 600;
    }}
    QPushButton:hover, QToolButton#actionButton:hover {{ background: #F2F7FB; border-color: #B9CAD8; }}
    QPushButton#primaryButton {{ color: {c['blue']}; border-color: #9CCDF1; }}
    QPushButton#primaryActionButton {{
        color: white; background: {c['blue']}; border-color: {c['blue']};
        min-height: 38px; padding: 0 18px;
    }}
    QPushButton#primaryActionButton:hover {{ background: #066BB9; border-color: #066BB9; }}
    QPushButton#primaryActionButton:disabled {{
        color: #9EADBA; background: #E3E9EE; border-color: #D1DAE2;
    }}
    QPushButton#dangerButton {{ color: {c['danger']}; border-color: {c['danger']}; background: white; }}
    QPushButton#dangerButton:hover {{ background: {c['danger_soft']}; }}
    QPushButton:disabled {{ color: #9EADBA; background: #EDF1F4; border-color: #D6DEE5; }}
    QProgressBar {{
        min-height: 12px; max-height: 12px; border: 0; border-radius: 6px;
        background: #E4EAF0; text-align: center;
    }}
    QProgressBar::chunk {{ border-radius: 6px; background: {c['cyan']}; }}
    QTableWidget {{
        background: white; color: {c['text']}; border: 0; gridline-color: {c['border']};
        selection-background-color: {c['blue_soft']}; selection-color: {c['text']};
    }}
    QHeaderView::section {{
        background: white; border: 0; border-bottom: 1px solid {c['border']};
        color: #4B6075; padding: 10px 8px; font-weight: 700;
    }}
    QTableWidget::item {{ border-bottom: 1px solid {c['border']}; padding: 8px; }}
    QListWidget, QTextEdit {{
        background: white; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 8px;
    }}
    QFrame#footer {{ background: white; border-top: 1px solid {c['border']}; }}
    QFrame#fileIconContainer {{ background: #EDF2F6; border: 0; border-radius: 8px; }}
    QToolTip {{ color: {c['text']}; background: white; border: 1px solid {c['border']}; padding: 5px; }}
    """
