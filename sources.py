

import hashlib
import re

from data_manager import DATA_DIR
from obis import ObisCollector, check_obis_online, is_obis_host, parse_obis_url
from scraper import PRESET_SOURCES as GBIF_PRESETS
from scraper import (
    GbifCollector,
    UnsupportedUrlError,
    check_query_online,
    describe_query,
    output_file_for as gbif_output_file_for,
    parse_source_url,
    parse_web_address,
    query_identity,
)

INATURALIST_ON_GBIF_URL = ("https://api.gbif.org/v1/occurrence/search?datasetKey=50c9509d-22c7-4a22-a47d-8c48425ef4a7"
                           "&taxonKey=1&hasCoordinate=true")
# Ready-made sources for the "Choose a source" list. OBIS ids were checked on OBIS:
# 136980 = dolphins (Delphinidae), 136999 = sea turtles (Cheloniidae),
# 10193 = sharks & rays (Elasmobranchii).
PRESET_SOURCES = GBIF_PRESETS + [
    ("iNaturalist observations (via GBIF)", INATURALIST_ON_GBIF_URL),
    ("OBIS — Dolphins worldwide", "https://obis.org/taxon/136980"),
    ("OBIS — Sea turtles worldwide", "https://api.obis.org/v3/occurrence?taxonid=136999"),
    ("OBIS — Sharks & rays worldwide", "https://obis.org/taxon/10193"),
]
CUSTOM_SOURCE_LABEL = "Custom URL (type or paste a GBIF or OBIS address)"

SUPPORTED_SITES_TEXT = (
    "Wildlife Explorer collects from these wildlife websites:\n"
    "  - GBIF (all wildlife):  https://www.gbif.org/occurrence/search?...  or  https://api.gbif.org/v1/occurrence/search?...\n"
    "  - OBIS (ocean wildlife): https://obis.org/taxon/...,  /area/...,  /dataset/...  or  https://api.obis.org/v3/occurrence?...\n"
    "  - iNaturalist: through GBIF (choose 'iNaturalist observations (via GBIF)' in the list).")


def detect_source(url):
    """Return (site_name, query_parameters). Raises InvalidUrlError / UnsupportedUrlError with a reason."""
    host, _path, _pairs = parse_web_address(url)  # InvalidUrlError if not a web address at all
    if host in ("gbif.org", "www.gbif.org", "api.gbif.org"):
        return "GBIF", parse_source_url(url)
    if is_obis_host(host):
        return "OBIS", parse_obis_url(url)
    if host.endswith("inaturalist.org"):
        raise UnsupportedUrlError(
            "iNaturalist does not allow automated collection: its robots.txt forbids it and its website "
            "answers '403 Forbidden', so Wildlife Explorer does not scrape it.\n\n"
            "Good news: iNaturalist's research-grade observations are published on GBIF. Choose "
            "'iNaturalist observations (via GBIF)' in the source list, or use:\n" + INATURALIST_ON_GBIF_URL)
    raise UnsupportedUrlError(
        f"Unsupported URL: {host} is not a supported wildlife website.\n\n" + SUPPORTED_SITES_TEXT +
        "\n\nOther websites have different page layouts and access rules, so their data cannot be "
        "collected safely and correctly into the 8 wildlife columns.")


def output_file_for(url):
    """The CSV file a URL's records are saved into (the default GBIF query -> main dataset)."""
    site, params = detect_source(url)
    if site == "GBIF":
        return gbif_output_file_for(url)
    text = "_".join(f"{name}-{value}" for name, value in params)
    slug = re.sub(r"[^A-Za-z0-9-]+", "_", text)[:60].strip("_")
    digest = hashlib.sha1(query_identity(params).encode("utf-8")).hexdigest()[:6]
    return DATA_DIR / f"collected_obis_{slug}_{digest}.csv"


def describe_source(url):
    """e.g. 'OBIS - taxonid=136980'."""
    site, params = detect_source(url)
    return f"{site} - {describe_query(params)}"


def check_online(url, session=None):
    """Ask the website how many records match (downloads nothing). Returns (site, count)."""
    site, params = detect_source(url)
    if site == "GBIF":
        return site, check_query_online(params, session)
    return site, check_obis_online(params, session)


def make_collector(url, **options):
    """The right collector (GbifCollector or ObisCollector) for this URL."""
    site, _params = detect_source(url)
    collector_class = GbifCollector if site == "GBIF" else ObisCollector
    return collector_class(source_url=url, **options)
