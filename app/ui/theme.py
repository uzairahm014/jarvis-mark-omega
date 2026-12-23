"""Visual theme for J.A.R.V.I.S. MARK OMEGA."""

CYAN = "#00d4ff"
ICE = "#9be9ff"
BG = "#04070d"
PANEL = "rgba(9, 20, 32, 0.86)"
TEXT = "#e8f4ff"
DIM = "#73899d"
AMBER = "#ffb020"
RED = "#ff4d5a"
GREEN = "#37e6a2"

QSS = """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Bahnschrift", sans-serif; font-size: 13px; color: #e8f4ff; outline: none; }
QWidget { background-color: transparent; }
QMainWindow, QDialog { background-color: #04070d; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QStackedWidget { background-color: transparent; }
QWidget#Root { background: qradialgradient(cx:0.5, cy:-0.05, radius:1.15, fx:0.5, fy:-0.05, stop:0 #0b2638, stop:0.35 #06131f, stop:0.75 #030911, stop:1 #02050a); }

/* ---------- glass panels ---------- */
QWidget#Panel, QFrame#Panel {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(13, 30, 46, 0.92), stop:0.5 rgba(8, 19, 31, 0.92), stop:1 rgba(5, 13, 22, 0.94));
    border: 1px solid rgba(120, 200, 255, 0.14);
    border-top: 1px solid rgba(160, 225, 255, 0.20);
    border-radius: 16px;
}
QFrame#Sidebar {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(11, 26, 40, 0.94), stop:1 rgba(5, 12, 21, 0.96));
    border: 1px solid rgba(120, 200, 255, 0.14);
    border-top: 1px solid rgba(160, 225, 255, 0.22);
    border-radius: 16px;
}
QFrame#PanelPlain { background-color: rgba(8, 19, 31, 0.72); border: 1px solid rgba(120, 200, 255, 0.12); border-radius: 12px; }
QFrame#HeaderStrip {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(9, 24, 38, 0.92), stop:0.5 rgba(6, 16, 27, 0.90), stop:1 rgba(9, 24, 38, 0.92));
    border: 1px solid rgba(120, 200, 255, 0.14);
    border-top: 1px solid rgba(160, 225, 255, 0.22);
    border-radius: 16px;
}
QFrame#Dock {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(9, 24, 38, 0.94), stop:0.5 rgba(6, 16, 27, 0.92), stop:1 rgba(9, 24, 38, 0.94));
    border: 1px solid rgba(120, 200, 255, 0.16);
    border-top: 1px solid rgba(160, 225, 255, 0.24);
    border-radius: 18px;
}
QFrame#MetricCard {
    background-color: rgba(5, 15, 25, 0.72);
    border: 1px solid rgba(120, 200, 255, 0.10);
    border-radius: 12px;
}
QFrame#StageGlow {
    background-color: qradialgradient(cx:0.5, cy:0.45, radius:0.7, fx:0.5, fy:0.45, stop:0 rgba(0, 170, 230, 0.14), stop:0.6 rgba(0, 120, 180, 0.04), stop:1 rgba(0, 0, 0, 0));
    border: none;
}
QFrame#Divider { background-color: rgba(120, 200, 255, 0.10); border: none; max-height: 1px; min-height: 1px; }

/* ---------- typography ---------- */
QLabel#Title { font-size: 17px; font-weight: 800; letter-spacing: 3px; color: #f2fbff; }
QLabel#Subtitle { font-size: 8px; font-weight: 600; letter-spacing: 2px; color: #6d879c; }
QLabel#SectionLabel { font-size: 9px; font-weight: 700; letter-spacing: 2px; color: #8fe9ff; padding-top: 4px; }
QLabel#Dim { color: #73899d; }
QLabel#Cyan { color: #00d4ff; }
QLabel#Clock { font-family: "Cascadia Mono", "Consolas", "JetBrains Mono", monospace; font-size: 11px; letter-spacing: 0.5px; color: #a9d8ef; }
QLabel#PageTitle { font-size: 15px; font-weight: 700; letter-spacing: 4px; color: #f2fbff; }
QLabel#LogoChip {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(0, 212, 255, 0.30), stop:1 rgba(0, 100, 180, 0.22));
    border: 1px solid rgba(110, 225, 255, 0.65);
    border-radius: 11px;
    color: #eaf9ff;
    font-size: 19px;
    font-weight: 800;
}
QLabel#StateChip {
    border: 1px solid rgba(0, 212, 255, 0.42);
    border-radius: 12px;
    padding: 4px 14px;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 2px;
    color: #9be9ff;
    background: rgba(0, 212, 255, 0.08);
}
QLabel#ModelChip {
    border: 1px solid rgba(120, 200, 255, 0.16);
    border-radius: 11px;
    padding: 4px 11px;
    font-size: 9px;
    letter-spacing: 1px;
    color: #8fb2c8;
    background: rgba(6, 18, 30, 0.7);
}
QLabel#MetricValue { font-size: 20px; font-weight: 600; color: #eaf8ff; }
QLabel#MetricLabel { font-size: 9px; font-weight: 700; letter-spacing: 1.5px; color: #73899d; }
QLabel#StatusChip { font-size: 9px; font-weight: 600; letter-spacing: 1.2px; color: #73899d; }
QLabel#ActivityText { color: #a9e6ff; font-size: 12px; }
QLabel#EmptyTitle { font-size: 15px; font-weight: 700; letter-spacing: 3px; color: #bfeaff; }
QLabel#EmptyText { font-size: 12px; color: #73899d; }
QLabel#KeyLabel { font-size: 10px; font-weight: 700; letter-spacing: 1.5px; color: #8fe9ff; }
QLabel#FieldLabel { font-size: 9px; font-weight: 700; letter-spacing: 1.2px; color: #7fa2b8; }

/* ---------- buttons ---------- */
QPushButton {
    background: rgba(0, 212, 255, 0.06);
    border: 1px solid rgba(120, 200, 255, 0.20);
    border-radius: 10px;
    padding: 8px 14px;
    color: #c6e9fb;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.8px;
}
QPushButton:hover { background: rgba(0, 212, 255, 0.16); border-color: rgba(120, 225, 255, 0.55); color: #ffffff; }
QPushButton:pressed { background: rgba(0, 212, 255, 0.28); }
QPushButton:disabled { color: #3f5568; border-color: rgba(120, 200, 255, 0.07); background: rgba(0, 212, 255, 0.015); }
QPushButton#Nav {
    text-align: left;
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    background: transparent;
    padding: 10px 12px;
    color: #93b4ca;
    letter-spacing: 1.4px;
    font-size: 10px;
    font-weight: 600;
    border-radius: 10px;
}
QPushButton#Nav:hover { background: rgba(0, 212, 255, 0.07); color: #eaf8ff; }
QPushButton#Nav[active="true"] {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0, 212, 255, 0.22), stop:1 rgba(0, 212, 255, 0.02));
    border-left: 3px solid #35dcff;
    color: #ffffff;
}
QPushButton#Primary {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3fe0ff, stop:1 #00b4ec);
    border: 1px solid rgba(150, 240, 255, 0.65);
    color: #02141f;
    font-weight: 800;
    letter-spacing: 1px;
    padding: 9px 18px;
}
QPushButton#Primary:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7aeaff, stop:1 #19c6f8); color: #010e16; }
QPushButton#Primary:pressed { background-color: #00a6da; }
QPushButton#Danger { border-color: rgba(255, 77, 90, 0.45); color: #ffb5bb; background: rgba(255, 77, 90, 0.07); }
QPushButton#Danger:hover { background: rgba(255, 77, 90, 0.22); border-color: rgba(255, 120, 130, 0.75); }
QPushButton#HeaderBtn { background: rgba(8, 22, 36, 0.6); border: 1px solid rgba(120, 200, 255, 0.16); border-radius: 9px; padding: 5px 11px; font-size: 9px; font-weight: 600; letter-spacing: 1.2px; color: #9fc0d6; }
QPushButton#HeaderBtn:hover { background: rgba(0, 212, 255, 0.14); color: #ffffff; border-color: rgba(120, 225, 255, 0.5); }
QPushButton#HeaderBtn:checked { background: rgba(255, 176, 32, 0.2); border-color: #ffb020; color: #ffd58a; }
QPushButton#Mini { font-size: 8px; font-weight: 700; letter-spacing: 1px; padding: 4px 9px; border-radius: 7px; }
QPushButton#Mini:checked { color: #9be9ff; border-color: rgba(0, 212, 255, 0.6); background: rgba(0, 212, 255, 0.14); }
QPushButton#Suggestion {
    text-align: left;
    padding: 10px 14px;
    border-radius: 11px;
    font-size: 11px;
    font-weight: 500;
    letter-spacing: 0;
    color: #c6e9fb;
    background: rgba(8, 22, 36, 0.7);
    border: 1px solid rgba(120, 200, 255, 0.14);
}
QPushButton#Suggestion:hover { background: rgba(0, 212, 255, 0.13); border-color: rgba(0, 212, 255, 0.5); color: #ffffff; }
QPushButton#MicButton { border-radius: 21px; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; padding: 0; font-size: 16px; background: rgba(0, 212, 255, 0.08); border: 1px solid rgba(120, 200, 255, 0.28); }
QPushButton#MicButton:hover { background: rgba(0, 212, 255, 0.2); }
QPushButton#MicButton[on="true"] { background: rgba(0, 212, 255, 0.34); border: 1px solid #6fe9ff; color: #ffffff; }
QPushButton#PTT { border-radius: 21px; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; padding: 0; font-size: 14px; background: rgba(0, 212, 255, 0.05); border: 1px solid rgba(120, 200, 255, 0.22); }
QPushButton#PTT:pressed { background: rgba(0, 212, 255, 0.42); border-color: #6fe9ff; }

/* ---------- inputs ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: rgba(4, 13, 22, 0.92);
    border: 1px solid rgba(120, 200, 255, 0.16);
    border-radius: 10px;
    padding: 8px 11px;
    color: #eaf8ff;
    selection-background-color: rgba(0, 212, 255, 0.4);
}
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QComboBox:hover { border-color: rgba(120, 200, 255, 0.34); }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid rgba(0, 212, 255, 0.75); background: rgba(5, 16, 27, 0.96); }
QLineEdit#ChatInput { border-radius: 22px; padding: 11px 18px; font-size: 14px; background: rgba(4, 14, 24, 0.94); border: 1px solid rgba(120, 200, 255, 0.20); }
QLineEdit#ChatInput:focus { border: 1px solid rgba(0, 212, 255, 0.8); background: rgba(5, 17, 28, 0.98); }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: #06131f; border: 1px solid rgba(0, 212, 255, 0.35); selection-background-color: rgba(0, 212, 255, 0.25); color: #eaf8ff; outline: none; }
QTextBrowser { background: transparent; border: none; padding: 4px; }
QListWidget { background: transparent; border: none; }
QListWidget::item { padding: 8px 10px; border-radius: 8px; color: #a9c6da; margin: 1px 0; }
QListWidget::item:selected { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0, 212, 255, 0.20), stop:1 rgba(0, 212, 255, 0.05)); color: #ffffff; }
QListWidget::item:hover { background: rgba(0, 212, 255, 0.08); }
QListWidget#ChatScroll { background: transparent; border: none; }

/* ---------- chat bubbles ---------- */
QFrame#UserBubble {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0f78a8, stop:1 #0a4f80);
    border: 1px solid rgba(140, 230, 255, 0.42);
    border-radius: 14px;
}
QFrame#AssistantBubble {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(13, 32, 48, 0.92), stop:1 rgba(7, 18, 30, 0.92));
    border: 1px solid rgba(120, 200, 255, 0.16);
    border-left: 2px solid #35dcff;
    border-radius: 14px;
}
QFrame#AssistantBubble[error="true"] { border-left: 2px solid #ff4d5a; border-color: rgba(255, 77, 90, 0.45); }
QFrame#AssistantBubble[streaming="true"] { border-left: 2px solid #9be9ff; }
QLabel#Avatar {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(0, 212, 255, 0.30), stop:1 rgba(0, 100, 180, 0.22));
    border: 1px solid rgba(110, 225, 255, 0.6);
    border-radius: 15px;
    color: #eaf9ff;
    font-size: 14px;
    font-weight: 800;
}
QLabel#ChatMeta { font-size: 8px; font-weight: 600; letter-spacing: 1.4px; color: #6d879c; }
QLabel#ChatName { font-size: 9px; font-weight: 700; letter-spacing: 1.8px; color: #6fe6ff; }

/* ---------- scrollbars ---------- */
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 7px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(120, 200, 255, 0.22); border-radius: 3px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: rgba(0, 212, 255, 0.5); }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 7px; }
QScrollBar::handle:horizontal { background: rgba(120, 200, 255, 0.22); border-radius: 3px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: rgba(0, 212, 255, 0.5); }

/* ---------- controls ---------- */
QProgressBar { background: rgba(120, 200, 255, 0.08); border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0088cc, stop:1 #7af0ff); border-radius: 3px; }
QCheckBox { spacing: 8px; color: #cfe8f7; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid rgba(0, 212, 255, 0.45); border-radius: 4px; background: rgba(5, 15, 24, 0.9); }
QCheckBox::indicator:hover { border-color: #6fe9ff; }
QCheckBox::indicator:checked { background: #00c2ec; border-color: #9be9ff; }
QGroupBox {
    border: 1px solid rgba(120, 200, 255, 0.14);
    border-radius: 14px;
    margin-top: 16px;
    padding: 16px 14px 12px 14px;
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(9, 22, 36, 0.85), stop:1 rgba(5, 13, 23, 0.9));
    font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: #8fe9ff; letter-spacing: 1.6px; font-size: 10px; font-weight: 700; }
QTabWidget::pane { border: 1px solid rgba(120, 200, 255, 0.12); border-radius: 14px; top: -1px; background: rgba(6, 16, 27, 0.5); }
QTabBar::tab {
    background: rgba(8, 20, 33, 0.6);
    color: #7f9fb5;
    padding: 8px 15px;
    margin-right: 6px;
    border: 1px solid rgba(120, 200, 255, 0.10);
    border-radius: 10px;
    letter-spacing: 1px;
    font-size: 10px;
    font-weight: 600;
}
QTabBar::tab:hover { color: #d6f2ff; border-color: rgba(120, 200, 255, 0.3); }
QTabBar::tab:selected { color: #ffffff; background: rgba(0, 212, 255, 0.16); border-color: rgba(0, 212, 255, 0.6); }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: rgba(0, 212, 255, 0.18); }
QSlider::groove:horizontal { height: 4px; background: rgba(120, 200, 255, 0.15); border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: #35dcff; border: 1px solid #b9f3ff; }
QSlider::sub-page:horizontal { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0088cc, stop:1 #6ff0ff); border-radius: 2px; }
QToolTip { background: #06131f; color: #dcefff; border: 1px solid rgba(0, 212, 255, 0.4); padding: 6px; border-radius: 6px; }
QMessageBox, QWizard, QWizardPage { background-color: #040c15; }
QMessageBox QLabel, QDialog QLabel { background-color: transparent; }
QTableWidget { background: transparent; border: 1px solid rgba(120, 200, 255, 0.12); border-radius: 10px; gridline-color: rgba(120, 200, 255, 0.07); }
QHeaderView::section { background: rgba(0, 212, 255, 0.06); color: #8fe9ff; border: none; padding: 7px; font-size: 10px; letter-spacing: 1px; }
"""
