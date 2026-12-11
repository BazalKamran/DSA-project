
import sys
from dataclasses import dataclass

from sort_helpers import build_digit_keys



def selection_sort(items, metrics):
    """Find the smallest remaining element and swap it to the front. O(n²) always, O(1) space, unstable."""
    n = len(items)
    for i in range(n - 1):
        smallest = i
        for j in range(i + 1, n):
            if metrics.compare(items[j], items[smallest]) < 0:
                smallest = j
        metrics.swap(items, i, smallest)  # swap() does nothing when smallest == i
    return items



def merge_sort(items, metrics):
    """Split in halves, sort each half, merge them. O(n log n) always, O(n) space, stable."""
    if len(items) <= 1:
        return list(items)
    return _merge_sort(items, 0, len(items), metrics)


def _merge_sort(items, low, high, metrics):
    """Sort the part items[low:high] and return it as a new list."""
    if high - low <= 1:
        return items[low:high]
    middle = (low + high) // 2
    left = _merge_sort(items, low, middle, metrics)
    right = _merge_sort(items, middle, high, metrics)
    return merge(left, right, metrics)


def merge(left, right, metrics):
    """Merge two sorted lists into one sorted list."""
    result = []
    i = 0  # position in left
    j = 0  # position in right
    while i < len(left) and j < len(right):
        if metrics.compare(left[i], right[j]) <= 0:  # "<=": on a tie take LEFT first -> stable
            result.append(left[i])
            i += 1
        else:
            result.append(right[j])
            j += 1
        metrics.count_move()


    rest_of_left = left[i:]
    rest_of_right = right[j:]
    result.extend(rest_of_left)
    metrics.count_move(len(rest_of_left))
    result.extend(rest_of_right)
    metrics.count_move(len(rest_of_right))
    return result



def insertion_sort(items, metrics):
    """Take the next element and shift bigger elements right until its place is found.
    Best O(n), worst O(n²), O(1) space, stable. (Bucket Sort uses it to sort each bucket.)"""
    for i in range(1, len(items)):
        current = items[i]
        j = i - 1
        while j >= 0 and metrics.compare(items[j], current) > 0:
            items[j + 1] = items[j]  # shift one place right (a move, not a swap)
            metrics.count_move()
            j -= 1
        if j + 1 != i:  # current really moved
            items[j + 1] = current
            metrics.count_move()
    return items



def bubble_sort(items, metrics):
    """Swap neighbours that are in the wrong order; stop when a whole pass swaps nothing.
    Best O(n), worst O(n²), O(1) space, stable."""
    n = len(items)
    for pass_number in range(n - 1):
        swapped = False
        for j in range(n - 1 - pass_number):  # the last pass_number elements are already in place
            if metrics.compare(items[j], items[j + 1]) > 0:
                metrics.swap(items, j, j + 1)
                swapped = True
        if not swapped:
            break  # already sorted
    return items



def quick_sort(items, metrics):
    
    _quick_sort(items, 0, len(items) - 1, metrics)
    return items


def _quick_sort(items, low, high, metrics):

    while low < high:
        pivot = items[(low + high) // 2]

        
        less = low
        i = low
        greater = high
        while i <= greater:
            result = metrics.compare(items[i], pivot)
            if result < 0:
                metrics.swap(items, less, i)
                less += 1
                i += 1
            elif result > 0:
                metrics.swap(items, i, greater)
                greater -= 1
            else:
                i += 1

        
        if less - low < high - greater:
            _quick_sort(items, low, less - 1, metrics)
            low = greater + 1
        else:
            _quick_sort(items, greater + 1, high, metrics)
            high = less - 1



def shell_sort(items, metrics):
    
    n = len(items)

    gap = 1
    while gap < n // 3:
        gap = 3 * gap + 1  # 1, 4, 13, 40, 121, ...

    while gap >= 1:
        for i in range(gap, n):
            current = items[i]
            j = i
            while j >= gap and metrics.compare(items[j - gap], current) > 0:
                items[j] = items[j - gap]  # shift by 'gap' (a move, not a swap)
                metrics.count_move()
                j -= gap
            if j != i:
                items[j] = current
                metrics.count_move()
        gap = gap // 3
    return items


# ================================================================ 7. Heap Sort
def heap_sort(items, metrics):
    """Build a max-heap (every parent >= its children; the biggest is at the top, index 0),
    then repeatedly swap the top to the end and repair the heap ("sift down").
    O(n log n) always, O(1) space, unstable."""
    n = len(items)

    # Step 1: build the heap, starting from the last parent.
    for parent in range(n // 2 - 1, -1, -1):
        _sift_down(items, parent, n, metrics)

    # Step 2: move the biggest element to the end, one by one.
    for end in range(n - 1, 0, -1):
        metrics.swap(items, 0, end)
        _sift_down(items, 0, end, metrics)
    return items


def _sift_down(items, root, size, metrics):
    """Move items[root] down until it is >= both children. Children of i are 2i+1 and 2i+2."""
    while True:
        child = 2 * root + 1  # left child
        if child >= size:
            return
        right_child = child + 1
        if right_child < size and metrics.compare(items[right_child], items[child]) > 0:
            child = right_child  # use the bigger child
        if metrics.compare(items[child], items[root]) <= 0:
            return
        metrics.swap(items, root, child)
        root = child


# ================================================================ 8. Counting Sort
def counting_sort_by_key(values, key_list, k, metrics):
    """
    Stable counting sort. Every value is a position p, and key_list[p] is its key (a number 0..k-1).
      1. count how many values have each key
      2. turn the counts into running totals (where the block of each key ends)
      3. place the values from RIGHT to LEFT (this keeps equal keys in order = stable)
    Radix Sort uses this function for every digit.
    """
    count = [0] * k
    for value in values:
        count[key_list[value]] += 1

    for number in count:
        if number == len(values):
            return values  # every value has the same key: nothing to move

    total = 0
    for key in range(k):
        total += count[key]
        count[key] = total  # count[key] = where the block of this key ends

    output = [None] * len(values)
    for value in reversed(values):
        key = key_list[value]
        count[key] -= 1
        output[count[key]] = value
        metrics.count_move()
    return output


def counting_sort(items, metrics):
    """No comparisons. O(n + k) time and space, stable (k = number of different keys).
    Our keys are text and decimals, not small numbers, so:
      A. find the k different keys and number them 0..k-1 in sorted order (digit by digit)
      B. counting-sort all n records by that number."""
    if len(items) <= 1:
        return items
    digits, bases = build_digit_keys(items, metrics)  # digits[p] = the key of item p as a list of numbers

    # A1. the different keys (remember the first position of each one)
    keys = []
    for item_digits in digits:
        keys.append(tuple(item_digits))
    first_position = {}
    for position in range(len(keys)):
        if keys[position] not in first_position:
            first_position[keys[position]] = position
    different = list(first_position.values())

    # A2. put the different keys in order: counting sort on each digit, last digit first
    for d in range(len(bases) - 1, -1, -1):
        metrics.check_cancel()
        digit_list = []
        for item_digits in digits:
            digit_list.append(item_digits[d])
        different = counting_sort_by_key(different, digit_list, bases[d], metrics)

    # A3. number the different keys 0, 1, 2 ... in that order
    number_of_key = {}
    for number in range(len(different)):
        number_of_key[keys[different[number]]] = number

    # B. counting sort of all records by their number
    number_list = []
    for key in keys:
        number_list.append(number_of_key[key])
    order = counting_sort_by_key(list(range(len(items))), number_list, len(different), metrics)

    result = []
    for position in order:
        result.append(items[position])
    return result


# ================================================================ 9. Radix Sort
def radix_sort(items, metrics):
    """LSD Radix Sort: a stable counting sort on each digit, from the LAST digit to the first.
    A digit is one character of a text (or one byte of a number). No comparisons.
    O(d·(n + b)) time, O(n + b) space, stable."""
    if len(items) <= 1:
        return items
    digits, bases = build_digit_keys(items, metrics)

    order = list(range(len(items)))  # positions of the items, in their current order
    for d in range(len(bases) - 1, -1, -1):
        metrics.check_cancel()
        digit_list = []
        for item_digits in digits:
            digit_list.append(item_digits[d])
        order = counting_sort_by_key(order, digit_list, bases[d], metrics)

    result = []
    for position in order:
        result.append(items[position])
    return result


# ================================================================ 10. Bucket Sort
def bucket_sort(items, metrics):
    """Make n buckets over the key range, put every item in its bucket,
    Insertion-sort each bucket, then join the buckets.
    Average O(n + k), worst O(n²) when most keys fall into one bucket, O(n + k) space, stable."""
    n = len(items)
    if n <= 1:
        return items

    # The first sort level decides the bucket. Numbers and text are handled differently.
    first_keys = []  # (is_missing, value) of the first sort level for each item
    for item in items:
        first_keys.append(metrics.key_of(item)[0])
    present_values = []
    for is_missing, value in first_keys:
        if not is_missing:
            present_values.append(value)

    if len(present_values) > 0 and not isinstance(present_values[0], str):
        bucket_numbers = _number_buckets(first_keys, present_values, metrics.directions[0], n)
    else:
        bucket_numbers = _digit_buckets(items, metrics, n)

    # Put every item into its bucket.
    buckets = []
    for _ in range(n):
        buckets.append([])
    for position in range(n):
        buckets[bucket_numbers[position]].append(items[position])
        metrics.count_move()

    # Sort each bucket and join them.
    result = []
    for number in range(n):
        if number % 1000 == 0:
            metrics.check_cancel()
        insertion_sort(buckets[number], metrics)
        result.extend(buckets[number])
        metrics.count_move(len(buckets[number]))
    return result


def _number_buckets(first_keys, present_values, ascending, n):
    """Latitude/Longitude: bucket = (value - smallest) / (biggest - smallest) * n.
    Missing values go into the last bucket."""
    smallest = present_values[0]
    biggest = present_values[0]
    for value in present_values:
        if value < smallest:
            smallest = value
        if value > biggest:
            biggest = value

    bucket_numbers = []
    for is_missing, value in first_keys:
        if is_missing:
            bucket_numbers.append(n - 1)
            continue
        if biggest > smallest:
            fraction = (value - smallest) / (biggest - smallest)  # 0.0 ... 1.0
        else:
            fraction = 0.0
        if not ascending:
            fraction = 1.0 - fraction
        bucket = int(fraction * n)
        if bucket > n - 1:
            bucket = n - 1
        bucket_numbers.append(bucket)
    return bucket_numbers


def _digit_buckets(items, metrics, n):
    """Text: the bucket comes from the first digits (characters) that DIFFER between items.
    Digits that are the same for every item (like '2026-0' in all dates) are skipped."""
    digits, bases = build_digit_keys(items, metrics)

    varying_positions = []
    for p in range(len(bases)):
        for item_digits in digits:
            if item_digits[p] != digits[0][p]:
                varying_positions.append(p)
                break

    # Use enough of those digits to tell the n buckets apart.
    used_positions = []
    capacity = 1  # how many different values the used digits can make
    for p in varying_positions:
        if capacity >= n * 64:
            break
        capacity = capacity * bases[p]
        used_positions.append(p)

    bucket_numbers = []
    for item_digits in digits:
        number = 0
        for p in used_positions:
            number = number * bases[p] + item_digits[p]
        bucket_numbers.append(number * n // capacity)  # whole-number maths, no rounding errors
    return bucket_numbers


# ================================================================ the ten algorithms at a glance
@dataclass(frozen=True)
class AlgorithmInfo:
    name: str
    function: object
    best: str
    average: str
    worst: str
    space: str
    stable: bool
    uses_swaps: bool               # False: the algorithm shifts / copies / places instead of swapping
    summary: str
    comparison_based: bool = True  # False: Counting, Radix and Bucket Sort

    @property
    def stability_label(self):
        if self.stable:
            return "Stable"
        return "Unstable"

    @property
    def kind_label(self):
        if self.comparison_based:
            return "Comparison"
        return "Non-comparison"


ALGORITHMS = [
    AlgorithmInfo(name="Selection Sort", function=selection_sort,
                  best="O(n²)", average="O(n²)", worst="O(n²)", space="O(1)", stable=False, uses_swaps=True,
                  summary="Repeatedly selects the smallest remaining element and swaps it to the front."),
    AlgorithmInfo(name="Merge Sort", function=merge_sort,
                  best="O(n log n)", average="O(n log n)", worst="O(n log n)", space="O(n)", stable=True,
                  uses_swaps=False,
                  summary="Splits the list in halves, sorts each half, then merges them. Copies instead of swapping."),
    AlgorithmInfo(name="Insertion Sort", function=insertion_sort,
                  best="O(n)", average="O(n²)", worst="O(n²)", space="O(1)", stable=True, uses_swaps=False,
                  summary="Inserts each element into the sorted part on its left by shifting bigger elements right."),
    AlgorithmInfo(name="Bubble Sort", function=bubble_sort,
                  best="O(n)", average="O(n²)", worst="O(n²)", space="O(1)", stable=True, uses_swaps=True,
                  summary="Swaps neighbouring elements that are out of order; stops early when a pass makes no swap."),
    AlgorithmInfo(name="Quick Sort", function=quick_sort,
                  best="O(n log n)", average="O(n log n)", worst="O(n²)", space="O(log n)", stable=False,
                  uses_swaps=True,
                  summary="Partitions around a middle pivot into <, =, > groups (3-way) and sorts the < and > groups."),
    AlgorithmInfo(name="Shell Sort", function=shell_sort,
                  best="O(n log n)", average="O(n^1.25)", worst="O(n^1.5)", space="O(1)", stable=False,
                  uses_swaps=False,
                  summary="Insertion Sort on elements a 'gap' apart, gap shrinking 40, 13, 4, 1 (Knuth). "
                          "Average is about O(n^1.25) (measured, not proven)."),
    AlgorithmInfo(name="Counting Sort", function=counting_sort,
                  best="O(n + k)", average="O(n + k)", worst="O(n + k)", space="O(n + k)", stable=True,
                  uses_swaps=False, comparison_based=False,
                  summary="Counts how many records have each key and places them with running totals. k = number "
                          "of different keys (numbered first, digit by digit). No comparisons."),
    AlgorithmInfo(name="Bucket Sort", function=bucket_sort,
                  best="O(n + k)", average="O(n + k)", worst="O(n²)", space="O(n + k)", stable=True,
                  uses_swaps=False, comparison_based=False,
                  summary="Spreads records into n buckets by key range, Insertion-sorts each bucket, joins them. "
                          "Worst case when most records fall into one bucket."),
    AlgorithmInfo(name="Radix Sort", function=radix_sort,
                  best="O(d·(n + b))", average="O(d·(n + b))", worst="O(d·(n + b))", space="O(n + b)", stable=True,
                  uses_swaps=False, comparison_based=False,
                  summary="LSD: stable counting sort on each digit/character, last digit first. "
                          "d = digits per key, b = digit base. No comparisons."),
    AlgorithmInfo(name="Heap Sort", function=heap_sort,
                  best="O(n log n)", average="O(n log n)", worst="O(n log n)", space="O(1)", stable=False,
                  uses_swaps=True,
                  summary="Builds a max-heap, then repeatedly swaps the biggest element to the end and sifts down."),
]

# Look-ups used by the GUI: name -> info, and the list of names.
ALGORITHM_BY_NAME = {}
ALGORITHM_NAMES = []
for _info in ALGORITHMS:
    ALGORITHM_BY_NAME[_info.name] = _info
    ALGORITHM_NAMES.append(_info.name)


if __name__ == "__main__":
    from benchmark import run_demo, run_summary

    if len(sys.argv) > 1:
        run_demo(" ".join(sys.argv[1:]))  # e.g. python sorting.py heap
    else:
        run_summary()
