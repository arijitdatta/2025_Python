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

    print(
        " --- now doing the same thing with a for loop instead of list comprehension..."
    )

    async with httpx.AsyncClient(timeout=15.0) as client:
        # fetch_order_item(client, pid) for pid in product_ids -> can also be written as a for loop:
        tasks = []  # STORES ACTUAL COROUTINE OBJECTS (PENDING WORK TICKETS) TO BE EXECUTED CONCURRENTLY -- without calling-AMAZING
        for pid in product_ids:
            # 1. Does NOT hit the network yet! Just creates a "pending work ticket" (Coroutine object)
            ticket = fetch_order_item(client, pid)
            tasks.append(ticket)

        # 2. NOW all 5 tickets are handed to the Event Loop and executed concurrently!
        items = await asyncio.gather(*tasks)

    # Results processing
    for item in items:
        badge = (
            " [READY TO SHIP]"
            if item.availabilityStatus == "In Stock"
            else " [LOW STOCK]"
        )
        print(f"Product #{item.id}: {item.title} (${item.price:.2f}){badge}")
    print(f"Fetched {len(items)} live products in {time.perf_counter() - start:.2f}s")


asyncio.run(run_http_demo())
