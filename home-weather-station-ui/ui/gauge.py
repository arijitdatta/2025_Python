from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QPainter, QPen, QColor, QFont
from PySide6.QtCore import Qt
import math


class Gauge(QWidget):
    def __init__(self, title, min_val=0, max_val=100):
        super().__init__()
        self.title = title
        self.value = 0
        self.min_val = min_val
        self.max_val = max_val
        self.setMinimumSize(200, 200)

    def update_value(self, value):
        self.value = value
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = self.rect()
        center = rect.center()
        radius = min(rect.width(), rect.height()) // 2 - 10

        # --- Background (matte dark)
        painter.setBrush(QColor("#121821"))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(center, radius, radius)

        # --- Outer ring
        pen = QPen(QColor("#2a3440"))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(center, radius, radius)

        # --- Colored zones (soft tones)
        for i in range(0, 100, 5):
            angle = -120 + (i * 240 / 100)

            if i < 60:
                color = QColor("#3aa657")   # soft green
            elif i < 80:
                color = QColor("#d9a441")   # amber
            else:
                color = QColor("#c94a4a")   # muted red

            pen.setColor(color)
            pen.setWidth(4)
            painter.setPen(pen)

            start_angle = int(angle * 16)
            span_angle = int((240 / 100 * 5) * 16)

            painter.drawArc(
                center.x() - radius,
                center.y() - radius,
                radius * 2,
                radius * 2,
                start_angle,
                span_angle,
            )

        # --- Needle
        value_ratio = (self.value - self.min_val) / (self.max_val - self.min_val)
        angle = -120 + (value_ratio * 240)

        needle_length = radius - 25
        x = center.x() + needle_length * math.cos(math.radians(angle))
        y = center.y() + needle_length * math.sin(math.radians(angle))

        pen = QPen(QColor("#e84c3d"))
        pen.setWidth(3)
        painter.setPen(pen)
        painter.drawLine(center.x(), center.y(), int(x), int(y))

        # --- Center hub
        painter.setBrush(QColor("#2a3440"))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(center, 6, 6)

        # --- Title
        painter.setPen(QColor("#9fb3c8"))
        font = QFont("Arial", 10)
        painter.setFont(font)
        painter.drawText(10, 20, self.title)

        # --- Value display
        font = QFont("Arial", 12, QFont.Bold)
        painter.setFont(font)
        painter.drawText(center.x() - 20, center.y() + 10, str(self.value))