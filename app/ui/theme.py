"""Visual theme for J.A.R.V.I.S. MARK OMEGA."""

CYAN = "#00d4ff"
ICE = "#8fe9ff"
BG = "#03070c"
PANEL = "rgba(8, 18, 28, 0.82)"
TEXT = "#dcefff"
DIM = "#6f8da3"
AMBER = "#ffb020"
RED = "#ff4d5a"
GREEN = "#37e6a2"

QSS = """
* { font-family: "Segoe UI", "Bahnschrift", "Segoe UI Variable", sans-serif; font-size: 13px; color: #dcefff; outline: none; }
QWidget { background-color: transparent; }
QMainWindow, QDialog { background-color: #03070c; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QStackedWidget { background-color: transparent; }
QWidget#Root { background: qradialgradient(cx:0.5, cy:0.0, radius:1.0, fx:0.5, fy:0.0, stop:0 #08202f, stop:0.45 #040c15, stop:1 #020509); }
QWidget#Panel, QFrame#Panel { background-color: rgba(7, 17, 27, 0.86); border: 1px solid rgba(0, 212, 255, 0.18); border-radius: 12px; }
QFrame#PanelPlain { background-color: rgba(7, 17, 27, 0.72); border: 1px solid rgba(0, 212, 255, 0.14); border-radius: 10px; }
QFrame#HeaderStrip { background: rgba(4, 12, 20, 0.85); border: 1px solid rgba(0, 212, 255, 0.18); border-radius: 10px; }
QLabel#Title { font-size: 20px; font-weight: 700; letter-spacing: 4px; color: #eaf8ff; }
QLabel#Subtitle { font-size: 9px; letter-spacing: 2px; color: #6f8da3; }
QLabel#SectionLabel { font-size: 10px; font-weight: 600; letter-spacing: 2px; color: #8fe9ff; padding-top: 4px; }
QLabel#Dim { color: #6f8da3; }
QLabel#Cyan { color: #00d4ff; }
QLabel#StateChip { border: 1px solid rgba(0, 212, 255, 0.4); border-radius: 10px; padding: 3px 12px; font-size: 10px; letter-spacing: 2px; color: #8fe9ff; background: rgba(0, 212, 255, 0.08); }
QLabel#MetricValue { font-size: 20px; font-weight: 600; color: #eaf8ff; }
QLabel#MetricLabel { font-size: 9px; letter-spacing: 1.5px; color: #6f8da3; }
QPushButton { background: rgba(0, 212, 255, 0.07); border: 1px solid rgba(0, 212, 255, 0.28); border-radius: 8px; padding: 7px 14px; color: #bfeaff; }
QPushButton:hover { background: rgba(0, 212, 255, 0.18); border-color: rgba(0, 212, 255, 0.6); color: #ffffff; }
QPushButton:pressed { background: rgba(0, 212, 255, 0.3); }
QPushButton:disabled { color: #4a6377; border-color: rgba(0, 212, 255, 0.1); background: rgba(0, 212, 255, 0.02); }
QPushButton#Nav { text-align: left; border: 1px solid transparent; border-left: 2px solid transparent; background: transparent; padding: 9px 12px; color: #9fc0d6; letter-spacing: 1px; font-size: 11px; border-radius: 6px; }
QPushButton#Nav:hover { background: rgba(0, 212, 255, 0.07); color: #eaf8ff; }
QPushButton#Nav[active="true"] { background: rgba(0, 212, 255, 0.12); border-left: 2px solid #00d4ff; color: #ffffff; }
QPushButton#Primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0, 170, 230, 0.35), stop:1 rgba(0, 212, 255, 0.22)); border: 1px solid rgba(0, 212, 255, 0.75); color: #ffffff; font-weight: 600; }
QPushButton#Primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0, 200, 255, 0.5), stop:1 rgba(0, 212, 255, 0.35)); }
QPushButton#Danger { border-color: rgba(255, 77, 90, 0.55); color: #ffb5bb; background: rgba(255, 77, 90, 0.08); }
QPushButton#Danger:hover { background: rgba(255, 77, 90, 0.22); }
QPushButton#MicButton { border-radius: 19px; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; font-size: 15px; }
QPushButton#MicButton[on="true"] { background: rgba(0, 212, 255, 0.3); border-color: #00d4ff; color: #ffffff; }
QPushButton#PTT { border-radius: 19px; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; font-size: 14px; }
QPushButton#PTT:pressed { background: rgba(0, 212, 255, 0.45); }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: rgba(5, 15, 24, 0.9); border: 1px solid rgba(0, 212, 255, 0.22); border-radius: 8px; padding: 7px 10px; color: #eaf8ff; selection-background-color: rgba(0, 212, 255, 0.4); }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: rgba(0, 212, 255, 0.7); }
QLineEdit#ChatInput { border-radius: 19px; padding: 9px 16px; font-size: 14px; background: rgba(5, 16, 26, 0.94); }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #06131f; border: 1px solid rgba(0, 212, 255, 0.35); selection-background-color: rgba(0, 212, 255, 0.25); color: #eaf8ff; outline: none; }
QTextBrowser { background: transparent; border: none; padding: 4px; }
QListWidget { background: transparent; border: none; }
QListWidget::item { padding: 7px 8px; border-radius: 6px; color: #a9c6da; }
QListWidget::item:selected { background: rgba(0, 212, 255, 0.14); color: #ffffff; }
QListWidget::item:hover { background: rgba(0, 212, 255, 0.07); }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(0, 212, 255, 0.25); border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(0, 212, 255, 0.5); }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: rgba(0, 212, 255, 0.25); border-radius: 4px; min-width: 30px; }
QProgressBar { background: rgba(0, 212, 255, 0.08); border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0088cc, stop:1 #6ff0ff); border-radius: 3px; }
QCheckBox { spacing: 8px; color: #cfe8f7; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid rgba(0, 212, 255, 0.45); border-radius: 4px; background: rgba(5, 15, 24, 0.9); }
QCheckBox::indicator:checked { background: #00c2ec; border-color: #8fe9ff; }
QGroupBox { border: 1px solid rgba(0, 212, 255, 0.18); border-radius: 10px; margin-top: 14px; padding: 14px 12px 12px 12px; background-color: #07111b; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #8fe9ff; letter-spacing: 1.5px; font-size: 11px; }
QTabWidget::pane { border: 1px solid rgba(0, 212, 255, 0.16); border-radius: 8px; top: -1px; }
QTabBar::tab { background: transparent; color: #7f9fb5; padding: 8px 14px; border: 1px solid transparent; border-bottom: 2px solid transparent; letter-spacing: 1px; font-size: 11px; }
QTabBar::tab:selected { color: #eaf8ff; border-bottom: 2px solid #00d4ff; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: rgba(0, 212, 255, 0.25); }
QSlider::groove:horizontal { height: 4px; background: rgba(0, 212, 255, 0.15); border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; background: #00d4ff; }
QSlider::sub-page:horizontal { background: rgba(0, 212, 255, 0.5); border-radius: 2px; }
QToolTip { background: #06131f; color: #dcefff; border: 1px solid rgba(0, 212, 255, 0.4); padding: 5px; }
QMessageBox, QWizard, QWizardPage { background-color: #040c15; }
QMessageBox QLabel, QDialog QLabel { background-color: transparent; }
QTableWidget { background: transparent; border: 1px solid rgba(0, 212, 255, 0.14); border-radius: 8px; gridline-color: rgba(0, 212, 255, 0.08); }
QHeaderView::section { background: rgba(0, 212, 255, 0.06); color: #8fe9ff; border: none; padding: 6px; font-size: 10px; letter-spacing: 1px; }
"""
