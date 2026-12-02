import asyncio
import time


# 'async def' defines a coroutine (non-blocking function)
async def fetch_customer_balance(customer_id: int) -> str:
    print(f"Fetching balance for Customer #{customer_id}...")
    await asyncio.sleep(1.0)  # Simulates a 1-second network API call without blocking
    return f"Customer #{customer_id}: $1,250.00"


async def run_sequential_demo() -> None:
    start = time.perf_counter()

    # Pass unawaited coroutine calls into gather() -> all 3 fire concurrently!
    # Total time will be ~1.0s instead of 3.0s!
    results = await asyncio.gather(
        fetch_customer_balance(101),
        fetch_customer_balance(102),
        fetch_customer_balance(103),
    )

    elapsed = time.perf_counter() - start
    print(f"Gathered Results: {results}")
    print(f"Concurrent time: {elapsed:.2f}s")


# Entry point that boots the asyncio Event Loop
asyncio.run(run_sequential_demo())


# async io mini-task


async def run_many_sequential_demo() -> None:
    start = time.perf_counter()

    print("--- Starting Many Sequential Demo -----")

    # Pass unawaited coroutine calls into gather() -> all 3 fire concurrently!
    # Total time will be ~1.0s instead of 3.0s!
    results = await asyncio.gather(
        fetch_customer_balance(101),
        fetch_customer_balance(102),
        fetch_customer_balance(103),
        fetch_customer_balance(104),
        fetch_customer_balance(105),
        fetch_customer_balance(106),
        fetch_customer_balance(107),
        fetch_customer_balance(108),
        fetch_customer_balance(109),
        fetch_customer_balance(110),
        fetch_customer_balance(111),
        fetch_customer_balance(112),
    )

    elapsed = time.perf_counter() - start
    print(f"Gathered Results: {results}")
    print(f"Concurrent time: {elapsed:.2f}s")


# Entry point that boots the asyncio Event Loop
asyncio.run(run_many_sequential_demo())
