# A list of dictionaries (like List<Map<String, Object>> in Java)
# Mental Model: List<Map<String, Object>> (like a 3-row table in memory)
# - Outer [...] = list of 3 independent rows (indexed 0, 1, 2 — NOT keyed by ID)
# - Inner {...} = dict (HashMap) for one row, where every field name ("id", "owner", etc.)
#                 is a str key and its value is an Object/Any (int, str, bool, float).
# - Dict lookup uses brackets: row["owner"]  |  Pydantic Object uses dots: acc.owner

# 1. A DICTIONARY (HashMap) - accessed with ["key"]
accounts = [
    {"id": 101, "owner": "Arjun", "active": True, "balance": 1500.50},
    {"id": 102, "owner": "Priya", "active": False, "balance": 250.00},
    {"id": 103, "owner": "Rohan", "active": True, "balance": 750.00},
]

for acc in accounts:
    if acc["active"] and acc["balance"] > 750:  # True/False are capitalized in Python
        print(
            f"Active Account #{acc['id']} belongs to {acc['owner']} with a balance of ${acc['balance']:.2f}"
        )

print("Print an individual account's details:")
firstElementIndex = 0
print(accounts[firstElementIndex])
print(accounts[firstElementIndex]["owner"])
