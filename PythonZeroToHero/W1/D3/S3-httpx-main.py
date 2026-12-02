# installed httpx for this first:
# uv add httpx
import asyncio
import time

import httpx
from pydantic import BaseModel


class OrderItem(BaseModel):
    id: int
    title: str
    category: str
    price: float
    stock: int
    availabilityStatus: str


async def fetch_order_item(client: httpx.AsyncClient, product_id: int) -> OrderItem:
    url = f"https://dummyjson.com/products/{product_id}?delay=1000"
    response = await client.get(url)
    response.raise_for_status()
    return OrderItem(
        **response.json()
    )  # You'll also see double-star ** in Python—which we actually already used in OrderItem(**response.json())! double ** unpacks a dict into keyword args id=1, title="...", price=9.99!


async def run_http_demo() -> None:
    start = time.perf_counter()
    product_ids = [1, 2, 3, 4, 5]

    async with httpx.AsyncClient(timeout=15.0) as client:
        items = await asyncio.gather(
            *[
                fetch_order_item(client, pid) for pid in product_ids
            ]  # In Python, putting a single asterisk * in front of a list inside a function call unpacks the list elements into separate comma-separated positional arguments (the exact inverse of Java's varargs Object... args!).
        )

    # Reslts processing
    for item in items:
        badge = (
            " [READY TO SHIP]"
            if item.availabilityStatus == "In Stock"
            else " [LOW STOCK]"
        )
        print(f"Product #{item.id}: {item.title} (${item.price:.2f}){badge}")
    print(f"Fetched {len(items)} live products in {time.perf_counter() - start:.2f}s")


asyncio.run(run_http_demo())
