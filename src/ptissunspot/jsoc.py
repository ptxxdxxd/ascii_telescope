"""HMI continuum images from JSOC, Stanford's archive of SDO data."""

# astropy publishes no type stubs, so its types end where its calls begin.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false, reportAttributeAccessIssue=false

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

# A JSON value can be anything until it has been checked.
from typing import Any
from urllib.parse import urlencode

import numpy as np
from astropy.io import fits

from ptissunspot.download import fetch
from ptissunspot.errors import PtissunspotError
from ptissunspot.geometry import DiskGeometry, Floats

# JSOC's https endpoint only speaks TLS 1.0, which current clients refuse.
JSOC_URL = "http://jsoc.stanford.edu"
SERIES = "hmi.Ic_720s"
KEYWORDS = "T_REC,CRPIX1,CRPIX2,CDELT1,CROTA2,RSUN_OBS,CRLT_OBS,CRLN_OBS"
TIME_FORMAT = "%Y.%m.%d_%H:%M:%S_TAI"
SEARCH_WINDOW = timedelta(hours=3)


class JsocError(PtissunspotError):
    pass


class NoImageError(JsocError):
    pass


@dataclass(frozen=True)
class ContinuumRecord:
    """One image. `observed` is in TAI, 37 s ahead of UTC since 2017."""

    observed: datetime
    segment_path: str
    geometry: DiskGeometry


def closest_record(when: datetime) -> ContinuumRecord:
    """The good-quality image nearest to a time in TAI."""
    start = (when - SEARCH_WINDOW).strftime(TIME_FORMAT)
    end = (when + SEARCH_WINDOW).strftime(TIME_FORMAT)
    records = _query(f"{SERIES}[{start}-{end}][? QUALITY=0 ?]")
    if not records:
        raise NoImageError(
            f"no usable HMI image within 3 hours of {when:%Y-%m-%d %H:%M} TAI"
        )
    return min(records, key=lambda record: abs(record.observed - when))


def latest_record() -> ContinuumRecord:
    """The newest good-quality image, usually about four days old."""
    (newest,) = _query(f"{SERIES}[$]")
    return closest_record(newest.observed)


def load_image(record: ContinuumRecord, cache_dir: Path) -> Floats:
    """The image's pixels, from the cache if it has been fetched before."""
    cached = cache_dir / f"{SERIES}.{record.observed:%Y%m%d_%H%M%S}_TAI.fits"
    if cached.exists():
        return _read_pixels(cached.read_bytes(), str(cached))
    url = JSOC_URL + record.segment_path
    downloaded = fetch(url)
    pixels = _read_pixels(downloaded, url)
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Renaming is atomic, so an interrupted run can't leave half an image.
    partial = cached.with_suffix(".partial")
    partial.write_bytes(downloaded)
    partial.replace(cached)
    return pixels


def _query(record_set: str) -> list[ContinuumRecord]:
    query = urlencode(
        {"ds": record_set, "op": "rs_list", "key": KEYWORDS, "seg": "continuum"}
    )
    reply = fetch(f"{JSOC_URL}/cgi-bin/ajax/jsoc_info?{query}")
    try:
        listing = json.loads(reply)
    except ValueError as error:
        raise JsocError(f"JSOC did not answer with JSON: {reply[:80]!r}") from error
    try:
        return _parse_listing(listing, record_set)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise JsocError(f"unexpected reply from JSOC: {reply[:200]!r}") from error


def _parse_listing(
    listing: Mapping[str, Any], record_set: str
) -> list[ContinuumRecord]:
    if listing["status"] != 0:
        raise JsocError(f"JSOC rejected {record_set}: {listing['error']}")
    if listing["count"] == 0:
        return []
    columns = {column["name"]: column["values"] for column in listing["keywords"]}
    return [
        ContinuumRecord(
            observed=datetime.strptime(columns["T_REC"][row], TIME_FORMAT),
            segment_path=segment_path,
            geometry=DiskGeometry(
                crpix1=float(columns["CRPIX1"][row]),
                crpix2=float(columns["CRPIX2"][row]),
                cdelt_arcsec=float(columns["CDELT1"][row]),
                crota2_deg=float(columns["CROTA2"][row]),
                rsun_obs_arcsec=float(columns["RSUN_OBS"][row]),
                crlt_obs_deg=float(columns["CRLT_OBS"][row]),
                crln_obs_deg=float(columns["CRLN_OBS"][row]),
            ),
        )
        for row, segment_path in enumerate(listing["segments"][0]["values"])
    ]


def _read_pixels(content: bytes, source: str) -> Floats:
    try:
        with fits.open(BytesIO(content)) as hdus:
            return np.asarray(hdus[1].data, dtype=np.float64)
    except (OSError, IndexError) as error:
        raise JsocError(f"{source} is not a FITS image") from error
