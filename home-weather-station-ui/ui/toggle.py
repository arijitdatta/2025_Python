from PySide6.QtWidgets import QPushButton


class ToggleSwitch(QPushButton):
    def __init__(self):
        super().__init__("Feedback: 1")
        self.state = 1
        self.clicked.connect(self.toggle)

    def toggle(self):
        self.state += 1
        if self.state > 3:
            self.state = 1

        self.setText(f"Feedback: {self.state}")
        self.clicked.emit(self.state)