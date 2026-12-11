
import csv
import json
import math
import os
import re
import shutil
from datetime import datetime
from pathlib import Path


COLUMNS = [
    "Scientific Name",
    "Common Name",
    "Kingdom",
    "Country",
    "Observation Date",
    "Latitude",
    "Longitude",
    "Occurrence ID",
]

NUMERIC_COLUMNS = ["Latitude", "Longitude"]
TEXT_COLUMNS = [column for column in COLUMNS if column not in NUMERIC_COLUMNS]

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
DEFAULT_DATA_FILE = DATA_DIR / "wildlife_records.csv"


def is_numeric_column(column):
    """True for Latitude / Longitude."""
    return column in NUMERIC_COLUMNS


# ---------------------------------------------------------------------------
# Cleaning helpers
# ---------------------------------------------------------------------------
def clean_text(value):
    """Turn any value into a tidy one-line string ("" if missing)."""
    if value is None:
        return ""
    # split() + join() removes extra spaces, tabs and new lines.
    return " ".join(str(value).split())


def parse_coordinate(value, lowest, highest):
   
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):  # rejects NaN and infinity
        return None
    if number < lowest or number > highest:
        return None
    return number


_DATE_PATTERN = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")


def normalize_date(event_date, year=None):
    
    text = clean_text(event_date)
    if text:
        text = text.split("/")[0]  # date range -> start date
        text = text.split("T")[0]  # remove time of day
        match = _DATE_PATTERN.match(text)
        if match:
            month = match.group(2)
            day = match.group(3)
            month_ok = month is None or 1 <= int(month) <= 12
            day_ok = day is None or 1 <= int(day) <= 31
            if month_ok and day_ok:
                return text
    if year not in (None, ""):
        try:
            year_number = int(year)
        except (TypeError, ValueError):
            return ""
        if 1 <= year_number <= 9999:
            return f"{year_number:04d}"
    return ""


def normalize_gbif_record(raw, common_name=""):
    
    occurrence_id = clean_text(raw.get("key") or raw.get("gbifID"))
    if not occurrence_id:
        return None

    latitude = parse_coordinate(raw.get("decimalLatitude"), -90.0, 90.0)
    longitude = parse_coordinate(raw.get("decimalLongitude"), -180.0, 180.0)
    # A coordinate is only useful as a pair. If one half is bad, drop both.
    if latitude is None or longitude is None:
        latitude = None
        longitude = None

    return {
        "Scientific Name": clean_text(raw.get("scientificName")),
        "Common Name": clean_text(raw.get("vernacularName")) or clean_text(common_name),
        "Kingdom": clean_text(raw.get("kingdom")),
        "Country": clean_text(raw.get("country")),
        "Observation Date": normalize_date(raw.get("eventDate"), raw.get("year")),
        "Latitude": latitude,
        "Longitude": longitude,
        "Occurrence ID": occurrence_id,
    }


def display_value(record, column):
   
    value = record.get(column)
    if value is None:
        return ""
    if is_numeric_column(column):
        return format_number(value)
    return str(value)


def format_number(value):
   
    if value is None:
        return ""
    return repr(float(value))



def record_to_row(record):
    """Record -> list of 8 strings for the CSV file."""
    row = []
    for column in COLUMNS:
        value = record.get(column)
        if is_numeric_column(column):
            row.append(format_number(value))
        else:
            row.append("" if value is None else str(value))
    return row


def row_to_record(row):
   
    record = {}
    for column in TEXT_COLUMNS:
        record[column] = clean_text(row.get(column))
    record["Latitude"] = parse_coordinate(row.get("Latitude"), -90.0, 90.0)
    record["Longitude"] = parse_coordinate(row.get("Longitude"), -180.0, 180.0)
    if record["Latitude"] is None or record["Longitude"] is None:
        record["Latitude"] = None
        record["Longitude"] = None
    if not record["Occurrence ID"]:
        return None
    return record


def load_csv(path):
    
    records = []
    seen_ids = set()
    report = {"rows_read": 0, "malformed": 0, "duplicates": 0}

    
    with open(path, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        header = [name.strip() for name in (reader.fieldnames or [])]
        if header != COLUMNS:
            raise ValueError(
                "This CSV file does not have the 8 Wildlife Explorer columns.\n"
                f"Expected: {', '.join(COLUMNS)}\nFound: {', '.join(header)}"
            )
        for row in reader:
            report["rows_read"] += 1
            if None in row:
                report["malformed"] += 1
                continue
            record = row_to_record(row)
            if record is None:
                report["malformed"] += 1
                continue
            if record["Occurrence ID"] in seen_ids:
                report["duplicates"] += 1
                continue
            seen_ids.add(record["Occurrence ID"])
            records.append(record)
    return records, report


def save_csv(path, records):
   
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    with open(temp_path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for record in records:
            writer.writerow(record_to_row(record))
    os.replace(temp_path, path)


def append_csv(path, records):
    
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0
    with open(path, "a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        if needs_header:
            writer.writerow(COLUMNS)
        for record in records:
            writer.writerow(record_to_row(record))
        file.flush()
        os.fsync(file.fileno())



STATE_FILE = DATA_DIR / "collection_state.json"
BACKUP_DIR = DATA_DIR / "backups"


def load_json(path):
   
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def save_json(path, data):
    
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False)
    temp.replace(path)


def state_file_for(output_csv):
    """The file that remembers how far a collection into output_csv got (to resume it)."""
    output_csv = Path(output_csv)
    if output_csv.resolve() == DEFAULT_DATA_FILE.resolve():
        return STATE_FILE
    return output_csv.with_name(output_csv.stem + "_state.json")


# ---------------------------------------------------------------- backups (target smaller than the file)
def _new_backup_folder(output_csv):
    """A new, empty folder: data/backups/<file name>_<date_time> (adds _2, _3 ... if it exists)."""
    name = Path(output_csv).stem
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = BACKUP_DIR / f"{name}_{stamp}"
    number = 1
    while folder.exists():
        number += 1
        folder = BACKUP_DIR / f"{name}_{stamp}_{number}"
    folder.mkdir(parents=True)
    return folder


def start_fresh_collection(output_csv, state_file=None):
    """'Collect NEW': MOVE the old CSV and its state file into a backup folder (nothing is deleted)."""
    output_csv = Path(output_csv)
    state_file = Path(state_file or state_file_for(output_csv))
    files_to_move = []
    for path in (output_csv, state_file):
        if path.exists():
            files_to_move.append(path)
    if not files_to_move:
        return None
    folder = _new_backup_folder(output_csv)
    for path in files_to_move:
        shutil.move(str(path), str(folder / path.name))
    return folder


def trim_collection(output_csv, keep, state_file=None):
    """'Keep first N': save a backup copy, then keep only the first `keep` records.
    The state file stays, so collecting more later continues after the last position."""
    output_csv = Path(output_csv)
    state_file = Path(state_file or state_file_for(output_csv))
    records = load_csv(output_csv)[0]
    folder = _new_backup_folder(output_csv)
    for path in (output_csv, state_file):
        if path.exists():
            shutil.copy2(str(path), str(folder / path.name))
    save_csv(output_csv, records[:keep])
    return folder, len(records)
