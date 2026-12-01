"""

Your Final W1D2 Mini-Task (5 Lines of Code)

Combine your orders list from earlier with a with block in W1/D2/main.py:
1. Use with open("W1/D2/paid_orders.txt", "w", encoding="utf-8") as f: to write one line per "PAID" order
in the format: Order #5001: Neha - $250.00.
2. Open "W1/D2/paid_orders.txt" in "r" mode using with, loop through the lines, and print each line cleanly
using .strip().
Run that 5-line file with mini-task locally and reply done (or ask any questions about with or file handling) to
complete W1D2!
"""

from pydantic import BaseModel, Field


class Order(BaseModel):
    order_id: int = Field(..., description="The unique identifier for the order")
    customer: str = Field(..., description="The name of the customer")
    amount: float = Field(..., description="The total amount of the order")
    status: str = Field("PENDING", description="The current status of the order")


custOrdersRaw = [
    {"order_id": 5001, "customer": "Neha", "amount": 250.0, "status": "PAID"},
    {"order_id": 5002, "customer": "Vikram", "amount": 90.5},
    {"order_id": 5003, "customer": "Ananya", "amount": 410.75, "status": "PAID"},
    {"order_id": 5004, "customer": "Kabir", "amount": 150.0, "status": "CANCELLED"},
]

orderList: list[Order] = []
for eachRawCustOrder in custOrdersRaw:
    order_obj = Order(**eachRawCustOrder)
    orderList.append(order_obj)

with open("W1/D2/paid_orders.txt", "w", encoding="utf-8") as file:
    for eachOrder in orderList:
        if eachOrder.status == "PAID":
            file.write(
                f"Order #{eachOrder.order_id}: {eachOrder.customer} - ${eachOrder.amount:.2f}\n"
            )

with open("W1/D2/paid_orders.txt", "r", encoding="utf-8") as file:
    for line in file:
        print(line.strip())