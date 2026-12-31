def total(prices, discount=0):
    return max(0, sum(prices) - discount)
