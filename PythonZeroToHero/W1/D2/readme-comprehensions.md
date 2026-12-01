# W1D2 Notes: List & Dict Comprehensions (Java Streams Equivalent)

## 1. Bracket Symmetry (Matches Empty Collection Literals)

| Collection Type | Empty Literal | Comprehension Wrapper | Inside the Wrapper |
| :--- | :--- | :--- | :--- |
| **`list`** (`ArrayList`) | `[]` | **`[`** `...` **`]`** | Single item: `o.customer` |
| **`dict`** (`HashMap`) | `{}` | **`{`** `...` **`}`** | Key-value pair with `:`: `o.customer: o.amount` |
| **`set`** (`HashSet`) | `set()` | **`{`** `...` **`}`** | Single item (no `:`): `o.customer` |

## 2. The Mental Formula (Read Left-to-Right)
* **List Comprehension:** `[ <WHAT_TO_KEEP> for <ITEM> in <COLLECTION> if <CONDITION> ]`
* **Dict Comprehension:** `{ <KEY>: <VALUE> for <ITEM> in <COLLECTION> if <CONDITION> }`

## 3. Java Streams -> Python Comprehension Bridge

| Operation | Java 8+ Streams | Python Comprehension |
| :--- | :--- | :--- |
| **Map (`List<String>`)** | `orders.stream().map(Order::customer).toList()` | `[o.customer for o in orders]` |
| **Filter + Map** | `orders.stream().filter(o -> o.amount > 300).map(Order::customer).toList()` | `[o.customer for o in orders if o.amount > 300]` |
| **List -> O(1) Lookup Map** | `orders.stream().collect(Collectors.toMap(Order::orderId, o -> o))` | `{o.order_id: o for o in orders}` |
| **Filter + Map to Dict** | `orders.stream().filter(o -> !o.status.equals("CANCELLED")).collect(Collectors.toMap(Order::customer, Order::amount))` | `{o.customer: o.amount for o in orders if o.status != "CANCELLED"}` |

## 4. Syntax Traps to Avoid
* **Always include `for <ITEM>`:** Never jump straight from `<KEY>: <VALUE>` to `in <COLLECTION>`—Python requires `for <ITEM>` in the middle to bind the loop variable.
* **No trailing colon `:`:** Unlike a standard `for o in orders:` block, comprehensions do **not** end the `for` or `if` clause with a colon (the only `:` allowed in a dict comprehension is between `<KEY>: <VALUE>`).
* **Keep it to 1 loop:** If you ever find yourself nesting two `for` loops inside `[...]`, stop and write a standard `for` loop instead for readability.
