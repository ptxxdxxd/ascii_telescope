"""Solar images with spots at known places."""

from dataclasses import dataclass

import numpy as np

from ptissunspot.geometry import DiskGeometry, Floats

QUIET_CENTRE_DN = 58_000.0


@dataclass(frozen=True)
class PlantedSpot:
    latitude: float
    longitude: float
    radius_deg: float
    umbra_radius_deg: float = 0.0

    @property
    def area_msh(self) -> float:
        return float(1 - np.cos(np.radians(self.radius_deg))) * 1e6

    @property
    def umbra_area_msh(self) -> float:
        return float(1 - np.cos(np.radians(self.umbra_radius_deg))) * 1e6


def full_disk_geometry(size: int = 1024) -> DiskGeometry:
    """An HMI frame binned to size x size, stored upside down as HMI's are."""
    return DiskGeometry(
        crpix1=size / 2 + 3.2,
        crpix2=size / 2 - 1.7,
        cdelt_arcsec=0.504 * 4096 / size,
        crota2_deg=180.0136,
        rsun_obs_arcsec=970.4,
        crlt_obs_deg=2.887737,
        crln_obs_deg=211.4,
    )


def render_sun(
    geometry: DiskGeometry, spots: list[PlantedSpot], size: int = 1024
) -> Floats:
    """Limb-darkened disk with 3% granulation noise, NaN off the disk."""
    y, x = np.mgrid[0:size, 0:size]
    mu = geometry.cos_heliocentric_angle(x, y)
    # Limb darkening near 617 nm, Neckel & Labs (1994) shape to two terms.
    quiet = QUIET_CENTRE_DN * (1 - 0.55 * (1 - mu) - 0.15 * (1 - mu) ** 2)
    noise = np.random.default_rng(20261114).normal(1.0, 0.03, (size, size))
    image = quiet * noise

    latitude, longitude = np.radians(geometry.pixel_to_heliographic(x, y))
    for spot in spots:
        spot_latitude, spot_longitude = np.radians([spot.latitude, spot.longitude])
        cos_separation = np.sin(latitude) * np.sin(spot_latitude) + np.cos(
            latitude
        ) * np.cos(spot_latitude) * np.cos(longitude - spot_longitude)
        separation = np.degrees(np.arccos(np.clip(cos_separation, -1, 1)))
        image[separation < spot.radius_deg] *= 0.75
        image[separation < spot.umbra_radius_deg] *= 0.4
    return image
