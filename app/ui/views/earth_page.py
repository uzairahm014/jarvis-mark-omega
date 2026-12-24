"""Earth visualisation page."""
from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..widgets import EarthView, HudFrame


class EarthPage(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        bar = HudFrame()
        bar.setObjectName("Panel")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(14, 8, 14, 8)
        bar_layout.setSpacing(6)
        title = QLabel("CITY FOCUS")
        title.setObjectName("SectionLabel")
        bar_layout.addWidget(title)
        bar_layout.addStretch(1)
        for name in ("London", "New York", "Tokyo", "Dubai", "Karachi", "Sydney"):
            btn = QPushButton(name)
            btn.setObjectName("HeaderBtn")
            btn.setToolTip(f"Fly to {name} and load live weather")
            btn.clicked.connect(lambda _=False, n=name: self.earth.focus_place(n))
            bar_layout.addWidget(btn)
        layout.addWidget(bar)

        self.earth = EarthView()
        self.earth.setMinimumHeight(420)
        layout.addWidget(self.earth, 1)

        note = QLabel("Live 3D Earth: public-domain NASA day/night imagery · weather and place search from Open-Meteo · country facts from restcountries.com. "
                      "You can also say: “JARVIS, show me Earth”, “zoom into London”, “show me the weather in Tokyo”.")
        note.setObjectName("Dim")
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 10px; padding: 0 4px;")
        layout.addWidget(note)
