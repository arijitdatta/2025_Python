import random


def get_mock_data():
    return {
        "temp": random.randint(24, 35),
        "humidity": random.randint(40, 80),
        "window_open": random.choice([True, False])
    }