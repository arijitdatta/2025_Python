from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame
)
from PySide6.QtCore import QTimer, Qt

from ui.gauge import Gauge
from ui.led import LEDIndicator
from ui.toggle import ToggleSwitch
from data.mock_data import get_mock_data


class Dashboard(QWidget):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Home Cockpit System")
        self.setStyleSheet("background-color: #0b0f14; color: #9fb3c8;")

        main_layout = QVBoxLayout()

        # --- TOP PANEL (3 columns)
        top_layout = QHBoxLayout()

        # LEFT → OUTDOOR
        left_panel = self.create_panel("OUTDOOR")
        self.out_temp = Gauge("Temp (Out)", 0, 50)
        self.out_humidity = Gauge("Humidity (Out)", 0, 100)
        left_panel.layout().addWidget(self.out_temp)
        left_panel.layout().addWidget(self.out_humidity)

        # CENTER → DECISION
        center_panel = self.create_panel("DECISION")
        self.led = LEDIndicator("WINDOW")
        center_panel.layout().addWidget(self.led)

        # RIGHT → INDOOR
        right_panel = self.create_panel("INDOOR")
        self.in_temp = Gauge("Temp (In)", 0, 50)
        self.in_humidity = Gauge("Humidity (In)", 0, 100)
        right_panel.layout().addWidget(self.in_temp)
        right_panel.layout().addWidget(self.in_humidity)

        top_layout.addWidget(left_panel)
        top_layout.addWidget(center_panel)
        top_layout.addWidget(right_panel)

        # --- BOTTOM PANEL (feedback)
        bottom_layout = QVBoxLayout()

        self.toggle = ToggleSwitch()
        self.hud = QLabel("SYSTEM READY")
        self.hud.setAlignment(Qt.AlignCenter)
        self.hud.setStyleSheet("color: #3aa657; font-size: 14px;")

        bottom_layout.addWidget(self.toggle)
        bottom_layout.addWidget(self.hud)

        main_layout.addLayout(top_layout)
        main_layout.addLayout(bottom_layout)

        self.setLayout(main_layout)

        # --- TIMER (mock data)
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_data)
        self.timer.start(2000)

        # --- FEEDBACK
        self.toggle.clicked.connect(self.handle_feedback)

    def create_panel(self, title):
        panel = QFrame()
        panel.setStyleSheet("""
            QFrame {
                border: 1px solid #2a3440;
                border-radius: 8px;
                padding: 5px;
            }
        """)

        layout = QVBoxLayout()

        label = QLabel(title)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet("font-weight: bold; color: #d9a441;")

        layout.addWidget(label)
        panel.setLayout(layout)

        return panel

    def update_data(self):
        data = get_mock_data()

        # Simulated split (for now)
        self.out_temp.update_value(data["temp"] + 2)
        self.out_humidity.update_value(data["humidity"] + 5)

        self.in_temp.update_value(data["temp"])
        self.in_humidity.update_value(data["humidity"])

        if data["window_open"]:
            self.led.set_green()
        else:
            self.led.set_red()

    def handle_feedback(self, value):
        self.hud.setText(f"FEEDBACK RECORDED: {value}")