import math


def calculate_zscore(amount: float, history: list[dict]) -> float:
    """Z-score of current transaction amount vs customer history."""
    if len(history) < 2:
        return 0.0

    amounts = [float(h.get("settlement_amount", 0)) for h in history]
    n = len(amounts)
    mean = sum(amounts) / n
    variance = sum((x - mean) ** 2 for x in amounts) / n
    std = math.sqrt(variance)

    if std == 0:
        return 0.0

    return round((amount - mean) / std, 4)
