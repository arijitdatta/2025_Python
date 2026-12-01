---

## 6. Context Managers (`with` / Java `try-with-resources` Equivalent)

### How `with` Works
Python's `with` statement guarantees that cleanup (`.close()`, releasing locks, closing HTTP/DB connections) runs the instant execution leaves the indented block—even if an exception crashes the code inside.

### Java-to-Python Bridge

| Concept | Java `try-with-resources` | Python `with` Statement |
| :--- | :--- | :--- |
| **Syntax** | `try (FileWriter f = new FileWriter("a.txt")) { ... }` | `with open("a.txt", "w", encoding="utf-8") as f:` |
| **Cleanup Mechanism** | Calls `AutoCloseable.close()` in hidden `finally` | Calls `__enter__()` on block start and `__exit__()` on exit |
| **Post-Block Access** | `f` is out of scope outside `{ ... }` | `f` stays in variable scope, **but is closed** (calling `f.read()` raises `ValueError: I/O operation on closed file`) |

### Key Traps & Rules
1. **File Modes:** `"w"` **overwrites** the entire file from scratch, `"a"` appends to the end, and `"r"` opens read-only. Always pass `encoding="utf-8"`.
2. **Explicit Newlines (`\n`):** `f.write(...)` does **not** add a newline automatically (unlike Java's `println()`). Always append `\n`, and use `line.strip()` when reading lines back.
3. **Files are Lazy Generators:** Looping `for line in f:` streams one line at a time from disk in `O(1)` memory—you can read a 50 GB transaction log without loading it all into RAM.
