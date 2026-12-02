
📊 Progress Tracker

• Current Session: W1D3 — Recall Gate (W1D2 Verification)
• Overall Progress: [Week 1 / 12 | Session 3 / 36] (5.6% → 8.3%)
• Next Milestone: W4D3 — Exam 1: The Data Pipeline

🔒 Day-Start Recall Problem (Testing W1D2)

Create W1/D3/main.py and write a script from scratch that performs the following steps:
1. Define a Pydantic model Transaction with fields:
	• tx_id: str
	• customer: str
	• amount: float
	• flagged: bool (defaults to False)
2. Start with this list of Transaction objects:
	• Transaction(tx_id="TX01", customer="Aarav", amount=1200.0, flagged=True)
	• Transaction(tx_id="TX02", customer="Diya", amount=450.0, flagged=False)
	• Transaction(tx_id="TX03", customer="Ishaan", amount=3200.5, flagged=True)
	• Transaction(tx_id="TX04", customer="Meera", amount=80.0, flagged=False)
3. Use a list comprehension to create flagged_ids: list[str] containing only the tx_ids where flagged is True.
4. Use a dict comprehension to create amount_by_tx: dict[str, float] mapping tx_id -> amount for all transactions with amount > 500.
5. Write a generator function stream_clean_transactions(txns: list[Transaction]) that yields only transactions where flagged is False.
6. Use a with context manager to write each clean transaction from your generator into "W1/D3/clean_txns.txt" in the format TX02: Diya ($450.00)\n, then read "W1/D3/clean_txns.txt" back using with and print every line alongside flagged_ids and amount_by_tx.

Exact Expected Console Output:

text
Flagged IDs: ['TX01', 'TX03']
High-Value Map: {'TX01': 1200.0, 'TX03': 3200.5}
Clean File Line -> TX02: Diya ($450.00)
Clean File Line -> TX04: Meera ($80.00)
Use code with caution.
Solve this locally in W1/D3/main.py until your terminal matches the exact output above, then reply recall done to unlock Step 1 of W1D3 (asyncio & async/await)!
