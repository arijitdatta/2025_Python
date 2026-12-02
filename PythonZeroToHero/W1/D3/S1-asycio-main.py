import asyncio
import time


# 'async def' defines a coroutine (non-blocking function)
async def fetch_customer_balance(customer_id: int) -> str:
    print(f"Fetching balance for Customer #{customer_id}...")
    await asyncio.sleep(1.0)  # Simulates a 1-second network API call without blocking
    return f"Customer #{customer_id}: $1,250.00"


async def run_sequential_demo() -> None:
    start = time.perf_counter()

    # Running sequentially with 'await' one after another takes ~2.0 seconds
    res1 = await fetch_customer_balance(101)
    res2 = await fetch_customer_balance(102)

    elapsed = time.perf_counter() - start
    print(res1)
    print(res2)
    print(f"Sequential time: {elapsed:.2f}s")


# Entry point that boots the asyncio Event Loop
asyncio.run(run_sequential_demo())
