

import time
from dataclasses import dataclass

from data_manager import COLUMNS, is_numeric_column
from sort_helpers import compare_keys, sort_key

LINEAR = "Linear Search"


@dataclass
class SearchResult:
    matches: list
    comparisons: int
    elapsed_ms: float
    algorithm: str
    message: str = ""


def make_search_key(column, value):
   
    if column not in COLUMNS:
        raise ValueError(f"Unknown column: {column}")
    text = "" if value is None else str(value).strip()
    if text == "":
        raise ValueError("Please type a value to search for.")
    if is_numeric_column(column):
        try:
            return (0, float(text))
        except ValueError:
            raise ValueError(f"{column} must be a number, for example 33.68 or -12.5.") from None
    return (0, text.casefold())


def linear_search(records, column, value):
    
    target = make_search_key(column, value)
    start = time.perf_counter()
    matches = []
    comparisons = 0
    for record in records:
        comparisons += 1
        if compare_keys(sort_key(record, column), target) == 0:
            matches.append(record)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return SearchResult(matches, comparisons, elapsed_ms, LINEAR)


def search(records, column, value):
    """Entry point used by the GUI (Search tab)."""
    return linear_search(records, column, value)
