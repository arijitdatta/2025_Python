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


# 1. List Comprehension: Filter PAID orders and extract customer names
paid_customers: list[str] = [o.customer for o in orderList if o.status == "PAID"]
print(f"Paid Customers: {paid_customers}")


# 2. Dict Comprehension: Turn list[Order] into an O(1) lookup map keyed by order_id
orders_by_id: dict[int, Order] = {o.order_id: o for o in orderList}
print(f"Lookup #5002: {orders_by_id[5002].customer} (${orders_by_id[5002].amount:.2f})")


# Mini Task D2:
# 1. Write a list comprehension high_value_ids that collects just the order_id (int) of all orders with amount > 200.
# 2. Write a dict comprehension amount_by_customer that maps o.customer -> o.amount (dict[str, float]) for all orders that are not "CANCELLED" (hint: Python uses != just like Java).
# 3. Print both high_value_ids and amount_by_customer.

high_value_ids: list[int] = [
    eachOrder for eachOrder in orderList if eachOrder.amount > 200
]
print(f"High Value Order IDs: {[o.order_id for o in high_value_ids]}")

amount_by_customer: dict[str, float] = {
    eachOrder.customer: eachOrder.amount
    for eachOrder in orderList
    if eachOrder.status != "CANCELLED"
}
print(f"Amount by Customer (not cancelled): {amount_by_customer}")
