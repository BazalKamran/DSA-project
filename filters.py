
from dataclasses import dataclass

from data_manager import COLUMNS, is_numeric_column

TEXT_OPERATORS = ["contains", "starts with", "ends with", "equals", "does not equal"]
NUMERIC_OPERATORS = ["=", ">", "<", ">=", "<="]
NUMERIC_OPERATOR_NAMES = {
    "=": "equals (=)",
    ">": "greater than (>)",
    "<": "less than (<)",
    ">=": "greater than or equal (>=)",
    "<=": "less than or equal (<=)",
}
CONNECTORS = ["AND", "OR"]
FLOAT_TOLERANCE = 1e-9  # two decimals closer than this count as equal


def operators_for(column):
    """The operators the user may choose for this column."""
    if is_numeric_column(column):
        return NUMERIC_OPERATORS
    return TEXT_OPERATORS


@dataclass
class FilterCondition:
    column: str
    operator: str
    value: str
    negate: bool = False    # True means NOT
    connector: str = "AND"  # how this condition joins the PREVIOUS one

    def describe(self):
        """e.g.  Country equals 'Pakistan'   or   NOT (Country equals 'Pakistan')"""
        text = f"{self.column} {self.operator} '{self.value}'"
        if self.negate:
            return f"NOT ({text})"
        return text


def validate_condition(condition):
    """Raise ValueError with a friendly message if the condition is wrong."""
    if condition.column not in COLUMNS:
        raise ValueError(f"Unknown column: {condition.column}")
    if condition.operator not in operators_for(condition.column):
        raise ValueError(f"'{condition.operator}' cannot be used with {condition.column}.")
    if condition.connector not in CONNECTORS:
        raise ValueError("Connector must be AND or OR.")
    text = str(condition.value).strip()
    if text == "":
        raise ValueError("Please type a value for the filter.")
    if is_numeric_column(condition.column):
        try:
            float(text)
        except ValueError:
            raise ValueError(f"{condition.column} needs a number, for example 24.86 or -33.9.") from None


def _text_match(cell, operator, wanted):
    """Does a text cell match? Upper/lower case is ignored."""
    if cell is None or str(cell).strip() == "":  # missing value
        return operator == "does not equal"
    cell = str(cell).casefold()
    wanted = wanted.casefold()
    if operator == "contains":
        return wanted in cell
    if operator == "starts with":
        return cell.startswith(wanted)
    if operator == "ends with":
        return cell.endswith(wanted)
    if operator == "equals":
        return cell == wanted
    if operator == "does not equal":
        return cell != wanted
    raise ValueError(f"Unknown text operator: {operator}")


def _number_match(cell, operator, wanted):
    """Does a Latitude/Longitude cell match?"""
    if cell is None or cell == "":  # missing value
        return False
    try:
        cell = float(cell)
    except (TypeError, ValueError):
        return False  # an invalid stored value never matches
    if operator == "=":
        return abs(cell - wanted) <= FLOAT_TOLERANCE
    if operator == ">":
        return cell > wanted
    if operator == "<":
        return cell < wanted
    if operator == ">=":
        return cell >= wanted
    if operator == "<=":
        return cell <= wanted
    raise ValueError(f"Unknown numeric operator: {operator}")


def condition_matches(record, condition):
    """Does this ONE condition (including its NOT) accept the record?"""
    cell = record.get(condition.column)
    wanted = str(condition.value).strip()
    if is_numeric_column(condition.column):
        result = _number_match(cell, condition.operator, float(wanted))
    else:
        result = _text_match(cell, condition.operator, wanted)

    if condition.negate:  # NOT flips the answer
        return not result
    return result


def split_into_or_groups(conditions):
    """
    [A, AND B, OR C, AND D]  ->  [[A, B], [C, D]]
    Inside a group the conditions are joined by AND; the groups are joined by OR.
    """
    groups = []
    for index in range(len(conditions)):
        condition = conditions[index]
        if index == 0 or condition.connector == "OR":
            groups.append([condition])  # start a new group
        else:
            groups[-1].append(condition)  # AND: add to the current group
    return groups


def record_matches(record, conditions):
    """True if the record passes the whole AND / OR / NOT expression."""
    if not conditions:
        return True
    for group in split_into_or_groups(conditions):
        group_ok = True
        for condition in group:  # AND: every condition of the group must match
            if not condition_matches(record, condition):
                group_ok = False
                break
        if group_ok:  # OR: one matching group is enough
            return True
    return False


def apply_filters(records, conditions):
    """Return a NEW list with the records that match (in their original order)."""
    for condition in conditions:
        validate_condition(condition)
    result = []
    for record in records:
        if record_matches(record, conditions):
            result.append(record)
    return result


def describe_conditions(conditions):
    """Readable expression for the GUI, e.g.  (A AND B) OR (C)"""
    if not conditions:
        return "No filters active."
    groups = split_into_or_groups(conditions)
    parts = []
    for group in groups:
        texts = []
        for condition in group:
            texts.append(condition.describe())
        inner = " AND ".join(texts)
        if len(groups) > 1:
            inner = f"({inner})"
        parts.append(inner)
    return " OR ".join(parts)
