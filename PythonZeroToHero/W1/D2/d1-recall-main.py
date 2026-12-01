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

for eachOrder in orderList:
    if eachOrder.status == "PAID" and eachOrder.amount > 300:
        print(
            f"Order ID: {eachOrder.order_id}, Paid Order: {eachOrder.customer} =${eachOrder.amount:.2f}"
        )

print(f"Total Orders Processed: {len(orderList)}")
