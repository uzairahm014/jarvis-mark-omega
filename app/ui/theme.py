"""Visual theme for J.A.R.V.I.S. MARK OMEGA (HUD edition)."""

CYAN = "#00d4ff"
ACCENT = "#38d9ff"
ICE = "#9feaff"
BG = "#02060c"
PANEL = "rgba(5, 15, 26, 0.92)"
TEXT = "#e6f3fb"
DIM = "#6d8ba1"
AMBER = "#ffb454"
RED = "#ff5563"
GREEN = "#35e6a8"

QSS = """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif; font-size: 13px; color: #e6f3fb; outline: none; }
QWidget { background-color: transparent; }
QMainWindow, QDialog { background-color: #02060c; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QStackedWidget { background-color: transparent; }
QWidget#Root { background: transparent; }

/* ---------- HUD panels: sharp corners, hairline borders, bright top-left edge ---------- */
QWidget#Panel, QFrame#Panel {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(7, 19, 32, 0.93), stop:0.55 rgba(4, 13, 23, 0.94), stop:1 rgba(2, 8, 15, 0.96));
    border: 1px solid rgba(56, 217, 255, 0.14);
    border-top: 1px solid rgba(56, 217, 255, 0.34);
    border-left: 1px solid rgba(56, 217, 255, 0.26);
    border-radius: 0px;
}
QFrame#Sidebar {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(6, 18, 31, 0.95), stop:1 rgba(3, 9, 17, 0.97));
    border: 1px solid rgba(56, 217, 255, 0.14);
    border-top: 1px solid rgba(56, 217, 255, 0.36);
    border-left: 1px solid rgba(56, 217, 255, 0.28);
    border-radius: 0px;
}
QFrame#PanelPlain {
    background-color: rgba(4, 13, 23, 0.76);
    border: 1px solid rgba(56, 217, 255, 0.13);
    border-left: 2px solid rgba(56, 217, 255, 0.42);
    border-radius: 0px;
}
QFrame#HeaderStrip {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(7, 21, 35, 0.94), stop:0.5 rgba(4, 13, 23, 0.93), stop:1 rgba(7, 21, 35, 0.94));
    border: 1px solid rgba(56, 217, 255, 0.14);
    border-top: 1px solid rgba(56, 217, 255, 0.36);
    border-bottom: 1px solid rgba(56, 217, 255, 0.26);
    border-radius: 0px;
}
QFrame#Dock {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(7, 21, 35, 0.95), stop:0.5 rgba(4, 13, 23, 0.93), stop:1 rgba(7, 21, 35, 0.95));
    border: 1px solid rgba(56, 217, 255, 0.16);
    border-top: 1px solid rgba(56, 217, 255, 0.38);
    border-radius: 0px;
}
QFrame#MetricCard {
    background-color: rgba(3, 11, 20, 0.80);
    border: 1px solid rgba(56, 217, 255, 0.10);
    border-left: 2px solid rgba(56, 217, 255, 0.34);
    border-radius: 0px;
}
QFrame#StageGlow {
    background-color: qradialgradient(cx:0.5, cy:0.45, radius:0.7, fx:0.5, fy:0.45, stop:0 rgba(0, 170, 230, 0.14), stop:0.6 rgba(0, 120, 180, 0.04), stop:1 rgba(0, 0, 0, 0));
    border: none;
}
QFrame#Divider { background-color: rgba(56, 217, 255, 0.12); border: none; max-height: 1px; min-height: 1px; }

/* ---------- typography ---------- */
QLabel#Title { font-family: "Bahnschrift", "Segoe UI", sans-serif; font-size: 19px; font-weight: 700; letter-spacing: 4px; color: #f4fcff; }
QLabel#Subtitle { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 8px; font-weight: 600; letter-spacing: 2px; color: #5f86a0; }
QLabel#SectionLabel {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 9px; font-weight: 700; letter-spacing: 2.2px; color: #7fe4ff;
    padding: 2px 0 2px 8px;
    border-left: 2px solid rgba(56, 217, 255, 0.8);
}
QLabel#Dim { color: #6d8ba1; }
QLabel#Cyan { color: #38d9ff; }
QLabel#Clock { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; letter-spacing: 1px; color: #8fc6e0; }
QLabel#PageTitle { font-family: "Bahnschrift", "Segoe UI", sans-serif; font-size: 20px; font-weight: 700; letter-spacing: 5px; color: #f4fcff; }
QLabel#LogoChip {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(56, 217, 255, 0.30), stop:1 rgba(0, 70, 120, 0.24));
    border: 1px solid rgba(120, 232, 255, 0.75);
    border-radius: 0px;
    color: #ecfaff;
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 19px;
    font-weight: 800;
}
QLabel#StateChip {
    border: 1px solid rgba(56, 217, 255, 0.46);
    border-left: 3px solid rgba(56, 217, 255, 0.9);
    border-radius: 0px;
    padding: 4px 12px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 2px;
    color: #9feaff;
    background: rgba(56, 217, 255, 0.07);
}
QLabel#ModelChip {
    border: 1px solid rgba(56, 217, 255, 0.16);
    border-radius: 0px;
    padding: 4px 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 9px;
    letter-spacing: 1px;
    color: #7fa3ba;
    background: rgba(4, 14, 24, 0.7);
}
QLabel#MetricValue { font-family: "Bahnschrift", "Segoe UI", sans-serif; font-size: 21px; font-weight: 600; color: #eaf8ff; }
QLabel#MetricLabel { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.8px; color: #6d8ba1; }
QLabel#StatusChip { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9px; font-weight: 600; letter-spacing: 1.4px; color: #6d8ba1; }
QLabel#ActivityText { color: #a7e6ff; font-size: 12px; }
QLabel#EmptyTitle { font-family: "Bahnschrift", "Segoe UI", sans-serif; font-size: 18px; font-weight: 700; letter-spacing: 6px; color: #c4efff; }
QLabel#EmptyText { font-size: 12px; color: #7c98ad; }
QLabel#KeyLabel { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 10px; font-weight: 700; letter-spacing: 1.8px; color: #7fe4ff; }
QLabel#FieldLabel { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.4px; color: #7fa2b8; }

/* ---------- buttons ---------- */
QPushButton {
    background: rgba(56, 217, 255, 0.05);
    border: 1px solid rgba(56, 217, 255, 0.24);
    border-bottom: 2px solid rgba(56, 217, 255, 0.36);
    border-radius: 0px;
    padding: 8px 14px;
    color: #c6e9fb;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1px;
}
QPushButton:hover { background: rgba(56, 217, 255, 0.16); border-color: rgba(120, 230, 255, 0.7); border-bottom-color: #38d9ff; color: #ffffff; }
QPushButton:pressed { background: rgba(56, 217, 255, 0.3); }
QPushButton:disabled { color: #3f5568; border-color: rgba(56, 217, 255, 0.07); background: rgba(56, 217, 255, 0.015); }
QPushButton#Nav {
    text-align: left;
    border: 1px solid transparent;
    border-left: 2px solid transparent;
    background: transparent;
    padding: 10px 10px;
    color: #86a6bd;
    font-family: "Cascadia Mono", "Consolas", monospace;
    letter-spacing: 1.2px;
    font-size: 10px;
    font-weight: 600;
    border-radius: 0px;
}
QPushButton#Nav:hover { background: rgba(56, 217, 255, 0.06); color: #eaf8ff; border-left: 2px solid rgba(56, 217, 255, 0.4); }
QPushButton#Nav[active="true"] {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(56, 217, 255, 0.22), stop:0.7 rgba(56, 217, 255, 0.05), stop:1 rgba(56, 217, 255, 0.0));
    border: 1px solid rgba(56, 217, 255, 0.22);
    border-left: 3px solid #38d9ff;
    color: #ffffff;
}
QPushButton#Primary {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9ff2ff, stop:0.45 #38d9ff, stop:1 #0f9fd8);
    border: 1px solid rgba(170, 244, 255, 0.85);
    border-bottom: 2px solid #0a7fae;
    color: #02141f;
    font-weight: 800;
    letter-spacing: 1.4px;
    padding: 9px 18px;
}
QPushButton#Primary:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #b8f7ff, stop:0.45 #52e0ff, stop:1 #19aee6); color: #010e16; }
QPushButton#Primary:pressed { background-color: #00a6da; }
QPushButton#Danger { border-color: rgba(255, 85, 99, 0.45); border-bottom: 2px solid rgba(255, 85, 99, 0.7); color: #ffb5bb; background: rgba(255, 85, 99, 0.07); }
QPushButton#Danger:hover { background: rgba(255, 85, 99, 0.22); border-color: rgba(255, 130, 140, 0.8); }
QPushButton#HeaderBtn { background: rgba(4, 14, 24, 0.7); border: 1px solid rgba(56, 217, 255, 0.18); border-radius: 0px; padding: 5px 10px; font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9px; font-weight: 600; letter-spacing: 1.2px; color: #9fc0d6; }
QPushButton#HeaderBtn:hover { background: rgba(56, 217, 255, 0.14); color: #ffffff; border-color: rgba(120, 230, 255, 0.6); }
QPushButton#HeaderBtn:checked { background: rgba(255, 180, 84, 0.18); border-color: #ffb454; color: #ffd58a; }
QPushButton#Mini { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 8px; font-weight: 700; letter-spacing: 1px; padding: 4px 8px; border-radius: 0px; }
QPushButton#Mini:checked { color: #9feaff; border-color: rgba(56, 217, 255, 0.7); background: rgba(56, 217, 255, 0.14); }
QPushButton#Suggestion {
    text-align: left;
    padding: 10px 12px;
    border-radius: 0px;
    border: 1px solid rgba(56, 217, 255, 0.14);
    border-left: 2px solid rgba(56, 217, 255, 0.45);
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 11.5px;
    font-weight: 500;
    letter-spacing: 0;
    color: #c6e9fb;
    background: rgba(4, 15, 26, 0.74);
}
QPushButton#Suggestion:hover { background: rgba(56, 217, 255, 0.13); border-color: rgba(56, 217, 255, 0.5); border-left: 2px solid #38d9ff; color: #ffffff; }
QPushButton#MicButton { border-radius: 21px; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; padding: 0; font-size: 16px; background: rgba(56, 217, 255, 0.08); border: 1px solid rgba(56, 217, 255, 0.32); border-bottom: 2px solid rgba(56, 217, 255, 0.5); }
QPushButton#MicButton:hover { background: rgba(56, 217, 255, 0.2); }
QPushButton#MicButton[on="true"] { background: rgba(56, 217, 255, 0.34); border: 1px solid #6fe9ff; color: #ffffff; }
QPushButton#PTT { border-radius: 21px; min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; padding: 0; font-size: 14px; background: rgba(56, 217, 255, 0.05); border: 1px solid rgba(56, 217, 255, 0.26); }
QPushButton#PTT:pressed { background: rgba(56, 217, 255, 0.42); border-color: #6fe9ff; }

/* ---------- inputs ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: rgba(3, 11, 20, 0.92);
    border: 1px solid rgba(56, 217, 255, 0.18);
    border-bottom: 1px solid rgba(56, 217, 255, 0.3);
    border-radius: 0px;
    padding: 8px 11px;
    color: #eaf8ff;
    selection-background-color: rgba(56, 217, 255, 0.4);
}
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QComboBox:hover { border-color: rgba(56, 217, 255, 0.38); }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid rgba(56, 217, 255, 0.8); background: rgba(4, 15, 26, 0.97); }
QLineEdit#ChatInput {
    border-radius: 0px;
    border: 1px solid rgba(56, 217, 255, 0.22);
    border-left: 2px solid rgba(56, 217, 255, 0.7);
    border-bottom: 2px solid rgba(56, 217, 255, 0.4);
    padding: 11px 16px;
    font-size: 14px;
    background: rgba(3, 11, 20, 0.94);
}
QLineEdit#ChatInput:focus { border: 1px solid rgba(56, 217, 255, 0.85); border-left: 2px solid #38d9ff; background: rgba(4, 15, 27, 0.98); }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: #04101b; border: 1px solid rgba(56, 217, 255, 0.4); selection-background-color: rgba(56, 217, 255, 0.25); color: #eaf8ff; outline: none; }
QTextBrowser { background: transparent; border: none; padding: 4px; }
QListWidget { background: transparent; border: none; }
QListWidget::item { padding: 8px 10px; border-radius: 0px; color: #a9c6da; margin: 1px 0; border-left: 2px solid transparent; }
QListWidget::item:selected { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(56, 217, 255, 0.22), stop:1 rgba(56, 217, 255, 0.04)); border-left: 2px solid #38d9ff; color: #ffffff; }
QListWidget::item:hover { background: rgba(56, 217, 255, 0.08); }
QListWidget#ChatScroll { background: transparent; border: none; }

/* ---------- message slabs ---------- */
QFrame#UserBubble {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(14, 78, 110, 0.92), stop:1 rgba(7, 40, 68, 0.94));
    border: 1px solid rgba(110, 226, 255, 0.42);
    border-right: 3px solid #38d9ff;
    border-radius: 0px;
}
QFrame#AssistantBubble {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(8, 23, 38, 0.93), stop:1 rgba(3, 11, 20, 0.95));
    border: 1px solid rgba(56, 217, 255, 0.15);
    border-left: 3px solid #38d9ff;
    border-radius: 0px;
}
QFrame#AssistantBubble[error="true"] { border-left: 3px solid #ff5563; border-color: rgba(255, 85, 99, 0.45); }
QFrame#AssistantBubble[streaming="true"] { border-left: 3px solid #c4f4ff; }
QLabel#Avatar {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(56, 217, 255, 0.32), stop:1 rgba(0, 70, 130, 0.26));
    border: 1px solid rgba(120, 232, 255, 0.7);
    border-radius: 0px;
    color: #ecfaff;
    font-family: "Bahnschrift", "Segoe UI", sans-serif;
    font-size: 15px;
    font-weight: 800;
}
QLabel#ChatMeta { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 8px; font-weight: 600; letter-spacing: 1.6px; color: #5f86a0; }
QLabel#ChatName { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9px; font-weight: 700; letter-spacing: 2px; color: #6fe6ff; }

/* ---------- scrollbars ---------- */
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(56, 217, 255, 0.26); border-radius: 0px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: rgba(56, 217, 255, 0.6); }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 6px; }
QScrollBar::handle:horizontal { background: rgba(56, 217, 255, 0.26); border-radius: 0px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: rgba(56, 217, 255, 0.6); }

/* ---------- controls ---------- */
QProgressBar { background: rgba(56, 217, 255, 0.08); border: none; border-radius: 0px; height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0a7fae, stop:1 #7af0ff); border-radius: 0px; }
QCheckBox { spacing: 8px; color: #cfe8f7; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid rgba(56, 217, 255, 0.5); border-radius: 0px; background: rgba(3, 11, 20, 0.9); }
QCheckBox::indicator:hover { border-color: #6fe9ff; }
QCheckBox::indicator:checked { background: #38d9ff; border-color: #b9f3ff; }
QGroupBox {
    border: 1px solid rgba(56, 217, 255, 0.14);
    border-top: 1px solid rgba(56, 217, 255, 0.34);
    border-left: 2px solid rgba(56, 217, 255, 0.34);
    border-radius: 0px;
    margin-top: 18px;
    padding: 18px 14px 12px 14px;
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(6, 18, 31, 0.86), stop:1 rgba(3, 10, 18, 0.92));
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 7px;
    color: #7fe4ff;
    font-family: "Cascadia Mono", "Consolas", monospace;
    letter-spacing: 2px; font-size: 10px; font-weight: 700;
}
QTabWidget::pane { border: 1px solid rgba(56, 217, 255, 0.14); border-radius: 0px; top: -1px; background: rgba(3, 11, 20, 0.5); }
QTabBar::tab {
    background: rgba(4, 14, 24, 0.65);
    color: #7f9fb5;
    padding: 9px 15px;
    margin-right: 2px;
    border: 1px solid rgba(56, 217, 255, 0.10);
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    letter-spacing: 1.2px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 600;
}
QTabBar::tab:hover { color: #d6f2ff; border-color: rgba(56, 217, 255, 0.32); }
QTabBar::tab:selected { color: #ffffff; background: rgba(56, 217, 255, 0.14); border-color: rgba(56, 217, 255, 0.5); border-bottom: 2px solid #38d9ff; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: rgba(56, 217, 255, 0.22); }
QSlider::groove:horizontal { height: 4px; background: rgba(56, 217, 255, 0.15); border-radius: 0px; }
QSlider::handle:horizontal { width: 12px; height: 16px; margin: -6px 0; border-radius: 0px; background: #38d9ff; border: 1px solid #b9f3ff; }
QSlider::sub-page:horizontal { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0a7fae, stop:1 #6ff0ff); border-radius: 0px; }
QToolTip { background: #04101b; color: #dcefff; border: 1px solid rgba(56, 217, 255, 0.45); padding: 6px; border-radius: 0px; }
QMessageBox, QWizard, QWizardPage { background-color: #02060c; }
QMessageBox QLabel, QDialog QLabel { background-color: transparent; }
QTableWidget { background: transparent; border: 1px solid rgba(56, 217, 255, 0.12); border-radius: 0px; gridline-color: rgba(56, 217, 255, 0.07); }
QHeaderView::section { background: rgba(56, 217, 255, 0.07); color: #7fe4ff; border: none; padding: 7px; font-family: "Cascadia Mono", "Consolas", monospace; font-size: 10px; letter-spacing: 1px; }
"""
