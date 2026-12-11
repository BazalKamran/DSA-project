
import hashlib
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

import requests

from data_manager import (DATA_DIR, DEFAULT_DATA_FILE, STATE_FILE, append_csv, load_csv, load_json,
                          normalize_gbif_record, save_json, state_file_for)

API_SEARCH_URL = "https://api.gbif.org/v1/occurrence/search"
SPECIES_URL = "https://api.gbif.org/v1/species/{}"
# Default: animals (taxonKey=1 = kingdom Animalia) that have coordinates.
DEFAULT_SOURCE_URL = ("https://api.gbif.org/v1/occurrence/search?taxonKey=1&hasCoordinate=true"
                      "&hasGeospatialIssue=false&occurrenceStatus=PRESENT")
PRESET_SOURCES = [
    ("Default — all animals worldwide (main dataset)", DEFAULT_SOURCE_URL),
    ("Birds of Pakistan", "https://www.gbif.org/occurrence/search?country=PK&taxon_key=212&has_coordinate=true"),
    ("Mammals worldwide", "https://api.gbif.org/v1/occurrence/search?taxonKey=359&hasCoordinate=true"
                          "&hasGeospatialIssue=false&occurrenceStatus=PRESENT"),
]

PAGE_SIZE = 300                  # GBIF gives at most 300 records per request
MAX_RECORDS_PER_QUERY = 100_000  # GBIF does not page past 100,000 results
FAST_PAGING_LIMIT = 10_000       # pages after result 10,000 are very slow, so we stop there
FIRST_SAVE = 5                   # save + show the first 5 records at once,
SAVE_EVERY = 25                  # then 25 at a time
USER_AGENT = "WildlifeExplorer/1.0 (CS200 university DSA project; educational use)"
COMMON_NAME_CACHE_FILE = DATA_DIR / "common_name_cache.json"
NOT_FILTERS = {"view", "advanced", "locale", "entity", "q_mode", "limit", "offset"}  # not search filters
STOPPED_BY_USER = "Stopped by the user."


class UnsupportedUrlError(ValueError):
    """A URL we cannot collect from."""


class InvalidUrlError(UnsupportedUrlError):
    """Text that is not a web address at all."""


class CollectionError(Exception):
    """The website keeps failing, or rejects our request."""



def parse_web_address(url):
    
    text = (url or "").strip()
    if text == "":
        raise InvalidUrlError("Please enter a URL.")
    for character in text:
        if character.isspace():
            raise InvalidUrlError("Invalid URL: a web address cannot contain spaces.")
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https"):
        raise InvalidUrlError("Invalid URL: only http:// or https:// addresses are supported.")
    try:
        host = (parsed.hostname or "").lower()
    except ValueError:
        host = ""
    if "." not in host:
        raise InvalidUrlError(f"Invalid URL: '{url.strip()}' is not a valid web address.")
    return host, parsed.path.rstrip("/"), parse_qsl(parsed.query)  # "a=1&b=2" -> [("a","1"), ("b","2")]


def snake_to_camel(name):
    
    words = name.split("_")
    result = words[0]
    for word in words[1:]:
        result += word[:1].upper() + word[1:]
    return result


def parse_source_url(url):
    
    host, path, pairs = parse_web_address(url)
    if host == "api.gbif.org" and path == "/v1/occurrence/search":
        filters = pairs
    elif host in ("www.gbif.org", "gbif.org") and path.endswith("/occurrence/search"):
        filters = []
        for name, value in pairs:
            filters.append((snake_to_camel(name), value))
    elif host in ("www.gbif.org", "gbif.org", "api.gbif.org"):
        raise UnsupportedUrlError("This is a GBIF address, but not an occurrence SEARCH.\n\nTip: on gbif.org open "
                                  "'Occurrences', choose filters, then copy the address bar, e.g.\n"
                                  "  https://www.gbif.org/occurrence/search?country=PK&taxon_key=212")
    else:
        raise UnsupportedUrlError("Unsupported URL.\n\nThis is not a GBIF occurrence search "
                                  "(https://www.gbif.org/occurrence/search?... or api.gbif.org/v1/occurrence/search?...)")
    real_filters = []
    for name, value in filters:
        if name not in NOT_FILTERS:
            real_filters.append((name, value))
    return real_filters


def query_identity(params):
    
    return urlencode(params)


def describe_query(params):
    if not params:
        return 
    parts = []
    for name, value in params:
        parts.append(f"{name}={value}")
    return ", ".join(parts)


def output_file_for(source_url):
    
    params = parse_source_url(source_url)
    if query_identity(params) == query_identity(parse_source_url(DEFAULT_SOURCE_URL)):
        return DEFAULT_DATA_FILE
    readable = "_".join(f"{name}-{value}" for name, value in params) or "all"
    readable = re.sub(r"[^A-Za-z0-9-]+", "_", readable)[:60].strip("_")
    short_code = hashlib.sha1(query_identity(params).encode("utf-8")).hexdigest()[:6]
    return DATA_DIR / f"collected_{readable}_{short_code}.csv"



def check_query_online(params, session=None, timeout=20):
    """Ask GBIF how many records match (limit=0: send only the count, no records)."""
    session = session or requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    try:
        response = session.get(API_SEARCH_URL, params=list(params) + [("limit", 0)], timeout=timeout)
    except (requests.ConnectionError, requests.Timeout) as error:
        raise CollectionError(f"Could not reach GBIF ({type(error).__name__}). Check your internet connection.") from None
    if response.status_code == 400:
        raise CollectionError(f"GBIF does not accept this query: {response.text.strip()[:200]}")
    if response.status_code != 200:
        raise CollectionError(f"GBIF answered with HTTP {response.status_code}. Try again later.")
    try:
        return int(response.json().get("count", 0))
    except (ValueError, TypeError):
        raise CollectionError("GBIF sent an answer that could not be read.") from None



class PageResult:
    

    def __init__(self):
        self.stopped = False   
        self.finished = True   
        self.new_records = 0   


class GbifCollector:
   
    SOURCE_NAME = "GBIF"

    def __init__(self, source_url=DEFAULT_SOURCE_URL, output_csv=DEFAULT_DATA_FILE, target=15_000,
                 lookup_common_names=True, state_file=None, cache_file=COMMON_NAME_CACHE_FILE,
                 page_delay=1.0, lookup_delay=0.05, max_retries=4, session=None,
                 on_status=None, on_progress=None, on_batch=None):
        self.params = self.parse_url(source_url)
        self.output_csv = Path(output_csv)
        self.target = min(int(target), MAX_RECORDS_PER_QUERY)  # TOTAL records wanted in the file
        self.lookup_common_names = lookup_common_names
        self.state_file = Path(state_file or state_file_for(self.output_csv))
        self.cache_file = Path(cache_file)
        self.page_delay = page_delay      # seconds between pages (be polite to the server)
        self.lookup_delay = lookup_delay
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

        # The GUI's functions to call with news (do nothing if not given).
        self.on_status = on_status or (lambda message: None)
        self.on_progress = on_progress or (lambda collected, target: None)
        self.on_batch = on_batch or (lambda records: None)

        self._not_paused = threading.Event()  # SET = keep going, CLEAR = paused
        self._not_paused.set()
        self._stop = threading.Event()        # SET = Stop was pressed

        self.common_name_cache = {}
        self.collected = 0  # records in the CSV file so far
        self.summary = {"new_records": 0, "duplicates_skipped": 0, "invalid_skipped": 0, "name_lookup_errors": 0,
                        "total_records": 0, "available_on_gbif": None, "errors": [], "finished_reason": ""}

    def parse_url(self, url):
        
        return parse_source_url(url)

    
    def pause(self):
        self._not_paused.clear()
        self.on_status("Paused. Click Resume to continue.")

    def resume(self):
        self._not_paused.set()
        self.on_status("Resumed.")

    def stop(self):
        self._stop.set()
        self._not_paused.set()  

    def _wait_if_paused(self):
        """Wait while paused. Returns False if Stop was pressed."""
        while not self._not_paused.is_set() and not self._stop.is_set():
            self._not_paused.wait(0.2)
        return not self._stop.is_set()

    def _sleep(self, seconds):
        self._stop.wait(seconds)  

    
    def _get_json(self, url, params=None):
       
        problem = ""
        for attempt in range(1, self.max_retries + 1):
            if self._stop.is_set():
                return None
            wait_seconds = 2 ** attempt
            try:
                response = self.session.get(url, params=params, timeout=30)
            except (requests.ConnectionError, requests.Timeout) as error:
                response = None
                problem = f"network problem: {type(error).__name__}"

            if response is not None:
                code = response.status_code
                if code == 200:
                    try:
                        return response.json()
                    except ValueError:
                        problem = "the server sent data that is not valid JSON"
                elif code == 404:
                    return None
                elif code == 429 or code >= 500:
                    problem = f"HTTP {code} (server busy)"
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        wait_seconds = int(retry_after)  # the server says how long to wait
                else:  # e.g. 400: our request is wrong, retrying will not help
                    raise CollectionError(f"{self.SOURCE_NAME} rejected the request (HTTP {code}): {response.text[:200]}")

            if attempt < self.max_retries:
                self.on_status(f"Problem: {problem}. Retrying in {wait_seconds} s "
                               f"(attempt {attempt + 1} of {self.max_retries})...")
                self._sleep(wait_seconds)
        raise CollectionError(f"Giving up after {self.max_retries} attempts: {problem}")

    def _common_name_for(self, raw):
        
        if raw.get("vernacularName"):
            return raw["vernacularName"]
        taxon_key = raw.get("acceptedTaxonKey") or raw.get("taxonKey")
        if not self.lookup_common_names or not taxon_key:
            return ""
        cache_key = str(taxon_key)
        if cache_key not in self.common_name_cache:
            try:
                species = self._get_json(SPECIES_URL.format(taxon_key))
            except CollectionError:
                self.summary["name_lookup_errors"] += 1
                return
            if self._stop.is_set():
                return ""
            self.common_name_cache[cache_key] = (species or {}).get("vernacularName") or ""
            self._sleep(self.lookup_delay)
        return self.common_name_cache[cache_key]

    def _ids_already_saved(self):
        ids = set()
        if self.output_csv.exists() and self.output_csv.stat().st_size > 0:
            for record in load_csv(self.output_csv)[0]:
                ids.add(record["Occurrence ID"])
        return ids

    def _save_records(self, records):
        
        if not records:
            return
        append_csv(self.output_csv, records)
        self.collected += len(records)
        self.summary["new_records"] += len(records)
        self.on_batch(records)
        self.on_progress(self.collected, self.target)

    def _batch_size(self):
        """5 records for the first batch (the user quickly sees it working), then 25."""
        if self.summary["new_records"] == 0:
            return FIRST_SAVE
        return SAVE_EVERY

    def _record_id(self, raw):
        return str(raw.get("key") or raw.get("gbifID") or "")  # GBIF calls the record id "key"

    def _to_record(self, raw, record_id):
        return normalize_gbif_record(raw, self._common_name_for(raw))  # -> our 8 columns (data_manager.py)

    def _process_page(self, results, seen_ids, description):
        """Turn the NEW results of one page into records and save them in small batches."""
        page = PageResult()
        batch = []
        for position, raw in enumerate(results):
            if not self._wait_if_paused():  # Stop was pressed
                page.stopped = True
                page.finished = False
                break
            record_id = self._record_id(raw)
            if record_id != "" and record_id in seen_ids:  # we already have it
                self.summary["duplicates_skipped"] += 1
                continue
            if position % 5 == 0:
                self.on_status(f"{description} (record {position + 1} of {len(results)}, "
                               "looking up common names)...")
            record = self._to_record(raw, record_id)
            if record is None:  # e.g. no id
                self.summary["invalid_skipped"] += 1
                continue

            seen_ids.add(record["Occurrence ID"])
            batch.append(record)
            page.new_records += 1
            if self.collected + len(batch) >= self.target:  
                page.finished = position == len(results) - 1  
                break
            if len(batch) >= self._batch_size():
                self._save_records(batch)
                batch = []
        self._save_records(batch)  
        return page

    def run(self):
        """Collect until the target is reached, Stop is pressed, or the website has no more records."""
        seen_ids = self._ids_already_saved()
        self.collected = len(seen_ids)
        self.on_progress(self.collected, self.target)
        if self.collected >= self.target:
            return self._finish(f"Nothing to collect: {self.output_csv.name} already has {self.collected} "
                                f"records, which is at least your target of {self.target} (the TOTAL in the file). "
                                "Choose a bigger target, or use another URL.")
        self.common_name_cache = load_json(self.cache_file)
        try:
            reason = self._collect(seen_ids)
        except CollectionError as error:
            self.summary["errors"].append(str(error))
            reason = f"Stopped because of an error: {error}"
        except OSError as error:
            self.summary["errors"].append(str(error))
            reason = f"Could not write the data file: {error}"
        finally:
            save_json(self.cache_file, self.common_name_cache)
        return self._finish(reason)

    def _finish(self, reason):
        self.summary["finished_reason"] = reason
        self.summary["total_records"] = self.collected
        self.on_status(reason)
        return self.summary

    def _partitions(self):
        
        for name, _value in self.params:
            if name == "month":
                return [([], MAX_RECORDS_PER_QUERY, "whole query")]
        parts = [([], FAST_PAGING_LIMIT, "whole query")]
        for month in range(1, 13):
            parts.append(([("month", str(month))], FAST_PAGING_LIMIT, f"month {month}"))
        return parts

    def _collect(self, seen_ids):
        
        query = query_identity(self.params)
        parts = self._partitions()
        part, offset = 0, 0
        state = load_json(self.state_file)
        if state.get("query") == query:  # same query as last time: continue where it stopped
            part = state.get("partition", 0)
            offset = state.get("next_offset", 0)
            if part > 0 or offset > 0:
                self.on_status(f"Resuming the previous collection (part {part + 1}, offset {offset}).")

        # STEP 2
        self.on_status("Checking the URL with GBIF...")
        available = check_query_online(self.params, self.session)
        self.summary["available_on_gbif"] = available
        if available == 0:
            return "GBIF has no records for this URL's filters - nothing to collect."
        self.on_status(f"GBIF reports {available:,} matching records. Collecting...")

        while self.collected < self.target:
            if not self._wait_if_paused():
                return STOPPED_BY_USER
            if part >= len(parts):
                return f"No more records can be collected quickly for this query. {self.collected} records collected."
            extra_filters, last_offset, part_name = parts[part]
            if offset >= last_offset:  # this part is used up: go to the next one
                part += 1
                offset = 0
                save_json(self.state_file, {"query": query, "partition": part, "next_offset": offset})
                continue

    
            limit = min(PAGE_SIZE, last_offset - offset)
            skipped = self.summary["duplicates_skipped"]
            self.on_status(f"Requesting records {offset + 1} to {offset + limit} (part {part + 1} of {len(parts)}: "
                           f"{part_name}) from GBIF (can take a minute when GBIF is busy)... "
                           f"Skipped so far: {skipped:,} records you already have.")
            response = self._get_json(API_SEARCH_URL, self.params + extra_filters + [("limit", limit), ("offset", offset)])
            if response is None:
                return STOPPED_BY_USER
            results = response.get("results") or []


            page = self._process_page(results, seen_ids, f"Processing page at offset {offset}")


            if page.finished:
                offset += len(results)
                if response.get("endOfRecords") or len(results) == 0:  # this part has no more records
                    part += 1
                    offset = 0
            save_json(self.state_file, {"query": query, "partition": part, "next_offset": offset})
            save_json(self.cache_file, self.common_name_cache)

            if page.stopped:
                return STOPPED_BY_USER
            if len(results) > 0 and page.new_records == 0:  # a whole page we already have: say so
                self.on_status(f"Skipping records you already have: {self.summary['duplicates_skipped']:,} so far. "
                               "The counter goes up again when new records are found.")
            self._sleep(self.page_delay)  # be polite to the server
        return f"Target of {self.target} records reached."


if __name__ == "__main__":
    
    import sys
    source = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_SOURCE_URL
    collector = GbifCollector(source_url=source, output_csv=output_file_for(source),
                              target=int(sys.argv[1]) if len(sys.argv) > 1 else 15_000, on_status=print)
    started = time.perf_counter()
    print(collector.run(), f"\nTook {time.perf_counter() - started:.0f} seconds.")
