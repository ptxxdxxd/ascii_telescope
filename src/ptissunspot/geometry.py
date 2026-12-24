"""Where a pixel of a solar image lies on the Sun.

Two right-handed frames centred on the Sun, in units of the solar radius:

- observer frame: X towards the observer, Y towards solar west, Z towards
  the projection of solar north on the sky
- heliographic frame: the observer frame tilted about Y by B0, the
  observer's latitude, so that Z is the rotation axis

Longitudes are Stonyhurst: zero on the meridian facing the observer,
positive to the west. The conventions follow Thompson (2006), A&A 449, 791.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

type Floats = NDArray[np.float64]

ARCSEC_PER_RADIAN = 180 * 3600 / np.pi


@dataclass(frozen=True)
class DiskGeometry:
    """The FITS keywords that place the Sun in a square-pixel image.

    Pixel arguments to the methods are zero-based array indices, x along
    columns. CRPIX counts from one, as in the FITS header.
    """

    crpix1: float
    crpix2: float
    cdelt_arcsec: float
    crota2_deg: float
    rsun_obs_arcsec: float
    crlt_obs_deg: float
    crln_obs_deg: float

    @property
    def observer_distance(self) -> float:
        """Distance from the Sun's centre in solar radii."""
        # RSUN_OBS is the angle to the tangent point on the limb.
        return float(1 / np.sin(self.rsun_obs_arcsec / ARCSEC_PER_RADIAN))

    def pixel_to_heliographic(
        self, x: ArrayLike, y: ArrayLike
    ) -> tuple[Floats, Floats]:
        """Latitude and longitude in degrees, NaN off the disk."""
        west, north = self.pixel_to_sky(x, y)
        to_surface = self._distance_to_surface(west**2 + north**2)
        towards = self.observer_distance - to_surface
        west = to_surface * west
        north = to_surface * north

        b0 = np.radians(self.crlt_obs_deg)
        axis = north * np.cos(b0) + towards * np.sin(b0)
        meridian = towards * np.cos(b0) - north * np.sin(b0)
        return np.degrees(np.arcsin(axis)), np.degrees(np.arctan2(west, meridian))

    def heliographic_to_pixel(
        self, latitude_deg: ArrayLike, longitude_deg: ArrayLike
    ) -> tuple[Floats, Floats]:
        """Pixel of a point on the near side of the Sun."""
        latitude = np.radians(latitude_deg)
        longitude = np.radians(longitude_deg)
        axis = np.sin(latitude)
        west = np.cos(latitude) * np.sin(longitude)
        meridian = np.cos(latitude) * np.cos(longitude)

        b0 = np.radians(self.crlt_obs_deg)
        towards = meridian * np.cos(b0) + axis * np.sin(b0)
        north = axis * np.cos(b0) - meridian * np.sin(b0)
        to_point = self.observer_distance - towards
        return self.sky_to_pixel(west / to_point, north / to_point)

    def pixel_to_sky(self, x: ArrayLike, y: ArrayLike) -> tuple[Floats, Floats]:
        """Tangents of the angles west and north of the Sun's centre."""
        scale = self.cdelt_arcsec / ARCSEC_PER_RADIAN
        column = (np.asarray(x, dtype=np.float64) - (self.crpix1 - 1)) * scale
        row = (np.asarray(y, dtype=np.float64) - (self.crpix2 - 1)) * scale
        rotation = np.radians(self.crota2_deg)
        return (
            column * np.cos(rotation) - row * np.sin(rotation),
            column * np.sin(rotation) + row * np.cos(rotation),
        )

    def sky_to_pixel(self, west: ArrayLike, north: ArrayLike) -> tuple[Floats, Floats]:
        scale = self.cdelt_arcsec / ARCSEC_PER_RADIAN
        rotation = np.radians(self.crota2_deg)
        west = np.asarray(west, dtype=np.float64)
        north = np.asarray(north, dtype=np.float64)
        column = west * np.cos(rotation) + north * np.sin(rotation)
        row = north * np.cos(rotation) - west * np.sin(rotation)
        return column / scale + self.crpix1 - 1, row / scale + self.crpix2 - 1

    def cos_heliocentric_angle(self, x: ArrayLike, y: ArrayLike) -> Floats:
        """mu: 1 at disk centre, 0 at the limb, NaN off the disk."""
        west, north = self.pixel_to_sky(x, y)
        tan2 = west**2 + north**2
        # Law of cosines in the triangle observer, surface point, Sun centre.
        line_of_sight = self._distance_to_surface(tan2) * np.sqrt(1 + tan2)
        return (self.observer_distance**2 - 1 - line_of_sight**2) / (2 * line_of_sight)

    def pixel_area_msh(self, x: ArrayLike, y: ArrayLike) -> Floats:
        """Area of the Sun a pixel covers, in millionths of a hemisphere."""
        west, north = self.pixel_to_sky(x, y)
        to_surface = self._distance_to_surface(west**2 + north**2)
        facing_area = (to_surface * self.cdelt_arcsec / ARCSEC_PER_RADIAN) ** 2
        return facing_area / self.cos_heliocentric_angle(x, y) / (2 * np.pi) * 1e6

    def _distance_to_surface(self, tan2: Floats) -> Floats:
        """Distance along X at which the line of sight meets the sphere."""
        # The point at depth t is (D - t, t * west, t * north). Setting its
        # length to 1 gives (1 + tan2) t^2 - 2 D t + D^2 - 1 = 0; the smaller
        # root is the near side.
        distance = self.observer_distance
        discriminant = distance**2 - (1 + tan2) * (distance**2 - 1)
        on_disk = np.where(discriminant >= 0, discriminant, np.nan)
        return (distance - np.sqrt(on_disk)) / (1 + tan2)
