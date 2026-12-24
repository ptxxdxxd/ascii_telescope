"""NOAA's daily list of numbered sunspot regions."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

# A JSON value can be anything until it has been checked.
from typing import Any

from ptissunspot.download import fetch
from ptissunspot.errors import PtissunspotError

REGIONS_URL = "https://services.swpc.noaa.gov/json/solar_regions.json"

# "N15W0*" is a region that has rotated past the limb.
LOCATION = re.compile(r"([NS])(\d\d)([EW])(\d\d|0\*)")


class NoaaError(PtissunspotError):
    pass


@dataclass(frozen=True)
class NoaaRegion:
    """A region with visible spots. Position and area hold at the end of
    `observed`, 24:00 UTC."""

    observed: date
    number: int
    latitude: int
    longitude: int
    area_msh: int
    spot_count: int


def fetch_regions() -> bytes:
    """The current list, which covers about the last 30 days."""
    return fetch(REGIONS_URL)


def parse_regions(reply: bytes) -> list[NoaaRegion]:
    try:
        rows = json.loads(reply)
    except ValueError as error:
        raise NoaaError(f"region list is not JSON: {reply[:80]!r}") from error
    regions: list[NoaaRegion] = []
    for row in rows:
        try:
            region = _parse_row(row)
        except (KeyError, TypeError, ValueError) as error:
            raise NoaaError(f"unexpected entry in the region list: {row}") from error
        if region is not None:
            regions.append(region)
    return regions


def _parse_row(row: Mapping[str, Any]) -> NoaaRegion | None:
    """None for a region with no visible spots."""
    location = LOCATION.fullmatch(row["location"])
    if location is None:
        raise ValueError(row["location"])
    north_south, latitude, east_west, longitude = location.groups()
    # Spotless regions stay on the list with no area.
    if row["area"] is None or longitude == "0*":
        return None
    return NoaaRegion(
        observed=date.fromisoformat(row["observed_date"]),
        number=row["region"],
        latitude=int(latitude) if north_south == "N" else -int(latitude),
        longitude=int(longitude) if east_west == "W" else -int(longitude),
        area_msh=int(row["area"]),
        spot_count=int(row["number_spots"]),
    )
