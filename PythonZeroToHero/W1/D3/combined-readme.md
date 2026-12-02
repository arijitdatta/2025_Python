# Week 1, Day 3 (`W1D3`): Asyncio, Concurrency & Live HTTP with `httpx`

## 🎯 Core Concepts Covered
1. **Step 1 — `asyncio` & `async/await`:** Single-threaded cooperative concurrency via an Event Loop.
2. **Step 2 — `asyncio.gather(*...)`:** Concurrent fan-out/fan-in execution (`O(max_latency)` instead of `O(sum_latency)`).
3. **Step 3 — `httpx` + Pydantic:** Non-blocking HTTP connection pooling (`async with`), fail-fast error handling (`raise_for_status()`), and typed JSON validation (`BaseModel`), cleanly separated into a Service layer.

---

## ☕ Java-to-Python Concurrency Bridge

| Concept | Java (`CompletableFuture` / `WebClient`) | Python (`asyncio` / `httpx`) |
| :--- | :--- | :--- |
| **Non-Blocking Method** | `CompletableFuture<OrderItem> fetch(int id)` | `async def fetch(item_id: int) -> OrderItem:` |
| **Non-Blocking Wait** | `.join()` / `.thenApply(...)` | `result = await fetch(1)` |
| **Non-Blocking Delay** | `CompletableFuture.delayedExecutor(...)` | `await asyncio.sleep(1.0)` *(NEVER `time.sleep`)* |
| **Boot Event Loop** | `ExecutorService` / Netty EventLoop | `asyncio.run(main())` *(at the single CLI entrypoint)* |
| **Fan-Out & Join All** | `CompletableFuture.allOf(f1, f2).join()` | `results = await asyncio.gather(c1, c2)` |
| **Unpack List to Varargs** | `list.toArray(new CompletableFuture[0])` | `await asyncio.gather(*[fetch(i) for i in ids])` |
| **Async Resource Cleanup** | `try (var client = ...)` (`AutoCloseable`) | `async with httpx.AsyncClient() as client:` |
| **Fail-Fast HTTP Check** | `if (res.statusCode() >= 400) throw ...` | `response.raise_for_status()` |

---

## ⚠️ Syntax & Architecture Traps to Remember
* **Function Coloring (`async` is contagious):** `await` can only live inside an `async def` function. Every caller up the stack (`Service` → `Controller` → `asyncio.run()` or FastAPI) must be `async def`.
* **Never block the single thread:** Never call `time.sleep()` or heavy synchronous file I/O directly inside `async def`—it freezes the entire Event Loop for all concurrent tasks.
* **No `await` inside `gather()`:** Pass unstarted coroutine objects (`asyncio.gather(a(), b())`), not `asyncio.gather(await a(), await b())`.
* **Cross-`await` Race Conditions:** `asyncio` guarantees atomicity *between* `await` lines, **not across** an `await` boundary—still use DB optimistic locking (`@Version`) or `asyncio.Lock` for read-modify-write state updates.
* **Clean Architecture:** Encapsulate `async with httpx.AsyncClient()` and `asyncio.gather(*...)` inside your **Service** class so your **Controller** remains 100% agnostic of HTTP transport details.

---

## 🧩 Complete Reference Implementation (`W1/D3/main.py`)

```python
import asyncio
import time
import httpx
from pydantic import BaseModel


# --- DOMAIN MODEL (W1D1 Pydantic) ---
class OrderItem(BaseModel):
    id: int
    title: str
    category: str
    price: float
    stock: int
    availabilityStatus: str


# --- SERVICE LAYER (Encapsulates HTTP, Connection Pool & Concurrency) ---
class OrderItemService:
    BASE_URL = "https://dummyjson.com"

    async def _fetch_one(
        self, client: httpx.AsyncClient, product_id: int
    ) -> OrderItem:
        response = await client.get(f"{self.BASE_URL}/{product_id}?delay=1000")
        response.raise_for_status()
        return OrderItem(**response.json())

    async def get_order_items(self, product_ids: list[int]) -> list[OrderItem]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            return await asyncio.gather(
                *[self._fetch_one(client, pid) for pid in product_ids]
            )


# --- CONTROLLER / ENTRYPOINT LAYER (Transport-Agnostic) ---
async def order_controller(service: OrderItemService) -> None:
    start = time.perf_counter()
    items = await service.get_order_items([1, 2, 3, 4, 5])

    for item in items:
        badge = " [READY TO SHIP]" if item.availabilityStatus == "In Stock" else " [LOW STOCK]"
        print(f"Product #{item.id}: {item.title} (\${item.price:.2f}){badge}")

    print(f"Fetched {len(items)} live products in {time.perf_counter() - start:.2f}s")


if __name__ == "__main__":
    asyncio.run(order_controller(OrderItemService()))
```

tasks = [fetch_order_item(client, pid) for pid in]
await asyncio.gather(*tasks)
await asyncio.gather(tasks, tasks, tasks, tasks, tasks)


