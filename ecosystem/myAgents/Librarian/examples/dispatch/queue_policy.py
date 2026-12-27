"""Example for the documentation agents. No remote calls are made."""


def reserve_questions(requested: int, available: int) -> int:
    """Reserve up to three questions from the remaining shared budget.

    Other workers can use the same budget. The caller holds the queue lock
    and supplies the current count before subtracting this reservation.
    """
    if requested < 0 or available < 0:
        raise ValueError("Counts cannot be negative")
    if not available:
        return 0
    return min(3, requested, available)
