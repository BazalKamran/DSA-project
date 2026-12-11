

import requests

from data_manager import load_json, normalize_gbif_record, save_json
from scraper import (
    STOPPED_BY_USER,
    USER_AGENT,
    CollectionError,
    GbifCollector,
    UnsupportedUrlError,
    parse_web_address,
    query_identity,
)

OBIS_API_URL = "https://api.obis.org/v3/occurrence"
GBIF_MATCH_URL = "https://api.gbif.org/v1/species/match"
OBIS_PAGE_SIZE = 1000
_WEBSITE_PAGES = {"taxon": "taxonid", "area": "areaid", "dataset": "datasetid", "node": "nodeid",
                  "institute": "instituteid"}


def is_obis_host(host):
    return host in ("obis.org", "www.obis.org", "api.obis.org")


def parse_obis_url(url):
    """OBIS URL -> list of (name, value) API parameters. Raises UnsupportedUrlError otherwise."""
    host, path, pairs = parse_web_address(url)
    if host == "api.obis.org" and path in ("/v3/occurrence", "/occurrence"):
        params = [(name, value) for name, value in pairs if name.lower() not in ("size", "after", "skip")]
        if not params:
            raise UnsupportedUrlError("Please add a filter to the OBIS search, e.g. ?taxonid=136980 (dolphins).")
        return params
    parts = [part for part in path.split("/") if part]
    if host in ("obis.org", "www.obis.org") and len(parts) == 2 and parts[0] in _WEBSITE_PAGES:
        return [(_WEBSITE_PAGES[parts[0]], parts[1])]
    raise UnsupportedUrlError(
        "This is an OBIS address, but not one Wildlife Explorer can collect from.\n\n"
        "Supported OBIS pages:\n"
        "  https://obis.org/taxon/136980    (a species or group, e.g. dolphins)\n"
        "  https://obis.org/area/34268      (an ocean area, e.g. the Arabian Sea)\n"
        "  https://obis.org/dataset/<id>    (one dataset)\n"
        "  https://api.obis.org/v3/occurrence?taxonid=136980")


def check_obis_online(params, session=None, timeout=30):
    """How many records OBIS has for these filters (downloads just 1 record)."""
    session = session or requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    try:
        response = session.get(OBIS_API_URL, params=list(params) + [("size", 1)], timeout=timeout)
    except (requests.ConnectionError, requests.Timeout) as error:
        raise CollectionError(f"Could not reach OBIS ({type(error).__name__}). Check your internet connection.") from None
    if response.status_code != 200:
        raise CollectionError(f"OBIS does not accept this query (HTTP {response.status_code}): "
                              f"{response.text.strip()[:200]}")
    try:
        return int(response.json().get("total") or 0)
    except (ValueError, TypeError):
        raise CollectionError("OBIS sent an answer that could not be read.") from None


class ObisCollector(GbifCollector):
    """
    Same Pause/Resume/Stop, saving and duplicate checks as GbifCollector (it inherits them).
    Only four things differ for OBIS: reading the URL, the record id, finding common names,
    and how the pages are requested.
    """

    SOURCE_NAME = "OBIS"

    def parse_url(self, url):
        return parse_obis_url(url)

    def _record_id(self, raw):
        """OBIS calls the record's unique id 'id'."""
        return str(raw.get("id") or "")

    def _to_record(self, raw, record_id):
        """One raw OBIS result -> our 8-column record. (Our cleaning code reads the id from 'key'.)"""
        raw_with_key = dict(raw)
        raw_with_key["key"] = record_id
        return normalize_gbif_record(raw_with_key, self._common_name_for(raw))

    def _common_name_for(self, raw):
        """OBIS's own common name, otherwise GBIF's common name for the same scientific name (remembered)."""
        if raw.get("vernacularName"):
            return raw["vernacularName"]
        name = raw.get("scientificName")
        if not self.lookup_common_names or not name:
            return ""

        cache_key = "name:" + name
        if cache_key not in self.common_name_cache:
            try:
                match = self._get_json(GBIF_MATCH_URL, [("name", name)]) or {}
            except CollectionError:
                self.summary["name_lookup_errors"] += 1
                return ""
            if match.get("matchType") in ("EXACT", "FUZZY") and match.get("usageKey"):
                self.common_name_cache[cache_key] = str(match["usageKey"])  # GBIF's number for this taxon
            else:
                self.common_name_cache[cache_key] = ""

        taxon_key = self.common_name_cache[cache_key]
        if taxon_key == "":
            return ""
        return super()._common_name_for({"taxonKey": taxon_key})  # the GBIF lookup in scraper.py

    def _collect(self, seen_ids):
        """Page through OBIS: "the next 1,000 records after the last id". Returns the reason for stopping."""
        query = query_identity(self.params)
        state = load_json(self.state_file)
        after = None  # the id of the last record we received (None = start at the beginning)
        if state.get("query") == query:
            after = state.get("after")
        if after:
            self.on_status("Resuming the previous OBIS collection.")

        self.on_status("Checking the URL with OBIS...")
        available = check_obis_online(self.params, self.session)
        self.summary["available_on_gbif"] = available
        if available == 0:
            return "OBIS has no records for this URL's filters - nothing to collect."

        while self.collected < self.target:
            if not self._wait_if_paused():
                return STOPPED_BY_USER
            self.on_status(f"Requesting {OBIS_PAGE_SIZE} records from OBIS (skipped so far: "
                           f"{self.summary['duplicates_skipped']:,} already saved). When OBIS is busy this can "
                           "take a minute - the window stays usable.")

            filters = self.params + [("size", OBIS_PAGE_SIZE)]
            if after:
                filters = filters + [("after", after)]
            response = self._get_json(OBIS_API_URL, filters)
            if response is None:
                return STOPPED_BY_USER
            results = response.get("results") or []

            page = self._process_page(results, seen_ids, "Processing OBIS records")

            if page.finished and len(results) > 0:
                after = results[-1]["id"]  # next time: continue after the last record of this page
            save_json(self.state_file, {"query": query, "after": after})
            save_json(self.cache_file, self.common_name_cache)

            if page.stopped:
                return STOPPED_BY_USER
            if self.collected >= self.target:
                break
            if len(results) < OBIS_PAGE_SIZE:  # a short page means OBIS has nothing more
                return "OBIS has no more records for this URL."
            self._sleep(self.page_delay)
        return f"Target of {self.target} records reached."
