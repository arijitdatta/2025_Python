from pydantic import BaseModel, Field


class Transaction(BaseModel):
    tx_id: str = Field(..., description="The unique identifier for the transaction")
    customer: str = Field(
        ..., description="The name of the customer associated with the transaction"
    )
    amount: float = Field(..., description="The amount of the transaction")
    flagged: bool = Field(
        ..., description="Indicates if the transaction is flagged for review"
    )


transactions: list[Transaction] = []
transactions.append(
    Transaction(tx_id="TX01", customer="Aarav", amount=1200.0, flagged=True)
)
transactions.append(
    Transaction(tx_id="TX02", customer="Diya", amount=450.0, flagged=False)
)
transactions.append(
    Transaction(tx_id="TX03", customer="Ishaan", amount=3200.5, flagged=True)
)
transactions.append(
    Transaction(tx_id="TX04", customer="Meera", amount=80.0, flagged=False)
)

flagged_transactions = [eachTx.tx_id for eachTx in transactions if eachTx.flagged]
tx_more_than_500: dict[str, float] = {
    eachTx.tx_id: eachTx.amount for eachTx in transactions if eachTx.amount > 500
}


def stream_clean_transactions(txns: list[Transaction]):
    for eachTxn in txns:
        if not eachTxn.flagged:
            yield eachTxn


with open("clean_txns.txt", "w") as fileOut:
    for clean_txn in stream_clean_transactions(transactions):
        fileOut.writelines(
            f"{clean_txn.tx_id}: {clean_txn.customer},(${clean_txn.amount})\n"
        )  # this dollar sign is just for currency, not a variable. It is a string literal.

with open("clean_txns.txt", "r") as fileIn:
    for eachLine in fileIn:
        print(eachLine.strip())
