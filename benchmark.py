

import time
from dataclasses import dataclass

from data_manager import COLUMNS, DEFAULT_DATA_FILE, load_csv
from sort_helpers import SortMetrics, decorate, make_record_comparator, natural_compare
from sorting import ALGORITHM_BY_NAME, ALGORITHMS, AlgorithmInfo


# ================================================================ 1. sorting records (Sort tab)
def record_keys(item):
    
    return item[0]


def make_metrics(levels, cancel_event=None):
    
    directions = []
    for _column, ascending in levels:
        directions.append(ascending)
    return SortMetrics(make_record_comparator(levels), cancel_event,
                       key_function=record_keys, directions=directions)


@dataclass
class SortResult:
    records: list
    algorithm: AlgorithmInfo
    levels: list
    comparisons: int
    swaps: int
    moves: int
    elapsed_ms: float


def validate_levels(levels):
    
    if not levels:
        raise ValueError("Choose at least one column to sort by.")
    used = set()
    for column, _ascending in levels:
        if column not in COLUMNS:
            raise ValueError(f"Unknown column: {column}")
        if column in used:
            raise ValueError(f"The column '{column}' is used twice in the sort levels.")
        used.add(column)


def take_records(sorted_items):
    
    records = []
    for item in sorted_items:
        records.append(item[2])
    return records


def sort_records(records, levels, algorithm_name, cancel_event=None):
   
    validate_levels(levels)
    info = ALGORITHM_BY_NAME[algorithm_name]
    items = decorate(records, levels)  
    metrics = make_metrics(levels, cancel_event)

    start = time.perf_counter()
    sorted_items = info.function(items, metrics)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    return SortResult(
        records=take_records(sorted_items),
        algorithm=info,
        levels=list(levels),
        comparisons=metrics.comparisons,
        swaps=metrics.swaps,
        moves=metrics.moves,
        elapsed_ms=elapsed_ms,
    )


@dataclass
class BenchmarkRow:
    algorithm: object  
    elapsed_ms: float
    comparisons: int
    swaps: int
    moves: int
    verified: bool


@dataclass
class BenchmarkReport:
    rows: list
    record_count: int
    column: str
    ascending: bool

    @property
    def all_verified(self):
        for row in self.rows:
            if not row.verified:
                return False
        return True


def is_correct_result(sorted_items, original_items, compare, reference_keys):
    
    if len(sorted_items) != len(original_items):
        return False

    # Check 1: every neighbour pair is in the right order.
    for index in range(len(sorted_items) - 1):
        if compare(sorted_items[index], sorted_items[index + 1]) > 0:
            return False


    seen = [False] * len(original_items)
    for item in sorted_items:
        position = item[1]
        if seen[position]:
            return False
        seen[position] = True

   
    if reference_keys is not None:
        for index in range(len(sorted_items)):
            if sorted_items[index][0] != reference_keys[index]:
                return False
    return True


def run_benchmark(records, column, ascending=True, on_progress=None, cancel_event=None):
    
    levels = [(column, ascending)]
    validate_levels(levels)
    base_items = decorate(records, levels)  
    compare = make_record_comparator(levels)

    rows = []
    reference_keys = None  
    number = 0
    for info in ALGORITHMS:
        number += 1
        if on_progress:
            on_progress(f"Running {info.name} ({number} of {len(ALGORITHMS)}) on {len(base_items)} records...")

        items = list(base_items) 
        metrics = make_metrics(levels, cancel_event)

        start = time.perf_counter()
        result = info.function(items, metrics)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        verified = is_correct_result(result, base_items, compare, reference_keys)
        if reference_keys is None and verified:
            reference_keys = []
            for item in result:
                reference_keys.append(item[0])

        rows.append(BenchmarkRow(info, elapsed_ms, metrics.comparisons, metrics.swaps, metrics.moves, verified))

    return BenchmarkReport(rows, len(base_items), column, ascending)



STABILITY_PAIRS = [(2, "a"), (2, "b"), (1, "c"), (2, "d"), (1, "e"), (0, "f"), (2, "g"), (1, "h")]


def compare_by_key(pair_a, pair_b):
    
    return natural_compare(pair_a[0], pair_b[0])


def key_of_pair(pair):
    
    return ((0, pair[0]),)


def _pair_metrics():

    return SortMetrics(compare_by_key, key_function=key_of_pair)


def _labels_with_key(pairs, key):
    labels = []
    for item_key, label in pairs:
        if item_key == key:
            labels.append(label)
    return labels


def _kept_order(result):
    
    for key in (0, 1, 2):
        if _labels_with_key(result, key) != _labels_with_key(STABILITY_PAIRS, key):
            return False
    return True


def find_algorithm(text):
    
    for info in ALGORITHMS:
        if text.strip().lower() in info.name.lower():
            return info.name
    names = []
    for info in ALGORITHMS:
        names.append(info.name)
    raise SystemExit(f"Unknown algorithm '{text}'. Choose one of: " + ", ".join(names))


def _first_real_records(how_many):
    
    if not DEFAULT_DATA_FILE.exists():
        return []
    records, _report = load_csv(DEFAULT_DATA_FILE)
    return records[:how_many]


def run_summary():
    """One line per algorithm: sorts numbers correctly?, stability check, and 2,000 real records."""
    records = _first_real_records(2000)
    numbers = [29, -4, 15, 0, 15, -33.5, 8, 2]
    print(f"{'Algorithm':36} {'numbers':8} {'stable?':16} {'2,000 real records (Country, then Name)'}")

    for info in ALGORITHMS:
        numbers_ok = info.function(list(numbers), SortMetrics()) == [-33.5, -4, 0, 2, 8, 15, 15, 29]
        if numbers_ok:
            numbers_text = "OK"
        else:
            numbers_text = "WRONG"
        stable = _kept_order(info.function(list(STABILITY_PAIRS), _pair_metrics()))
        stable_text = f"{stable} ({info.stability_label})"

        line = f"{info.name:36} {numbers_text:8} {stable_text:16}"
        if records:
            result = sort_records(records, [("Country", True), ("Scientific Name", True)], info.name)
            line += (f" {result.elapsed_ms:8.1f} ms  comparisons {result.comparisons:>9,}  "
                     f"swaps {result.swaps:>7,}  moves {result.moves:>9,}")
        print(line)
    print("\nDetailed demo of one algorithm:  python sorting.py heap")


def _sort_and_report(function, values, compare=None, key=None):
    """Sort a small list, print before/after and the counts, return the result."""
    metrics = SortMetrics(compare, key_function=key)
    result = function(list(values), metrics)
    print(f"  before: {values}")
    print(f"  after:  {result}")
    print(f"  comparisons={metrics.comparisons}, swaps={metrics.swaps}, moves={metrics.moves}")
    return result


def run_demo(name):
    """Detailed demo of one algorithm: numbers, words, stability check, 2,000 real records."""
    name = find_algorithm(name)
    info = ALGORITHM_BY_NAME[name]
    print("=" * 70)
    print(info.name)
    print(f"Best {info.best} | Average {info.average} | Worst {info.worst} | "
          f"Space {info.space} | {info.stability_label}")
    print(info.summary)
    print("=" * 70)

    print("\n1) Numbers (negatives and duplicates):")
    _sort_and_report(info.function, [29, -4, 15, 0, 15, -33.5, 8, 2])

    print("\n2) Words:")
    _sort_and_report(info.function, ["tiger", "lion", "bear", "eagle", "ant"])

    print("\n3) Stability check - pairs (key, original position), sorted by key only:")
    result = _sort_and_report(info.function, STABILITY_PAIRS, compare_by_key, key=key_of_pair)
    print(f"  equal keys kept their order: {_kept_order(result)}  (label says: {info.stability_label})")

    print("\n4) Real wildlife records:")
    sample = _first_real_records(2000)
    if not sample:
        print("  No data/wildlife_records.csv yet - collect records in the app first.")
        return
    result = sort_records(sample, [("Country", True), ("Scientific Name", True)], name)
    print(f"  Sorted {len(sample)} real records by Country, then Scientific Name.")
    print(f"  time={result.elapsed_ms:.2f} ms, comparisons={result.comparisons:,}, "
          f"swaps={result.swaps:,}, moves={result.moves:,}")
    print("  first 5 rows:")
    for record in result.records[:5]:
        print(f"    {record['Country']:<15} {record['Scientific Name']}")
