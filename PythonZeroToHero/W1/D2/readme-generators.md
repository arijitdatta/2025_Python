---

## 5. Generators & `yield` (Lazy Streaming / Java `Stream` Equivalent)

### `return` vs. `yield`
* **`return` (Eager / All-At-Once):** Loops through the entire collection, builds a full `list` in RAM, and hands it back only after everything finishes.
* **`yield` (Lazy / Pause & Resume):** Pauses the function right at `yield`, hands **one** item to the caller, freezes all local variables in place, and resumes from that exact line on the next loop step (`O(1)` memory).

### Java-to-Python Bridge

| Concept | Java Equivalent | Python Equivalent |
| :--- | :--- | :--- |
| **Create Lazy Stream** | `Stream<Double> gen = amounts.stream().filter(...);` | `gen = stream_transactions(amounts, 100.0)` |
| **What `print(gen)` shows** | `ReferencePipeline$2@6d06d69c` (Lazy object, not an error) | `<generator object stream_transactions at 0x...>` |
| **Trigger Execution** | `gen.forEach(...)` (Terminal operation) | `for transaction in gen:` (Calls `next(gen)` per step) |

### Key Rules to Remember
1. **Calling the function does NOT run it:** `gen = stream_transactions(...)` only creates a paused generator object. Nothing inside runs until a `for` loop (or `list(gen)` / `sum(gen)`) pulls from it.
2. **Ping-Pong Execution:** During `for transaction in gen:`, the generator body and the caller's `for` loop alternate one item at a time (`Yielding...` -> `Processing...` -> `Yielding...` -> `Processing...`).
3. **Single-Use:** Like a Java `Stream`, once a generator finishes iterating, it is exhausted and cannot be looped over a second time.
