# 1. Write customer audit lines safely (auto-closes file when block ends)
with open("W1/D2/audit.log", "w", encoding="utf-8") as file:
    file.write("Account #101: Deposited $500.00\n")
    file.write("Account #102: Withdrew $120.00\n")

# 2. Read the file back safely
with open("W1/D2/audit.log", "r", encoding="utf-8") as file:
    for line in file:  # Bonus: a file object in Python is ALSO a lazy generator!
        print(f"Log Entry -> {line.strip()}")  # .strip() removes the trailing '\n'
