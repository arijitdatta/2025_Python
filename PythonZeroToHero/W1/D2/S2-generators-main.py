# 1. Write a generator function stream_transactions(amounts: list[float], min_threshold: float) that loops through amounts and yields only the amounts greater than or equal to min_threshold.
# 2. Call stream_transactions([120.0, 45.0, 890.0, 310.0, 15.0], 100.0) and loop over it with a for loop to print each qualifying transaction.


def stream_transactions(amounts: list[float], min_threshold: float):
    for eachAmt in amounts:
        if eachAmt >= min_threshold:
            print("Yielding amount:", eachAmt)
            yield eachAmt


gen = stream_transactions([120.0, 45.0, 890.0, 310.0, 15.0], 100.0)

"""
Till here if you execute, you will get: 
<generator object stream_transactions at 0x107731210>  -->  It is NOT an error—it is Python's toString() output showing that you 
created a lazy Iterator object, which stays paused until a for loop calls next() on it -> so the for loop does the next() part!
"""

for transaction in gen:
    print("Processing transaction:", transaction)
