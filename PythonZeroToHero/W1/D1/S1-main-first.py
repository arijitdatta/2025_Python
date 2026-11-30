def greetCustomer(customerName: str, balance: float) -> str:
    if balance > 1000:
        return f"Hello VIP {customerName}, you have a high balance of ${balance:.2f}."
    elif balance > 500:
        return f"Hello {customerName}, you have a moderate balance of ${balance:.2f}."
    else:
        return f"Hello {customerName}, you have a low balance of ${balance:.2f}."


msg1 = greetCustomer("Arjun", 1500.50)
msg2 = greetCustomer("Priya", 250.0)

print(msg1)
print(msg2)
