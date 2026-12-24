"""Find sunspot groups in an HMI continuum image."""

from collections import deque
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ptissunspot.errors import PtissunspotError
from ptissunspot.geometry import DiskGeometry, Floats

# Fractions of the quiet Sun's brightness at the same distance from the limb.
# Outer edge: Yeo et al. (2014), doi:10.1051/0004-6361/201322502, section 3.2.1.
# Umbra: the HMI example in Norton et al. (2017), doi:10.3847/1538-4357/aa7052.
PENUMBRA_BELOW = 0.88
UMBRA_BELOW = 0.56

# Closer to the limb than this, foreshortening stretches one HMI pixel over
# more than 4 pixels' worth of Sun and granulation contrast swamps small spots.
MIN_MU = 0.25

# Lowering this to 1 finds 3 more of the 68 NOAA regions in the README's
# validation run, and 12 more groups that NOAA doesn't list.
MIN_SPOT_AREA_MSH = 3.0

# Spots this close on the Sun belong to one group. Bipolar groups stretch
# along the equator, so the reach in longitude is longer.
LINK_LATITUDE_DEG = 4.0
LINK_LONGITUDE_DEG = 7.0


class BlankImageError(PtissunspotError):
    pass


@dataclass(frozen=True)
class SunspotGroup:
    latitude: float
    longitude: float
    carrington_longitude: float
    extent_deg: float
    area_msh: float
    umbra_area_msh: float
    spot_count: int


@dataclass(frozen=True)
class _Spot:
    latitude: float
    longitude: float
    east_edge: float
    west_edge: float
    area_msh: float
    umbra_area_msh: float


def find_groups(image: Floats, geometry: DiskGeometry) -> list[SunspotGroup]:
    """Sunspot groups in the image, largest first."""
    contrast = flatten_limb_darkening(image, geometry)
    spots = [
        spot
        for pixels in _connected_regions(contrast < PENUMBRA_BELOW)
        if (spot := _measure_spot(pixels, contrast, geometry)).area_msh
        >= MIN_SPOT_AREA_MSH
    ]
    groups = [_combine(members, geometry) for members in _link_spots(spots)]
    return sorted(groups, key=lambda group: group.area_msh, reverse=True)


def flatten_limb_darkening(image: Floats, geometry: DiskGeometry) -> Floats:
    """Brightness relative to the quiet Sun at the same mu.

    NaN where the image has no data and beyond MIN_MU.
    """
    rows, columns = np.ogrid[: image.shape[0], : image.shape[1]]
    mu = geometry.cos_heliocentric_angle(columns, rows)
    usable = (mu > MIN_MU) & np.isfinite(image)
    if not usable.any():
        raise BlankImageError("image has no usable pixels on the solar disk")

    # The median of each ring ignores spots, which cover a small part of it.
    edges = np.linspace(MIN_MU, 1.0, 51)
    ring = np.digitize(mu[usable], edges)
    brightness = image[usable]
    ring_mu: list[float] = []
    ring_brightness: list[float] = []
    for index in range(1, len(edges)):
        members = brightness[ring == index]
        if members.size:
            ring_mu.append((edges[index - 1] + edges[index]) / 2)
            ring_brightness.append(float(np.median(members)))
    profile = np.polynomial.Polynomial.fit(ring_mu, ring_brightness, deg=4)

    contrast = np.full(image.shape, np.nan)
    contrast[usable] = brightness / profile(mu[usable])
    return contrast


def _connected_regions(mask: NDArray[np.bool_]) -> list[NDArray[np.intp]]:
    """Groups of touching True pixels, diagonals included, as (row, column)."""
    unvisited = {(int(row), int(column)) for row, column in np.argwhere(mask)}
    regions: list[NDArray[np.intp]] = []
    while unvisited:
        start = unvisited.pop()
        region = [start]
        frontier = deque([start])
        while frontier:
            row, column = frontier.popleft()
            for neighbour in (
                (row + down, column + across)
                for down in (-1, 0, 1)
                for across in (-1, 0, 1)
            ):
                if neighbour in unvisited:
                    unvisited.remove(neighbour)
                    region.append(neighbour)
                    frontier.append(neighbour)
        regions.append(np.array(region, dtype=np.intp))
    return regions


def _measure_spot(
    pixels: NDArray[np.intp], contrast: Floats, geometry: DiskGeometry
) -> _Spot:
    rows, columns = pixels.T
    area = geometry.pixel_area_msh(columns, rows)
    latitude, longitude = geometry.pixel_to_heliographic(columns, rows)
    in_umbra = contrast[rows, columns] < UMBRA_BELOW
    # Spots are a few degrees wide and MIN_MU keeps longitudes within 90
    # degrees, so averaging the coordinates directly is safe.
    return _Spot(
        latitude=float(np.average(latitude, weights=area)),
        longitude=float(np.average(longitude, weights=area)),
        east_edge=float(longitude.min()),
        west_edge=float(longitude.max()),
        area_msh=float(area.sum()),
        umbra_area_msh=float(area[in_umbra].sum()),
    )


def _link_spots(spots: list[_Spot]) -> list[list[_Spot]]:
    """Chain together spots that are within linking distance of each other."""
    unlinked = list(spots)
    groups: list[list[_Spot]] = []
    while unlinked:
        members = [unlinked.pop()]
        # `members` grows while it is walked, so newly linked spots get
        # their own neighbours checked too.
        for member in members:
            near = [spot for spot in unlinked if _within_reach(member, spot)]
            members.extend(near)
            unlinked = [spot for spot in unlinked if spot not in near]
        groups.append(members)
    return groups


def _within_reach(first: _Spot, second: _Spot) -> bool:
    return (
        abs(first.latitude - second.latitude) < LINK_LATITUDE_DEG
        and abs(first.longitude - second.longitude) < LINK_LONGITUDE_DEG
    )


def _combine(spots: list[_Spot], geometry: DiskGeometry) -> SunspotGroup:
    area = np.array([spot.area_msh for spot in spots])
    longitude = float(np.average([spot.longitude for spot in spots], weights=area))
    return SunspotGroup(
        latitude=float(np.average([spot.latitude for spot in spots], weights=area)),
        longitude=longitude,
        carrington_longitude=(geometry.crln_obs_deg + longitude) % 360,
        extent_deg=max(spot.west_edge for spot in spots)
        - min(spot.east_edge for spot in spots),
        area_msh=float(area.sum()),
        umbra_area_msh=sum(spot.umbra_area_msh for spot in spots),
        spot_count=len(spots),
    )
