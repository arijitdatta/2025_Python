from PySide6.QtWidgets import QLabel


class LEDIndicator(QLabel):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.setText(title)
        self.set_red()

    def set_green(self):
        self.setStyleSheet("background-color: green; color: black; padding: 10px;")

    def set_red(self):
        self.setStyleSheet("background-color: red; color: white; padding: 10px;")