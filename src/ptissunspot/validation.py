"""Compare detected groups with NOAA's regions for the same moment."""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

import numpy as np

from ptissunspot.detection import SunspotGroup
from ptissunspot.errors import PtissunspotError
from ptissunspot.noaa import NoaaRegion

# NOAA gives whole degrees and puts a region's centre by eye. Regions span up
# to about 10 degrees, so half of that still means the same region.
MAX_SEPARATION_DEG = 5.0

# Detection stops at 75 degrees from disk centre. Scoring stops short of that
# so a region straddling the edge isn't counted as a miss.
MAX_SCORED_LONGITUDE_DEG = 70.0


class NothingMatchedError(PtissunspotError):
    pass


@dataclass(frozen=True)
class Match:
    region: NoaaRegion
    group: SunspotGroup
    separation_deg: float

    @property
    def area_ratio(self) -> float:
        return self.group.area_msh / self.region.area_msh


@dataclass(frozen=True)
class DayComparison:
    matches: list[Match]
    missed: list[NoaaRegion]
    unlisted: list[SunspotGroup]


@dataclass(frozen=True)
class Summary:
    regions: int
    matched: int
    unlisted: int
    median_separation_deg: float
    median_area_ratio: float


def match_regions(
    groups: Sequence[SunspotGroup], regions: Sequence[NoaaRegion]
) -> DayComparison:
    """Pair groups with regions one to one, closest pairs first."""
    pairs = sorted(
        (
            Match(region, group, _separation_deg(region, group))
            for region in regions
            for group in groups
        ),
        key=lambda pair: pair.separation_deg,
    )
    matches: list[Match] = []
    for pair in pairs:
        if pair.separation_deg > MAX_SEPARATION_DEG:
            break
        if all(
            pair.region != taken.region and pair.group != taken.group
            for taken in matches
        ):
            matches.append(pair)
    matched_regions = [match.region for match in matches]
    matched_groups = [match.group for match in matches]
    return DayComparison(
        matches=sorted(
            (match for match in matches if _is_scored(match.region)),
            key=lambda match: match.region.number,
        ),
        missed=[
            region
            for region in regions
            if region not in matched_regions and _is_scored(region)
        ],
        unlisted=[
            group
            for group in groups
            if group not in matched_groups and _is_scored(group)
        ],
    )


def _is_scored(place: NoaaRegion | SunspotGroup) -> bool:
    return abs(place.longitude) <= MAX_SCORED_LONGITUDE_DEG


def summarize(days: Sequence[DayComparison]) -> Summary:
    matches = [match for day in days for match in day.matches]
    if not matches:
        raise NothingMatchedError("no NOAA region was matched in this period")
    return Summary(
        regions=len(matches) + sum(len(day.missed) for day in days),
        matched=len(matches),
        unlisted=sum(len(day.unlisted) for day in days),
        median_separation_deg=median(match.separation_deg for match in matches),
        median_area_ratio=median(match.area_ratio for match in matches),
    )


def _separation_deg(region: NoaaRegion, group: SunspotGroup) -> float:
    """Great-circle angle, by the haversine formula."""
    region_latitude, group_latitude = np.radians([region.latitude, group.latitude])
    half_north = (group_latitude - region_latitude) / 2
    half_west = np.radians(group.longitude - region.longitude) / 2
    haversine = (
        np.sin(half_north) ** 2
        + np.cos(region_latitude) * np.cos(group_latitude) * np.sin(half_west) ** 2
    )
    return float(np.degrees(2 * np.arcsin(np.sqrt(haversine))))
