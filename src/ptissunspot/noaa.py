"""NOAA's daily list of numbered sunspot regions."""

import json
import re
from dataclasses import dataclass
from datetime import date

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
        location = LOCATION.fullmatch(row["location"])
        if location is None:
            raise NoaaError(
                f"region {row['region']}: unreadable location {row['location']!r}"
            )
        north_south, latitude, east_west, longitude = location.groups()
        # Spotless regions stay on the list with no area.
        if row["area"] is None or longitude == "0*":
            continue
        regions.append(
            NoaaRegion(
                observed=date.fromisoformat(row["observed_date"]),
                number=row["region"],
                latitude=int(latitude) if north_south == "N" else -int(latitude),
                longitude=int(longitude) if east_west == "W" else -int(longitude),
                area_msh=row["area"],
                spot_count=row["number_spots"],
            )
        )
    return regions
