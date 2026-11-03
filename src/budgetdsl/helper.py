PRIORITY = {"must pay": 0, "high": 1, "medium": 2, "low": 3}


def normalize_priority(value) -> str:
    if value is None:
        return "low"

    return str(getattr(value, "level", value)).strip().lower()


def priority_rank(value) -> int:
    return PRIORITY.get(normalize_priority(value), 99)
