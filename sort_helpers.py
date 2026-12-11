

import struct

from data_manager import is_numeric_column



def sort_key(record, column):
    """Build the comparable key of one record for one column."""
    value = record.get(column)
    if is_numeric_column(column):
        if value is None or value == "":
            return (1, 0.0)
        return (0, float(value))
    text = "" if value is None else str(value).strip()
    if text == "":
        return (1, "")
    return (0, text.casefold())


def compare_keys(key_a, key_b, ascending=True):
   
    missing_a, value_a = key_a
    missing_b, value_b = key_b
    if missing_a or missing_b:
        if missing_a and missing_b:
            return 0
        return 1 if missing_a else -1  # missing goes last
    if value_a < value_b:
        return -1 if ascending else 1
    if value_a > value_b:
        return 1 if ascending else -1
    return 0


def natural_compare(a, b):
    
    if a is None or b is None:
        if a is None and b is None:
            return 0
        return 1 if a is None else -1
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def decorate(records, levels):
   
    items = []
    position = 0
    for record in records:
        keys = tuple(sort_key(record, column) for column, _ascending in levels)
        items.append((keys, position, record))
        position += 1
    return items


def make_record_comparator(levels):
    
    directions = [ascending for _column, ascending in levels]

    if all(directions):
       
        def compare_ascending(item_a, item_b):
            keys_a = item_a[0]
            keys_b = item_b[0]
            if keys_a < keys_b:
                return -1
            if keys_a > keys_b:
                return 1
            return 0

        return compare_ascending

    def compare(item_a, item_b):
        keys_a = item_a[0]
        keys_b = item_b[0]
        for level, ascending in enumerate(directions):
            result = compare_keys(keys_a[level], keys_b[level], ascending)
            if result != 0:
                return result
        return 0  # equal on every level

    return compare



class SortCancelled(Exception):
    """Raised inside an algorithm when the user presses Cancel."""


def plain_key(value):
    """Key of a plain value (number, text or None) - one ascending level."""
    if value is None:
        return ((1, 0.0),)
    return ((0, value),)


class SortMetrics:
    def __init__(self, compare_function=None, cancel_event=None, key_function=None, directions=None):
        self.comparisons = 0
        self.swaps = 0
        self.moves = 0
        self._compare = compare_function or natural_compare
        self._cancel_event = cancel_event
        self.key_of = key_function or plain_key
        self.directions = list(directions) if directions else [True]

    def compare(self, a, b):
        """Compare a and b (negative: a first, 0: equal, positive: b first)."""
        self.comparisons += 1
        # Every 50,000 comparisons, check whether the user pressed Cancel.
        if self._cancel_event is not None and self.comparisons % 50_000 == 0:
            if self._cancel_event.is_set():
                raise SortCancelled()
        return self._compare(a, b)

    def check_cancel(self):
        """Used by algorithms that make few comparisons (e.g. once per Radix pass)."""
        if self._cancel_event is not None and self._cancel_event.is_set():
            raise SortCancelled()

    def swap(self, items, i, j):
        """Exchange items[i] and items[j]. Swapping a place with itself is not counted."""
        if i == j:
            return
        items[i], items[j] = items[j], items[i]
        self.swaps += 1

    def count_move(self, how_many=1):
        """Record that elements were shifted/copied into a new position."""
        self.moves += how_many



MISSING_FLAG_BASE = 2  # the "missing" digit is 0 or 1
BYTE_BASE = 256


def float_to_ordered_int(value):
    
    value = float(value) + 0.0  # turns -0.0 into 0.0 (they are equal)
    bits = int.from_bytes(struct.pack(">d", value), "big")
    if bits >> 63:  # sign bit set: negative number
        return bits ^ 0xFFFF_FFFF_FFFF_FFFF
    return bits | (1 << 63)


def character_ranks(texts):
   
    present = bytearray(0x110000)  # one place for every possible character
    for text in texts:
        for character in text:
            present[ord(character)] = 1
    ranks = {}
    position = present.find(1)
    while position != -1:
        ranks[chr(position)] = len(ranks) + 1
        position = present.find(1, position + 1)
    return ranks


def build_digit_keys(items, metrics):
    
    keys = [metrics.key_of(item) for item in items]
    digits = [[] for _ in items]
    bases = []
    for level, ascending in enumerate(metrics.directions):
        pairs = [key[level] for key in keys]
        present_values = [value for missing, value in pairs if not missing]
        is_text = bool(present_values) and isinstance(present_values[0], str)

        # 1. the missing flag
        bases.append(MISSING_FLAG_BASE)
        for item_digits, (missing, _value) in zip(digits, pairs):
            item_digits.append(1 if missing else 0)

        if is_text:
            # 2. text: one digit per character, padded with 0
            ranks = character_ranks(present_values)
            top = len(ranks) + 1
            length = 0
            for value in present_values:
                if len(value) > length:
                    length = len(value)
            for item_digits, (missing, value) in zip(digits, pairs):
                codes = [0] * length
                if not missing:
                    for index, character in enumerate(value):
                        codes[index] = ranks[character]
                    if not ascending:
                        codes = [top - code for code in codes]
                item_digits.extend(codes)
            bases.extend([top + 1] * length)
        else:
            # 3. numbers: 8 bytes of the order-keeping whole number
            for item_digits, (missing, value) in zip(digits, pairs):
                if missing:
                    item_digits.extend([0] * 8)
                    continue
                number_bytes = float_to_ordered_int(value).to_bytes(8, "big")
                if ascending:
                    item_digits.extend(number_bytes)
                else:
                    item_digits.extend(BYTE_BASE - 1 - byte for byte in number_bytes)
            bases.extend([BYTE_BASE] * 8)
    return digits, bases
