from pydantic import BaseModel, Field


# Parentheses (BaseModel) are Python's syntax for extends BaseModel in Java.
class CustomerAccount(BaseModel):
    id: int = Field(..., description="The unique identifier for the account")
    owner: str = Field(..., description="The name of the account owner")
    active: bool = Field(..., description="Indicates if the account is active")
    balance: float = Field(..., description="The current balance of the account")


# 2. Raw dictionaries (just like JSON coming from an API or database)
raw_accounts = [
    {"id": 101, "owner": "Arjun", "balance": 500.0, "active": True},
    {"id": 102, "owner": "Priya", "balance": 1200.0, "active": False},
    {"id": 103, "owner": "Rohan", "balance": 750.0},  # 'active' defaults to True!
]

# 3. Convert each dict into a real CustomerAccount object
accounts: list[CustomerAccount] = []
for raw in raw_accounts:
    # '**raw' unpacks {"id": 101, ...} into CustomerAccount(id=101, ...)
    account_obj = CustomerAccount(**raw)
    accounts.append(account_obj)

# 4. Now use clean Object dot-notation (acc.owner, acc.balance)!
for acc in accounts:
    if acc.active and acc.balance > 400:
        print(f"VIP Customer: {acc.owner} (${acc.balance:.2f})")
